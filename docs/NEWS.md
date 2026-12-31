# News as facts

`pitwall/news.py` reads titles of a short list of sources and turns some of them into facts such as "five grid places for this driver". The form of a fact is in [CONTRACT_V72.md](CONTRACT_V72.md). It keeps the title, the link, the times and the fact. It never keeps or shows the text of an article.

## Sources, checked on 2026-12-31

Pages were read with a fetch tool that can return a stored copy. This is a reading of public pages, not legal advice. **No feed has been read by the program itself yet**, because the place where it was written cannot reach these sites.

**On**

| Source | Feed | robots.txt | Terms |
|---|---|---|---|
| FIA news, official | [rss/news](https://www.fia.com/rss/news), RSS 2.0 with dates | [Allowed, 10 seconds between requests](https://www.fia.com/robots.txt) | [Clause 2.9](https://www.fia.com/sites/default/files/basicpage/file/Terms%20and%20Conditions%20FIA%20Website.pdf): personal, non-commercial use, unchanged, source named. Clause 2.4 allows quoting extracts with the source |

This feed covers all FIA sports and rarely names a grid penalty. **With the default setting most weekends will give no usable news.** That is the price of staying inside the terms.

**In the program, but off.** The owner can add one with `--feeds NAME` after asking the source for permission.

| Name | Feed | Why it is off |
|---|---|---|
| `fia_documents` | [Document list](https://www.fia.com/documents/championships/fia-formula-one-world-championship-14) | Clause 2.5 of the terms reserves championship information. A title names the car and the offence, not the penalty. The PDFs are not opened |
| `formula1` | [all.xml](https://www.formula1.com/en/latest/all.xml), RSS without dates | robots.txt allows it and the [legal notices](https://formula1.com/en/information/legal-notices.7egvZU48hzrypubGBNcQKt) allow non-commercial use of feeds. The [guidelines](https://www.formula1.com/en/toolbar/guidelines.html) forbid text and data mining without a licence. A fact without a date is never usable |
| `racefans` | [feed](https://www.racefans.net/feed/) | [robots.txt](https://www.racefans.net/robots.txt) allows it. The [terms](https://www.racefans.net/about/) refer to a copyright notice that is not on the page |
| `sky` | [rss/12433](https://www.skysports.com/rss/12433) | robots.txt allows it. The terms could not be opened |
| `crash` | [rss/f1](https://www.crash.net/rss/f1) | The terms could not be opened. robots.txt was not read |
| `planetf1` | [feed](https://www.planetf1.com/feed) | robots.txt and the terms were not read |

**Not in the program**

| Source | Why |
|---|---|
| [RACER](https://racer.com/terms-and-conditions) | Forbids every automatic access |
| [RacingNews365](https://racingnews365.com/terms-and-conditions) | Forbids robots and saving content |
| [Motorsport.com](https://www.motorsport.com/info/terms-of-use/), [Autosport](https://www.autosport.com/info/terms-of-use/) | Storing content needs written permission |
| [The Race](https://the-race.com/terms-and-conditions/) | Storing electronic copies needs permission |
| BBC Sport | The feed could not be opened, so nothing about it is verified |

The program reads robots.txt before each feed and obeys it. A refusal is recorded and not worked around.

## Rules

A title is written in lower case, without accents and with numbers as digits. Two steps decide.

**1. The whole sentence must fit a trusted form.** The forms stand in `FORMS` in `pitwall/news.py`. The driver is the subject, by whole name or by a family name that only one driver has, and nothing may stand between him and the verb. The object is this race and nothing after it. So "Russell Crowe", "Lawson's father" and "British Grand Prix parade" fit nothing.

| Kind | Example of a form | Usable |
|---|---|---|
| `grid_penalty` | "X handed five-place grid penalty for (race)", "X to start from the back of the grid". The back counts as as many places as there are drivers | yes |
| `pit_lane_start` | "X to start (race) from the pit lane" | yes |
| `not_racing` | "X ruled out of (race)", "X to miss (race)" | if confirmed |
| `substitution` | "Y replaces X for (race)". `driver_id` is the stand-in, the extra field `replaces` is the driver who is out. The entry list then holds the stand-in | if confirmed |
| `power_unit`, `upgrade` | read more loosely, because they change nothing | never, they have no defined effect |
| `other` | a document about one car | never |

**2. No warning word may be in it.** The title is stored with its reason and not used when it
- is a question, or contains a word of doubt (could, faces, risk, reportedly, if),
- denies something, or repeats what somebody said,
- looks back or ahead, names another year, another race, the next race or another series,
- speaks of an engineer, a relative, a fan, a simulator, a parade, a press conference or a test,
- is about the sprint only, a time penalty, a fine or a suspended penalty.

**Confirmed** means: an official source says it, or two sources with different names, or the driver is missing in the OpenF1 driver list of a finished qualifying or sprint session. One report alone takes nobody out of a race, and `why_not` says so. If two sources say that a driver is out and only one names the stand-in, only the absence counts. If the driver took part in a later session, the older news is dropped. The program cannot see whether one paper copied the other.

**Taking back.** Overturned, reversed, withdrawn, removed, dropped, deleted, reinstated, a won appeal, "keeps pole", fit again, cleared to race and similar words remove an earlier fact about the same driver. This is read generously, because a fact that is wrongly dropped is only a missing one. An appeal that is lost or only planned removes nothing.

Then time counts. A title is read from 21 days before the race until its start. If it does not name the race, it must be from the last four days before the race day. A source that gives no date gives no usable fact.

Last, facts about one driver are compared.
- An official fact replaces a different reported one. An official "no penalty" removes a reported penalty. A report never removes an official fact.
- Reports that contradict each other are all unusable. The same fact from two sources counts once.
- The newest title of a page counts, so a correction replaces the first version.
- Once the official grid is known no grid penalty is usable, because the grid contains it.

Feeds are untrusted. Document types and entities are refused before the XML is read, 2 MB is the limit for a feed and 2,000 signs for a title before it is cleaned, markup and hidden signs are removed from titles, only https links to the same site are kept, and redirects to other sites are refused. Words in a title are only compared with the patterns. Nothing in them is followed.

## How good are the rules

Counted per fact, new engines and new parts included. Precision is the share of found facts that are right. Recall is the share of true facts that were found. The tables measure the sentence rules. The second source for an absence comes on top.

**Rules of today**, frozen in commit `ebd66e1`

| Invented headlines | Facts in them | Right | Wrong | Missed | Precision | Recall |
|---|---|---|---|---|---|---|
| `CHECK`, 36, written before the first rules | 15 | 14 | 0 | 1 | 1.00 | 0.93 |
| `BUILD`, 36, used while writing the first rules | 18 | 18 | 0 | 0 | 1.00 | 1.00 |
| **`FRESH`, 60, written after the freeze, scored once** | 24 | 17 | 0 | 7 | **1.00** | **0.71** |
| of these the 30 plain ones | 16 | 15 | 0 | 1 | 1.00 | 0.94 |
| of these the 30 hard ones | 8 | 2 | 0 | 6 | 1.00 | 0.25 |

**Rules before the audit**

| Headlines | Facts in them | Right | Wrong | Missed | Precision | Recall |
|---|---|---|---|---|---|---|
| **64 hard invented ones by the auditor, who had not seen the rules** | 21 | 17 | 5 | 4 | **0.77** | **0.81** |
| `CHECK` | 15 | 15 | 0 | 0 | 1.00 | 1.00 |
| `BUILD` | 18 | 18 | 0 | 0 | 1.00 | 1.00 |
| 94 real titles, first try | 15 | 6 | 0 | 9 | 1.00 | 0.40 |
| the same 94 after the rules were widened with them | 15 | 11 | 0 | 4 | 1.00 | 0.73 |

What this shows and what not:
- The auditor's figure is the only one from a second person. It showed that the perfect scores of `CHECK` and `BUILD` meant little. His whole list is not in the project, so the new rules were not scored on it. The examples printed in the [audit](AUDIT_V72.md) are tests now, and all of them give the right answer. The rules were rewritten with these examples in view.
- `FRESH` was written by the author of the rules, who knew them. It is a weaker test than a list by somebody else.
- The new rules trade recall for precision. On the 47 of the real titles that are about penalties, absences or parts, which hold all 15 facts, they find 6 and invent none. Before the audit they found 11.
- 17 right facts without a mistake do not prove a precision of 1. By the rule of three the true share of wrong facts could still be about one in six.
- The real titles came from search results and feed listings of 2020 to 2026, were picked and labelled by hand by the author of the rules, and are not stored here because they belong to their publishers.

## Known limits

- Titles that leave out the number of places or the driver ("Red Bull star to start from the pit lane") give nothing. That is common.
- A second half of the sentence that the forms do not know, such as "Lawson in at Red Bull", makes a true title unusable.
- "Faces a penalty" is often certain in fact, but it is not used.
- A stand-in must be in the entry list or must have raced in the last three seasons.
- Only English is read.
- The rules know nothing about penalties for a race that were given at the race before, unless the title names the right race.
