.PHONY: daily daily-push update state dataset compare setup work architect review helper status archive acts annexes db arrivals quality page lookup verify test lint check october
setup:    ## install everything
	uv sync
work:     ## start or resume the run
	@python3 tools/session.py work
architect: ## talk through a design question with the architect
	@python3 tools/session.py architect
review:   ## open a fresh reviewer for the stop reached now
	@python3 tools/session.py review
helper:   ## small job for a free model; NAME=<name> TASK=<file>, optional MODEL=<model>
	@python3 tools/helper.py "$(NAME)" "$(TASK)" $(MODEL)
status:   ## where are we, and what is blocking
	@python3 tools/progress.py status
archive:  ## fetch every missing day, skipping unchanged files
	uv run python -m sanctions_lag.archive sync
acts:     ## find every sanctions act on EUR-Lex and save the new ones
	uv run python -m sanctions_lag.acts sync
annexes:  ## read every act: how many names does it add, and can we tell?
	uv run python -m sanctions_lag.annexes
db:       ## build the database from the saved files, check it (P2.7) and its changes (Phase 3), find arrivals
	uv run python -m sanctions_lag.database build
	uv run python -m sanctions_lag.database check
	uv run python -m sanctions_lag.changes check
	uv run python -m sanctions_lag.arrival
arrivals: ## when each new listing arrived, and each act's status (Phase 4); writes data/arrivals.csv
	uv run python -m sanctions_lag.arrival
	uv run python -m sanctions_lag.arrival check
	uv run python research/gap_check.py
	uv run python research/arrival_check.py
quality:  ## records that arrived wrong, details per act, rules per version (Phase 6); writes data/quality.csv, details.csv, quality-history.csv
	uv run python -m sanctions_lag.quality
	uv run python -m sanctions_lag.quality check
page:     ## export site/data/*.json (numbers only, checked by a schema) and build the static page in site/ (Phase 7)
	uv run python -m sanctions_lag.page
	uv run python -m sanctions_lag.page check
dataset:  ## package the CSV files for citing, the citation file and the feed (Phase 8): site/dataset/, CITATION.cff, site/feed.xml
	uv run python -m sanctions_lag.dataset
	uv run python -m sanctions_lag.dataset check
	uv run python -m sanctions_lag.feed
	uv run python -m sanctions_lag.feed check
compare:  ## check your own list against ours, on this computer, nothing uploaded: LIST=yours.csv [DAY=2026-12-14]
	python3 src/sanctions_lag/compare.py "$(LIST)" $(if $(DAY),--day $(DAY))
daily:    ## one day of the daily job from the public files and the current list (P8.4): rows.csv, arrivals.csv, feed
	uv run python -m sanctions_lag.daily run
	uv run python -m sanctions_lag.daily changed
daily-push: ## the daily job on this computer, then commit and push (paused: the Commission's link needs EU Login, P8.8)
	git pull --rebase
	$(MAKE) daily
	git add data/rows.csv data/days.csv data/versions.csv data/first-seen.csv data/acts.json data/arrivals.csv data/last-updated.txt site/feed.xml
	git commit -m "Daily update: $$(date -u +%Y-%m-%d)"
	git push
update:   ## the daily steps on the Commission's list saved by hand from a browser (B16): FILE=saved.xml [PUSH=1]
	@test -n "$(FILE)" || { echo "usage: make update FILE=path/to/saved.xml [PUSH=1]"; exit 1; }
	git pull --rebase --autostash
	uv run python -m sanctions_lag.daily update "$(FILE)"
	git add data/rows.csv data/days.csv data/versions.csv data/first-seen.csv data/acts.json data/arrivals.csv data/last-updated.txt site/feed.xml
	@git diff --cached --stat
	@if [ "$(PUSH)" = 1 ]; then ok=y; else printf 'Commit and push these files? [y/N] '; read ok; fi; \
	case "$$ok" in y|Y) ;; *) git reset -q; echo "not pushed; the files stay changed"; exit 1;; esac
	git commit -m "Update by hand: $$(date -u +%Y-%m-%d)"
	git push
state:    ## write the state files from the database and prove that replaying every version equals it (P8.4)
	uv run python -m sanctions_lag.daily export
	uv run python -m sanctions_lag.daily replay
lookup:   ## was a record in the list on a day? ID=EU.123.45 DAY=2026-10-20
	uv run python -m sanctions_lag.changes lookup "$(ID)" "$(DAY)"
verify:   ## re-hash every archived file and every saved act
	uv run python -m sanctions_lag.archive verify
	uv run python -m sanctions_lag.acts verify
test:
	uv run pytest -q
lint:
	uv run ruff check . && uv run ruff format --check .
check: lint test  ## run before finishing any phase
	@python3 tools/progress.py check
october:  ## reproduce the main finding from official files, then look at every other act
	uv run python research/october_official.py
	uv run python research/breadth.py
