"""Search the research library in research/library.json.

Entries are data only: text is tokenised and returned, never executed, rendered or fetched.
"""
import json
import math
import re
import unicodedata
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from .config import ROOT

LIBRARY = ROOT / "research" / "library.json"
FIELDS = ("id", "title", "authors", "year", "venue", "doi", "url", "topics", "method", "data", "findings", "limitations", "relevance_to_pitwall",
          "licence", "access", "verified_on", "checked", "page_copy_date", "check_note")
WEIGHTS = {"title": 3, "topics": 3, "authors": 2, "venue": 1, "method": 1, "data": 1, "findings": 1, "limitations": 1, "relevance_to_pitwall": 1}
STOP = frozenset("a an and are as at be by for from has in is it its of on or our that the this to was were what which with".split())
SPELLING = {"tire": "tyre", "modeling": "modelling", "optimization": "optimisation", "license": "licence", "rl": "reinforcement", "f1": "formula"}
K1, B = 1.5, .75


def tokens(text):
    """Lower-case words without accents, common words or plural endings. British and American spellings match."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(text).lower()) if not unicodedata.combining(c))
    out = []
    for word in re.findall(r"[a-z0-9]+", plain):
        if word in STOP:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "is", "us")):
            word = word[:-1]
        out.append(SPELLING.get(word, word))
    return out


def load(path=LIBRARY):
    """Return the list of entries. Raises ValueError if the file does not have the expected shape."""
    entries = json.loads(Path(path).read_text(encoding="utf-8")).get("entries")
    if not isinstance(entries, list):
        raise ValueError("library has no list of entries")
    for n, e in enumerate(entries):
        if not isinstance(e, dict) or set(e) != set(FIELDS):
            raise ValueError(f"entry {n} does not have the expected fields")
    return entries


@lru_cache(maxsize=1)
def _index():
    entries = load()
    docs = []
    for e in entries:
        count = Counter()
        for field, weight in WEIGHTS.items():
            value = e[field]
            for word in tokens(" ".join(value) if isinstance(value, list) else value or ""):
                count[word] += weight
        docs.append(count)
    seen = Counter(word for d in docs for word in d)
    idf = {w: math.log(1 + (len(docs) - n + .5) / (n + .5)) for w, n in seen.items()}
    size = [sum(d.values()) for d in docs]
    return entries, docs, idf, size, sum(size) / max(len(size), 1)


def topics():
    """Topic names with the number of entries each."""
    return dict(sorted(Counter(t for e in _index()[0] for t in e["topics"]).items()))


def search(query, topic=None, limit=10):
    """Rank entries by BM25. `topic` keeps exact topic matches, ignoring case. An empty query lists entries in file order.

    Returns copies of the entries with a `score`. Entries that share no word with the query are left out.
    """
    entries, docs, idf, size, mean = _index()
    words = set(tokens(query or ""))
    hits = []
    for k, e in enumerate(entries):
        if topic is not None and topic.strip().lower() not in (t.lower() for t in e["topics"]):
            continue
        score = sum(idf[w] * docs[k][w] * (K1 + 1) / (docs[k][w] + K1 * (1 - B + B * size[k] / mean)) for w in words if w in docs[k])
        if score > 0 or not str(query or "").strip():
            hits.append((-score, k))
    return [dict(deepcopy(entries[k]), score=round(-s, 4)) for s, k in sorted(hits)[:max(0, int(limit))]]
