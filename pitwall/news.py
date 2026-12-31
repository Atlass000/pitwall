"""Headlines of a short list of public sources, turned into dated facts by rules that can be read. What was checked and when: docs/NEWS.md

Only the title, the link, the time and the fact are kept, never the text of an article. The words of a page are data: nothing in them is followed.
A rule that is not sure says no. A missing fact costs a little accuracy, an invented one costs the trust in the forecast.
"""
import hashlib
import html
import re
import time
import unicodedata
import xml.etree.ElementTree as ET  # entities and document types are refused before parsing, see items_of  # nosec B405
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .telemetry.client import ABSENT, AGAIN, AGENT, REFUSED, Trouble, reason

MAX_BYTES, MAX_ITEMS, MAX_TITLE = 2_000_000, 300, 300
OLDEST = 21  # days before a race from which its news are read
WEEKEND = 4  # days before the race day. A headline that names no race counts only inside them
Fact = dict[str, Any]


@dataclass(frozen=True)
class Feed:
    """`on`: its robots.txt and its terms were read and allow this use. The others are asked only when the owner names them."""
    key: str
    name: str
    url: str
    status: str  # official or reported
    on: bool
    note: str
    form: str = "rss"
    gap: float = 2.  # seconds between two requests, at least the Crawl-delay of robots.txt
    site: str = ""  # where its links lead, if that is not where the feed is. Only tests use it


FEEDS = (
    Feed("fia", "FIA news", "https://www.fia.com/rss/news", "official", True, "robots.txt allows it. The terms allow personal, non-commercial use that names the source", gap=10.),
    Feed("fia_documents", "FIA documents", "https://www.fia.com/documents/championships/fia-formula-one-world-championship-14", "official", False,
         "the terms reserve championship information, so ask the FIA first. A title names the car and the offence but not the penalty", "documents", 10.),
    Feed("formula1", "Formula 1", "https://www.formula1.com/en/latest/all.xml", "official", False, "its guidelines forbid text and data mining without a licence. The feed gives no dates"),
    Feed("racefans", "RaceFans", "https://www.racefans.net/feed/", "reported", False, "robots.txt allows it, but the terms refer to a notice that could not be read"),
    Feed("sky", "Sky Sports", "https://www.skysports.com/rss/12433", "reported", False, "the terms could not be read"),
    Feed("crash", "Crash.net", "https://www.crash.net/rss/f1", "reported", False, "robots.txt and the terms were not read"),
    Feed("planetf1", "PlanetF1", "https://www.planetf1.com/feed", "reported", False, "robots.txt and the terms were not read"),
)


# ---------------------------------------------------------------- reading a feed
class Stay(HTTPRedirectHandler):
    """A redirect may only stay on the same site."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        a, b = urlsplit(req.full_url), urlsplit(newurl)
        if (a.scheme, a.netloc) != (b.scheme, b.netloc):
            raise Trouble("refused", f"sent on to another site: {b.netloc[:80]}", code)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, sleep=time.sleep, timeout: float = 30) -> bytes:
    """One page of limited size, with two more attempts if the site is busy. A refusal is final."""
    if not url.startswith(("https://", "http://127.0.0.1:")):
        raise ValueError("Only https is used outside this computer")
    why, http = "", None
    for attempt in range(3):
        if attempt:
            sleep(5 * attempt)
        try:
            with build_opener(Stay).open(Request(url, headers={"User-Agent": AGENT, "Accept": "application/rss+xml, application/xml, text/html, text/plain"}), timeout=timeout) as answer:  # noqa: S310 - checked above
                body = answer.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise Trouble("unexpected", f"more than {MAX_BYTES // 1_000_000} MB", 200, attempt + 1)
            return body
        except HTTPError as e:
            http = e.code
            e.close()
            if http not in AGAIN:
                raise Trouble("absent" if http in ABSENT else "refused" if http in REFUSED else "unexpected", f"HTTP {http}", http, attempt + 1) from e
            why = f"HTTP {http}"
        except (URLError, OSError, HTTPException) as e:
            why = reason(e)
            if "Tunnel connection failed: 40" in why:  # the network of this computer does not allow the site
                raise Trouble("refused", why, 403, attempt + 1) from e
    raise Trouble("failed", why, http, 3)


def plain(text: str | None) -> str:
    """One line of text without markup, control signs or signs that change the direction of writing."""
    text = html.unescape(text or "")
    text = html.unescape(re.sub(r"<[^>]*>", " ", text))
    text = re.sub(r"<[^>]*>?", " ", text)
    text = "".join(" " if c.isspace() else c for c in text if c.isspace() or unicodedata.category(c)[0] != "C")
    return re.sub(r" +", " ", text).strip()


def safe_link(link: str | None, home: str) -> str | None:
    """The link if it is https and belongs to the site of the feed."""
    try:
        u, h = urlsplit((link or "").strip()), urlsplit(home)
        site = ".".join((h.hostname or "").split(".")[-2:])
        ok = u.scheme == "https" and not u.username and not u.password and u.port in (None, 443) and u.hostname and (u.hostname == h.hostname or u.hostname.endswith("." + site) or u.hostname == site)
    except ValueError:
        return None
    return u.geturl() if ok and len(u.geturl()) <= 500 and not re.search(r"[\s<>\"']", u.geturl()) else None


def moment(text: str | None) -> datetime | None:
    """An RSS or Atom time stamp in UTC. A time without a zone is not trusted."""
    for read in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            t = read((text or "").strip())
        except (ValueError, TypeError, IndexError):
            continue
        if t.tzinfo:
            return t.astimezone(timezone.utc)
    return None


def items_of(body: bytes, home: str) -> list[tuple[str, str, datetime | None]]:
    """(title, link, time) of an RSS 2.0 or Atom feed. Titles that are too long and links to other sites are left out."""
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise Trouble("unexpected", "the feed is not UTF-8") from e
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I) or "\0" in text:
        raise Trouble("unexpected", "the feed has a document type or entities, which are never needed and can do harm")
    try:
        root = ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", text))  # noqa: S314 - no document type, no entities, limited size  # nosec B314
    except (ET.ParseError, RecursionError) as e:
        raise Trouble("unexpected", "the feed is not valid XML") from e
    name = lambda e: str(e.tag).rsplit("}", 1)[-1]
    if name(root) not in ("rss", "feed", "RDF"):
        raise Trouble("unexpected", "not an RSS or Atom feed")
    out = []
    for node in [e for e in root.iter() if name(e) in ("item", "entry")][:MAX_ITEMS]:
        part = {name(e): e for e in reversed(list(node))}
        title = plain("".join(part["title"].itertext())) if "title" in part else ""
        links = [e.get("href") or e.text for e in node if name(e) == "link" and e.get("rel", "alternate") == "alternate"]
        link = next((x for x in (safe_link(v, home) for v in links) if x), None)
        when = next((t for t in (moment(part[k].text) for k in ("pubDate", "published", "updated", "date") if k in part) if t), None)
        if title and link and len(title) <= MAX_TITLE:
            out.append((title, link, when))
    return out


class Links(HTMLParser):
    """The text of every link to a PDF."""

    def __init__(self):
        super().__init__()
        self.href, self.words, self.found = None, [], []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and self.href is None:
            href = dict(attrs).get("href") or ""
            self.href, self.words = (href if href.lower().endswith(".pdf") else None), []

    def handle_data(self, data):
        if self.href is not None:
            self.words.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.found.append((self.href, plain(" ".join(self.words))))
            self.href = None


def paris(text: str) -> datetime | None:
    """The times in the document list, 05.12.26 19:36, are those of Paris."""
    try:
        t = datetime.strptime(text, "%d.%m.%y %H:%M")
        try:
            return t.replace(tzinfo=ZoneInfo("Europe/Paris")).astimezone(timezone.utc)
        except ZoneInfoNotFoundError:  # Windows without the package tzdata. Winter time is the later one, so nothing is known too early
            return t.replace(tzinfo=timezone(timedelta(hours=1))).astimezone(timezone.utc)
    except ValueError:
        return None


def documents_of(body: bytes, home: str) -> list[tuple[str, str, datetime | None]]:
    """The same for the list of documents of the FIA. The PDFs are not opened."""
    p = Links()
    p.feed(body.decode("utf8", "replace"))
    out = []
    for href, text in p.found[:MAX_ITEMS]:
        m = re.search(r"(.*?)\s*Published on\s*:?\s*(\d\d\.\d\d\.\d\d \d\d:\d\d)", text)
        link = safe_link(urljoin(home, href), home)
        if m and link and len(m[1]) <= MAX_TITLE:
            out.append((m[1].strip(), link, paris(m[2])))
    if not out:
        raise Trouble("unexpected", "no documents were found on the page")
    return out


# ---------------------------------------------------------------- names and races
ALIASES = dict(  # what a headline may call a race besides its own name
    bahrain="bahrain|sakhir", jeddah="saudi( arabian?)?|jeddah", melbourne="australian? (gp|grand prix)|australia|melbourne|albert park", suzuka="japanese (gp|grand prix)|japan|suzuka", shanghai="chinese (gp|grand prix)|china|shanghai",
    miami="miami", montreal="canadian (gp|grand prix)|canada|montreal", monaco="monaco|monte carlo", portimao="portuguese (gp|grand prix)|portugal|portimao|algarve", silverstone="british (gp|grand prix)|silverstone",
    spielberg="austrian (gp|grand prix)|austria|spielberg|red bull ring", hungaroring="hungarian (gp|grand prix)|hungary|hungaroring|budapest", monza="italian (gp|grand prix)|italy|monza", madring="spanish (gp|grand prix)|spain|madrid|madring",
    baku="azerbaijan|baku", istanbul="turkish (gp|grand prix)|turkiye|turkey|istanbul", austin="(united states|us|usa) (gp|grand prix)|austin|cota", interlagos="(brazilian|sao paulo) (gp|grand prix)|brazil|sao paulo|interlagos",
    lusail="qatar|lusail|losail") | {"spa-francorchamps": "belgian (gp|grand prix)|belgium|spa|spa-francorchamps", "marina-bay": "singapore|marina bay", "mexico-city": "mexico( city)?|mexican (gp|grand prix)", "las-vegas": "(las )?vegas",
                                     "yas-marina": "abu dhabi|yas marina", "catalunya": "barcelona|catalunya", "imola": "imola|emilia[- ]romagna", "zandvoort": "dutch (gp|grand prix)|netherlands|zandvoort", "sepang": "malaysian? (gp|grand prix)|malaysia|sepang"}
NUMBERS = dict(zip("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen twenty thirty forty".split(), [*range(1, 16), 20, 30, 40]))


def simple(text: str) -> str:
    """Lower case, no accents, straight quotes, numbers as digits: the form in which all rules read."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text.replace("ı", "i").replace("ø", "o")) if not unicodedata.combining(c)).lower()
    text = re.sub("[‘’`´]", "'", re.sub("[“”«»]", '"', re.sub("[‐‑‒–—−]", "-", text)))
    return re.sub(rf"\b({'|'.join(NUMBERS)})\b", lambda m: str(NUMBERS[m[1]]), text)


def surname(name: str) -> str:
    return re.sub(r" (jr|sr)\.?$", "", simple(name)).split(" ")[-1]


def slug(name: str) -> str:
    """An id in the style of F1DB for somebody it does not know yet."""
    return re.sub(r"[^a-z0-9]+", "-", simple(name)).strip("-")


def people(text: str, entries: list[dict[str, Any]]) -> list[tuple[int, str]]:
    """(position, driver_id) of everybody of the entry list who is named, by family name as a whole word."""
    out: dict[str, int] = {}
    for e in entries:
        for m in re.finditer(rf"(?<![\w-]){re.escape(surname(e['name']))}(?![\w-])(?! (sr|senior)\b)", text):
            out.setdefault(e["driver_id"], m.start())
    return sorted((at, who) for who, at in out.items())


def teams(text: str, entries: list[dict[str, Any]]) -> list[str]:
    text = text.replace("red bull ring", "").replace("visa cash app ", "")
    return [t for t in dict.fromkeys(e["constructor_id"] for e in entries) if re.search(rf"\b{t.replace('-', '[ -]')}\b", text)]


def races_in(text: str) -> set[str]:
    return {c for c, pattern in ALIASES.items() if re.search(rf"\b({pattern})\b", text)}


# ---------------------------------------------------------------- the rules, all on the simple form
PLACE = r"(\d{1,2})[- ](?:grid[- ])?(?:place|position|spot|slot)s?\b"
KINDS = (  # what a headline is about. The first that fits counts
    ("substitution", r"\b(replac(es?|ed|ing)|stand(s|ing)? in|stood in|deputi[sz](es?|ing|ed)|step(s|ped|ping)? in|fill(s|ed|ing)? in|substitut(es?|ed|ing)|sub(s|bing)? for|call(s|ed)? up)\b"),
    ("not_racing", r"\b(miss(es|ed|ing)?|ruled out|sidelined|withdr[ae]ws?|withdrawn|pull(s|ed)? out|sit(s|ting)? out|skips?|unfit|race ban|banned|out of)\b"),
    ("pit_lane_start", r"\bpit[- ]?lane start|\bstart(s|ing)?\b.{0,40}\b(from|in) (the )?pit[- ]?lane\b"),
    ("grid_penalty", rf"\bgrid (penalt|drop|demotion|sanction)|{PLACE}.{{0,20}}\b(penalt|drop|demotion)|\b(back|rear) of (the )?(grid|field)\b|\b(demoted|relegated|drop(s|ped)?|los(es|t)) .{{0,12}}{PLACE}.*\bgrid\b|\bpenalt(y|ies)\b"),
    ("power_unit", r"\b(power units?|engines?|energy store|turbocharger|control electronics|gearbox)\b"),
    ("upgrade", r"\b(upgrades?|upgraded|updates?|new (floor|front wing|rear wing|sidepods?|parts|bodywork))\b"),
)
SERIES = r"\b(f[234]|formula ?([2-4]|e|regional|academy)|f1 academy|indycar|indy 500|moto(gp|[23e])|wec|wrc|le mans|nascar|imsa|rally\w*|dakar|supercup|super formula|dtm|gt[34]|kart\w*|e-?sports?|sim rac\w+)\b"
ASKING = r"\?|^(could|will|can|should|would|who|whose|why|what|what's|how|when|where|which|is|are|does|do|did|has|have|was)\b"
UNSURE = (r"\b(could|might|would|should|possibl[ey]|potential(ly)?|probabl[ey]|likely|unlikely|expect(s|ed)?|fac(e|es|ing)|risk(s|ing)?|threat(s|en|ens|ened)?|loom(s|ing)?|fear(s|ed)?|rumou?r(s|ed)?|reportedly|claim(s|ed)?|"
          r"consider(s|ing|ed)?|hop(e|es|ing)|want(s|ed)?|if|unless|doubt(s|ful)?|investigat\w+|summon\w*|await(s|ing)?|pending|call(s|ed)? for|urges?|asks?|predict(s|ed|ion)?|warn(s|ed|ing)?|eye(s|ing)?|mull(s|ing)?|weigh(s|ing)?|"
          r"poised|in line for|danger|appeal(s|ed)?|plan(s|ned|ning)?|think(s|ing)?|talks|suggest(s|ed)?|hint(s|ed)?|near(s|ing)?|clos(e|ing) to|on the verge|brink|bet(s|ting)?|odds|scenario|theory|explain(s|ed|er)?|ponder(s|ing)?)\b"
          r"|(?<!\d )\bmay\b(?! \d)")
CLEAR = r"\b(avoid(s|ed)?|escap(e|es|ed)|dodg(e|es|ed)|spared|clear(s|ed)|overturn(s|ed)?|rescind(s|ed)?|cancel(s|led)?|scrap(s|ped)?|quash(es|ed)?|revok(es|ed)|annul(s|led)?|reprieve|no (further action|action|penalty|grid penalty|grid drop)|without (a )?penalty|off the hook|not penali[sz]ed|unpunished|lifted)\b"
WELL = r"\b((declared|passed|deemed) fit|fit to race|cleared to (race|drive)|will race|return(s|ed|ing)?|back (in|from|for)|recover(s|ed)?)\b"
DENIED = r"\b(not|never|no|den(y|ies|ied)|dismiss(es|ed)?|reject(s|ed)?|rules out|rule out|ruling out|refut(es|ed)|den(ial|ying)|insists?|unaware|false|wrongly|rather|hoax|fake|joke|untrue|myth|mistakenly|satire)\b|n't\b"
PAST = (r"\b(last (year|season|time|week|weekend|month)|years? ago|on this day|throwback|flashback|retro|histor(y|ic)|remember\w*|recall\w*|look(s|ing)? back|reflect(s|ed|ing)?|still (hurts?|angry)|when he|once|former(ly)?|career|classic|"
        r"greatest|worst|best|ranked|season review|of the season|this season|so far|in \d{4}|on (his|her|their))\b")
LATER = r"\b(20\d\d|next (year|season|race|week|month|round)|long[- ]term|contract|sign(s|ed)|from 20\d\d|full[- ]time|permanent(ly)?|seat|line-?up)\b"
OFFICE = r"\b(boss|principal|chief|engineer|engineers|ceo|director|adviser|advisor|mechanic|commentator|pundit|president|sponsor|supplier|contender|leader|champion)\b"
PRACTICE = r"\b(fp ?[123]|practice (session|1|2|3|outing|run)|(first|1st|opening|friday|second|final) practice|rookie (session|outing)|test(s|ing)?|media day|shakedown|demo)\b"
SPRINT_CAUSE = r"\b(after|for|in|over|following) (the )?(silverstone )?sprint (crash|collision|clash|incident|contact|shunt|tangle)\b|\bafter (the )?sprint\b"
CAUSE = r",? \b(for|after|following|over) (\w+ing\b|(a |an |the )?(\w+ )?(collision|crash|clash|contact|incident|tangle|shunt|block))|\b(as|while|but|promot\w+|handing|gifting|putting|giving|lifting|to the benefit)\b"
SPEECH = r"^[^:]{0,60}\b(boss|principal|chief|engineer|director)\b[^:]{0,20}:|^(the )?{names}( and {names})?:"
OUT = r"\b((to |will |set to |forced to )?miss(es|ing)?|(is |has been )?ruled out (of|for|from|at)|sidelined (for|from|at)|(to |has )?withdr(awn?|aws|ew)( from| of)|(to |has )?pull(s|ed)? out of|(to |will )?sits? out|(to |will )?skips?|unfit (for|to race)|banned (from|for)|out of|race ban (for|at|rules him out))\b"
STAND = r"(?:(?:to |will |set to |called (?:up|in) to |drafted in to )?(?:replaces?|replacing|stands? in for|standing in for|stood in for|steps? in for|stepping in for|deputi[sz]es? for|deputi[sz]ing for|fills? in for|filling in for|substitutes? for|substituting for|subs? for))"


def clause(text: str) -> str:
    """The first half of a sentence such as `Hadjar to miss the race, Lawson steps in`."""
    return re.split(CAUSE + "|, ", text, maxsplit=1)[0]


def why_not(text: str, race: dict[str, Any], kind: str, names: str) -> str | None:
    """The first reason not to believe a headline, in plain words."""
    here, year = races_in(text), re.findall(r"\b(?:19|20)\d\d\b", text)
    quoted = " ".join(re.findall(r"\"[^\"]*\"|(?<!\w)'[^']{12,}'(?!\w)", text))
    checks = (
        (re.search(SERIES, text), "it is about another series"),
        (re.search(ASKING, text), "it is a question"),
        (re.search(UNSURE, text), "it does not say that it is certain"),
        (re.search(CLEAR, text) or (kind == "not_racing" and re.search(WELL, clause(text))), "it says that it does not happen"),
        (re.search(DENIED, text), "it contains a denial"),
        (re.search(PAST, text) or any(int(y) < race["season"] for y in year), "it looks back"),
        (here - {race["circuit_id"]}, "it names another race"),
        (re.search(SPEECH.replace("{names}", f"({names})"), text) or (quoted and any(re.search(p, quoted) for _, p in KINDS)), "it repeats what somebody said"),
        (re.search(r"\bsprint\b", text) and not re.search(SPRINT_CAUSE, text), "it is about the sprint"),
        (re.search(r"\bteam-?mate", text), "it speaks of a team mate without saying who"),
    )
    return next((why for hit, why in checks if hit), None)


def rules(title: str, race: dict[str, Any], entries: list[dict[str, Any]], known: dict[str, tuple[str, str]] | None = None) -> Fact | None:
    """What one headline says about this race, or None if it is about something else.

    The answer has kind, driver_id, constructor_id, places, why_not, clears, and for a stand-in `stand_in` (id, name) and `replaces`."""
    text = simple(title)
    text = re.sub(r"\b(will not|won't|cannot|can't|unable to|not) (race|compete|take part|start)\b(?! from| in the pit| on)", "to miss the race", text)
    kind = next((k for k, pattern in KINDS if re.search(pattern, text)), None)
    named, made = people(text, entries), teams(text, entries)
    if not kind or not (named or made):
        return None
    if kind == "power_unit" and re.search(r"\bgrid (penalt|drop)", text):
        kind = "grid_penalty"
    if kind in ("substitution", "not_racing") and not re.search(STAND + "|" + OUT + r"|\breplaced (by|with)\b|\breplaces? .* with\b", text):
        later = next((k for k, pattern in KINDS[2:] if re.search(pattern, text)), None)  # "steps in" or "misses" in another sense
        if later is None:
            return None
        kind = later
    ids = "|".join(re.escape(surname(e["name"])) for e in entries)
    out = dict(kind=kind, driver_id=named[0][1] if len(named) == 1 else None, constructor_id=None, places=None, why_not=why_not(text, race, kind, ids), clears=False)
    out["clears"] = len(named) == 1 and kind in ("grid_penalty", "pit_lane_start", "not_racing") and out["why_not"] == "it says that it does not happen"
    if kind == "substitution" and re.search(OUT, clause(text)) and not out["why_not"]:
        first = stand_in(text, title, out, race, entries, known or {})
        return absence(clause(text), title, out | dict(kind="not_racing"), race, entries, known) if first["why_not"] else first
    if out["why_not"]:
        return out
    return dict(substitution=stand_in, not_racing=absence, pit_lane_start=lane, grid_penalty=penalty, power_unit=engine, upgrade=parts)[kind](text, title, out, race, entries, known or {})


def subject(text: str, out: Fact, entries) -> tuple[str, Fact]:
    """The part of the sentence that says what happened, and the one driver in it. `for impeding Piastri` names somebody else."""
    head = re.split(CAUSE, text, maxsplit=1)[0]
    here = people(head, entries)
    who = here[0][1] if len(here) == 1 else None
    why = None if who else "it names more than one driver" if here else "it does not name a driver"
    return head, out | dict(driver_id=who, constructor_id=next((e["constructor_id"] for e in entries if e["driver_id"] == who), None), why_not=why)


def penalty(text, title, out, race, entries, known):
    if re.search(r"\d+[- ]seconds?\b|\btime penalt|\bfined?\b|\breprimand|\bpenalty points?\b|\bdrive-through\b|\bstop-go\b", text):
        return out | dict(why_not="it is not a penalty on the grid")
    head, out = subject(text, out, entries)
    if out["why_not"]:
        return out
    grid = bool(re.search(r"\bgrid\b", text))
    sizes = {int(m[1]) for m in re.finditer(PLACE, text)}
    if grid and re.search(r"\b(start(s|ing)?|sent|demoted|relegated|drop(s|ped)?|moved)\b.{0,30}\b(back|rear) of (the )?(grid|field)\b|\bback[- ]of[- ](the[- ])?grid (penalty|start)", head):
        return out | dict(places=len(entries))
    lost = re.search(rf"{PLACE}.{{0,30}}\b(penalt|drop|demotion|sanction)|\b(demoted|relegated|drop(s|ped)?|los(es|t)|moved (back|down)|penali[sz]ed)\b.{{0,12}}{PLACE}|\bpenalt.*\b{PLACE}", text)
    if grid and lost and len(sizes) == 1 and 1 <= max(sizes) <= 80:
        return out | dict(places=sizes.pop())
    return out | dict(why_not="it does not say how many places are lost" if grid and not sizes else "it is not clearly a penalty on the grid")


def lane(text, title, out, race, entries, known):
    head, out = subject(text, out, entries)
    return out if out["why_not"] or re.search(KINDS[2][1], head) else out | dict(why_not="it does not clearly say who starts from the pit lane")


def absence(text, title, out, race, entries, known):
    head, out = subject(clause(text), out, entries)
    if out["why_not"]:
        return out
    m = re.search(OUT, head)
    rest = head[m.end():] if m else ""
    event = r"(grand prix|gp|race|weekend|event|silverstone)".replace("silverstone", ALIASES.get(race["circuit_id"], "race"))
    if not m or not re.match(rf"\W*(the |this |his |home |sunday's |whole |entire |rest of (the )?|remainder of (the )?)*({'|'.join(str(race['season']).split())} )?{event}\b", rest):
        return out | dict(why_not="it does not clearly say that the race is missed")
    if re.search(PRACTICE + r"|\b(qualifying|q[123]|podium|points|win|victory|lap|pole|start of)\b", rest):
        return out | dict(why_not="it is about a part of the weekend, not the race")
    return out


def stand_in(text, title, out, race, entries, known):
    m = re.search(rf"(.*?)\b{STAND}\b(.*)", text)
    before, after = (m[1], m[2]) if m else ("", "")
    if m2 := re.search(r"(.*?)\b(?:is |has been |to be |will be )?replaced by\b(.*)", text):
        before, after = m2[2], m2[1]
    elif m2 := re.search(r"\b(?:replaces?|replaced)\b(.*?)\bwith\b(.*)", text):
        before, after = m2[2], m2[1]
    gone = people(after, entries)
    if len(gone) != 1 or re.search(rf"\b{surname(name_of(gone[0][1], entries))}'s?\b", after):
        return out | dict(driver_id=None, why_not="it does not clearly say who is replaced")
    away = gone[0][1]
    if re.search(OFFICE, text) or re.search(LATER.replace("20\\d\\d", rf"(?!{race['season']}\b)20\d\d"), text):
        return out | dict(why_not="it is not about a car in this race")
    if re.search(PRACTICE, text):
        return out | dict(why_not="it is about a part of the weekend, not the race")
    inside, others = people(before, entries), {}
    for family, who in known.items():
        if re.search(rf"(?<![\w-]){re.escape(family)}(?![\w-])", before):
            others[who[0]] = who
    others = {k: v for k, v in others.items() if k not in {e["driver_id"] for e in entries}}
    if len(inside) + len(others) != 1:
        return out | dict(driver_id=None, why_not="it does not clearly say who drives instead")
    who = (inside[0][1], name_of(inside[0][1], entries)) if inside else next(iter(others.values()))
    team = next(e["constructor_id"] for e in entries if e["driver_id"] == away)
    return out | dict(driver_id=who[0], constructor_id=team, stand_in=who, replaces=away)


def engine(text, title, out, race, entries, known):
    if not re.search(r"\b(new|fresh|extra|additional|\d(st|nd|rd|th)|fourth|fifth|sixth)\b.{0,20}\b(power unit|engine|energy store|turbocharger|control electronics|gearbox)\b", text) or \
            not re.search(r"\b(tak(es?|ing)|fits?|fitted|gets?|introduc(es?|ed)|chang(es?|ed)|receives?|us(es?|ing)|installs?|given|runs?)\b", text) or re.search(OFFICE + "|" + LATER, text):
        return None
    head, out = subject(text, out, entries)
    return out | dict(why_not=out["why_not"] or NO_EFFECT["power_unit"])


def parts(text, title, out, race, entries, known):
    if not re.search(r"\b(bring(s|ing)?|introduc(es?|ed|ing)|unveil(s|ed)?|unleash(es|ed)?|debut(s|ed)?|reveal(s|ed)?|fits?|fitted|runs?|running|adds?|confirm(s|ed)?|arrives?|with)\b", text):
        return None
    made = teams(text, entries)
    return out | dict(driver_id=None, constructor_id=made[0] if len(made) == 1 else None, why_not=NO_EFFECT["upgrade"] if len(made) == 1 else "it does not name exactly one team")


NO_EFFECT = dict(power_unit="a new power unit has no defined effect. A penalty for it is a fact of its own", upgrade="an upgrade has no defined effect. Its result shows in practice")


def name_of(who, entries):
    return next(e["name"] for e in entries if e["driver_id"] == who)


def document(title: str, link: str, race: dict[str, Any], entries: list[dict[str, Any]]) -> Fact | None:
    """A title from the document list of the FIA. It names the car and the offence. The penalty itself is only in the PDF, which is not read."""
    text = simple(title)
    about = re.search(r"/(?:doc_\d+_-_)?(\d{4})_([a-z_]+?)_grand_prix", simple(link))
    if not about or int(about[1]) != race["season"] or slug(race["name"]).removesuffix("-grand-prix") != about[2].replace("_", "-"):
        return None
    m = re.search(r"\b(infringement|decision|offence)\b.*?\bcar (\d+)\b", text)
    who = [e for e in entries if m and e["number"] == int(m[2])]
    if not who:
        return None
    clears = "no further action" in text
    return dict(kind="other", driver_id=who[0]["driver_id"], constructor_id=who[0]["constructor_id"], places=None, clears=clears,
                why_not="the stewards took no further action" if clears else "the title does not say what the penalty is. It is in the document")


# ---------------------------------------------------------------- facts of a race
def utc(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def item(feed: Feed, title: str, link: str, when: datetime | None, read: datetime) -> dict[str, Any]:
    """What is kept of a headline. A time in the future is a mistake of the source, so the time of reading counts."""
    return dict(title=title, source=dict(name=feed.name, url=link), published_utc=utc(min(when, read)) if when else None, read_utc=utc(read), status=feed.status)


def judge(items: list[dict[str, Any]], race: dict[str, Any], entries: list[dict[str, Any]], known: dict[str, tuple[str, str]] | None = None,
          grid: list[dict[str, Any]] | None = None, qualifying: list[dict[str, Any]] | None = None) -> list[Fact]:
    """All facts about one race, from headlines read now and earlier. `race` needs season, name, circuit_id, date and race_utc.

    One page gives one fact, and its newest title counts, because sources correct themselves."""
    day = datetime.fromisoformat(race["date"]).replace(tzinfo=timezone.utc)
    start = datetime.fromisoformat(race["race_utc"]) if race.get("race_utc") else day + timedelta(days=1)
    pages: dict[str, dict[str, Any]] = {}
    for i in sorted(items, key=lambda i: i["read_utc"]):
        pages[i["source"]["url"]] = i
    facts = []
    for url, i in pages.items():
        when = datetime.fromisoformat(i["published_utc"]) if i["published_utc"] else None
        if when and not day - timedelta(days=OLDEST) <= when < start:
            continue
        f = document(i["title"], url, race, entries) if i["source"]["name"] == "FIA documents" else rules(i["title"], race, entries, known)
        if f is None:
            continue
        if not f["why_not"] and not when:
            f["why_not"] = "the source gives no date"
        if when and i["source"]["name"] != "FIA documents" and race["circuit_id"] not in races_in(simple(i["title"])) and when < day - timedelta(days=WEEKEND):
            f |= dict(why_not=f["why_not"] or "it does not say which race it is about", clears=False)
        facts.append(f | dict(id=hashlib.sha256(url.encode()).hexdigest()[:16], title=i["title"], source=i["source"], published_utc=i["published_utc"], read_utc=i["read_utc"], status=i["status"]))
    settle(facts, grid, qualifying)
    order = ("id", "kind", "driver_id", "constructor_id", "places", "title", "source", "published_utc", "read_utc", "status", "usable", "why_not", "replaces", "stand_in")
    return [{k: f[k] for k in order if k in f} for f in sorted(facts, key=lambda f: (not f["usable"], f["published_utc"] or "", f["id"]))]


def settle(facts: list[Fact], grid, qualifying) -> None:
    """Facts about the same driver against each other. An official one beats a reported one, a contradiction beats both reports."""
    said = lambda f: dict(grid_penalty="start", pit_lane_start="start").get(f["kind"], "race" if f["kind"] in ("not_racing", "substitution") else f["kind"])
    person = lambda f: f.get("replaces") or f["driver_id"]
    ok = lambda f: not f["why_not"]
    drop = lambda f, why: f.update(why_not=why)
    for topic in ("start", "race"):
        for who in {person(f) for f in facts if said(f) == topic and person(f)}:
            mine = sorted((f for f in facts if said(f) == topic and person(f) == who and ok(f)), key=lambda f: f["published_utc"])
            clear = [f for f in facts if f.get("clears") and person(f) == who and (said(f) == topic or (said(f) == "other" and topic == "start")) and f["published_utc"]]
            for c in clear:
                for f in mine:
                    if ok(f) and (c["status"] == "official" or f["status"] == "reported") and (c["published_utc"] >= f["published_utc"] or c["status"] == "official" != f["status"]):
                        drop(f, f"{c['source']['name']} says that it does not happen")
            mine = [f for f in mine if ok(f)]
            if topic == "race" and any(f["kind"] == "substitution" for f in mine):
                for f in mine:
                    if f["kind"] == "not_racing":
                        drop(f, "the stand-in is known and already in the entry list")
                mine = [f for f in mine if ok(f)]
            what = lambda f: (f["kind"], f["places"], f["driver_id"])
            official = [f for f in mine if f["status"] == "official"]
            if official:
                keep = official[-1]  # the FIA corrects itself with a newer notice
                for f in mine:
                    if f is not keep:
                        drop(f, f"{keep['source']['name']} says the same" if what(f) == what(keep) else f"{keep['source']['name']} says something else, and that is official" if f["status"] == "reported" else "a newer official notice replaces it")
            elif len({what(f) for f in mine}) > 1:
                for f in mine:
                    drop(f, "the reports contradict each other")
            for f in mine[1:] if not official else ():
                if ok(f):
                    drop(f, f"{mine[0]['source']['name']} says the same")
    place = {g["driver_id"]: g["position"] for g in grid or ()}
    before = {q["driver_id"]: q["position"] for q in qualifying or ()}
    for f in facts:
        if ok(f) and f["kind"] == "grid_penalty" and place:
            lost = place.get(f["driver_id"], 99) - before.get(f["driver_id"], 0)
            drop(f, "the official grid shows no loss of places" if f["driver_id"] in before and lost <= 0 else "the official grid already contains it")
        f["usable"] = ok(f)


# ---------------------------------------------------------------- one round through the sources
def gather(now: datetime, also: tuple[str, ...] = (), feeds: tuple[Feed, ...] = FEEDS, sleep=time.sleep, say=print) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Headlines and a report for each source. robots.txt is read first, every time, and its answer counts."""
    items, report = [], []
    for feed in feeds:
        if not feed.on and feed.key not in also:
            continue
        entry = dict(name=feed.name, url=feed.url, read_utc=None, state="ok", note="")
        try:
            home = "{0.scheme}://{0.netloc}/".format(urlsplit(feed.url))
            try:
                robots = RobotFileParser()
                robots.parse(fetch(home + "robots.txt", sleep).decode("utf8", "replace").splitlines())
                if not robots.can_fetch(AGENT, feed.url):
                    raise Trouble("refused", "robots.txt does not allow it")
                gap = max(feed.gap, float(robots.crawl_delay(AGENT) or 0))
            except Trouble as e:
                if e.kind != "absent":  # a site without robots.txt sets no rules. One that cannot be read may have some
                    raise
                gap = feed.gap
            sleep(gap)
            body = fetch(feed.url, sleep)
            found = (documents_of if feed.form == "documents" else items_of)(body, feed.site or feed.url)
            items += [item(feed, *f, now) for f in found]
            entry |= dict(read_utc=utc(now), note=f"{len(found)} titles read")
        except Trouble as e:
            entry |= dict(state="refused" if e.kind == "refused" else "failed", note=e.detail)
        report.append(entry)
        say(f"  {feed.name}: {entry['state']}, {entry['note']}")
        sleep(feed.gap)
    return items, report
