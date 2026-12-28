# EU sanctions lag

[![Daily data update](https://github.com/prathviraj080/eu-sanctions-lag/actions/workflows/daily.yml/badge.svg?branch=main)](https://github.com/prathviraj080/eu-sanctions-lag/actions/workflows/daily.yml)
[![Site published](https://github.com/prathviraj080/eu-sanctions-lag/actions/workflows/pages.yml/badge.svg?branch=main)](https://github.com/prathviraj080/eu-sanctions-lag/actions/workflows/pages.yml)
[![Site up to date](https://github.com/prathviraj080/eu-sanctions-lag/actions/workflows/fresh.yml/badge.svg?branch=main)](https://github.com/prathviraj080/eu-sanctions-lag/actions/workflows/fresh.yml)

When the EU sanctions someone, how long until that listing reaches the EU's consolidated list, and what
arrives different from the legal act?

**Site:** <https://prathviraj080.github.io/eu-sanctions-lag/>

| You want to | Go to |
|---|---|
| see which acts are not in the list yet | [Acts](https://prathviraj080.github.io/eu-sanctions-lag/acts.html), or [one page to print](https://prathviraj080.github.io/eu-sanctions-lag/register.html) |
| compare your own list, or look up a record on a past date | [Check your list](https://prathviraj080.github.io/eu-sanctions-lag/check.html) |
| know what to do while the list is behind | [Articles](https://prathviraj080.github.io/eu-sanctions-lag/articles/) |
| hear about each new act | [Alerts](https://prathviraj080.github.io/eu-sanctions-lag/feed.html) |
| see the delays in charts, or take the data | [Charts](https://prathviraj080.github.io/eu-sanctions-lag/dashboard.html), [Data](https://prathviraj080.github.io/eu-sanctions-lag/dataset/) |

> This is research data, not a screening tool. Don't use it to check a person or a company. For compliance, always
> use the official sources.

## Findings

Of the 36 EU acts that added new listings and were at least 30 days old on 22 December 2026:

- **19 had arrived in full, 1 in part and 16 not at all.** Only 8 were complete within 30 days.
- **Complete acts took 1 to 175 days** to arrive.
- **The largest act took 65 days.** On 12 October 2026 the EU announced 1,569 listings linked to Russia's arms industry
  (act 2026/2281). On 10 December almost none could be found in the public list; the version of 16 December has them all.
- **Some listings arrive wrong.** Of the 576 that had arrived by 14 December, 51 companies came in as people, 106 records
  carry an act date that differs from the Official Journal, and 8 parties have two records. A sample of each kind was
  checked against the official text.

The page has the newest numbers; these are a snapshot.

A difference between the list and an act is not called an error until the Commission says which text is right.
[docs/findings.md](docs/findings.md) has the evidence for each point, how sure we are, and the ideas that turned out
wrong.

## The data

Everything published holds counts, dates, act numbers, row IDs and the EU's record IDs. **It holds no names.**

| File | One row per |
|---|---|
| `arrivals.csv` | act: published, arrived, days and status |
| `gaps.csv` | awaited listing not in the list 30 days after its act, with the reason |
| `quality.csv` | record that arrived different from its act, or from the list's own rules |
| `quality-check.csv` | quality hit drawn and compared with the official act |
| `quality-history.csv` | saved list version and quality rule |
| `details.csv` | act and identifying detail (birth date, alias, number): given in the act, kept in the list |
| `listings.csv` | EU record ID, with the day it first appeared in a saved version and the act it arrived for |
| `columns.csv` | column of every file, with its description |

They are in [`site/dataset/`](site/dataset/), with a [Data Package](site/dataset/datapackage.json) descriptor. Each
release is also kept in a dated folder, such as `site/dataset/2026-12-14/`, that is never overwritten, so a citation
can name a version. Cite it with [CITATION.cff](CITATION.cff). The page also offers an Atom feed of new acts, acts that
are now in the list and stalled ones: [`site/feed.xml`](site/feed.xml).

The terms used (arrived, awaited, stalled, already listed, the matching steps and the quality rules) are defined in
[docs/definitions.md](docs/definitions.md). The tables and files are described in [docs/tables.md](docs/tables.md),
the sources in [docs/data-sources.md](docs/data-sources.md).

### Check your own list

The [Check your list](https://prathviraj080.github.io/eu-sanctions-lag/check.html) page compares a file with ours in your browser; nothing is uploaded. The same
comparison runs from a terminal, with plain Python 3.9 or later.

```sh
make compare LIST=yours.csv            # or DAY=2026-12-14 for an earlier version
```

## How it works

1. **Acts.** Every EU sanctions act since 1 April 2026 is found on EUR-Lex, and each annex row that adds a listing is
   read from the official text.
2. **List versions.** Every version of the Commission's consolidated list is archived with its checksum.
3. **Arrival.** For each new listing, the first list version with a record of the same programme that matches its name
   or long number and cites the act. One matcher, with four steps (exact, normalised, similar, number), measured on
   judged pairs.
4. **Quality.** Five rules look for records that arrive with a wrong act date, listing date, kind, a duplicate or a
   wrong reference; drawn hits are checked against the official act.
5. **Output.** The CSV files, the page and the feed are built from these, and checked for names before they are
   written.

The page explains the method in plain words: [method](https://prathviraj080.github.io/eu-sanctions-lag/method.html).

## Reproduce it

You need [uv](https://docs.astral.sh/uv/) and Python 3.13. Run `make help` for every target.

```sh
make setup      # install
make archive    # download the list history into data/raw/ (not committed); the first run takes a while
make acts       # find and save the acts from EUR-Lex
make db         # build the database from the saved files and check it
make arrivals   # data/arrivals.csv and data/gaps.csv
make quality    # data/quality.csv, details.csv, quality-history.csv
make page dataset   # the page, the dataset folder and the feed
make october    # reproduce the October finding from the official files alone
make check      # lint and tests (on invented data only)
```

Scripts in [`research/`](research/) each reproduce one finding; [docs/findings.md](docs/findings.md) names the
script for each.

### Updates

The job in [`.github/workflows/daily.yml`](.github/workflows/daily.yml) runs twice a day on GitHub. It reads the
Commission's current list and the new acts on EUR-Lex, checks the result and commits it. If a check fails, or a source
can't be reached, nothing is published and the next run tries again. An act whose text isn't on EUR-Lex yet is
left out until it is, and the page names it. After two
weeks, [`reminders.yml`](.github/workflows/reminders.yml) opens an issue, and closes it once the text is read. EUR-Lex's answers sometimes miss an act that it still has, so the job asks more
than once and keeps what it already knew. It stops if the text of such an act is gone too.

From 18 December 2026 the Commission's links asked for an EU Login for a few days. If that returns, a list saved from a
signed-in browser can be read with `make update FILE=path/to/list.xml`, which runs the same steps and checks.

This moves `data/rows.csv`, `data/arrivals.csv` and the feed forward. The page and the dataset folder need the full
archive, which holds names and is kept in a private repository. The job in
[`.github/workflows/rebuild.yml`](.github/workflows/rebuild.yml) runs twice a day after this one: it saves the
Commission's new lists there, rebuilds everything, and publishes only if every check passes, no earlier result is lost
and no listed name is in the files (`sanctions_lag.rebuild`). Its public log leaves out the output of those steps. Until then the page keeps its "Data as of" date. No published number depends on OpenSanctions' own data, and the daily job never uses it.

## Repository layout

| Path | What's in it |
|---|---|
| `src/sanctions_lag/` | the pipeline: fetching, reading acts, the database, matching, quality, page, dataset, feed |
| `research/` | one script per finding |
| `tests/` | tests on small invented lists, never real records |
| `data/` | the pipeline's state: per-row results, record first-seen days, the archive manifest (checksums), judged pairs |
| `reference/` | hand-checked tables: base regulations per programme, and which annexes the list covers |
| `site/` | the static site (built from `src/sanctions_lag/render.py` and `templates/`), the dataset folder and the feed, served by GitHub Pages |
| `docs/` | findings, definitions, tables and data sources |

## Corrections

Found a mistake? Use the [corrections page](https://prathviraj080.github.io/eu-sanctions-lag/corrections.html) or
[open an issue](https://github.com/prathviraj080/eu-sanctions-lag/issues/new/choose). Give the act number, a row ID or
record ID, and a link to the official source. **Please don't paste names.**

## Licence and sources

- **Code:** MIT ([LICENSE](LICENSE)).
- **Data and page text:** CC BY 4.0 ([LICENSE-DATA](LICENSE-DATA)).
- **Sources:** the European Commission's consolidated list of persons, groups and entities subject to EU financial
  sanctions (reused under Commission Decision 2011/833/EU), and the acts of the Official Journal on EUR-Lex. Versions
  of the list before 12 December 2026 were archived by [OpenSanctions](https://www.opensanctions.org) (CC BY-NC 4.0),
  which also served to check our work. All numbers are ours.

Inspired by [lean-dutch-law](https://github.com/degrootruben/lean-dutch-law) by Ruben de Groot.
