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

MAX_BYTES, MAX_ITEMS, MAX_TITLE, MAX_RAW = 2_000_000, 300, 300, 2000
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
    text = html.unescape((text or "")[:MAX_RAW])  # cut first, so that a huge title costs nothing
    text = html.unescape(re.sub(r"<[^<>]*>", " ", text))
    text = re.sub(r"<[^<>]*>?", " ", text)
    text = "".join(" " if c.isspace() else c for c in text if c.isspace() or unicodedata.category(c)[0] != "C")
    return re.sub(r" +", " ", text).strip()


def safe_link(link: str | None, home: str) -> str | None:
    """The link if it is https and belongs to the site of the feed."""
    if len(link or "") > 600:
        return None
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
        except (ValueError, TypeError, IndexError, OverflowError):
            continue
        if t.tzinfo and 1990 < t.year < 2100:  # the edges of the calendar cannot be moved to another zone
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
        raw = "".join(part["title"].itertext()) if "title" in part else ""
        title = plain(raw) if len(raw) <= MAX_RAW else ""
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
KINDS = (  # what a headline is about. The first that fits counts. This alone never makes a fact usable
    ("substitution", r"\b(replac(es?|ed|ing)|stand(s|ing)? in|stood in|deputi[sz](es?|ing|ed)|step(s|ped|ping)? in|fill(s|ed|ing)? in|substitut(es?|ed|ing)|sub(s|bing)? for|call(s|ed)? up)\b"),
    ("not_racing", r"\b(miss(es|ed|ing)?|ruled out|sidelined|withdr[ae]ws?|withdrawn|pull(s|ed)? out|sit(s|ting)? out|skips?|unfit|race ban|banned|out of|(will not|won't|cannot|can't|not going to|unable to) (race|start|compete|take part|drive))\b"),
    ("pit_lane_start", r"\bpit[- ]?lane start|\bstart(s|ing)?\b.{0,40}\b(from|in) (the )?pit[- ]?lane\b"),
    ("grid_penalty", r"\bgrid (penalt|drop|demotion|sanction)|\d[- ](grid[- ])?(place|position|spot|slot)s?\b.{0,30}\b(penalt|drop|demotion)|\b(back|rear) of (the )?(grid|field)\b|\b(demoted|relegated|drop(s|ped)?|los(es|t)) .{0,12}\d[- ](grid[- ])?(place|position|spot|slot)s?\b.*\bgrid\b|"
                     r"\b(demoted|relegated|drop(s|ped)?|los(es|t)) \d+ grid (place|position|spot|slot)s\b|\bpenalt(y|ies)\b"),
    ("power_unit", r"\b(power units?|engines?|energy store|turbocharger|control electronics|gearbox)\b"),
    ("upgrade", r"\b(upgrades?|upgraded|updates?|new (floor|front wing|rear wing|sidepods?|parts|bodywork))\b"),
)
SERIES = r"\b(f[234]|formula ?([2-4]|e|regional|academy)|f1 academy|indycar|indy 500|moto(gp|[23e])|wec|wrc|le mans|nascar|imsa|rally\w*|dakar|supercup|super formula|dtm|gt[34]|kart\w*|e-?sports?|sim rac\w+)\b"
ASKING = r"\?|^(could|will|can|should|would|who|whose|why|what|what's|how|when|where|which|is|are|does|do|did|has|have|was)\b"
UNSURE = (r"\b(could|might|would|should|possibl[ey]|potential(ly)?|probabl[ey]|likely|unlikely|expect(s|ed)?|fac(e|es|ing)|risk(s|ing)?|threat(s|en|ens|ened)?|loom(s|ing)?|fear(s|ed)?|rumou?r(s|ed)?|reportedly|claim(s|ed)?|"
          r"consider(s|ing|ed)?|hop(e|es|ing)|want(s|ed)?|if|unless|doubt(s|ful)?|investigat\w+|summon\w*|await(s|ing)?|pending|call(s|ed)? for|urges?|asks?|predict(s|ed|ion)?|warn(s|ed|ing)?|eye(s|ing)?|mull(s|ing)?|weigh(s|ing)?|"
          r"poised|in line for|danger|plan(s|ned|ning)?|think(s|ing)?|talks|suggest(s|ed)?|hint(s|ed)?|near(s|ing)?|clos(e|ing) to|on the verge|brink|bet(s|ting)?|odds|scenario|theory|explain(s|ed|er)?|ponder(s|ing)?|seek(s|ing)?|request(s|ed)?|"
          r"push(es|ing)? for|fight(s|ing)?|challeng(e|es|ing)|bid(s|ding)?|protest(s|ed)?|try|tries|trying)\b|(?<!\d )\bmay\b(?! \d)")
STANDS = r"\b(appeal (fails?|failed|rejected|dismissed|denied|thrown out|lost)|los(es|t|ing) (the |its |his |an? )?(appeal|right of review)|(rejects?|dismiss(es|ed)?|denies|refus(es|ed)|turns? down) .{0,40}(appeal|review|request)|(penalt\w*|decision|ban) (stands|upheld|confirmed)|upholds?)\b"
GONE = r"overturn(s|ed)?|revers(es?|ed)|rescind(s|ed)?|withdr(aws?|ew|awn)|remov(es?|ed)|drop(s|ped)?(?! \d| to\b| back| down)|delet(es?|ed)|lift(s|ed)?|cancel(s|s?led)?|scrap(s|ped)?|quash(es|ed)?|annul(s|led)?|revok(es?|ed)|suspend(s|ed)?|reduc(es?|ed)|waiv(es?|ed)|void(s|ed)?|thrown out|throws? out|set aside|erased?|struck (out|off)|wiped|undone"
PENALTY = r"(penalt(y|ies)|sanction|grid drop|demotion|punishment)"
FREE = (rf"\b{PENALTY}\b.{{0,40}}\b({GONE})\b|\b({GONE})\b.{{0,40}}\b{PENALTY}\b|\b(avoid(s|ed)?|escap(e|es|ed)|dodg(e|es|ed)|spared|clear(s|ed)|reprieve|exonerated|no (further action|action|penalty|grid penalty|grid drop|sanction)|without (a )?(grid )?penalty|off the hook|"
        r"not penali[sz]ed|unpunished|reinstated|restored|given back|gets? .{0,20} back|(keep|retain)s? .{0,20}(pole|front row|grid|place|position|spot|slot)|w(ins?|on) (the |its |his |an? )?(appeal|right of review)|appeal (succeeds|successful|upheld|won)|successful appeal)\b")
FIT = (r"\b(((declared|passed|deemed|confirmed) )?fit (to|for|again|after|enough)|((declared|passed|deemed|confirmed) fit)|(cleared|able|ready|allowed|gets? the green light) (to|for) (race|drive|start|compete|return|\w+ (gp|grand prix|race))|(will|to|can|set to) race\b|(will|to) (start|drive|compete) .{0,60}after all|all[- ]clear|green light|"
       r"(will|does|do|to) not miss|won't miss|not (going to |set to )?miss|never miss|den(y|ies|ied) .{0,30}miss|return(s|ed|ing)? (to|for|from|at|in) .{0,30}|back (in|from|for) .{0,40}|recover(s|ed)?)\b")
DENIED = r"\b(not|never|no|den(y|ies|ied)|dismiss(es|ed)?|reject(s|ed)?|rules out|rule out|ruling out|refut(es|ed)|den(ial|ying)|insists?|unaware|false|wrongly|rather|hoax|fake|joke|untrue|myth|mistakenly|satire|after all)\b|n't\b"
PAST = (r"\b(last (year|season|time|week|weekend|month)|years? ago|on this day|throwback|flashback|retro|histor(y|ic)|remember\w*|recall\w*|look(s|ing)? back|reflect(s|ed|ing)?|still (hurts?|angry)|when he|once|former(ly)?|career|classic|"
        r"greatest|worst|best|ranked|season review|of the season|this season|so far|in \d{4}|on (his|her|their)|yesterday's)\b")
ELSEWHERE = (r"\b(simulators?|sim|virtual|video ?game|game|parade|press|conference|media|interviews?|podcast|charity|party|gala|awards?|premiere|film|movie|show|event|exhibition|demo|demonstration|filming|autograph|fans?|fanzone|ceremony|anthem|briefing|meeting|dinner|"
             r"market|merchandise|sponsor|test(s|ing)?|shakedown|tyre test|fantasy|quiz|football|boxing|cricket|marathon|golf|suspended|probation|next (race|round|event|gp|grand prix|week|weekend|year|season|month)|following (race|round|gp|grand prix))\b")
OTHERS = r"\b(engineer|engineers|father|dad|mother|mum|brother|sister|son|daughter|wife|girlfriend|partner|manager|trainer|physio|coach|boss|principal|chief|ceo|director|advis[eo]r|mechanics?|commentator|pundit|president|namesake|fan|supporter|actor|singer|doctor|spokes\w+|chef)\b"
LATER = r"\b(next (year|season)|long[- ]term|contract|sign(s|ed)|from 20\d\d|full[- ]time|permanent(ly)?|seat|line-?up)\b"
SPRINT_CAUSE = r"\b(after|for|in|over|following) (the )?(silverstone )?sprint (crash|collision|clash|incident|contact|shunt|tangle)\b|\bafter (the )?sprint\b"
CAUSE = r",? \b(for|after|following|over) (\w+ing\b|(a |an |the )?(\w+ )?(collision|crash|clash|contact|incident|tangle|shunt|block))|\b(as|while|but|promot\w+|handing|gifting|putting|giving|lifting|to the benefit)\b"
SPEECH = r"^[^:]{0,60}\b(boss|principal|chief|engineer|director)\b[^:]{0,20}:|^(the )?{names}( and {names})?:"
NICKNAMES = {"alexander-albon": "alex", "oliver-bearman": "ollie", "sergio-perez": "checo", "kimi-antonelli": "andrea kimi|andrea", "gabriel-bortoleto": "gabi", "carlos-sainz-jr": "carlos"}
NO_EFFECT = dict(power_unit="a new power unit has no defined effect. A penalty for it is a fact of its own", upgrade="an upgrade has no defined effect. Its result shows in practice")
UNCLEAR = "the sentence does not state it in one of the forms that this program trusts"

# The forms that are trusted. The whole headline has to fit, from the first word to the last. {who} is a driver of the entry list as <3>, {new} is he or a reserve.
# {race} is this race and nothing after it, so "British Grand Prix parade" does not fit, and "Russell Crowe" or "Lawson's father" is no {who}.
WHY = (r"(?: (?:for|after|following|over|due to|because of) (?:(?:impeding|blocking|causing|hitting|colliding|crashing|exceeding|ignoring|changing|taking|overtaking|forcing|breaching|speeding|failing|using|leaving|baulking|holding)\b.*|"
       r"(?:(?:a|an|the|his|{team}'?s?|late|new|extra|\d(?:st|nd|rd|th)) )*(?:engine|gearbox|power unit|pu|component|turbocharger|battery|parc ferme|set-?up|qualifying|q[123]|practice|fp[123]|sprint|pit lane|unsafe release|yellow flag|red flag|collision|crash|clash|contact|incident|shunt|infringement|offence|breach|"
       r"rebuild|chassis|floor|wing|suspension|changes|stewards)\b.*))?")
ILL = r"(?: (?:with|through|due to|because of|after|following) (?:(?:a|an|the|his|heavy|big|serious|sudden) )*(?:\w+ )?(?:injur|illness|ill|sick|crash|accident|surgery|operation|appendicitis|fracture|concussion|virus|flu|fever|broken|food poisoning|infection|bereavement|family)\w*(?: .*)?)?"
CONFIRM = r"(?:,? (?:- )?(?:the )?(?:fia|stewards|{team}) (?:confirms?|announces?|rules?|says?))?"
ENTER = r"(?:(?:official|breaking|confirmed|fia): |(?:the )?(?:fia|stewards|{team}) (?:confirms?|announces?|reveals?)(?: that)? )?"
ASIDE = r"(?:,? (?:as|while|and|with)? ?{new} (?:steps? (?:in|up)|to (?:step in|replace him|stand in)|stands? in|replaces him|takes over|inherits|takes|gets|called up)\b.*)?"
N = r"(?P<places>\d{1,2})[- ](?:grid[- ])?(?:place|position|spot|slot)s?"
GET = r"(?:is |has been |was )?(?:given|handed|hit with|slapped with|dealt|issued(?: with)?|receives?|gets?|picks up|collects|takes|to serve|to take|must serve|will serve|serves|set for)"
AT = r"(?: (?:for|at|in|ahead of|before|on) {race})?"
FORMS: dict[str, tuple[str, ...]] = dict(
    grid_penalty=(
        rf"{{who}} {GET} (?:an? )?{N} (?:(?:engine|gearbox|power unit) )?(?:grid )?(?:penalty|drop|demotion){{end}}",
        rf"(?:the )?(?:fia )?stewards (?:hand|give|hit) {{who}} (?:with )?(?:an? )?{N} (?:grid )?(?:penalty|drop|demotion){{end}}",
        rf"(?:an? )?{N} (?:grid )?(?:penalty|drop|demotion) for {{who}}{{end}}", rf"(?:an? )?{N} {{who}} grid (?:penalty|drop){{end}}",
        rf"{{who}} (?:is |has been )?(?:demoted|relegated|penali[sz]ed|drops?|dropped|loses|moved back|to drop|will drop) {N}(?: (?:on|down) (?:the )?(?:{{here}} (?:gp |grand prix )?)?(?:starting )?grid)?{{end}}",
        r"{who} (?:is |has been )?(?:to |will |must |forced to )?(?:be )?(?:start|starts|sent|relegated|demoted|dropped|drops)(?: {race})? (?:from |to |at )?(?:the )?(?P<back>back|rear) of (?:the )?grid{end}", rf"{{who}} {GET} (?:an? )?(?P<back>back)[- ]of[- ](?:the[- ])?grid (?:penalty|start){{end}}"),
    pit_lane_start=(
        r"{who} (?:to |will |must |forced to |has to |set to |is to )?(?:start|starts)(?: {race})? from (?:the )?pit[- ]?lane{end}", rf"{{who}} {GET} (?:an? )?pit[- ]?lane start{{end}}", r"(?:an? )?pit[- ]?lane start for {who}{end}"),
    not_racing=(
        r"{who} (?:is |has been |officially )*ruled out (?:of|for|from) {race}{ill}", r"{who} (?:to |will |is to |must |forced to |set to |has to )?(?:miss(?:es)?|sits? out|skips?|withdraws? from|pulls? out of) {race}{ill}", r"{who} (?:is |has been |has )?withdrawn from {race}{ill}",
        r"{who} (?:will not|won't|cannot|can't|unable to|is not going to) (?:race|start|compete|take part|drive)(?: for {team})?(?: in| at)? {race}{ill}"),
    substitution=(
        r"(?P<new>{new}) (?:to |will |set to |called up to |drafted in to |is to )?(?:replaces?|stands? in for|steps? in for|deputi[sz]es? for|fills? in for|substitutes? for|subs? for) (?:the )?(?:injured |ill |sick |unwell |absent )?(?P<old>{who})(?: at {team})? (?:for|at|in) {race}{ill}",
        r"(?P<old>{who}) (?:is |has been |to be |will be )?replaced by (?P<new>{new})(?: at {team})? (?:for|at|in) {race}{ill}", r"(?:the )?{team} (?:to )?(?:replaces?|replaced) (?P<old>{who}) with (?P<new>{new}) (?:for|at|in) {race}{ill}"))


def tokens(text: str, entries: list[dict[str, Any]], known: dict[str, tuple[str, str]]) -> tuple[str, list[tuple[str, str]]]:
    """The text with every driver as <number>, by his family name or his whole name. Two drivers with one family name need the first name."""
    who = [(e["driver_id"], e["name"]) for e in entries] + [v for v in known.values() if v[0] not in {e["driver_id"] for e in entries}]
    family = [surname(name) for _, name in who]
    for k, (ident, name) in enumerate(who):
        first = simple(name).split(" ")[0] + ("|" + NICKNAMES[ident] if ident in NICKNAMES else "")
        text = re.sub(rf"(?<![\w<'-])(?:(?:{first}) ){'?' if family.count(family[k]) == 1 else ''}{re.escape(family[k])}(?: jr\.?)?(?![\w-])", f"<{k}>", text)
    return text, who


def form(kind: str, text: str, race: dict[str, Any], entries: list[dict[str, Any]], known: dict[str, tuple[str, str]]) -> tuple[re.Match[str] | None, list[tuple[str, str]]]:
    """The first trusted form that the whole sentence fits."""
    line, who = tokens(text.rstrip(" .!"), entries, known)
    team = "(?:" + "|".join(re.escape(t.replace("-", " ")) for t in dict.fromkeys(e["constructor_id"] for e in entries)) + ")"
    driver = "<(?:" + "|".join(str(k) for k in range(len(entries))) + ")>"
    title = rf"(?:(?:{team}(?:'s)? )?(?:f1 )?(?:driver )?)?"
    here = f"(?:{ALIASES.get(race['circuit_id'], 'here')})"
    event = rf"(?:the |this |his |sunday's |home |season-opening |{race['season']} |f1 )*(?:{here}(?: (?:f1 )?(?:gp|grand prix|race|weekend))?|race|grand prix)(?: {race['season']})?"
    fill = lambda p: (p.replace("{end}", AT + WHY + AT + ASIDE + CONFIRM).replace("{ill}", ILL + ASIDE + CONFIRM).replace("{who}", title + driver).replace("{new}", title + r"<\d+>").replace("{race}", event).replace("{team}", team).replace("{here}", here))
    return next((m for p in FORMS.get(kind, ()) if (m := re.fullmatch(fill(ENTER + p), line))), None), who


def why_not(text: str, race: dict[str, Any], names: str) -> str | None:
    """The first reason not to believe a headline, in plain words. A sentence that passes still has to fit one of the trusted forms."""
    here, year = races_in(text), re.findall(r"\b(?:19|20)\d\d\b", text)
    quoted = " ".join(re.findall(r"\"[^\"]*\"|(?<!\w)'[^']{12,}'(?!\w)", text))
    checks = (
        (re.search(SERIES, text), "it is about another series"),
        (re.search(ASKING, text), "it is a question"),
        (re.search(UNSURE, text), "it does not say that it is certain"),
        (re.search(FREE, text), "it says that it does not happen"),
        (re.search(DENIED, re.sub(r"\b(will not|won't|cannot|can't|not going to) (race|start|compete|take part|drive)\b", "", text)), "it contains a denial"),
        (re.search(ELSEWHERE, text), "it is not about a car in this race"),
        (re.search(OTHERS, text), "it is about somebody else, not clearly about the driver"),
        (re.search(PAST, text) or any(int(y) < race["season"] for y in year), "it looks back"),
        (any(int(y) > race["season"] for y in year) or re.search(LATER, text), "it is about a later time"),
        (here - {race["circuit_id"]}, "it names another race"),
        (re.search(SPEECH.replace("{names}", f"({names})"), text) or (quoted and any(re.search(p, quoted) for _, p in KINDS)), "it repeats what somebody said"),
        (re.search(r"\bsprint\b", text) and not re.search(SPRINT_CAUSE, text), "it is about the sprint"),
        (re.search(r"\bteam-?mate", text), "it speaks of a team mate without saying who"),
    )
    return next((why for hit, why in checks if hit), None)


def cancels(text: str, entries: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """What a sentence takes back: ("start", driver) for a penalty, ("race", driver) for an absence. Each part of the sentence is read alone.

    This is read generously: a fact that is wrongly dropped is only a missing one."""
    if re.search(ASKING, text) or re.search(STANDS, text) or re.search(rf"\b(?:not|never|won't be|isn't|wasn't|cannot be) (?:be |been )?(?:{GONE})\b", text) or re.search(SERIES, text):
        return []
    out = []
    for piece in re.split(r"[,;] | (?:as|while|but) ", text):
        topics = [t for t, pattern in (("start", FREE), ("race", FIT + r"|\bcleared\b")) if re.search(pattern, piece)]
        if topics and not re.search(UNSURE, re.sub(r"\b(after|following) (\w+ )?(protest|challenge|request|bid)\b", "", piece)):
            head = re.split(CAUSE, piece, maxsplit=1)[0]  # "for impeding Piastri" takes nothing back from Piastri
            out += [(t, d) for t in topics for _, d in people(head, entries) or people(piece, entries) or people(text, entries)]
    return out


def rules(title: str, race: dict[str, Any], entries: list[dict[str, Any]], known: dict[str, tuple[str, str]] | None = None) -> Fact | None:
    """What one headline says about this race, or None if it is about something else.

    The answer has kind, driver_id, constructor_id, places, why_not, `clears` (what it takes back, see `cancels`), and for a stand-in `stand_in` (id, name) and `replaces`."""
    text = simple(title)
    kind = next((k for k, pattern in KINDS if re.search(pattern, text)), None)
    named, made, known = people(text, entries), teams(text, entries), known or {}
    back = cancels(text, entries)
    if not (kind or back) or not (named or made):
        return None
    out: Fact = dict(kind=kind or dict(start="grid_penalty", race="not_racing")[back[0][0]], driver_id=named[0][1] if len(named) == 1 else None, constructor_id=None, places=None, why_not=None, clears=back, weak=not kind)
    out["constructor_id"] = next((e["constructor_id"] for e in entries if e["driver_id"] == out["driver_id"]), None)
    if back and (not kind or people(re.split(CAUSE, text, maxsplit=1)[0], entries)[:1] == [(named[0][0], back[0][1])]):
        return out | dict(why_not="it says that it does not happen")
    if kind == "power_unit" and re.search(r"\bgrid (penalt|drop)", text):
        out["kind"] = kind = "grid_penalty"
    if reason_not := why_not(text, race, "|".join(re.escape(surname(e["name"])) for e in entries)):
        return out | dict(why_not=reason_not)
    if kind in ("power_unit", "upgrade"):
        return (engine if kind == "power_unit" else parts)(text, out, entries)
    for k in dict.fromkeys((kind, *FORMS)):  # "misses the race, Lawson steps in" is about both
        m, who = form(str(k), text, race, entries, known)
        if m:
            return taken(str(k), m, who, out, entries)
    if re.search(r"\d+[- ]seconds?\b|\btime penalt|\bfined?\b|\breprimand|\bpenalty points?\b|\bdrive-through\b|\bstop-go\b", text):
        return out | dict(why_not="it is not a penalty on the grid")
    return out | dict(why_not="it names more than one driver, or not clearly the one it is about" if len(named) > 1 else UNCLEAR if named else "it does not name a driver")


def taken(kind: str, m: re.Match[str], who: list[tuple[str, str]], out: Fact, entries: list[dict[str, Any]]) -> Fact:
    """The fact of a sentence that fits."""
    parts_ = m.groupdict()
    number = lambda text: int(re.findall(r"<(\d+)>", text)[0])
    team = lambda d: next((e["constructor_id"] for e in entries if e["driver_id"] == d), None)
    if kind == "substitution":
        new, old = who[number(m["new"])], who[number(m["old"])]
        if new == old:
            return out | dict(why_not=UNCLEAR)
        return out | dict(kind=kind, driver_id=new[0], constructor_id=team(old[0]), stand_in=new, replaces=old[0])
    d = who[number(m[0])][0]  # in every form the first driver is the one it happens to
    places = None if kind != "grid_penalty" else len(entries) if parts_.get("back") else int(m["places"])
    if places is not None and not 1 <= places <= 80:
        return out | dict(why_not="the number of places is impossible")
    return out | dict(kind=kind, driver_id=d, constructor_id=team(d), places=places)


def engine(text: str, out: Fact, entries: list[dict[str, Any]]) -> Fact | None:
    if not re.search(r"\b(new|fresh|extra|additional|\d(st|nd|rd|th)|fourth|fifth|sixth)\b.{0,20}\b(power unit|engine|energy store|turbocharger|control electronics|gearbox)\b", text) or \
            not re.search(r"\b(tak(es?|ing)|fits?|fitted|gets?|introduc(es?|ed)|chang(es?|ed)|receives?|us(es?|ing)|installs?|given|runs?)\b", text) or re.search(r"\b(supplier|contender|leader|champion)\b", text):
        return None
    here = people(re.split(CAUSE, text, maxsplit=1)[0], entries)
    who = here[0][1] if len(here) == 1 else None
    return out | dict(driver_id=who, why_not=NO_EFFECT["power_unit"] if who else "it names more than one driver" if here else "it does not name a driver")


def parts(text: str, out: Fact, entries: list[dict[str, Any]]) -> Fact | None:
    if not re.search(r"\b(bring(s|ing)?|introduc(es?|ed|ing)|unveil(s|ed)?|unleash(es|ed)?|debut(s|ed)?|reveal(s|ed)?|fits?|fitted|runs?|running|adds?|confirm(s|ed)?|arrives?|with)\b", text):
        return None
    made = teams(text, entries)
    return out | dict(driver_id=None, constructor_id=made[0] if len(made) == 1 else None, why_not=NO_EFFECT["upgrade"] if len(made) == 1 else "it does not name exactly one team")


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
    clears = [("start", who[0]["driver_id"])] if "no further action" in text else []
    return dict(kind="other", driver_id=who[0]["driver_id"], constructor_id=who[0]["constructor_id"], places=None, clears=clears,
                weak=False, why_not="the stewards took no further action" if clears else "the title does not say what the penalty is. It is in the document")


# ---------------------------------------------------------------- facts of a race
def utc(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def item(feed: Feed, title: str, link: str, when: datetime | None, read: datetime) -> dict[str, Any]:
    """What is kept of a headline. A time in the future is a mistake of the source, so the time of reading counts."""
    return dict(title=title, source=dict(name=feed.name, url=link), published_utc=utc(min(when, read)) if when else None, read_utc=utc(read), status=feed.status)


def judge(items: list[dict[str, Any]], race: dict[str, Any], entries: list[dict[str, Any]], known: dict[str, tuple[str, str]] | None = None,
          grid: list[dict[str, Any]] | None = None, qualifying: list[dict[str, Any]] | None = None, drove: tuple[str, set[str]] | None = None) -> list[Fact]:
    """All facts about one race, from headlines read now and earlier. `race` needs season, name, circuit_id, date and race_utc.
    `drove` is the start of the newest session of the race drivers, and who took part in it.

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
            f |= dict(why_not=f["why_not"] or "it does not say which race it is about", clears=[])
        facts.append(f | dict(id=hashlib.sha256(url.encode()).hexdigest()[:16], title=i["title"], source=i["source"], published_utc=i["published_utc"], read_utc=i["read_utc"], status=i["status"]))
    settle(facts, grid, qualifying, drove)
    facts = [f for f in facts if not f.get("weak") or f.get("hit")]  # a sentence that only takes something back is kept if there was something
    order = ("id", "kind", "driver_id", "constructor_id", "places", "title", "source", "published_utc", "read_utc", "status", "usable", "why_not", "replaces", "stand_in")
    return [{k: f[k] for k in order if k in f} for f in sorted(facts, key=lambda f: (not f["usable"], f["published_utc"] or "", f["id"]))]


def settle(facts: list[Fact], grid: list[dict[str, Any]] | None, qualifying: list[dict[str, Any]] | None, drove: tuple[str, set[str]] | None) -> None:
    """Facts about the same driver against each other. An official one beats a reported one, a contradiction beats both reports, and nobody loses his seat on one report."""
    topic_of = dict(grid_penalty="start", pit_lane_start="start", not_racing="race", substitution="race")
    said = lambda f: topic_of.get(f["kind"], f["kind"])
    person = lambda f: f.get("replaces") or f["driver_id"]
    ok = lambda f: not f["why_not"]
    drop = lambda f, why: f.update(why_not=why)
    name = lambda f: f["source"]["name"]
    for c in facts:
        for f in facts if c.get("clears") and c["published_utc"] else ():
            if ok(f) and (said(f), person(f)) in c["clears"] and (c["status"] == "official" or f["status"] == "reported") and (c["published_utc"] >= f["published_utc"] or c["status"] == "official" != f["status"]):
                drop(f, f"{name(c)} says that it does not happen")
                c["hit"] = True
    groups: dict[tuple[str, str], list[Fact]] = {}
    for f in sorted((f for f in facts if ok(f) and said(f) in ("start", "race")), key=lambda f: f["published_utc"]):
        groups.setdefault((said(f), person(f)), []).append(f)
    for (topic, who), mine in groups.items():
        (absent if topic == "race" else moved)(who, mine, drop, name, drove)
    place = {g["driver_id"]: g["position"] for g in grid or ()}
    before = {q["driver_id"]: q["position"] for q in qualifying or ()}
    for f in facts:
        if ok(f) and f["kind"] == "grid_penalty" and place:
            lost = place.get(f["driver_id"], 99) - (before.get(f["driver_id"]) or 0)
            drop(f, "the official grid shows no loss of places" if before.get(f["driver_id"]) and lost <= 0 else "the official grid already contains it")
        f["usable"] = ok(f)


def moved(who, mine, drop, name, drove) -> None:
    """Penalties of one driver, oldest first."""
    what = lambda f: (f["kind"], f["places"])
    official = [f for f in mine if f["status"] == "official"]
    if official:
        keep = official[-1]  # the FIA corrects itself with a newer notice
        for f in mine:
            if f is not keep:
                drop(f, f"{name(keep)} says the same" if what(f) == what(keep) else f"{name(keep)} says something else, and that is official" if f["status"] == "reported" else "a newer official notice replaces it")
    elif len({what(f) for f in mine}) > 1:
        for f in mine:
            drop(f, "the reports contradict each other")
    else:
        for f in mine[1:]:
            drop(f, f"{name(mine[0])} says the same")


def absent(who, mine, drop, name, drove) -> None:
    """One driver who is said to be out, oldest first. A report alone does not count: a second source, an official one or the list of those who drove has to confirm it."""
    if drove and who in drove[1]:
        for f in [f for f in mine if f["published_utc"] < drove[0]]:
            drop(f, "he drove after this was written")
            mine.remove(f)
    away = bool(drove and who not in drove[1])
    sources = {name(f) for f in mine}
    if not away and len(sources) < 2 and not any(f["status"] == "official" for f in mine):
        for f in mine:
            drop(f, f"only {name(f)} says so. A second independent source, an official one or the list of drivers has to confirm it")
        return
    stand = [f for f in mine if f["kind"] == "substitution"]
    trusted = {}
    for d in {f["driver_id"] for f in stand}:
        same = [f for f in stand if f["driver_id"] == d]
        if any(f["status"] == "official" for f in same) or len({name(f) for f in same}) > 1 or (drove and away and d in drove[1]):
            trusted[d] = next((f for f in same if f["status"] == "official"), same[0])
    keep = next(iter(trusted.values())) if len(trusted) == 1 else None
    for f in stand:
        if f is not keep:
            drop(f, f"{name(keep)} says the same" if keep and keep["driver_id"] == f["driver_id"] else "another stand-in is confirmed" if keep else "the sources name different stand-ins" if len({x["driver_id"] for x in stand}) > 1 else f"only {name(f)} names the stand-in")
    outs = sorted((f for f in mine if f["kind"] == "not_racing"), key=lambda f: f["status"] != "official")
    for f in outs if keep else outs[1:]:
        drop(f, "the stand-in is known and already in the entry list" if keep else f"{name(outs[0])} says the same")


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
        except Exception as e:  # whatever a feed holds, the other sources go on
            entry |= dict(state="failed", note=f"the feed could not be understood ({type(e).__name__})")
        report.append(entry)
        say(f"  {feed.name}: {entry['state']}, {entry['note']}")
        sleep(feed.gap)
    return items, report
