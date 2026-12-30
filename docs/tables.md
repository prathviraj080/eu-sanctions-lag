# Tables

Fixed on 14 December 2026. It follows [definitions.md](definitions.md) and is built by
`src/sanctions_lag/database.py`.

One DuckDB file, `data/work/sanctions.duckdb`. It holds names, so Git ignores it. `make db` deletes it, builds it again
from the saved files in about 25 seconds, and runs the checks below. Nothing is ever edited by hand inside it.

## The list

| Table | One row per | Key | Holds |
|---|---|---|---|
| `list_day` | day we checked | `day` | which version was current, and where we got it |
| `list_version` | different file | `version` (SHA-1) | `generated_at`, number of records |
| `list_record` | record in a version | `version`, `eu_id` | `content_id` |
| `record_content` | different content of a record | `content_id` | EU ID, kind, programme, cited act, `designation_date`, UN ID |
| `record_field` | filled-in field | `content_id`, `element`, `item_id`, `place`, `field` | `value` |
| `record_link` | pair of linked EU IDs | `old_id`, `new_id` | type (reissued, split, merged or unclear), evidence, version |

- **Why split content from versions:** on 30 December the database held 20 versions, from 31 March to 16 December,
  with 125,016 records, but only 8,167 differ once the order of the elements and extra spaces are ignored. Counted on
  14 December over the first 19 versions, 1,266 to 4,422 records seemed to change in most versions without that
  step. With it, 40 changed in all 20. So the comparison of versions compares two `content_id`s and then only their fields.
- **`record_field` is long and narrow,** so that the comparison of versions can name any changed field without a list of columns.
  - `element` is the full path, such as `nameAlias/remark`.
  - `item_id` is the EU's own `logicalId` of the nearest parent that has one. Without it, a remark or contact detail would
    lose the name, birth date or address that it belongs to.
  - `place` numbers repeated children, after sorting them by value.
- **Views give it normal columns again:** `record_name`, `record_birth` and `record_number`.
- **The view `listing`** gives each EU ID its `listing_id`, through the "reissued" links only: the first EU ID of the
  listing. It serves the comparison of versions and the lookup, never an arrival.
- **`list_day`** takes the Commission's own file where a day has both sources. **`content_id`** is the start of the SHA-1 of
  the record's sorted fields, so the same content always gets the same ID.
- **"unclear"** links keep what a disappeared record shared a name with when nothing else settled it. They join no listing.

## The acts

| Table | One row per | Key | Holds |
|---|---|---|---|
| `act` | regulation | `act` | base regulation, signed, published, in force, checksum of the text, reading result and its reason, from the UN or not, count in the recitals per person, entity and entry |
| `act_decision` | act and possible twin | `act`, `decision` | whether it was chosen, and how |
| `annex_feed` | annex of a base regulation | `base`, `annex` | programme, feeds the list or not, from the UN or not, evidence |
| `corrigendum` | correction | `corrigendum` | act, published, in English or not, what it changes, whether it changed entries |
| `annex_row` | row in an act's annex | `row_id` | act, annex, section, action, `row_printed`, `row_now`, `repeat_of`, deleted on, `moved_from` |
| `annex_field` | detail of a row | `row_id`, `field`, `position`, `source` | `value` |

- **`row_id`** is written like `2026/2574 I entity 1846`, plus the action if it isn't "added". Act, annex, section, action and
  `row_printed` must be unique together as well.
- **`base` is a column,** because every act so far has one base regulation. An act with two is "cannot tell" until handled.
- **`action`** is added, replaced or deleted. It is in `row_id` because an act may delete entry 5 and add a new one.
  Published listings are the rows with "added", so for them act, annex, section and row number are unique.
- **`section`** is `person` or `entity`, taken from the heading. The annex is needed too: 2026/2278 adds people to two annexes.
- **`row_printed`** is the number in the first text. Acts without numbers get `p1`, `p2` and so on, by place.
- **`source`** in `annex_field` is the act or the correction, so both spellings stay.
- **`moved_from`** is the row that the same act deletes under the same name, as in 2026/2191. Such a row is no new listing.
- **`repeat_of` and deleted on stay empty** until the arrival step fills them.
- **Two tables are kept by hand,** in Git and without names. `reference/annex_feed.csv` becomes `annex_feed`, and
  `reference/base_regulation.csv` gives each base regulation its decision and its programme in the list. An annex that isn't
  in the first makes an act "cannot tell".
- **Everything else about the acts** comes from `data/acts.json` and `annexes.read_all`, which gives the rows and fields as below.

`row_id` holds no personal details, so the daily job can publish it.

## Changes between versions

| View or function | One row per | Holds |
|---|---|---|
| view `record_history` | EU ID | `listing_id`, `first_seen`, `last_changed`, `last_seen`, `gone`, versions, contents, `absent_between` |
| `changes.changes(con, a, b)` | changed field, or added or removed record | kind, EU ID, new ID, element, `item_id`, place, field, old, new, label |

- **Days in `record_history`** are days of `list_day`. `first_seen` on 1 April means "on or before". `gone` is the first
  saved day without the record, so it went on a day after `last_seen` and on or before `gone`. `last_changed` is the first
  day of the version whose content differs from the one before; it is empty for a record that never changed.
- **Kinds:** added, removed, changed, and reissued, which follows the view `listing` (reissued links only). A merged,
  split or unclear record shows as removed or added.
- **Labels:** real, or the noise "moved", "spelling" or "word order".
- `python -m sanctions_lag.changes check` (in `make db`) applies the changes to each version and must get the next one.
  `make lookup ID=... DAY=...` answers U2.

## Arrivals

`python -m sanctions_lag.arrival` (run by `make db` and `make arrivals`) fills the table `arrival` and writes
`data/arrivals.csv`. `... arrival check` checks both. The rules are in [definitions.md](definitions.md).

| Table | One row per | Key | Holds |
|---|---|---|---|
| `arrival` | added row | `row_id` | `result`, `version` and `day` of arrival, `eu_id` (unique), `how`, `kind`, `note` |

- **`result`:** arrived, already listed, awaited (not arrived), or moved (the same act deletes it elsewhere).
- **`how`:** which act the record cites (`act`, `twin` or only the act's `date`), the matching step (`exact`,
  `normalised`, `similar` or `number`, see definitions), and `number` if a long number is shared as well. **`kind`** is the record's `subjectType` on arrival, so a company that arrived as a person shows.
- **`note`:** for already listed or awaited rows, the earlier party: "in the list before the act as EU.x" or
  "repeats row X". For arrived rows, "in the list before the act" if that EU ID was there before, as UN listings can be.
- It uses no listing ID, so the daily job can run from the current list alone. The check confirms that leaving out the newest
  version changes no earlier arrival.

### `data/arrivals.csv`, one row per act (U1)

Published. It holds act numbers, dates, counts, statuses and booleans only; `tests/test_arrival.py` fails on any other
value and on any full name of the newest list.

| Column | Meaning |
|---|---|
| `act` | the EU regulation, such as 2026/2281 |
| `celex` | its EUR-Lex number, such as 32026R2281 |
| `programme` | the list's code for the programme of its base regulation, such as UKR |
| `un` | true if the act repeats UN listings. UN acts are never in the headline |
| `published` | the day of the Official Journal |
| `reading` | what reading the act gave: new listings, nothing new, not in scope (trade measures) or cannot tell |
| `new_listings` | rows the act adds to an annex that feeds the list, less rows it only moves |
| `already_listed` | of those, rows whose party was already on the same base regulation and that got no new record |
| `awaited` | `new_listings` minus `already_listed` |
| `arrived` | awaited rows with a record in the list |
| `possibly_listed` | awaited rows that didn't arrive but share a name or one number with an earlier party: a note only |
| `listed_elsewhere` | awaited rows that didn't arrive whose party is in the newest version under another programme: a note only (definitions, "Another base regulation") |
| `in_list_before` | arrived rows whose EU ID was in the list before the act, under another programme or act |
| `first_arrived`, `last_arrived` | the generation days, in Brussels, of the versions with the first and the last arrival |
| `days` | for complete acts: `last_arrived` minus `published`, in calendar days. The same day is 0 |
| `days_from` | the lower end if a version may have come out unseen on a day we didn't save; empty means exact |
| `at_least` | for part arrived and not arrived acts: `as_of` minus `published`. The lag is at least this |
| `status` | complete, part arrived, not arrived, nothing new or cannot tell |
| `stalled` | true for an act not complete at 180 days or more. It says nothing about the cause |
| `age` | `as_of` minus `published`, in days |
| `as_of` | the last day on which we checked which list version was current |

## Judged pairs and gaps

`python -m sanctions_lag.judging` draws the pairs for judging, freezes the answers and compares them.

| File | Committed | Holds |
|---|---|---|
| `data/work/judging/pairs.jsonl` | no, names | per pair: `pair`, side `a` (the act's row) and side `b` (the record), without IDs |
| `data/work/judging/judge-a.jsonl`, `judge-b.jsonl` | no | per pair: `pair`, `same` (true, false or null), `why` |
| `data/work/judging-key.json` | no | seed, newest version, cut-off, strata sizes, and per pair its `row_id`, `eu_id`, `content_id`, stratum, step and score |
| `data/judging.json` | yes | the key, both judges' `same` per pair, and the SHA-256 of the four judging files |
| `data/work/judging-tune/`, `data/work/judging-tune-key.json`, `data/judging-tune.json` | as above | the same for the 15 tuning pairs t001 to t015; the key also gives each pair's shared `births` and `numbers` |

`... judging measure` reads both freezes and prints the cut-off, precision and recall per step.

### `data/gaps.csv`, one row per gap

Published. Written by `python -m sanctions_lag.arrival` next to `data/arrivals.csv` and checked by `... arrival check`.
It holds row IDs, act numbers, EU IDs, dates, counts and fixed words only; `tests/test_arrival.py` fails on any other
value, on evidence that fits no template, and on any full name of the newest list. The rules are in
[definitions.md](definitions.md), "Gaps and their reasons".

| Column | Meaning |
|---|---|
| `row_id` | the added row: act, annex, section and the row number first printed |
| `act`, `published` | its act and the act's day in the Official Journal |
| `reason` | removed again, not an asset freeze, late, other spelling, not 30 days old or unexplained |
| `eu_id`, `day`, `days` | for late rows: the record, the day it arrived and the days after publication |
| `at_least` | for rows not arrived: `as_of` minus `published` |
| `evidence` | one fixed sentence per reason, with IDs, dates and counts only |
| `note` | for rows not arrived whose party is in the list under another programme: "in the list under P as EU ID", and for a move made by two acts ", an entry that act deleted on day". Empty otherwise |
| `as_of` | the last day on which we checked which list version was current |

## Database checks

1. Every key above is unique, and every row that points to another table finds it.
2. `list_record` has as many rows per version as the XML has records, and the fields of each version give back its names.
3. Added rows per act equal the recitals, or the act is "cannot tell". Acts without new listings have none.
4. Two rebuilds give the same checksum for every table, sorted by key.
5. Every record and every added row has a name. Rows and fields per act equal the reader's, acts and corrections equal the
   register, and each text still has its checksum.
6. Row numbers run on from act to act on every annex. A hole is allowed only where a saved consolidated text dates those
   rows before 1 April 2026: persons 2023 to 2031 of 269/2014 are from 16 March.

`make db` runs them on the real files, and `tests/test_database.py` on invented ones, including a broken copy.

## Quality

`python -m sanctions_lag.quality` (`make quality`) writes the hits of the quality rules (definitions,
"Quality rules"); `... quality check` fails if the file is out of date, and `... quality sample` gives the hits drawn
for checking by hand.

### `data/quality.csv`, one row per hit

Published. Rules, act numbers, row IDs, EU IDs, dates, counts and fixed words only; `tests/test_quality.py` fails on
any other value, on evidence that fits no template, and on any full name of the newest list.

| Column | Meaning |
|---|---|
| `rule` | act date, listing date, kind, duplicate or reference |
| `act` | the act the hit is about: the cited act, the act of the row, or for a duplicate the act the first record cites. For "reference" the number as the list cites it |
| `row_id` | the annex row the record answered, if it answered one |
| `eu_id` | the record. For a duplicate the first of the pair; the other is in the evidence |
| `evidence` | one fixed sentence per rule, with dates, IDs and counts |
| `checked` | `no` (possibly wrong), or the verdict by hand against the official act: `real` or `not real` |
| `as_of` | the last day on which we checked which list version was current |

### `data/quality-check.csv`, one row per hit checked by hand

Written by `uv run python research/quality_check.py`, which checks each drawn hit against the official act without the
rules' code. Published. `tests/test_quality.py` allows only the template words in `facts`.

| Column | Meaning |
|---|---|
| `rule`, `act`, `row_id`, `eu_id` | the hit, as in `data/quality.csv` |
| `verdict` | real, not real or cannot tell |
| `facts` | what the check found: counts of citations, dates of the text and the list, the section, shared numbers and names counted, entries of the consolidated text |

### `data/details.csv`, one row per act and detail

Written by `make quality`. Published. Act numbers, fixed words, counts and a date only; `tests/test_quality.py` fails on
any other value. Definitions in `docs/definitions.md`, "Identifying details per act". A share is `published`
/ `listings` or `arrived` / `arrived_listings`.

| Column | Meaning |
|---|---|
| `act` | the act, as in `data/arrivals.csv`; every act with awaited new listings |
| `detail` | birth date, alias, or tax or registration number |
| `listings` | the act's awaited new listings (`awaited` in `data/arrivals.csv`); for a birth date only its people |
| `published` | of those, how many give the detail in the act |
| `arrived_listings` | of `listings`, how many arrived |
| `arrived` | of those, how many give the detail in the record they arrived as |
| `lost` | arrived listings that give it in the act and not in the record |
| `gained` | arrived listings that give it in the record and not in the act |
| `differs` | birth date only: arrived listings whose act and record both give a full birth date, with none in common. Empty for the other details, which aren't compared by value |
| `as_of` | the last day on which we checked which list version was current |

### `data/quality-history.csv`, one row per saved version and rule

Written by `make quality`. Published. SHA-1s, days, rules and counts only. Decision 41.

| Column | Meaning |
|---|---|
| `version` | the SHA-1 of the saved list version |
| `day` | the day it was generated in Brussels |
| `rule` | one of the five quality rules |
| `hits` | its hits in that version, with the arrivals up to it |
| `new`, `gone` | hits that weren't there in the version before, and hits of the version before that are no longer there |
| `standing` | hits whose record still shows the problem in that version; for kind and listing date, those not yet fixed |
| `as_of` | the last day on which we checked which list version was current |

## The page

`make page` writes `site/data/*.json` and the site. The schema with every key is `SCHEMA` in
`src/sanctions_lag/page.py`; `python -m sanctions_lag.page check` says whether the files are current and valid.

| File | Holds |
|---|---|
| `summary.json` | as of, the headline for EU and UN acts, listings, gaps per reason, hits per rule with how many were drawn and real, the latest act with awaited rows, the October acts, stalled acts, the newest version |
| `acts.json` | one object per act: the columns of `arrivals.csv` (without `days_from`, `as_of`), arrivals as a running count per version day, gaps per reason, quality hits (rule, record ID, row ID, checked) and the rows of `details.csv` |
| `versions.json` | one object per list version: first day in use, records, added, removed, reissued and changed records against the version before (changed includes noise only), awaited listings first seen in it, and the hits of each rule (`quality-history.csv`) |

Quality hits on acts we don't track (19 of 182 on 14 December: 2 act dates, 5 duplicates of older acts, 12 references) count in `summary.json` only.

## The dataset package

`make dataset` (`sanctions_lag.dataset`, `sanctions_lag.feed`) writes what is published for reuse; `make compare` is for
other people's computers. Decision 45. The columns of every CSV file are described in `DESCRIBED` in
`src/sanctions_lag/dataset.py`, which is the source of `site/dataset/columns.csv` and `datapackage.json`.

| File | Holds |
|---|---|
| `site/dataset/{arrivals,gaps,quality,quality-check,quality-history,details}.csv` | the files of `data/`, unchanged |
| `site/dataset/listings.csv` | `eu_id`, `first_seen` (the day the first version with it was made; empty if in the first saved version), `gone` (empty if still listed), `act` and `published` (the act whose new listing arrived as this record; empty if none we follow), `as_of` |
| `site/dataset/columns.csv`, `datapackage.json`, `index.html` | descriptions, checksums, the file list |
| `site/dataset/YYYY-MM-DD/` | the same without `index.html`, kept for the first run of a month |
| `site/feed.xml`, `CITATION.cff` | the Atom feed, and how to cite |

## The daily state

Decision 46. `make state` writes these from the database and proves that replaying every saved version equals it. The
daily job (`sanctions_lag.daily run`) then moves them one day at a time. No file holds a name.

| File | One row per | Holds |
|---|---|---|
| `data/rows.csv` | added annex row (act, annex, section, row number) | `row_id`, `act`, `annex`, `section`, `row_number`, `status` (arrived, already listed, awaited, moved, not a new listing), `first_seen` (the day of the list version that answered it), `record_id`, `list_checksum` (SHA-1 of that version), `how`, `kind`, `note` (a record ID or row ID, in fixed words; on an awaited row "in the list before the act" is only a possible link, by a name or one number, never confirmed; `gaps.csv` says "possibly"), `as_of` |
| `data/days.csv` | day on which the list was checked | `day`, `version`, `source` |
| `data/versions.csv` | list version | `version` (SHA-1), `generated_at`, `records` |
| `data/first-seen.csv` | record ID ever seen | `record_id`, `first_seen` (generated day of the first version; 1 April 2026 means "on or before") |
| `data/last-updated.txt` | the last run | a UTC time, so that every run commits and the schedule stays alive |
