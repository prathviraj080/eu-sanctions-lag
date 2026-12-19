# sanctions-lag

When the EU sanctions someone, how long until that name is in the list banks load, and what arrives
wrong?

**Status:** public. Page: <https://prathviraj080.github.io/eu-sanctions-lag/>. Repository: <https://github.com/prathviraj080/eu-sanctions-lag>.

On 12 October 2026 the EU announced 1,569 new listings linked to Russia's arms industry. Two months
later, we could find 7 of those names in the EU's public list, and those look like older listings or namesakes. We don't
know why. The rest may simply be late: 59 days had passed, and six other acts took 70 to 175 days. The
[findings](docs/findings.md) hold the evidence, which passed an independent review.

> This is a research project, not a screening tool. Always use the official sources for compliance.

## What you get

- **A page** with one line per EU act: when it was published, when its listings reached the consolidated list that
  banks load, and what arrived different from the act (`site/index.html`; built by `make page`).
- **An open dataset** in `site/dataset/`: CSV files with column descriptions, a Data Package and `CITATION.cff`.
  It holds counts, dates, act numbers, row IDs and record IDs. **It holds no names.**
- **A feed** of new acts and stalled ones (`site/feed.xml`).
- **A check of your own list** against ours, on your own computer, nothing uploaded:
  `make compare LIST=yours.csv` (plain Python 3.9, no installation).
- **A daily job, run by hand for now** (see below; `make update`, `.github/workflows/daily.yml`) that moves `data/rows.csv`, `data/arrivals.csv` and the feed forward
  one day, from the public files and the Commission's current list. It keeps no raw file.

## Try it

You need [uv](https://docs.astral.sh/uv/).

```sh
make setup     # install
make archive   # download the list history; the first run takes a while
make october   # reproduce the finding above
make db        # rebuild the database from the saved files, and check it
make state     # write the daily job's state files, and prove that replaying every version equals the database
make check     # lint, tests and plan consistency
```

## Where the daily job runs

**Updated by hand; last update: see `data/last-updated.txt`.** On 18 December 2026 the Commission's feed and file
links (`webgate.ec.europa.eu/fsd/fsf`) began to send every client, from GitHub's runners and from the owner's computer
alike, to an EU Login page. EUR-Lex still answers. So the schedule in `daily.yml` is off, and the Commission's list is
saved by a person. No number depends on OpenSanctions' copy. The schedule must never be switched back on with OpenSanctions as
the source (decision 52). `probe.yml` shows by hand which hosts answer GitHub.

### How to update

1. Sign in with EU Login in a browser and open the Commission's consolidated list of financial sanctions (the full XML,
   not the feed). Save the file anywhere, such as `~/Downloads/list.xml`.
2. Run `make update FILE=~/Downloads/list.xml`. It refuses a file that is not the full list (a sign-in page, a wrong
   root element, too few records, no or a future generation date, older than the newest one saved). It then runs the
   same steps as the daily job, with the same checks on every value it writes, and refuses on any problem. Nothing is
   written then. Output holds counts only.
3. It lists the files it will commit, which can only be `data/rows.csv`, `days.csv`, `versions.csv`, `first-seen.csv`,
   `acts.json`, `arrivals.csv`, `last-updated.txt` and `site/feed.xml`, and asks "Commit and push these files?". Answer
   `y`, or start with `PUSH=1` to skip the question: `make update FILE=... PUSH=1`.
4. The list is also saved in `data/raw/` (not committed) so a full rebuild can use it. The page `site/index.html` and
   the dataset folder need the whole history: `make archive db arrivals quality page dataset state` on this computer,
   then push `site/`. Until then the page keeps its "Data as of" date.

When the Commission's public link works again, `make daily-push` does the same without a saved file, and the schedule
can go back into `daily.yml`.

## What the daily job does not do

The job works from a clean copy, so it has no history of list versions. Each day it downloads the current list and the
texts of the acts it needs, matches in memory, writes the rows and deletes the files. What needs every saved version
(the changes between versions, the quality rules, the reasons for gaps, the page and the dataset folder) is rebuilt
on a computer that holds the archive: `make archive db arrivals quality page dataset`. Until then the page shows the
date of its last full build.

## Corrections

Found a mistake? See [the corrections page](site/corrections.html): give the act number and a row ID or record ID, and
a link to the official source. **Please don't paste names.** A difference between the list and an act is not an error
until the Commission says which text is right.

## Licence and sources

The code is under the MIT licence ([LICENSE](LICENSE)). Our data and the page text are under CC BY 4.0 ([LICENSE-DATA](LICENSE-DATA)); [docs/terms.md](docs/terms.md) reads the terms of every source. The data comes from the European Commission's consolidated list and the English texts on EUR-Lex.
OpenSanctions (CC BY-NC 4.0) saved earlier versions of the list; no published number depends on its own data.

## Find your way

| File | What's in it |
|---|---|
| [PLAN.md](PLAN.md) | every phase and its tasks |
| [PROGRESS.md](PROGRESS.md) | what is done, unfinished or blocking |
| [AGENTS.md](AGENTS.md) | how people and LLMs should work here |
| [notes/](notes/README.md) | what each phase left behind for the next one |
| [docs/findings.md](docs/findings.md) | what we know, and how sure we are |
| [docs/data-sources.md](docs/data-sources.md) | where the data comes from |
| [docs/terms.md](docs/terms.md) | the terms of every source, and the licences |
| [docs/commission-note.md](docs/commission-note.md) | a draft note to the Commission, not sent |
| [docs/decisions.md](docs/decisions.md) | choices made, and why |

## Credits

- List data: the European Commission's consolidated list, and acts from EUR-Lex. Earlier list versions were saved by
  [OpenSanctions](https://www.opensanctions.org) (CC BY-NC 4.0), which also helped us check our work.
- Inspiration: [lean-dutch-law](https://github.com/degrootruben/lean-dutch-law) by Ruben de Groot.
