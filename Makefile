.PHONY: help setup archive acts annexes db arrivals quality page dataset state october lookup compare \
	update daily daily-push verify test lint check

STATE_FILES = data/rows.csv data/days.csv data/versions.csv data/first-seen.csv data/acts.json \
	data/arrivals.csv data/last-updated.txt site/feed.xml

help:     ## list the targets
	@grep -hE '^[a-z-]+: .*## ' Makefile | sed -E 's/^([a-z-]+):.*## /  \1\t/' | expand -t 14

setup:    ## install the dependencies
	uv sync

# --- full rebuild, on a computer that keeps the archive (data/raw/, never committed) ---
archive:  ## download every missing day of list history, skipping unchanged files
	uv run python -m sanctions_lag.archive sync
acts:     ## find every sanctions act on EUR-Lex and save the new ones
	uv run python -m sanctions_lag.acts sync
annexes:  ## read every act: how many listings it adds, and whether that can be told
	uv run python -m sanctions_lag.annexes
db:       ## build the database from the saved files and check it and its changes
	uv run python -m sanctions_lag.database build
	uv run python -m sanctions_lag.database check
	uv run python -m sanctions_lag.changes check
	uv run python -m sanctions_lag.arrival
arrivals: ## when each new listing arrived, and each act's status; writes data/arrivals.csv, data/gaps.csv
	uv run python -m sanctions_lag.arrival
	uv run python -m sanctions_lag.arrival check
	uv run python research/gap_check.py
	uv run python research/arrival_check.py
quality:  ## records that arrived wrong; writes data/quality.csv, details.csv, quality-history.csv
	uv run python -m sanctions_lag.quality
	uv run python -m sanctions_lag.quality check
page:     ## export site/data/*.json (numbers only, checked by a schema) and build the page in site/
	uv run python -m sanctions_lag.page
	uv run python -m sanctions_lag.page check
dataset:  ## package site/dataset/, CITATION.cff and site/feed.xml
	uv run python -m sanctions_lag.dataset
	uv run python -m sanctions_lag.dataset check
	uv run python -m sanctions_lag.feed
	uv run python -m sanctions_lag.feed check
state:    ## write the daily job's state files and prove that replaying every version equals the database
	uv run python -m sanctions_lag.daily export
	uv run python -m sanctions_lag.daily replay
verify:   ## re-hash every archived file and every saved act
	uv run python -m sanctions_lag.archive verify
	uv run python -m sanctions_lag.acts verify
october:  ## reproduce the October 2026 finding from official files, then look at every other act
	uv run python research/october_official.py
	uv run python research/breadth.py
lookup:   ## was a record in the list on a day? ID=EU.123.45 DAY=2026-10-20
	uv run python -m sanctions_lag.changes lookup "$(ID)" "$(DAY)"

# --- use the published data ---
compare:  ## check your own list against ours, on this computer, nothing uploaded: LIST=yours.csv [DAY=2026-12-14]
	python3 src/sanctions_lag/compare.py "$(LIST)" $(if $(DAY),--day $(DAY))

# --- daily update (no archive needed) ---
update:   ## the daily steps on the Commission's list saved from a browser: FILE=saved.xml [PUSH=1]
	@test -n "$(FILE)" || { echo "usage: make update FILE=path/to/saved.xml [PUSH=1]"; exit 1; }
	git pull --rebase --autostash
	uv run python -m sanctions_lag.daily update "$(FILE)"
	git add $(STATE_FILES)
	@git diff --cached --stat
	@if [ "$(PUSH)" = 1 ]; then ok=y; else printf 'Commit and push these files? [y/N] '; read ok; fi; \
	case "$$ok" in y|Y) ;; *) git reset -q; echo "not pushed; the files stay changed"; exit 1;; esac
	git commit -m "Update by hand: $$(date -u +%Y-%m-%d)"
	git push
daily:    ## one day of the daily job from the public files and the Commission's current list
	uv run python -m sanctions_lag.daily run
	uv run python -m sanctions_lag.daily changed
daily-push: ## the daily job on this computer, then commit and push (needs the Commission's public link)
	git pull --rebase
	$(MAKE) daily
	git add $(STATE_FILES)
	git commit -m "Daily update: $$(date -u +%Y-%m-%d)"
	git push

# --- development ---
test:     ## run the tests (invented data only)
	uv run pytest -q
lint:     ## lint and format check
	uv run ruff check . && uv run ruff format --check .
check: lint test  ## lint and tests

-include local.mk
