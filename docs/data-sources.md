# Data sources

## In use

### EU consolidated list, through OpenSanctions (`eu_fsf`)

- **What:** the Commission's Financial Sanctions Files, the list many banks load. Asset freezes only.
- **Files we keep:** `source.xml`, the official file as OpenSanctions received it, and
  `entities.ftm.json`, their cleaned version with shared IDs.
- **Where:** `https://data.opensanctions.org/datasets/<YYYYMMDD>/eu_fsf/index.json`
- **Detecting changes:** the checksum of `source.xml` stays the same until the list really changes.

Useful fields in `source.xml`:

| Field | Meaning | Watch out |
|---|---|---|
| `export@generationDate` | when the EU made the file | |
| `sanctionEntity@euReferenceNumber` | the EU's record ID | best key to publish |
| `sanctionEntity@designationDate` | when this record was listed | best date for measuring lag |
| `regulation@numberTitle` | the act, such as `2026/2292 (OJ L202602292)` | usually not the base act |
| `regulation@publicationDate` | the act's date | can be wrong, see findings |
| `nameAlias`, `birthdate`, `identification` | the details used for matching | often missing |

### EU consolidated list, from the Commission itself

- **What:** the same file, without OpenSanctions in between.
- **Where:** the [feed][feed] links to five formats: XML 1.0 and 1.1, CSV 1.0 and 1.1, and PDF. No account is
  needed, because the links carry a public token. From 18 December 2026 they sent every client to an EU Login page for
  a few days; on 22 December they answered again. If it returns, save the file from a signed-in browser and use
  `make update FILE=...`.
- **Detecting changes:** the feed gives the SHA-1 and time of each file. Only the current version is available.
- **Saved by `make archive`,** as dataset `eu_commission` in the manifest, whenever the checksum in the feed is new. Run it
  daily: a version that comes and goes between two runs is lost. The OpenSanctions history runs on next to it.
- **Tested on 13 December 2026:** all five files matched the feed. The XML 1.1 was generated on 10 December 2026 at
  15:54 and is byte-identical to our archived copy of that day. All formats hold the same 6,443 records.
- **Checking our history:** the Internet Archive saved the file too. Eight of our 19 versions are identical to its copies,
  and a ninth, of 15 October, has the same record IDs. Run `uv run python research/wayback_check.py`.
- **Known delay:** the [dataset page][portal] says the list "may not be fully up to date because updates are delayed
  compared to the relevant publications in the EU's Official Journal". It doesn't say by how much.

### EUR-Lex texts of the acts

- **What:** the official text of each act, with its annexes as HTML tables.
- **Where:** `http://publications.europa.eu/resource/celex/32026R2281` with the headers `Accept: application/xhtml+xml`
  and `Accept-Language: eng`. Saved in `data/raw/eurlex/`.
- **Watch out:** the order of the columns differs between acts. A row can add, replace or delete an entry, and only the
  sentence above it says which.
- **Saved by `make acts`,** once each: 91 acts since 1 April 2026, and their 10 corrections in English. `data/acts.json` holds the
  dates, links, parallel decisions and the SHA-1 of every text. It names no people, only organisations in official titles. A second download gives the same SHA-1.
- **Found in two ways:** by title, and by the link to one of the 37 regulations in `reference/base_regulation.csv`. The title
  alone misses 2026/2388 on Iraq, and the link alone misses corrections.
- **Is anything missing?** The row numbers say no: on each annex that feeds the list, every act starts where the one before it stopped.
  The only hole, persons 2023 to 2031 for Ukraine, was listed on 16 March, before our period.
- **Read by `make annexes`.** `reference/annex_feed.csv` says which annexes feed the list. The evidence is the article of the
  consolidated regulation that freezes the funds of everyone in that annex.

### EU Sanctions Map (not used as evidence)

- **What:** a website with the names and acts of each programme, at `https://www.sanctionsmap.eu/api/v1/regime/36`.
- **Watch out:** its names come from the same database. On 14 December 2026 the Ukraine programme had exactly the 2,953
  records of the list of 15 October, so it was two months behind and adds nothing.

### EU Official Journal designations, through OpenSanctions (`eu_journal_sanctions`)

- **What:** names transcribed from the annexes of EU legal acts, which are the authentic source.
- **File we keep:** `entities.ftm.json`. Use `startDate` for the listing date and `provisions` for the
  type of measure.
- **Detecting changes:** `last_change`, because the export itself differs every day.
- **Watch out:** it is a transcription, not the law itself. It also grew a lot during 2026 (its CSV
  was 0.2 MB on 1 June and 9 MB by October), so a record's first appearance in this dataset is not its
  publication date.

### EUR-Lex query service

- **What:** the official register of EU legal acts. Free, with no account needed.
- **Where:** `https://publications.europa.eu/webapi/rdf/sparql`
- **Tested:** it lists every act amending Regulation 269/2014, with dates and titles. See below.
- **Keep queries short and use GET.** POST gives 403 and a long query 414. Ask about 12 acts at a time, with a pause.
- **One answer can be incomplete.** On 28 December 2026 the same query, sent 8 times, gave all four acts twice, three of
  them four times and none twice. We combine three answers, and keep an act we already have if its text is still served.
- **Some acts have only a PDF in English.** On 28 December 2026 that was so for 2026/2836 and 2026/2841, published on
  21 December. We read the web version, so they stay out of every count, and the page names them, until
  EUR-Lex has the web version.

```sparql
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?celex ?date WHERE {
  ?base cdm:resource_legal_id_celex "32014R0269"^^<http://www.w3.org/2001/XMLSchema#string> .
  ?act cdm:resource_legal_amends_resource_legal ?base ;
       cdm:resource_legal_id_celex ?celex ;
       cdm:work_date_document ?date .
} ORDER BY DESC(?date)
```

## Not covered

Only the EU's list is measured. The UN, US, UK and Swiss lists and the Dutch national terrorism list are not.

## How long history lasts

OpenSanctions removes old days. On 12 December 2026 the oldest day available was 1 April, so roughly the
last eight months can still be downloaded. Running `make archive` at least once a month is plenty,
because it fills in every day missed since the last run.

Some days were never available, so a change on one of them shows up a day or more late in our history:

- **Consolidated list:** 10 May, 17 May, 2 August and 8 November 2026
- **Official Journal data:** 12, 13, 27, 29, 30 and 31 May 2026

## Licence

- **The Commission's files** are listed on the dataset page under the Commission's reuse decision, 2011/833/EU, and one
  CSV under CC BY 4.0.
- **OpenSanctions data** is CC BY-NC 4.0: free for [non-commercial use][exempt], with credit. They count
  compliance screening as commercial, so nobody may use this data at work without a licence.
- **This project** must credit OpenSanctions and the original publishers wherever it shows results.

[exempt]: https://www.opensanctions.org/docs/commercial/exemption/
[feed]: https://webgate.ec.europa.eu/fsd/fsf/public/rss
[portal]: https://data.europa.eu/data/datasets/consolidated-list-of-persons-groups-and-entities-subject-to-eu-financial-sanctions
