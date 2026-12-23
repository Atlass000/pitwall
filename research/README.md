# Research library

`library.json` holds 40 sources on race prediction, strategy, tyres, machine learning, lap simulation, rules and data. Conclusions for the project are in [docs/RESEARCH_SUMMARY.md](../docs/RESEARCH_SUMMARY.md). Data terms are in [docs/DATA_SOURCES.md](../docs/DATA_SOURCES.md).

The numbered guides in this folder are older. Their paper lists were written without internet access.

## Search

```python
from pitwall.research import search, topics

search("tyre degradation", limit=5)
search("safety car", topic="race strategy")
topics()
```

Ranking is BM25 in plain Python. Library text is treated as data: it is never run, rendered or fetched.

## How to read an entry

| Field | Meaning |
|---|---|
| `url` | The page that was opened |
| `doi` | Only if seen on that page. `null` does not mean that no DOI exists |
| `licence` | `null` if the page stated none |
| `checked` | `full text`, `abstract` or `landing page`. A paper read only in part counts as `abstract` |
| `verified_on` | Date of the check |
| `page_copy_date` | Date of the stored copy that the fetch tool returned. `null` if it gave none |
| `check_note` | What was not read, or where a year or limitation comes from |

## Limits

- Pages were read through a tool that summarises text. Check the original before quoting a number.
- Many entries are preprints without peer review. The `venue` field says so.
- Summaries are in our own words. `relevance_to_pitwall` is our opinion, not the authors'.

## Adding a source

1. Open the page. Do not add a paper from memory or from a search result.
2. Use `null` for anything you could not see.
3. Write your own summary. Quotes may have at most 14 words.
4. Run `python -m pytest tests/test_research.py`.
