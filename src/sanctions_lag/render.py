"""HTML for the page (Phase 7), from the JSON files of `page` alone.

`pages(files)` gives every file of the site as text: the overview, a page per act, the method
and the style sheet. A JSON file that is missing or fails its schema is left out of `files`, and
each part that needs it then says so instead of showing a number. No scripts, no outside fonts.
"""

import os
from datetime import date
from html import escape

from sanctions_lag.quality import RULES

PROGRAMMES = {  # plain words for the list's programme codes, by base regulation
    "AFG": "Afghanistan", "BLR": "Belarus", "CHEM": "chemical weapons", "COD": "DR Congo",
    "CYB": "cyber-attacks", "GIN": "Guinea", "HAM": "terrorism (Regulation 2024/386)",
    "HR": "human rights, worldwide", "IRN": "Iran", "IRQ": "Iraq", "LBY": "Libya", "MDA": "Moldova",
    "MLI": "Mali", "MMR": "Myanmar", "NIC": "Nicaragua", "PRK": "North Korea",
    "RUS": "Russia, human rights", "RUSDA": "Russia, destabilising activities", "SDN": "Sudan",
    "SDNZ": "Sudan, destabilising activities", "SSD": "South Sudan", "SYR": "Syria",
    "TAQA": "UN terrorism list (Regulation 881/2002)", "TERR": "terrorism (Regulation 2580/2001)",
    "UKR": "Ukraine",
}  # fmt: skip
COLOURS = {"complete": "c-complete", "part arrived": "c-part", "not arrived": "c-not"}
CHECKED = {"real": "differs from the act", "act repeats": "the act itself holds the same twice",
           "not real": "not in the act", "no": "not drawn for the check"}  # fmt: skip
CREDIT = (
    "Sources: the European Commission's consolidated list of persons, groups and entities subject "
    "to EU financial sanctions (reused under CC BY 4.0, decision 2011/833/EU), EUR-Lex (the acts "
    "of the Official Journal), and OpenSanctions, which archived the Commission's file before "
    "12 December 2026. All numbers are ours."
)
REPO = "https://github.com/prathviraj080/eu-sanctions-lag"
EURLEX = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{}"
NOT_A_TOOL = (
    "This is a measurement, not a screening tool. It shows counts, record IDs and links to the "
    "official text, never names. Don't use it to check a person or a company."
)


def n(value: int) -> str:
    return f"{value:,}"


def day(value: str) -> str:
    d = date.fromisoformat(value)
    return f"{d.day} {d:%B} {d.year}"


def short_day(value: str) -> str:
    d = date.fromisoformat(value)
    return f"{d.day} {d:%b}"


def slug(act: str) -> str:
    return act.replace("/", "-")


def programme(code: str | None) -> str:
    return escape(PROGRAMMES.get(code, code)) if code else "no programme"


def missing(name: str) -> str:
    return (f'<p class="missing" role="status">This part is not available: <code>data/{name}.json'
            "</code> is missing or doesn't pass its check. No number is shown rather than a "
            "wrong one.</p>")  # fmt: skip


def layout(title: str, body: str, depth: int = 0, as_of: str | None = None) -> str:
    up = "../" * depth
    when = f" Data as of {day(as_of)}." if as_of else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{escape(title)}</title>
<link rel="stylesheet" href="{up}style.css">
<link rel="alternate" type="application/atom+xml" title="New and stalled acts" href="{up}feed.xml">
</head>
<body>
<a class="skip" href="#main">Skip to the content</a>
<header><nav aria-label="Site"><a href="{up}index.html">Overview</a> <a href="{up}method.html">\
Method</a> <a href="{up}method.html#check">Data</a> <a href="{up}dataset/index.html">Dataset</a> \
<a href="{up}feed.xml">Feed</a> <a href="{up}corrections.html">Corrections</a></nav></header>
<main id="main">
{body}
</main>
<footer><p>{NOT_A_TOOL}{when}</p><p>{CREDIT}</p></footer>
</body>
</html>
"""


def bar(counts: dict[str, int]) -> str:
    """The headline as one bar of acts, with every number written next to it."""
    parts = [("complete", "arrived in full"), ("part_arrived", "in part"),
             ("not_arrived", "not at all")]  # fmt: skip
    total = counts["acts"] or 1
    spans = "".join(
        f'<span class="{COLOURS[k.replace("_", " ")]}" '
        f'style="width:{100 * counts[k] / total:.2f}%" title="{counts[k]} {label}"></span>'
        for k, label in parts
        if counts[k]
    )
    keys = "".join(
        f'<li><span class="swatch {COLOURS[k.replace("_", " ")]}"></span>{counts[k]} {label}</li>'
        for k, label in parts
    )
    return f'<div class="bar" aria-hidden="true">{spans}</div><ul class="key">{keys}</ul>'


def spark(act: dict, scale: int) -> str:
    """Share of awaited listings in the list, by days since the act, on one scale for all."""
    if not act["awaited"]:
        return ""
    width, height = 160, 28
    x = lambda d: 1 + (width - 2) * min(d, scale) / scale  # noqa: E731
    y = lambda k: height - 2 - (height - 4) * k / act["awaited"]  # noqa: E731
    published = date.fromisoformat(act["published"])
    points, level = [(x(0), y(0))], 0
    for step in act["arrivals"]:
        d = (date.fromisoformat(step["day"]) - published).days
        points += [(x(d), y(level)), (x(d), y(step["arrived"]))]
        level = step["arrived"]
    points.append((x(act["age"]), y(level)))
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in points)
    label = f"{level} of {act['awaited']} in the list after {act['age']} days"
    return (
        f'<svg class="spark" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="{label}"><title>{label}</title>'
        f'<line class="axis" x1="1" x2="{width - 1}" y1="{height - 2}" y2="{height - 2}"/>'
        f'<line class="ref" x1="{x(30):.1f}" x2="{x(30):.1f}" y1="2" y2="{height - 2}"/>'
        f'<polyline class="{COLOURS.get(act["status"], "c-not")}-line" points="{line}"/></svg>'
    )


def chart(act: dict, summary: dict | None) -> str:
    """A larger step chart for one act, with the 30 and 180 days marked, and a table view."""
    if not act["awaited"]:
        return ""
    width, height, left, bottom = 640, 220, 44, 30
    span = max(act["age"], 200)
    x = lambda d: left + (width - left - 10) * d / span  # noqa: E731
    y = lambda k: 10 + (height - bottom - 14) * (1 - k / act["awaited"])  # 4px above the axis  # noqa: E731
    published = date.fromisoformat(act["published"])
    points, dots, level = [(x(0), y(0))], [], 0
    for step in act["arrivals"]:
        d = (date.fromisoformat(step["day"]) - published).days
        points += [(x(d), y(level)), (x(d), y(step["arrived"]))]
        dots.append((x(d), y(step["arrived"]), d, step))
        level = step["arrived"]
    points.append((x(act["age"]), y(level)))
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in points)
    ticks = "".join(
        f'<line class="grid" x1="{x(t):.1f}" x2="{x(t):.1f}" y1="10" y2="{height - bottom}"/>'
        f'<text x="{x(t):.1f}" y="{height - 10}" text-anchor="middle">{t}</text>'
        for t in range(0, span + 1, 30)
    )
    marks = "".join(
        f'<line class="ref" x1="{x(d):.1f}" x2="{x(d):.1f}" y1="10" y2="{height - bottom}"/>'
        f'<text class="note" x="{x(d) + 4:.1f}" y="22">{label}</text>'
        for d, label in ((30, "30 days"), (180, "180 days"))
        if d <= span
    )
    colour = COLOURS.get(act["status"], "c-not")
    circles = "".join(
        f'<circle class="{colour}" cx="{a:.1f}" cy="{b:.1f}" r="4"><title>{n(s["arrived"])} of '
        f"{n(act['awaited'])} on {day(s['day'])}, day {d}</title></circle>"
        for a, b, d, s in dots
    )
    label = (f"{n(level)} of {n(act['awaited'])} awaited listings in the list "
             f"{act['age']} days after publication")  # fmt: skip
    svg = (
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{label}">'
        f'{ticks}{marks}<line class="axis" x1="{left}" x2="{width - 10}" '
        f'y1="{height - bottom}" y2="{height - bottom}"/>'
        f'<text x="{left - 6}" y="{y(act["awaited"]) + 4:.1f}" text-anchor="end">'
        f'{n(act["awaited"])}</text><text x="{left - 6}" y="{y(0) + 4:.1f}" '
        f'text-anchor="end">0</text>'
        f'<polyline class="{colour}-line" points="{line}"/>{circles}</svg>'
    )
    rows = "".join(
        f"<tr><td>{day(s['day'])}</td><td>{d}</td><td>{n(s['arrived'])}</td></tr>"
        for _, _, d, s in dots
    )
    view = (f"<details><summary>The chart as a table</summary>{table_wrap(
        '<table><thead><tr><th scope="col">List version of</th><th scope="col">Days after '
        'the act</th><th scope="col">In the list, in all</th></tr></thead><tbody>'
        + (rows or '<tr><td colspan="3">None arrived</td></tr>') + '</tbody></table>',
        'Arrivals of this act')}</details>")  # fmt: skip
    return (
        f"<figure><figcaption>Awaited listings in the list, by days since the act was "
        f"published. Each step is a list version.</figcaption>{svg}</figure>{view}"
    )


def table_wrap(table: str, label: str) -> str:
    return (
        f'<div class="scroll" role="region" aria-label="{escape(label)}" tabindex="0">{table}</div>'
    )


def when(act: dict) -> str:
    if act["status"] == "complete":
        return f"{act['days']} day{'s' * (act['days'] != 1)}"
    if act["at_least"] is not None:
        return f"at least {act['at_least']} days"
    return ""


def status_word(act: dict) -> str:
    word = act["status"] + (", stalled" if act["stalled"] else "")
    cls = COLOURS.get(act["status"])
    swatch = f'<span class="swatch {cls}"></span>' if cls else ""
    return f"{swatch}{escape(word)}"


# --- the overview --------------------------------------------------------------------------------


def answer(s: dict) -> str:
    h, u = s["headline"], s["headline_un"]
    return f"""<section aria-labelledby="answer">
<h1 id="answer">When the EU sanctions someone, how long until the name is in the list banks load?</h1>
<p class="lead">Of the <strong>{h["acts"]} EU legal acts</strong> that added names and were at least
{s["headline_days"]} days old on {day(s["as_of"])}, <strong>{h["complete"]} had arrived in full</strong>
in the EU's consolidated list, <strong>{h["part_arrived"]} in part</strong> and <strong>{h["not_arrived"]}
not at all</strong>. Only {h["complete_within_30_days"]} arrived in full within {s["headline_days"]}
days.</p>
{bar(h)}
<p>An act that hasn't arrived may still be on its way: see the October example below. {h["younger"]}
younger acts are left out until they are {s["headline_days"]} days old, {h["nothing_new"]} acts added no
new names, and {h["cannot_tell"]} could not be read with certainty ("cannot tell"). Acts that repeat a UN listing
are counted apart: {u["acts"]}, of which {u["complete"]} arrived in full and {u["not_arrived"]} not at all.
These count acts, not names: all acts together awaited {n(s["listings"]["awaited"])} listings, of
which {n(s["listings"]["arrived"])} had arrived. Measured on {s["versions"]} saved versions of the list, from {day(s["first_day"])} to the version of
{day(s["version_day"])}.</p>
<p class="notice">{NOT_A_TOOL}</p>
</section>"""


def latest(s: dict, acts: dict) -> str:
    act = acts.get(s["latest"])
    if not act:
        return ""
    if act["status"] == "complete":
        state = f"all {n(act['awaited'])} awaited listings had arrived, after {act['days']} days"
    elif act["status"] == "part arrived":
        state = f"{n(act['arrived'])} of {n(act['awaited'])} awaited listings had arrived"
    else:
        k = act["awaited"]
        state = (
            "its only awaited listing had not arrived"
            if k == 1
            else (f"none of its {n(k)} awaited listings had arrived")
        )
    young = (f" At {act['age']} days it is too young for the answer above, which waits "
             f"{s['headline_days']} days." if act["age"] < s["headline_days"] else "")  # fmt: skip
    return f"""<section aria-labelledby="latest">
<h2 id="latest">The latest act</h2>
<p><a href="acts/{slug(act["act"])}.html">Act {act["act"]}</a> ({programme(act["programme"])}) was
published on {day(act["published"])}. On {day(s["as_of"])} {state}.{young}</p>
</section>"""


def october(s: dict, acts: dict) -> str:
    mine = [acts[a] for a in s["october"] if a in acts]
    if not mine:
        return ""
    age = mine[0]["age"]
    done = sorted(a["days"] for a in acts.values() if a["status"] == "complete" and not a["un"])
    slower = [d for d in done if d > age]
    rows = "".join(
        f'<tr><th scope="row"><a href="acts/{slug(a["act"])}.html">{a["act"]}</a></th>'
        f'<td class="num">{n(a["awaited"])}</td><td class="num">{n(a["arrived"])}</td>'
        f'<td>{status_word(a)}</td><td>{when(a)}</td><td class="num">{n(a["new_listings"])}</td>'
        f'<td class="num">{n(a["already_listed"])}</td><td>{programme(a["programme"])}</td></tr>'
        for a in mine
    )
    waiting = [a for a in mine if a["status"] != "complete"]
    wrong = [
        (a["act"], sum(q["rule"] == "act date" for q in a["quality"])) for a in mine
    ]  # fmt: skip
    wrong = [(a, k) for a, k in wrong if k]
    open_text = ""
    if waiting:
        total = sum(a["awaited"] - a["arrived"] for a in waiting)
        open_text = (
            f"<p>For {' and '.join(a['act'] for a in waiting)}, {n(total)} awaited listings were not "
            f"in the list after {age} days. That doesn't show they are lost: of the {len(done)} EU "
            f"acts of any age that did arrive in full, {len(slower)} took longer than {age} days"
            + (f" ({slower[0]} to {slower[-1]})" if slower else "")
            + ". The cause is unknown, and we don't call it an error of the EU.</p>"
        )
    wrong_text = "".join(
        f"<p>What arrived can still arrive wrong: {k} records of {a} give the act another "
        'publication or entry-into-force date than the Official Journal (rule "act date", '
        "checked against the act).</p>"
        for a, k in wrong
    )
    return f"""<section aria-labelledby="october">
<h2 id="october">A worked example: {day(mine[0]["published"])}</h2>
<p>On this day the EU published {len(mine)} acts that added names. A row of an annex is one listing;
"already listed" rows were in the list through an earlier act, so we don't wait for them.</p>
{
        table_wrap(
            f'''<table class="day"><thead><tr><th scope="col">Act</th><th scope="col">Awaited</th>
<th scope="col">Arrived</th><th scope="col">Status</th><th scope="col">Time</th>
<th scope="col">New listings</th><th scope="col">Already listed</th><th scope="col">Programme</th>
</tr></thead>
<tbody>{rows}</tbody></table>''',
            "The acts of this day",
        )
    }
{open_text}{wrong_text}
</section>"""


def hits_cell(act: dict) -> str:
    """Hits of the act, and how many of them still stand, when not all do."""
    total = len(act["quality"])
    stand = sum(q["standing"] for q in act["quality"])
    return "" if not total else f"{total} ({stand} stand)" if stand < total else str(total)


def act_table(s: dict | None, acts: dict) -> str:
    waited = [a for a in acts.values() if a["awaited"]]
    scale = max((a["age"] for a in waited), default=1)
    rows = "".join(
        f'<tr><th scope="row"><a href="acts/{slug(a["act"])}.html">{a["act"]}</a>'
        f"{' (UN)' if a['un'] else ''}</th><td>{status_word(a)}</td>"
        f'<td class="num">{n(a["arrived"])} of {n(a["awaited"])}</td><td>{when(a)}</td>'
        f'<td>{spark(a, scale)}</td><td class="num">{hits_cell(a)}</td>'
        f"<td>{programme(a['programme'])}</td><td>{short_day(a['published'])}</td></tr>"
        for a in sorted(waited, key=lambda a: (a["published"], a["act"]))
    )
    other = [a for a in acts.values() if not a["awaited"]]
    quiet = "".join(
        f'<tr><th scope="row"><a href="acts/{slug(a["act"])}.html">{a["act"]}</a></th>'
        f"<td>{programme(a['programme'])}</td><td>{short_day(a['published'])}</td>"
        f'<td>{escape(a["reading"])}</td><td class="num">{hits_cell(a)}</td></tr>'
        for a in sorted(other, key=lambda a: (a["published"], a["act"]))
    )
    nothing, scope = (
        sum(a["reading"] == r for a in other) for r in ("nothing new", "not in scope")
    )
    rest = len(other) - nothing - scope
    quiet_note = (
        f' Of these {len(other)}, {nothing} are the acts that "added no new names" in the answer '
        f"above, {scope} are not in scope"
        + (f" and {rest} are UN repeats with nothing awaited" if rest else "")
        + "."
    )
    return f"""<section aria-labelledby="acts">
<h2 id="acts">Every act, one row each</h2>
<p>{len(waited)} acts added names we wait for. The line shows the share of their awaited listings
in the list, from the day of the act to {day(s["as_of"]) if s else "the last day checked"}, on one
scale of {scale} days for all; the thin mark is day 30. "Hits" are records that a quality rule
finds (see below); "stand" counts those still in the newest list.</p>
{
        table_wrap(
            f'''<table class="acts"><thead><tr><th scope="col">Act</th>
<th scope="col">Status</th><th scope="col">Arrived</th><th scope="col">Time</th>
<th scope="col">Over time</th><th scope="col">Hits</th><th scope="col">Programme</th>
<th scope="col">Published</th></tr></thead><tbody>{rows}</tbody></table>''',
            "Acts that added names",
        )
    }
<details><summary>{len(other)} acts with nothing to wait for</summary>
<p>"Nothing new" acts change or delete entries, or add only names that were listed already. "Not in
scope" acts touch only annexes that don't feed the list.{quiet_note}</p>
{
        table_wrap(
            f'''<table><thead><tr><th scope="col">Act</th><th scope="col">Programme</th>
<th scope="col">Published</th><th scope="col">Reading</th><th scope="col">Hits</th></tr></thead>
<tbody>{quiet}</tbody></table>''',
            "Acts with nothing to wait for",
        )
    }
</details>
</section>"""


def gaps_part(s: dict) -> str:
    rows = "".join(
        f'<tr><th scope="row">{escape(g["reason"])}</th><td class="num">{n(g["rows"])}</td></tr>'
        for g in s["gaps"]
    )
    total = sum(g["rows"] for g in s["gaps"])
    return f"""<section aria-labelledby="gaps">
<h2 id="gaps">Why listings are missing or late</h2>
<p>Of {n(s["listings"]["new_listings"])} new listings since {day(s["first_day"])},
{n(s["listings"]["already_listed"])} were in the list already and {n(s["listings"]["arrived"])} of
the {n(s["listings"]["awaited"])} awaited ones have arrived. {n(total)} awaited rows weren't in the
list {
        s["headline_days"]
    } days after their act (some arrived later), or are younger and not there yet. Each gets one
reason. "Unexplained" only means that the list gives no reason: it says nothing of the cause.
{s["listed_elsewhere"]} of them are in the list under another programme.</p>
{
        table_wrap(
            f'''<table><thead><tr><th scope="col">Reason</th><th scope="col">Rows</th></tr>
</thead><tbody>{rows}</tbody></table>''',
            "Gaps by reason",
        )
    }
</section>"""


def versions_part(versions: list[dict]) -> str:
    rules = [q["rule"] for q in versions[0]["quality"]] if versions else []
    head = "".join(f'<th scope="col">{escape(r)}</th>' for r in rules)

    def cell(v):
        return "" if v is None else n(v)

    rows = "".join(
        f'<tr><th scope="row">{short_day(v["day"])} {v["day"][:4]}</th><td class="num">{n(v["records"])}</td>'
        + "".join(f'<td class="num">{cell(v[k])}</td>'
                  for k in ("added", "removed", "reissued", "changed", "arrived"))
        + "".join(f'<td class="num">{n(q["standing"])}</td>' for q in v["quality"])
        + "</tr>"
        for v in reversed(versions)
    )  # fmt: skip
    return f"""<section aria-labelledby="versions">
<h2 id="versions">The list, version by version</h2>
<p>Each saved version of the consolidated list, newest first, from the day it was in use. Changes
count records against the version before: added, removed, reissued under a new record ID, and changed
in content. "Arrived" counts awaited listings first seen in it. The last columns count, for each
quality rule, the hits that stand in that version. A record that arrived wrong and was replaced
later no longer counts in the versions after.</p>
{
        table_wrap(
            f'''<table class="versions"><thead><tr><th scope="col">In use from</th>
<th scope="col">Records</th><th scope="col">Added</th><th scope="col">Removed</th>
<th scope="col">Reissued</th><th scope="col">Changed</th><th scope="col">Arrived</th>{head}
</tr></thead><tbody>{rows}</tbody></table>''',
            "List versions",
        )
    }
</section>"""


def last_stood(versions: list[dict], rule: str) -> tuple[str, int, str | None]:
    """The first day of the last version in which a hit of the rule stood, how many stood in it,
    and the first day of the version after (None if there is none)."""
    series = [(v["day"], next(q["standing"] for q in v["quality"] if q["rule"] == rule))
              for v in versions]  # fmt: skip
    last = max((i for i, (_, k) in enumerate(series) if k), default=None)
    if last is None:
        return "", 0, None
    after = series[last + 1][0] if last + 1 < len(series) else None
    return series[last][0], series[last][1], after


def checked_text(q: dict) -> str:
    """Of the drawn hits: how many differ from the act, and how many the act itself holds."""
    text = f"{q['real']} of {q['drawn']} drawn differ from the act"
    if q["repeats"]:
        text += f"; {q['repeats']} repeat what the act itself holds"
    return text


def gone_text(s: dict, versions: list[dict]) -> str:
    """For each rule with hits that no longer stand: what happened to them (B8)."""
    items = ""
    for q in s["quality"]:
        if q["standing"] >= q["hits"]:
            continue
        k = q["hits"] - q["standing"]
        one = k == 1
        text = (
            f'Rule "{escape(q["rule"])}": {n(q["hits"])} hits arrived, {n(q["standing"])} stand in '
            f"the version of {day(s['version_day'])}. "
            f"{n(k)} {'does' if one else 'do'} not stand: "
            + ("it arrived as the wrong kind and was" if one and q["rule"] == "kind" else
               "they arrived as the wrong kind and were" if q["rule"] == "kind" else
               "it was" if one else "they were")
            + (" replaced under a new record ID" if one else " replaced under new record IDs")
            + (", by a record of the right kind" if one and q["rule"] == "kind" else
               ", by records of the right kind" if q["rule"] == "kind" else "")
            + f", so {'its old record ID is' if one else 'their old record IDs are'} not in that version."
        )  # fmt: skip
        first, k, after = last_stood(versions, q["rule"]) if versions else ("", 0, None)
        if after:
            left = next(
                w["standing"]
                for v in versions
                if v["day"] == after
                for w in v["quality"]
                if w["rule"] == q["rule"]
            )
            text += (
                f" The last version in which one stood is the one in use from {day(first)}"
                f" ({n(k)} stood); in the version in use from {day(after)}, {n(left)} stand."
            )
        items += f"<li>{text}</li>"
    return f"<ul>{items}</ul>" if items else ""


def rules_part(s: dict, versions: list[dict]) -> str:
    rows = "".join(
        f'<tr><th scope="row">{escape(q["rule"])}</th><td>{escape(RULES[q["rule"]])}</td>'
        f'<td class="num">{n(q["hits"])}</td><td class="num">{n(q["standing"])}</td>'
        f'<td class="num">{q["acts"]}</td><td>{checked_text(q)}</td></tr>'
        for q in s["quality"]
    )
    return f"""<section aria-labelledby="rules">
<h2 id="rules">What arrives wrong</h2>
<p>Five rules look for records that arrived wrong or sit wrong in the saved versions of the list.
"Hits" counts every record a rule found in any version; "Stand now" counts those still in the
newest version, from {day(s["version_day"])}. Drawn hits were checked one by one against the
official act. A hit is a difference between the list and the act, not proof of its cause, except
where a table below says what the act itself holds.</p>
{gone_text(s, versions)}
{
        table_wrap(
            f'''<table><thead><tr><th scope="col">Rule</th><th scope="col">A hit is</th>
<th scope="col">Hits</th><th scope="col">Stand now</th><th scope="col">Acts</th>
<th scope="col">Checked against the act</th></tr></thead>
<tbody>{rows}</tbody></table>''',
            "Quality rules",
        )
    }
</section>"""


def overview(files: dict) -> str:
    s, acts = files.get("summary"), {a["act"]: a for a in files.get("acts", [])}
    parts = []
    if s:
        parts += [answer(s), latest(s, acts) if acts else missing("acts"),
                  october(s, acts) if acts else ""]  # fmt: skip
    else:
        parts += ['<h1 id="answer">When the EU sanctions someone, how long until the name is in '
                  "the list banks load?</h1>", missing("summary"), f'<p class="notice">{NOT_A_TOOL}</p>']  # fmt: skip
    parts.append(act_table(s, acts) if acts else missing("acts"))
    parts.append(gaps_part(s) if s else "")
    parts.append(versions_part(files["versions"]) if "versions" in files else missing("versions"))
    parts.append(rules_part(s, files.get("versions", [])) if s else "")
    title = "How late do EU sanctions reach the consolidated list?"
    return layout(title, "\n".join(p for p in parts if p), as_of=s["as_of"] if s else None)


# --- a page per act ------------------------------------------------------------------------------


DETAILS_TEXT = (
    "<p>Listings that give a full birth date (people only), an alias, or a tax or registration "
    'number: in the act, and in the record of those that arrived. "Another value" counts arrived '
    "birth dates that differ from the act.</p>"
)
HITS_TEXT = (
    '<p>"No, replaced": the record arrived like this but is no longer in the newest version '
    "of the list with the same problem. It was replaced under a new record ID, so its ID can't be "
    "found in the newest file.</p>"
)
DETAIL_HEADS = ("Detail", "In the act", "Arrived, in the list", "Lost", "Gained", "Another value")


def section(title: str, text: str, heads: tuple[str, ...], rows: str) -> str:
    """A heading, a line of text and a table, or nothing when there are no rows."""
    if not rows:
        return ""
    head = "".join(f'<th scope="col">{h}</th>' for h in heads)
    table = f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>"
    return f"<h2>{title}</h2>{text}{table_wrap(table, title)}"


def act_page(act: dict, s: dict | None) -> str:
    as_of = day(s["as_of"]) if s else "the last day checked"
    if act["status"] == "complete":
        state = (
            f"All {n(act['awaited'])} awaited listings arrived; the last was first seen in the "
            f"list version of {day(act['last_arrived'])}, {act['days']} days after the act."
        )
    elif act["status"] == "part arrived":
        state = (
            f"{n(act['arrived'])} of {n(act['awaited'])} awaited listings had arrived on {as_of}"
            f", the first on {day(act['first_arrived'])}. The rest had waited at least "
            f"{act['at_least']} days."
        )
    elif act["status"] == "not arrived":
        state = (
            f"None of its {n(act['awaited'])} awaited listings was in the list on {as_of}, at "
            f"least {act['at_least']} days after the act."
        )
    elif act["reading"] == "not in scope":
        state = "It touches only annexes that don't feed the list, so there is nothing to wait for."
    elif act["status"] == "nothing new":
        state = (
            "It added no new listings we wait for: it changes or deletes entries, or repeats names."
        )
    else:
        state = "We cannot tell what it adds: its annex couldn't be read with certainty."
    if act["stalled"]:
        state += (
            f" It is marked stalled: open after {s['stalled_days'] if s else 180} days or more."
        )
    notes = []
    if act["already_listed"]:
        notes.append(f"{act['already_listed']} rows were in the list already through an earlier "
                     "act, so we don't wait for them.")  # fmt: skip
    if act["in_list_before"]:
        notes.append(f"{act['in_list_before']} listings were in the list before the act, under the "
                     "UN's own listing; the days count until a record cited this act.")  # fmt: skip
    if act["listed_elsewhere"]:
        notes.append(
            f"{act['listed_elsewhere']} awaited {'row is' if act['listed_elsewhere'] == 1 else 'rows are'}"
            " in the list under another "
            "programme. They stay awaited, because their own programme hasn't listed them."
        )
    if act["possibly_listed"]:
        notes.append(f"{act['possibly_listed']} awaited {'row shares' if act['possibly_listed'] == 1 else 'rows share'}"
                     " a name or one number with an "
                     "earlier party, which is not enough to call them listed.")  # fmt: skip
    note = "".join(f"<li>{t}</li>" for t in notes)
    gaps = "".join(
        f'<tr><th scope="row">{escape(g["reason"])}</th><td class="num">{n(g["rows"])}</td></tr>'
        for g in act["gaps"]
    )
    hits = "".join(
        f'<tr><th scope="row">{escape(q["rule"])}</th><td>{q["eu_id"]}</td>'
        f"<td>{q['row_id'] or ''}</td><td>{'yes' if q['standing'] else 'no, replaced'}</td>"
        f"<td>{CHECKED[q['checked']]}</td></tr>"
        for q in act["quality"]
    )
    details = "".join(
        f'<tr><th scope="row">{escape(d["detail"])}</th><td class="num">{d["published"]} of '
        f'{d["listings"]}</td><td class="num">{d["arrived"]} of {d["arrived_listings"]}</td>'
        f'<td class="num">{d["lost"]}</td><td class="num">{d["gained"]}</td>'
        f'<td class="num">{"" if d["differs"] is None else d["differs"]}</td></tr>'
        for d in act["details"]
    )
    facts = "".join(
        f'<tr><th scope="row">{label}</th><td class="num">{n(act[key])}</td></tr>'
        for label, key in (("New listings in the act", "new_listings"),
                           ("Already listed", "already_listed"), ("Awaited", "awaited"),
                           ("Arrived", "arrived"))
    )  # fmt: skip
    facts = f'<table class="facts"><tbody>{facts}</tbody></table>' if act["new_listings"] else ""
    body = f"""<h1>Act {act["act"]}</h1>
<p class="lead">{"A UN listing repeated by the EU. " if act["un"] else ""}Programme:
{programme(act["programme"])}. Published in the Official Journal on {day(act["published"])}.
<a href="{EURLEX.format(act["celex"])}">The official text on EUR-Lex</a> ({act["celex"]}).</p>
<p>{status_word(act)}. {state}</p>
{f"<ul>{note}</ul>" if note else ""}
{facts}
{chart(act, s)}
{section("Gaps by reason", "", ("Reason", "Rows"), gaps)}
{section("Identifying details", DETAILS_TEXT, DETAIL_HEADS, details)}
{
        section(
            "Quality rule hits",
            HITS_TEXT if any(not q["standing"] for q in act["quality"]) else "",
            (
                "Rule",
                "Record ID",
                "Annex row",
                "Stands in the newest version",
                "Checked against the act",
            ),
            hits,
        )
    }
<p><a href="../index.html#acts">Back to every act</a></p>"""
    return layout(f"Act {act['act']}: arrival in the EU list", body, 1, s["as_of"] if s else None)


# --- the method ----------------------------------------------------------------------------------


def method(files: dict) -> str:
    s = files.get("summary")
    when = f"as of {day(s['as_of'])}" if s else ""
    body = f"""<h1>Method: what this shows, and what it doesn't</h1>
<section aria-labelledby="proves"><h2 id="proves">What it shows</h2>
<ul>
<li><strong>Published</strong> is the day an act appeared in the Official Journal. Its annex rows,
read from the official text on EUR-Lex, are the listings we wait for. Rows that only change or delete
an entry, and annexes that don't feed the list, are left out.</li>
<li><strong>Arrived</strong> is the first saved version of the EU's consolidated list with a record of
the act's programme that cites the act or its parallel decision, or else carries its date, and that
matches the row's name or long numbers. One record answers one row.</li>
<li><strong>Days</strong> run from publication to the version where the last awaited listing was
first seen. A list version is counted from the day it was in use; no day without a saved version
falls between two different versions, so the days are exact.</li>
<li>An act is <strong>complete</strong>, <strong>part arrived</strong> or <strong>not arrived</strong>.
The answer on the front page counts EU acts at least {s["headline_days"] if s else 30} days old;
acts that repeat UN listings are counted apart. Open acts are <strong>stalled</strong> from
{s["stalled_days"] if s else 180} days. Both limits are our choice, so every act is shown with its
own days.</li>
<li>The counts are compared with the numbers in the acts' own recitals. For the October gap, 20
rows drawn at random were also checked one by one against the official list.</li>
</ul></section>
<section aria-labelledby="not"><h2 id="not">What it doesn't show</h2>
<ul>
<li><strong>Why</strong> a listing is late or missing. "Not arrived" and "unexplained" describe the
public list only. We don't call a gap an error of the EU.</li>
<li>Whether banks get the names another way, for example from a supplier or a list behind a login.</li>
<li>What happens between two saved versions, or after the last day checked ({when}).</li>
<li>Whether a name is sanctioned. This is a measurement, not a screening tool: it never shows
names, and it can't be used to check a person or a company.</li>
<li>Matching is checked on 100 pairs judged by AI, not checked by a person. A spelling that shares
no rarer word, number or birth date with its row would be missed.</li>
</ul></section>
<section aria-labelledby="check"><h2 id="check">How to check it</h2>
<ul>
<li>Every act page links to the official text on EUR-Lex. Count its annex rows and compare.</li>
<li>Every number here is in the files <a href="data/summary.json">summary.json</a>,
<a href="data/acts.json">acts.json</a> and <a href="data/versions.json">versions.json</a>, which hold
only numbers, dates, act numbers, record IDs and fixed words.</li>
<li>From 12 December 2026 the consolidated list is the Commission's own file, saved with its
checksum. The 19 versions before that are the Commission's files as OpenSanctions archived them; 8 of
the 19 are confirmed byte-identical to copies from the Internet Archive or the Commission, and the
other 11 rest on OpenSanctions' copies alone. A quality hit or an
arrival names a record ID, so it can be found in the official file. A record ID that is no longer in
the newest file is in the saved file of the version where it stood; the act pages say which.</li>
<li>The code rebuilds everything from the saved files: <code>make db</code>, <code>make arrivals</code>,
<code>make quality</code>, then <code>make page</code>.</li>
</ul></section>"""
    return layout("Method", body, as_of=s["as_of"] if s else None)


CSS = """:root{--bg:#fff;--fg:#191919;--muted:#5c5c5c;--line:#d9d9d9;--soft:#f4f4f4;--link:#1a5fb4;
--complete:#257de0;--part:#f2a600;--not:#6a4ce2;--focus:#1a5fb4}
@media (prefers-color-scheme:dark){:root{--bg:#191919;--fg:#efefef;--muted:#a8a8a8;--line:#3a3a3a;
--soft:#242424;--link:#8ab8f5;--complete:#338ced;--part:#d28e05;--not:#9887ef;--focus:#8ab8f5}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,"Segoe UI",
Roboto,sans-serif}
header,main,footer{max-width:62rem;margin:0 auto;padding:0 1rem}
header nav{display:flex;flex-wrap:wrap;gap:.25rem 1.25rem;padding:.75rem 0;border-bottom:1px solid var(--line)}
a{color:var(--link)}
a:focus-visible,summary:focus-visible,.scroll:focus-visible{outline:3px solid var(--focus);
outline-offset:2px}
.skip{position:absolute;left:-999px}.skip:focus{left:1rem;top:.5rem;background:var(--bg);padding:.25rem}
h1{font-size:1.6rem;line-height:1.25;margin:1.5rem 0 .75rem}
h2{font-size:1.25rem;margin:2.25rem 0 .5rem}
.lead{font-size:1.15rem}
.notice,.missing{border-left:4px solid var(--muted);background:var(--soft);padding:.5rem .75rem}
.bar{display:flex;gap:2px;height:28px;margin:1rem 0 .5rem}
.bar span{display:block;height:100%;border-radius:4px}
.key{display:flex;flex-wrap:wrap;gap:.5rem 1.25rem;list-style:none;padding:0;margin:0 0 1rem}
.swatch{display:inline-block;width:.8em;height:.8em;border-radius:2px;margin-right:.35em;
vertical-align:-.05em}
.c-complete{background:var(--complete);fill:var(--complete)}
.c-part{background:var(--part);fill:var(--part)}
.c-not{background:var(--not);fill:var(--not)}
.c-complete-line,.c-part-line,.c-not-line{fill:none;stroke-width:2;stroke-linejoin:round}
.c-complete-line{stroke:var(--complete)}.c-part-line{stroke:var(--part)}.c-not-line{stroke:var(--not)}
svg .axis{stroke:var(--muted);stroke-width:1}svg .grid{stroke:var(--line);stroke-width:1}
svg .ref{stroke:var(--muted);stroke-width:1;stroke-dasharray:3 3}
svg text{fill:var(--muted);font-size:12px}
svg circle{stroke:var(--bg);stroke-width:2}
.spark{display:block}
.chart{width:100%;height:auto;max-width:640px}
figure{margin:1rem 0}figcaption{color:var(--muted);margin-bottom:.25rem}
.scroll{overflow-x:auto;margin:.5rem 0 1rem}
table{border-collapse:collapse;font-size:.95rem}
th,td{text-align:left;padding:.35rem .45rem;border-bottom:1px solid var(--line);vertical-align:middle}
thead th{color:var(--muted);font-weight:600;white-space:nowrap}
tbody th{font-weight:600;white-space:nowrap}
.acts td,.acts th,.day td,.day th{white-space:nowrap}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
details{margin:1rem 0}summary{cursor:pointer}
footer{margin-top:3rem;padding:1rem;border-top:1px solid var(--line);color:var(--muted);font-size:.9rem}
@media (max-width:40rem){h1{font-size:1.35rem}.lead{font-size:1.05rem}}
"""


def corrections(files: dict) -> str:
    s = files.get("summary")
    repo = os.environ.get("REPO_URL", REPO).rstrip("/")
    where = (
        f'<a href="{escape(repo)}/issues/new/choose">the project\'s issue form "Report a mistake"</a>'
        if repo
        else "the project's issue form &quot;Report a mistake&quot; (the link is added when the repository is public)"
    )
    body = f"""<h1>Corrections and how to report a mistake</h1>
<p class="lead">If a number here is wrong, or you can show that the list or an act says something
else than we report, tell us. We fix our own mistakes and list them below.</p>
<section aria-labelledby="report"><h2 id="report">Report a mistake</h2>
<ul>
<li>Use {where}. Give the <strong>act number</strong>, the <strong>row ID</strong> or
<strong>record ID</strong>, what you expected, and a link to the official source (EUR-Lex or the
Commission's file).</li>
<li>Please do <strong>not</strong> paste the name of a listed person or company. The row ID or the
record ID is enough for us to find it.</li>
<li>We check each report against the official source before we change anything, and we write down
what we changed and why.</li>
</ul></section>
<section aria-labelledby="ours"><h2 id="ours">Our mistakes</h2>
<p>None reported or found yet.</p></section>
<section aria-labelledby="theirs"><h2 id="theirs">Differences in the list or the acts</h2>
<p>Where the list differs from the act in the Official Journal, we show the difference and its
count on the <a href="index.html">overview</a>. A difference is not an error until the Commission
says which text is right: we don't know the cause. We plan to send the confirmed differences to
the Commission and to record its answer here.</p></section>
<section aria-labelledby="not-a-tool"><h2 id="not-a-tool">This is not a screening tool</h2>
<p>Always use the official sources for compliance.</p></section>"""
    return layout("Corrections", body, as_of=s["as_of"] if s else None)


def pages(files: dict) -> dict[str, str]:
    """Every file of the site, by its path under site/."""
    result = {
        "index.html": overview(files),
        "method.html": method(files),
        "corrections.html": corrections(files),
        "style.css": CSS,
    }
    for act in files.get("acts", []):
        result[f"acts/{slug(act['act'])}.html"] = act_page(act, files.get("summary"))
    return result
