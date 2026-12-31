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

A title is written in lower case, without accents and with numbers as digits. Then the first kind that fits is taken: stand-in, race missed, pit lane start, grid penalty, power unit, new parts.

| Kind | Needed | Usable |
|---|---|---|
| `grid_penalty` | one driver, a number of places and the word grid, or the back of the grid. The back counts as as many places as there are drivers | yes |
| `pit_lane_start` | one driver who starts from the pit lane | yes |
| `not_racing` | one driver who misses the race itself, not a practice or qualifying | yes |
| `substitution` | who is replaced, and one known driver who drives instead. `driver_id` is the stand-in, the extra field `replaces` is the driver who is out. The entry list then holds the stand-in | yes |
| `power_unit`, `upgrade` | one driver, or one team | never, they have no defined effect |
| `other` | a document about one car | never |

A title is not used, and the reason is stored, when it
- is a question, or contains a word of doubt (could, faces, set to face, risk, reportedly, if),
- denies something, or repeats what somebody said,
- looks back, names another year, another race or another series,
- is about the sprint only, a time penalty or a fine,
- names more than one driver in the part that says what happened. In "for impeding Piastri" the second name does not count.

Then time counts. A title is read from 21 days before the race until its start. If it does not name the race, it must be from the last four days before the race day. A source that gives no date gives no usable fact.

Last, facts about one driver are compared.
- An official fact replaces a different reported one. An official "no penalty" removes a reported penalty. A report never removes an official fact.
- Reports that contradict each other are all unusable. The same fact from two sources counts once.
- The newest title of a page counts, so a correction replaces the first version.
- Once the official grid is known no grid penalty is usable, because the grid contains it.

Feeds are untrusted. Document types and entities are refused before the XML is read, 2 MB is the limit, markup and hidden signs are removed from titles, only https links to the same site are kept, and redirects to other sites are refused. Words in a title are only compared with the patterns. Nothing in them is followed.

## How good are the rules

Counted per fact, new engines and new parts included. Precision is the share of found facts that are right. Recall is the share of true facts that were found.

| Headlines | Facts in them | Precision | Recall |
|---|---|---|---|
| `CHECK`, 36 invented, written and committed before the rules | 15 | 1.00 | 1.00 |
| `BUILD`, 36 invented, used while writing the rules | 18 | 1.00 | 1.00 |
| 94 real titles, first try | 15 | 1.00 (6 of 6) | **0.40** (6 of 15) |
| the same 94 real titles after the rules were widened with them | 15 | 1.00 (11 of 11) | 0.73 (11 of 15) |

**The perfect scores on invented headlines say little.** One author wrote the headlines and the rules in one session. The first try on real titles is the honest number: six in ten facts were missed and none was invented. The last row was tuned on its own titles. The real titles came from search results and feed listings of 2020 to 2026, were picked and labelled by hand by the same author, and are not stored here because they belong to their publishers. Six right facts are too few to call the precision certain.

## Known limits

- Titles that leave out the number of places or the driver ("Red Bull star to start from the pit lane") give nothing. That is common.
- "Faces a penalty" is often certain in fact, but it is not used.
- A stand-in must be in the entry list or must have raced in the last three seasons.
- Only English is read.
- The rules know nothing about penalties for a race that were given at the race before, unless the title names the right race.
