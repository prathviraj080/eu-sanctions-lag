"""HTML for the site, from the JSON files of `page` alone.

`pages(files)` gives every generated file of the site as text: the home page, the list of acts, a
page per act, the charts, the tools, the articles, the method and the corrections. A JSON file that is
missing or fails its schema is left out of `files`, and each part that needs it then says so instead
of showing a number. Fixed text is in `templates/`, the articles are in `articles`, and the style
sheets and scripts are plain files in `site/`. Nothing is loaded from another site.
"""

import os
from datetime import date, timedelta
from html import escape
from pathlib import Path

from sanctions_lag.articles import ARTICLES, Article
from sanctions_lag.icons import icon

PROGRAMMES = {  # plain words for the list's programme codes, by base regulation
    "AFG": "Afghanistan", "BLR": "Belarus", "CHEM": "Chemical weapons", "COD": "DR Congo",
    "CYB": "Cyber-attacks", "GIN": "Guinea", "HAM": "Terrorism (Regulation 2024/386)",
    "HR": "Human rights, worldwide", "IRN": "Iran", "IRQ": "Iraq", "LBY": "Libya", "MDA": "Moldova",
    "MLI": "Mali", "MMR": "Myanmar", "NIC": "Nicaragua", "PRK": "North Korea",
    "RUS": "Russia, human rights", "RUSDA": "Russia, destabilising activities", "SDN": "Sudan",
    "SDNZ": "Sudan, destabilising activities", "SSD": "South Sudan", "SYR": "Syria",
    "TAQA": "UN terrorism list (Regulation 881/2002)", "TERR": "Terrorism (Regulation 2580/2001)",
    "UKR": "Ukraine",
}  # fmt: skip
CHECKED = {"real": "Differs from the act", "act repeats": "The act itself holds the same twice",
           "not real": "Not in the act", "no": "Not compared"}  # fmt: skip
RULE_TITLES = {
    "act date": "The act has another date",
    "listing date": "The listing has another date",
    "kind": "A company came in as a person, or the reverse",
    "duplicate": "The same party has two records",
    "reference": "The record links to another act",
}
RULE_TEXT = {
    "act date": "The list gives an act another publication or entry-into-force date than the "
    "Official Journal.",
    "listing date": "The record's designation date differs from the date of listing in the act.",
    "kind": "A row of entities arrived as a person, or a row of people as an entity.",
    "duplicate": "Two records of one programme and kind are the same party.",
    "reference": "The record cites one act, but the link or Journal reference next to it names another.",
}
REASONS = {
    "removed again": "A later act removed it before it arrived",
    "not an asset freeze": "The annex doesn't freeze funds",
    "late": "Arrived, but after more than 30 days",
    "other spelling": "In the list under another spelling",
    "not 30 days old": "Not in the list, act under 30 days old",
    "unexplained": "Not in the list, and the list gives no reason",
}
DETAIL_WORDS = {
    "birth date": "Full birth date (people)",
    "alias": "Alias",
    "tax or registration number": "Tax or registration number",
}
CREDIT = (
    "Sources: the European Commission's consolidated list of persons, groups and entities subject "
    "to EU financial sanctions (reused under CC BY 4.0, decision 2011/833/EU), EUR-Lex (the acts "
    "of the Official Journal), and OpenSanctions, which archived the Commission's file before "
    "12 December 2026. All numbers are ours."
)
REPO = "https://github.com/prathviraj080/eu-sanctions-lag"
PAGES = "https://prathviraj080.github.io/eu-sanctions-lag/"
EURLEX = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{}"
NOT_A_TOOL = (
    "This is a measurement, not a screening tool. It shows counts, record IDs and links to the "
    "official text, never names. Don't use it to check a person or a company."
)
TEMPLATES = Path(__file__).resolve().parent / "templates"
PRIMER = "vendor/primer-21.5.1.css"  # GitHub's design system, kept in site/vendor/
OPEN = ("part arrived", "not arrived")
STATUS = {  # the word, the icon and the colour of each status, the same on every page
    "complete": ("In the list", "check-circle", "complete"),
    "part arrived": ("Partly in the list", "pulse", "part"),
    "not arrived": ("Not in the list", "hourglass", "not"),
    "nothing new": ("Nothing to wait for", "circle-slash", "none"),
    "cannot tell": ("Can't tell", "info", "none"),
}


# --- small helpers ------------------------------------------------------------------------------


def n(value: int) -> str:
    return f"{value:,}"


def count(k: int, one: str, many: str = "") -> str:
    return f"{n(k)} {one if k == 1 else many or one + 's'}"


def day(value: str) -> str:
    d = date.fromisoformat(value)
    return f"{d.day} {d:%B} {d.year}"


def short_day(value: str) -> str:
    d = date.fromisoformat(value)
    return f"{d.day} {d:%b} {d.year}"


def slug(act: str) -> str:
    return act.replace("/", "-")


def programme(code: str | None) -> str:
    return escape(PROGRAMMES.get(code, code)) if code else "No programme"


def missing_of(act: dict) -> int:
    return act["awaited"] - act["arrived"]


def newer(act: dict, s: dict | None) -> bool:
    """Was the act published after the newest version of the list? Then it couldn't be in it."""
    return bool(s) and act["status"] in OPEN and act["published"] > s["version_day"]


def missing(name: str) -> str:
    return (f'<p class="missing" role="status">This part is not available: <code>data/{name}.json'
            "</code> is missing or doesn't pass its check. No number is shown rather than a "
            "wrong one.</p>")  # fmt: skip


def template(name: str, **values: str) -> str:
    """A file of `templates/`, with each {{word}} replaced."""
    text = (TEMPLATES / name).read_text().rstrip("\n")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def status(act: dict) -> str:
    word, picture, colour = STATUS[act["status"]]
    return f'<span class="status status--{colour}">{icon(picture)} {word}</span>'


def label_180(act: dict) -> str:
    return '<span class="Label Label--severe">180+ days</span>' if act["stalled"] else ""


def table(heads: tuple[str, ...], rows: list[tuple], label: str, numeric: tuple = ()) -> str:
    """A table in a box that scrolls sideways when it must; one with many columns becomes a card per
    row on a phone. Cells are HTML; the first is a header."""
    wide = len(heads) > 4

    def name(i: int) -> str:
        return f' data-label="{escape(heads[i])}"' if wide else ""

    def cell(i: int, value: str) -> str:
        cls = ' class="num"' if i in numeric else ""
        return f'<th scope="row"{cls}>{value}</th>' if i == 0 else f"<td{cls}{name(i)}>{value}</td>"

    head = "".join(
        f'<th scope="col"{" class=num" if i in numeric else ""}>{h}</th>'
        for i, h in enumerate(heads)
    )
    body = "\n".join(
        "<tr>" + "".join(cell(i, v) for i, v in enumerate(row)) + "</tr>" for row in rows
    )
    return (f'<div class="scroll" role="region" aria-label="{escape(label)}" tabindex="0"><table{" class=stack" if wide else ""}>'
            f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>")  # fmt: skip


# --- the shell ----------------------------------------------------------------------------------

NAV = (
    ("index.html", "Overview", "home"), ("acts.html", "Acts", "law"),
    ("check.html", "Check your list", "checklist"), ("dashboard.html", "Charts", "graph"),
    ("articles/index.html", "Articles", "book"), ("dataset/index.html", "Data", "database"),
    ("method.html", "Method", "info"),
)  # fmt: skip


def layout(title: str, body: str, depth: int = 0, as_of: str | None = None, *,
           current: str | None = None, styles: tuple[str, ...] = (), scripts: tuple[str, ...] = (),
           description: str | None = None, path: str | None = None) -> str:  # fmt: skip
    """Every page in one shell: the same head, header, tabs and footer. `current` is the NAV entry
    the page belongs to, `path` its own address for links from elsewhere."""
    up = "../" * depth
    here = ' aria-current="page"'
    links = "\n".join(
        f'<a class="tab" href="{up}{href}"{here if href == current else ""}>{icon(i)}'
        f"<span>{text}</span></a>"
        for href, text, i in NAV
    )
    sheets = "".join(f'\n<link rel="stylesheet" href="{up}{s}">' for s in ("site.css", *styles))
    about = escape(description or "How long new EU sanctions take to reach the EU's consolidated "
                   "list, act by act. Counts and record IDs, no names.")  # fmt: skip
    canonical = f'\n<link rel="canonical" href="{PAGES}{path}">' if path else ""
    tail = "".join(f'\n<script src="{up}{s}"></script>' for s in ("copy.js", *scripts))
    fresh = f"<p>Data as of {day(as_of)}. Checked twice a day.</p>" if as_of else ""
    return f"""<!DOCTYPE html>
<html lang="en" data-color-mode="auto" data-light-theme="light" data-dark-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{escape(title)} · EU sanctions lag</title>
<meta name="description" content="{about}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{about}">
<meta property="og:image" content="{PAGES}social.png">
<meta name="twitter:card" content="summary_large_image">{canonical}
<link rel="icon" href="{up}favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{up}{PRIMER}">{sheets}
<link rel="alternate" type="application/atom+xml" title="New and stalled acts" href="{up}feed.xml">
</head>
<body>
<a class="skip-link" href="#main">Skip to the content</a>
<header class="site-header">
<div class="wrap site-bar">
<a class="site-name" href="{up}index.html">{icon("stopwatch")} EU sanctions lag</a>
<div class="site-actions">
<a class="btn btn-sm" href="{up}feed.html">{icon("rss")} Get alerts</a>
<a class="btn btn-sm hide-small" href="{REPO}">{icon("mark-github")} GitHub</a>
</div>
</div>
<nav class="wrap tabs" aria-label="Site">
{links}
</nav>
</header>
<main id="main" class="wrap">
{body}
</main>
<footer class="site-footer">
<div class="wrap footer-grid">
<div>
<p><strong>{NOT_A_TOOL}</strong></p>
<p>{CREDIT}</p>
{fresh}
</div>
<ul>
<li><a href="{up}corrections.html">Report a mistake</a></li>
<li><a href="{up}feed.html">Alerts</a></li>
<li><a href="{up}method.html#words">What the words mean</a></li>
<li><a href="{REPO}">Source code</a></li>
</ul>
</div>
</footer>{tail}
</body>
</html>
"""


def head(title: str, lead: str, extra: str = "") -> str:
    return f'<div class="page-head"><h1>{title}</h1><p class="lead">{lead}</p>{extra}</div>'


# --- the home page ------------------------------------------------------------------------------


def places(points: list[tuple[int, dict]], span: int) -> list[tuple[float, int, int, dict]]:
    """For each (days, act): its place across in percent, and the lowest row where it covers no other."""
    rows: list[list[float]] = []
    found = []
    for d, act in sorted(points, key=lambda p: (p[0], p[1]["awaited"], p[1]["act"])):
        x = 100 * d / span
        row = next((i for i, r in enumerate(rows) if x - r[-1] >= 4), len(rows))
        if row == len(rows):
            rows.append([])
        rows[row].append(x)
        found.append((x, row, d, act))
    return found


def strip(title: str, points: list[tuple[int, dict]], span: int, colour: str, mark: str) -> str:
    """One lane of the picture on the home page: a dot per act, at its days since publication. The act
    with the most listings and the one with the most days are named."""
    placed = places(points, span)
    height = 18 * (max((r for _, r, _, _ in placed), default=0) + 1)
    largest = max(points, key=lambda p: p[1]["awaited"], default=(0, None))[1]
    dots = notes = ""
    for i, (x, row, d, act) in enumerate(placed):
        text = (f"Act {act['act']}, {programme(act['programme'])}: "
                f"{count(act['awaited'], 'listing')}, {mark} {count(d, 'day')}")  # fmt: skip
        big = " dot--big" if act is largest else ""
        dots += (f'<a class="dot dot--{STATUS[act["status"]][2]}{big}" '
                 f'style="left:{x:.2f}%;bottom:{row * 18}px" '
                 f'href="acts/{slug(act["act"])}.html" title="{text}" aria-label="{text}"></a>')  # fmt: skip
        if act is largest:
            side = f"right:{100 - x:.2f}%" if x > 60 else f"left:{x:.2f}%"
            cls = "dot-note dot-note--left" if x > 60 else "dot-note"
            notes += (f'<span class="{cls}" style="{side};--line:{height - 18 * row + 4}px">'
                      f"{n(act['awaited'])} listings, {count(d, 'day')}</span>")  # fmt: skip
        elif i == len(placed) - 1:
            notes += (f'<span class="dot-last" style="left:{x:.2f}%;bottom:{row * 18 + 20}px">'
                      f"{count(d, 'day')}</span>")  # fmt: skip
    return (f'<div class="lane"><h3><span class="key key--{colour}"></span>{title}</h3>'
            f'<div class="lane-plot">{notes}<div class="lane-dots" style="height:{height}px">{dots}'
            "</div></div></div>")  # fmt: skip


def picture(s: dict, eu: list[dict]) -> str:
    done = [(a["days"], a) for a in eu if a["status"] == "complete"]
    wait = [(a["age"], a) for a in eu if a["status"] in OPEN]
    longest = max([d for d, _ in done + wait], default=30)
    span = 50 * (longest // 50 + 1)
    ticks = "".join(
        f'<span style="left:{100 * t / span:.2f}%">{t}</span>' for t in range(0, span + 1, 50)
    )
    return f"""<figure class="picture">
<figcaption><h2>Days from the legal act to the EU's list</h2>
<p>Each dot is one EU act that added listings since {day(s["first_day"])}. Select a dot to open it.</p></figcaption>
<div class="lanes" style="--day30:{100 * 30 / span:.2f}%">
{strip(f"{len(done)} acts are in the list in full: days it took", done, span, "complete", "in the list after")}
{strip(f"{len(wait)} acts are still waiting: days so far", wait, span, "not", "waiting for")}
<div class="scale" aria-hidden="true">{ticks}</div>
<p class="axis-title" aria-hidden="true">Days since the act was published</p>
</div>
<p class="note">Dashed line: 30 days. The larger dot is the act with the most listings. An orange dot is partly in the list.
Acts that only repeat a UN listing are left out here.</p>
</figure>"""


def figures(s: dict, eu: list[dict]) -> str:
    h = s["headline"]
    days = [a["days"] for a in eu if a["status"] == "complete"]
    waits = [a["age"] for a in eu if a["status"] in OPEN]
    late = sum(missing_of(a) for a in eu if a["status"] in OPEN and not newer(a, s))
    fresh = sum(missing_of(a) for a in eu if newer(a, s))
    items = (
        (f"{h['complete_within_30_days']} of {h['acts']}",
         f"acts were in the list in full within {s['headline_days']} days"),
        (f"{h['not_arrived'] + h['part_arrived']} of {h['acts']}", "are still not in it, or only partly"),
        (count(max(waits), "day") if waits else "None", "is the longest wait so far"
         + (f". The slowest act to arrive took {max(days)}" if days else "")),
        (n(late), f"listings are missing from the newest version, of {day(s['version_day'])}"
         + (f". Another {n(fresh)} were published after it" if fresh else "")),
    )  # fmt: skip
    cells = "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for value, label in items)
    return f"""<dl class="figures figures--home">{cells}</dl>
<p class="note">As of {day(s["as_of"])}. The first two count EU acts at least {s["headline_days"]} days old. Acts that repeat a UN
listing are left out. <a href="method.html">How it is measured</a></p>"""


TASKS = (
    ("articles/while-the-list-is-behind.html", "book", "Cover the gap",
     "What the rules ask, and a routine for the days when the list is behind the law."),
    ("register.html", "list-unordered", "Keep a record for your file",
     "Every open act on one page, with room to note how you covered it. Print it or take the CSV."),
    ("check.html", "checklist", "Check your own list",
     "Compare your file with the EU's list by record ID. It stays on your computer."),
    ("check.html#lookup", "calendar", "Look up a past date",
     "Was a record in the EU's list on the day of a payment? Look it up by its ID."),
)  # fmt: skip


def tasks() -> str:
    cards = "".join(
        f'<li><a href="{href}">{icon(i)}<span><strong>{title}</strong><span>{text}</span></span></a></li>'
        for href, i, title, text in TASKS
    )
    return f'<section aria-labelledby="tasks"><h2 id="tasks">What do you need?</h2><ul class="tasks">{cards}</ul></section>'


def unassessed(acts: list[dict]) -> str:
    """The acts whose annex we couldn't read. They may add listings, so they are never left out silently."""
    unread = sorted((a for a in acts if a["status"] == "cannot tell"), key=lambda a: a["act"])
    if not unread:
        return ""
    links = " and ".join(f'<a href="{EURLEX.format(a["celex"])}">{a["act"]}</a>' for a in unread)
    if len(unread) > 2:
        links = '<a href="acts.html#status=unread">See which</a>'
    return (f'<div class="flash flash-warn"><strong>{count(len(unread), "act")} not assessed.</strong> '
            f"We couldn't read the annex with certainty, so check the official text yourself: {links}.</div>")  # fmt: skip


def not_included(s: dict | None) -> str:
    """The acts and corrections that EUR-Lex lists without a text we can read. They are in no count."""
    waiting = sorted(s["waiting"], key=lambda w: w["celex"]) if s else []
    if not waiting:
        return ""
    links = [
        f'<a href="{EURLEX.format(w["celex"])}">{"" if len(w["celex"]) == 10 else "a correction of "}{w["act"]}</a> '
        f"(published {day(w['published'])})"
        for w in waiting
    ]
    text = ", ".join(links[:-1]) + (" and " if len(links) > 1 else "") + links[-1]
    acts = all(len(w["celex"]) == 10 for w in waiting)
    what = count(len(waiting), "act") if acts else count(len(waiting), "official text")
    return (f'<div class="flash flash-warn"><strong>{what} not included yet.</strong> '
            "We read the web version of the official texts, and EUR-Lex doesn't have all we need of it yet for "
            f"{text}. No number on this site counts what they add, so check the official text yourself.</div>")  # fmt: skip


def waiting_now(acts: list[dict], s: dict | None) -> str:
    """The open acts with the most missing listings, as a short list."""
    waiting = [a for a in acts if a["status"] in OPEN]
    un = sum(a["un"] for a in waiting)
    top = sorted(waiting, key=lambda a: (-missing_of(a), a["act"]))[:5]
    rows = "".join(
        f'<li class="Box-row"><span class="status status--{STATUS[a["status"]][2]}">{icon(STATUS[a["status"]][1])}</span>'
        f'<div><a class="row-title" href="acts/{slug(a["act"])}.html">Act {a["act"]}</a> '
        f"{programme(a['programme'])} {label_180(a)}"
        f"<p>{n(missing_of(a))} of {count(a['awaited'], 'new listing')} not in the list, "
        f"{count(a['age'], 'day')} after publication"
        f"{'. Newer than the newest list version' if newer(a, s) else ''}</p></div>"
        f'<a class="btn btn-sm" href="{EURLEX.format(a["celex"])}" aria-label="Official text of act {a["act"]}">'
        f"Official text</a></li>"
        for a in top
    )
    if not rows:
        rows = '<li class="Box-row">Every act is in the list in full.</li>'
    return f"""<section aria-labelledby="waiting">
<h2 id="waiting">Not in the list now</h2>
<p>The open acts with the most missing listings. Check that you have them from another source.</p>
{unassessed(acts)}{not_included(s)}<div class="Box"><ul class="rows">{rows}</ul>
<div class="Box-footer"><a href="acts.html">See all {len(waiting)} waiting acts</a>{f", including {un} that repeat a UN listing" if un else ""}</div></div>
</section>"""


def article_list(articles: tuple[Article, ...], up: str = "") -> str:
    return '<ul class="article-list">' + "".join(
        f'<li><p class="kicker">{a.kind} · {a.minutes} min read</p>'
        f'<h3><a href="{up}articles/{a.slug}.html">{escape(a.title)}</a></h3>'
        f"<p>{escape(a.lead)}</p></li>"
        for a in articles
    ) + "</ul>"  # fmt: skip


def overview(files: dict) -> str:
    s, acts = files.get("summary"), files.get("acts")
    eu = [a for a in acts or [] if a["awaited"] and not a["un"]]
    title = "New EU sanctions can take months to reach the EU's own list"
    lead = (
        "A new sanction applies once its legal act is in force. Whoever loads only the EU's consolidated "
        "list gets it later. This site measures how much later, for every act since April 2026."
    )
    parts = [
        head(title, lead),
        figures(s, eu) if s and acts else missing("summary" if not s else "acts"),
        waiting_now(acts, s) if acts else missing("acts"),
        tasks(),
        picture(s, eu) if s and acts else "",
        '<section aria-labelledby="reads"><h2 id="reads">Articles</h2>'
        + article_list(ARTICLES[:4])
        + "</section>",
        template("trust.html"),
    ]
    return layout(
        "New EU sanctions can take months to reach the EU's own list", "\n".join(parts),
        as_of=s["as_of"] if s else None, current="index.html", path="",
    )  # fmt: skip


# --- the list of acts ---------------------------------------------------------------------------


KINDS = {"complete": "done", "cannot tell": "unread"}


def act_row(a: dict, s: dict | None) -> str:
    kind = "waiting" if a["status"] in OPEN else KINDS.get(a["status"], "other")
    gone = missing_of(a)
    if kind in ("other", "unread"):
        share, time, order = "–", "–", 0
    else:
        width = 100 * a["arrived"] / a["awaited"]
        share = (f'<span class="meter" aria-hidden="true"><span style="width:{width:.1f}%"></span></span>'
                 f"{n(a['arrived'])} of {n(a['awaited'])}")  # fmt: skip
        order = a["days"] if kind == "done" else a["age"]
        time = count(order, "day") if kind == "done" else f"{count(order, 'day')} so far"
    un = ' <span class="Label Label--secondary">UN</span>' if a["un"] else ""
    fresh = (
        ' <span class="Label Label--secondary">Newer than the list</span>' if newer(a, s) else ""
    )
    words = f"{a['act']} {a['celex']} {programme(a['programme'])} {a['programme'] or ''}".lower()
    return (
        f'<tr data-kind="{kind}" data-programme="{a["programme"] or ""}" data-words="{words}" '
        f'data-published="{a["published"]}" data-days="{order}" data-missing="{gone}">'
        f'<th scope="row"><a href="acts/{slug(a["act"])}.html">{a["act"]}</a>{un}</th>'
        f'<td class="cell-programme">{programme(a["programme"])}</td>'
        f'<td class="cell-status">{status(a)} {label_180(a)}{fresh}</td>'
        f'<td class="cell-share">{share}</td><td class="cell-time">{time}</td>'
        f'<td class="cell-date">{short_day(a["published"])}</td>'
        f'<td class="cell-link"><a href="{EURLEX.format(a["celex"])}" '
        f'aria-label="Official text of act {a["act"]} on EUR-Lex">EUR-Lex</a></td></tr>'
    )


def acts_page(files: dict) -> str:
    s, acts = files.get("summary"), files.get("acts")
    if not acts:
        body = head("Acts", "Every EU sanctions act since April 2026.") + missing("acts")
        return layout("Acts", body, current="acts.html", path="acts.html")
    kinds = {
        "waiting": ("Waiting", sum(a["status"] in OPEN for a in acts)),
        "done": ("In the list", sum(a["status"] == "complete" for a in acts)),
        "unread": ("Not assessed", sum(a["status"] == "cannot tell" for a in acts)),
        "other": ("Nothing to wait for", sum(a["status"] == "nothing new" for a in acts)),
    }
    tabs = "".join(
        f'<button type="button" class="filter-tab" data-kind="{k}" aria-pressed="false">{word} '
        f'<span class="Counter">{c}</span></button>'
        for k, (word, c) in kinds.items()
        if c or k != "unread"
    )
    codes = sorted({a["programme"] for a in acts if a["programme"]}, key=programme)
    options = "".join(f'<option value="{c}">{programme(c)}</option>' for c in codes)
    rows = "\n".join(
        act_row(a, s) for a in sorted(acts, key=lambda a: (a["published"], a["act"]), reverse=True)
    )
    un = sum(a["status"] in OPEN and a["un"] for a in acts)
    version = f" in the version of {day(s['version_day'])}, the newest" if s else ""
    lead = (
        f"{kinds['waiting'][1]} acts have listings that can't be found in the EU's consolidated "
        f"list{version}. {'One of them repeats a UN listing' if un == 1 else f'{un} of them repeat a UN listing'}. "
        "Until they arrive, use the official text."
    )
    body = f"""{head("Which acts are not in the list yet?", lead)}
{unassessed(acts)}{not_included(s)}
<div class="Box acts-box">
<div class="Box-header acts-tools" id="acts-tools" hidden>
<div class="filter-tabs" role="group" aria-label="Status">{tabs}</div>
<div class="acts-filters">
<label class="field-search">{icon("search")}<span class="sr-only">Find an act</span>
<input class="form-control input-sm" type="search" id="act-search" placeholder="Act number, such as 2026/2281"></label>
<label><span class="sr-only">Programme</span><select class="form-select select-sm" id="act-programme">
<option value="">All programmes</option>{options}</select></label>
<label><span class="sr-only">Order</span><select class="form-select select-sm" id="act-sort">
<option value="published">Newest first</option><option value="days">Longest time first</option>
<option value="missing">Most missing first</option></select></label>
</div>
</div>
<div class="acts-scroll"><table class="acts" id="acts-table">
<thead><tr><th scope="col">Act</th><th scope="col">Programme</th><th scope="col">Status</th>
<th scope="col">New listings in the list</th><th scope="col">Time</th><th scope="col">Published</th>
<th scope="col">Official text</th></tr></thead>
<tbody>
{rows}
</tbody></table>
<p class="blankslate" id="acts-empty" hidden>No act matches. Clear the search or choose another status.</p></div>
<div class="Box-footer acts-foot"><span id="acts-count" aria-live="polite">{len(acts)} acts</span>
<span><a href="register.html">{icon("list-unordered")} Open acts to print</a>
<a href="dataset/arrivals.csv">{icon("download")} All acts as CSV</a>
<a href="feed.html">{icon("rss")} Get alerts</a></span></div>
</div>
<p class="note">An act isn't in the list "in full" until every new listing is. "180+ days" marks acts still incomplete after 180
days. "Newer than the list" means published after the newest version, so it couldn't be in it yet. A gap describes the public list. It isn't proof of a mistake,
and we don't know the cause. <a href="method.html#words">What the words mean</a></p>"""
    return layout(
        "Which acts are not in the list yet?", body, as_of=s["as_of"] if s else None,
        current="acts.html", scripts=("acts.js",), path="acts.html",
        description="Every EU sanctions act since April 2026: in the consolidated list or still "
        "waiting, for how long, with a link to the official text.",
    )  # fmt: skip


def register(files: dict) -> str:
    """The open acts on one page to print, with empty columns for what the reader did about each."""
    s, acts = files.get("summary"), files.get("acts")
    if not acts or not s:
        body = head("Open acts to keep on file", "") + missing("acts" if not acts else "summary")
        return layout("Open acts to keep on file", body, current="acts.html", path="register.html")
    due = sorted((a for a in acts if a["status"] in (*OPEN, "cannot tell")),
                 key=lambda a: (a["published"], a["act"]), reverse=True)  # fmt: skip
    rows = [
        (f'<a href="{EURLEX.format(a["celex"])}">{a["act"]}</a>', programme(a["programme"]), a["published"],
         a["in_force"] or "–",
         "Not assessed" if a["status"] == "cannot tell" else f"{n(missing_of(a))} of {n(a['awaited'])}", "", "", "")
        for a in due
    ]  # fmt: skip
    body = f"""{
        head(
            "Open acts to keep on file",
            f"The {len(due)} acts since April 2026 that were not in the EU's list in full, or "
            f"that we couldn't assess, on {day(s['as_of'])}. Fill in the last three columns yourself.",
        )
    }
{not_included(s)}
<p class="no-print"><button type="button" class="btn btn-primary" id="print">Print or save as PDF</button>
<button type="button" class="btn" id="register-csv" data-day="{s["as_of"]}">{
        icon("download")
    } CSV</button></p>
<div class="register">{
        table(
            (
                "Act",
                "Programme",
                "Published",
                "In force",
                "Listings missing",
                "Covered through",
                "Loaded on",
                "Checked by",
            ),
            rows,
            "Open acts",
            (4,),
        )
    }</div>
<p class="note">Compared with the list version of {
        day(s["version_day"])
    }. Source: EU sanctions lag, {PAGES}register.html, data as of
{
        s["as_of"]
    }. This is an independent measurement, not an official record, and it can't show what your own systems hold. It starts with
acts of April 2026.</p>"""
    return layout(
        "Open acts to keep on file", body, as_of=s["as_of"], current="acts.html", scripts=("register.js",),
        path="register.html",
        description="Every EU sanctions act that is not in the consolidated list in full, on one page to print.",
    )  # fmt: skip


# --- a page per act -----------------------------------------------------------------------------


def moment(picture: str, colour: str, title: str, text: str) -> str:
    return (f'<li class="TimelineItem"><span class="TimelineItem-badge badge--{colour}">{icon(picture)}'
            f'</span><div class="TimelineItem-body"><strong>{title}</strong><p>{text}</p></div></li>')  # fmt: skip


def timeline(act: dict, s: dict | None) -> str:
    """What happened to the act's listings, in order of the days."""
    published = date.fromisoformat(act["published"])
    k = act["awaited"]
    events = [(0, 0, moment("law", "none", f"{day(act['published'])}: published in the Official Journal",
                            f"{count(k, 'new listing')} to wait for."))]  # fmt: skip
    before = 0
    for step in act["arrivals"]:
        d = (date.fromisoformat(step["day"]) - published).days
        more = step["arrived"] - before
        before = step["arrived"]
        full = step["arrived"] == k
        rest = "That is all of them." if full else f"{n(k - before)} still missing."
        events.append((d, 1, moment(
            "check-circle" if full else "pulse", "complete" if full else "part",
            f"{day(step['day'])}: {count(more, 'listing')} in the list, day {d}", rest)))  # fmt: skip
    end = act["days"] if act["status"] == "complete" else act["age"]
    for limit in (30, 180):
        if limit <= end and not any(d == limit for d, _, _ in events):
            at = (published + timedelta(days=limit)).isoformat()
            events.append(
                (limit, 2, moment("clock", "none", f"{day(at)}: {limit} days", "Not complete."))
            )
    if act["status"] in OPEN:
        when = day(s["as_of"]) if s else "The last day checked"
        events.append((act["age"], 3, moment(
            "hourglass", "not", f"{when}: still waiting, day {act['age']}",
            f"{n(missing_of(act))} of {n(k)} not in the list.")))  # fmt: skip
    return '<ol class="timeline">' + "".join(e for _, _, e in sorted(events)) + "</ol>"


def verdict(act: dict, s: dict | None) -> str:
    """The first thing on an act's page: what is so, and what to do with it."""
    text = EURLEX.format(act["celex"])
    k, gone = act["awaited"], missing_of(act)
    if act["status"] == "complete":
        return (
            f"<p>{'Its only new listing is' if k == 1 else f'All {n(k)} new listings are'} in the EU's "
            f"list. The last arrived in the version of {day(act['last_arrived'])}, "
            f"<strong>{count(act['days'], 'day')}</strong> after publication.</p>"
        )
    if act["status"] in OPEN:
        as_of = day(s["as_of"]) if s else "the last day checked"
        what = (
            f"{n(act['arrived'])} of {n(k)} new listings had arrived"
            if act["arrived"]
            else "Its only new listing was not in the list"
            if k == 1
            else f"None of its {n(k)} new listings was in the list"
        )
        if newer(act, s):
            return (
                f"<p>The act is newer than the newest version of the EU's list, of {day(s['version_day'])}. So its "
                f"{count(k, 'new listing')} can't be in it yet.</p>"
                f'<p><a href="{text}">Use the annex in the official text</a>, or ask your supplier whether '
                f"act {act['act']} is loaded.</p>"
            )
        return (
            f"<p>{what} on {as_of}, <strong>{count(act['age'], 'day')}</strong> after publication.</p>"
            f"<p>If you load only the EU's list, you don't have {'it' if gone == 1 else f'these {n(gone)}'} through this act. "
            f'<a href="{text}">Use the annex in the official text</a>, or ask your supplier whether '
            f"act {act['act']} is loaded.</p>"
        )
    if act["reading"] == "not in scope":
        return "<p>It only touches annexes that don't feed the EU's list, so there is nothing to wait for.</p>"
    if act["status"] == "nothing new":
        return "<p>It changes or removes entries, or repeats earlier ones. It adds no new listing to wait for.</p>"
    return (
        "<p>We couldn't read its annex with certainty, so we give no number. It may add listings: "
        f'<a href="{text}">check the official text</a>.</p>'
    )


def notes(act: dict) -> str:
    found = []
    if act["already_listed"]:
        k = act["already_listed"]
        found.append(f"{count(k, 'row')} of the annex {'was' if k == 1 else 'were'} already listed through an earlier act, so "
                     f"{'it is' if k == 1 else 'they are'} not counted here.")  # fmt: skip
    if act["in_list_before"]:
        found.append(f"{count(act['in_list_before'], 'listing')} stood in the list before the act, under "
                     "the UN's own listing. The days count until a record cited this act.")  # fmt: skip
    if act["listed_elsewhere"]:
        k = act["listed_elsewhere"]
        found.append(f"{count(k, 'missing listing')} {'is' if k == 1 else 'are'} in the list under "
                     "another programme. We still count this as missing, because this act's own "
                     "programme doesn't have it.")  # fmt: skip
    if act["possibly_listed"]:
        k = act["possibly_listed"]
        found.append(f"{count(k, 'missing listing')} {'shares' if k == 1 else 'share'} a name or one "
                     "number with an earlier party. That isn't enough to call it listed.")  # fmt: skip
    return "<ul>" + "".join(f"<li>{t}</li>" for t in found) + "</ul>" if found else ""


def differences(act: dict) -> str:
    """The records of the act that differ from it, grouped by rule, the IDs folded away."""
    if not act["quality"]:
        return ""
    parts = ""
    for rule, title in RULE_TITLES.items():
        mine = [q for q in act["quality"] if q["rule"] == rule]
        if not mine:
            continue
        stand = sum(q["standing"] for q in mine)
        dated = any(q["list_date"] for q in mine)
        rows = [
            (q["eu_id"], q["row_id"] or "–",
             *((q["list_date"] or "–", q["act_date"] or "–") if dated else ()),
             "Yes" if q["standing"] else "No, replaced", CHECKED[q["checked"]])
            for q in mine
        ]  # fmt: skip
        pairs = {(q["list_date"], q["act_date"]) for q in mine}
        dates = ""
        if dated and len(pairs) == 1:
            (ours, theirs), *_ = pairs
            dates = f" The list says {day(ours)}, the act {day(theirs)}."
        now = (
            "none still is"
            if not stand
            else "all still are"
            if stand == len(mine)
            else f"{n(stand)} still are"
        )
        if len(mine) == 1:
            now = "it still is" if stand else "it no longer is"
        ids = table(("Record ID", "Annex row", *(("In the list", "In the act") if dated else ()),
                     "In the newest list", "Compared with the act"), rows, title)  # fmt: skip
        parts += (f"<h3>{title}</h3><p>{RULE_TEXT[rule]} {count(len(mine), 'record')} arrived like this; "
                  f"{now} in the newest version.{dates}</p>"
                  f"<details><summary>Show the record IDs</summary>{ids}</details>")  # fmt: skip
    return f'<section aria-labelledby="diff"><h2 id="diff">What differs from the act</h2>{parts}</section>'


def details(act: dict) -> str:
    if not act["details"]:
        return ""
    rows = [
        (DETAIL_WORDS[d["detail"]], f"{n(d['published'])} of {n(d['listings'])}",
         f"{n(d['arrived'])} of {n(d['arrived_listings'])}" if d["arrived_listings"] else "–",
         n(d["lost"]) if d["arrived_listings"] else "–",
         "–" if d["differs"] is None or not d["arrived_listings"] else n(d["differs"]))
        for d in act["details"]
        if d["listings"]
    ]  # fmt: skip
    other = sum(d["differs"] or 0 for d in act["details"])
    note = (f"<p>{count(other, 'person has', 'people have')} another birth date in the list than in the act.</p>"
            if other else "")  # fmt: skip
    return (
        '<section aria-labelledby="match"><h2 id="match">What there is to match on</h2>'
        "<p>How many listings give each detail, in the act and in the records that arrived. Listings "
        "without a birth date or number are harder to tell apart from people with the same name.</p>"
        + table(("Detail", "In the act", "In the list", "Lost on the way", "Another value"), rows,
                "Identifying details", (1, 2, 3, 4))
        + note
        + "</section>"
    )  # fmt: skip


def absent(act: dict) -> str:
    """The annex rows that aren't in the list, folded away when there are many."""
    if not act["missing"]:
        return ""
    rows = [row.split(" ")[1:] for row in act["missing"]]
    cells = [(f"Annex {annex}", kind.capitalize(), number) for annex, kind, number in rows]
    listed = table(("Annex", "Section", "Row"), cells, "Missing rows")
    fold = f"<details><summary>Show the {len(cells)} rows</summary>{listed}</details>"
    return ('<section aria-labelledby="gone"><h2 id="gone">Which listings are missing</h2>'
            "<p>Find these rows in the annex of the official text.</p>"
            f"{listed if len(cells) <= 12 else fold}</section>")  # fmt: skip


def act_page(act: dict, s: dict | None) -> str:
    gaps = "".join(
        f"<dt>{REASONS[g['reason']]}</dt><dd>{n(g['rows'])}</dd>" for g in act["gaps"] if g["rows"]
    )
    facts = f"<dt>Programme</dt><dd>{programme(act['programme'])}</dd>"
    facts += f"<dt>Published</dt><dd>{day(act['published'])}</dd>"
    if act["in_force"]:
        facts += f"<dt>In force</dt><dd>{day(act['in_force'])}</dd>"
    facts += f"<dt>EUR-Lex number</dt><dd>{act['celex']}</dd>"
    if act["new_listings"]:
        facts += f"<dt>New listings in the act</dt><dd>{n(act['new_listings'])}</dd>"
        if act["already_listed"]:
            facts += f"<dt>Of those, already listed</dt><dd>{n(act['already_listed'])}</dd>"
        facts += f"<dt>In the list</dt><dd>{n(act['arrived'])} of {n(act['awaited'])}</dd>"
    if act["un"]:
        facts += "<dt>Origin</dt><dd>Repeats a UN listing</dd>"
    reasons = (
        f"<h2>{'Late or missing' if missing_of(act) else 'Late'}</h2><dl>{gaps}</dl>"
        if gaps
        else ""
    )
    path = f"acts/{slug(act['act'])}.html"
    cite = (
        f"EU sanctions lag, act {act['act']}, data as of {s['as_of'] if s else ''}, {PAGES}{path}"
    )
    body = f"""<nav class="crumbs" aria-label="Breadcrumb"><a href="../acts.html">Acts</a> <span aria-hidden="true">/</span>
{act["act"]}</nav>
<div class="act-head"><h1>Act {act["act"]}</h1>
<p>{status(act)} {label_180(act)}</p></div>
<div class="with-side">
<div>
<div class="verdict verdict--{STATUS[act["status"]][2]}">{verdict(act, s)}</div>
{notes(act)}
{f'<section aria-labelledby="steps"><h2 id="steps">Timeline</h2>{timeline(act, s)}</section>' if act["awaited"] else ""}
{absent(act)}
{differences(act)}
{details(act) if act["awaited"] else ""}
</div>
<aside class="side" aria-label="Facts">
<a class="btn btn-primary btn-block" href="{EURLEX.format(act["celex"])}">{icon("link-external")} Official text</a>
<dl>{facts}</dl>
{reasons}
<h2>Cite this page</h2>
<p class="cite" id="cite">{cite}</p>
<button type="button" class="btn btn-sm" data-copy="#cite">{icon("copy")} Copy</button>
</aside>
</div>"""
    return layout(
        f"Act {act['act']}", body, 1, s["as_of"] if s else None, current="acts.html", path=path,
        description=f"When the new listings of EU act {act['act']} reached the EU's consolidated list.",
    )  # fmt: skip


# --- the other pages ----------------------------------------------------------------------------


def rules_table(s: dict) -> str:
    """The five rules, their hits, how many stand, and what the check against the acts gave."""

    def checked(q: dict) -> str:
        text = f"{q['real']} of {q['drawn']} differ from the act"
        return text + (f"; {q['repeats']} repeat what the act itself holds" if q["repeats"] else "")

    rows = [
        (RULE_TITLES[q["rule"]], RULE_TEXT[q["rule"]], n(q["hits"]), n(q["standing"]), checked(q))
        for q in s["quality"]
    ]
    return table(("Difference", "What it means", "Records", "Still in the newest list", "A sample, compared with the act"),
                 rows, "What arrives different", (2, 3))  # fmt: skip


def match_table(acts: list[dict]) -> str:
    """The newest acts with new listings: how many give a birth date or a number to match on."""
    newest = sorted((a for a in acts if a["awaited"] and a["details"]),
                    key=lambda a: (a["published"], a["act"]), reverse=True)[:12]  # fmt: skip
    rows = []
    for a in newest:
        d = {x["detail"]: x for x in a["details"]}
        born, number = d.get("birth date"), d.get("tax or registration number")
        rows.append((
            f'<a href="acts/{slug(a["act"])}.html">{a["act"]}</a>', programme(a["programme"]),
            short_day(a["published"]), n(a["awaited"]),
            f"{n(born['published'])} of {n(born['listings'])}" if born and born["listings"] else "No people",
            f"{n(number['published'])} of {n(number['listings'])}" if number else "–",
        ))  # fmt: skip
    return table(("Act", "Programme", "Published", "New listings", "People with a full birth date",
                  "With a tax or registration number"), rows, "What new listings give to match on", (3, 4, 5))  # fmt: skip


def dashboard(files: dict) -> str:
    """The charts: a page that draws everything from site/data/*.json."""
    s = files.get("summary")
    return layout(
        "Charts: how late new EU sanctions reach the list",
        template("dashboard.html", rules=rules_table(s) if s else missing("summary"),
                 match=match_table(files["acts"]) if files.get("acts") else missing("acts")),
        as_of=s["as_of"] if s else None, current="dashboard.html", styles=("dashboard.css",),
        scripts=("vendor/echarts-6.1.0.min.js", "dashboard.js"), path="dashboard.html",
        description="How long new EU sanctions listings take to reach the consolidated list, by act, "
        "programme and list version. Counts only, no names.",
    )  # fmt: skip


def feed_page(files: dict) -> str:
    """The feed inside the site: it reads feed.xml in the browser, so it is never older than the
    file that feed readers get, which the daily job rewrites without rebuilding the pages."""
    s = files.get("summary")
    return layout(
        "Get alerts", template("feed.html", copy=icon("copy")), as_of=s["as_of"] if s else None,
        scripts=("feed.js",), path="feed.html",
        description="Get an alert when an EU sanctions act adds listings, and when an act is still "
        "not in the list after 180 days.",
    )  # fmt: skip


def check_page(files: dict) -> str:
    s = files.get("summary")
    return layout(
        "Check your list", template("check.html", upload=icon("upload")),
        as_of=s["as_of"] if s else None, current="check.html", scripts=("check.js",),
        path="check.html",
        description="Compare your own sanctions list with the EU's by record ID, or look up whether a "
        "record was in the list on a date. Your file stays on your computer.",
    )  # fmt: skip


def method(files: dict) -> str:
    s = files.get("summary")
    return layout(
        "Method", template("method.html", as_of=day(s["as_of"]) if s else "the last day checked",
                           versions=str(s["versions"]) if s else "The"),
        as_of=s["as_of"] if s else None, current="method.html", path="method.html",
        description="How the delay is measured, how sure we are, and what the numbers don't show.",
    )  # fmt: skip


def corrections(files: dict) -> str:
    s = files.get("summary")
    repo = os.environ.get("REPO_URL", REPO).rstrip("/")
    return layout(
        "Report a mistake", template("corrections.html", issues=f"{escape(repo)}/issues/new/choose"),
        as_of=s["as_of"] if s else None, path="corrections.html",
    )  # fmt: skip


# --- the articles -------------------------------------------------------------------------------


def article_page(article: Article) -> str:
    """An article. Its numbers are fixed at the day it names, so it doesn't carry the data's date."""
    others = tuple(a for a in ARTICLES if a is not article)[:2]
    body = f"""<article class="article">
<nav class="crumbs" aria-label="Breadcrumb"><a href="index.html">Articles</a> <span aria-hidden="true">/</span>
{article.kind}</nav>
<h1>{escape(article.title)}</h1>
<p class="lead">{escape(article.lead)}</p>
<p class="byline">{day(article.day)} · {article.minutes} min read · Numbers as of {day(article.day)}. The
<a href="../acts.html">list of acts</a> has the newest.</p>
{template(f"articles/{article.slug}.html")}
</article>
<aside class="article-more" aria-labelledby="more"><h2 id="more">Read next</h2>{article_list(others, "../")}</aside>"""
    return layout(article.title, body, 1, current="articles/index.html", description=article.lead,
                  path=f"articles/{article.slug}.html")  # fmt: skip


def articles_page() -> str:
    body = head(
        "Articles", "What the measurements mean in practice, for people who work with the list."
    )
    return layout("Articles", body + article_list(ARTICLES, "../"), 1, current="articles/index.html",
                  path="articles/")  # fmt: skip


def moved(to: str) -> str:
    """A page for an old address."""
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>Moved</title>'
            f'<link rel="canonical" href="{PAGES}{to}"><meta http-equiv="refresh" content="0; url={to}">'
            f'</head><body><p>This page moved to <a href="{to}">{to}</a>.</p></body></html>\n')  # fmt: skip


def pages(files: dict) -> dict[str, str]:
    """Every generated file of the site, by its path under site/."""
    result = {
        "index.html": overview(files),
        "acts.html": acts_page(files),
        "register.html": register(files),
        "check.html": check_page(files),
        "dashboard.html": dashboard(files),
        "method.html": method(files),
        "corrections.html": corrections(files),
        "feed.html": feed_page(files),
        "articles/index.html": articles_page(),
        "october.html": moved("articles/1569-listings-65-days.html"),
    }
    for article in ARTICLES:
        result[f"articles/{article.slug}.html"] = article_page(article)
    for act in files.get("acts", []):
        result[f"acts/{slug(act['act'])}.html"] = act_page(act, files.get("summary"))
    return result
