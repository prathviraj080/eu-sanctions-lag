/* Check your list: compares the record IDs in a file with dataset/listings.csv, in the browser. The file is
   never sent anywhere, and nothing of it is shown except record IDs and counts. The rules are those of
   src/sanctions_lag/compare.py. */
"use strict";

{
  const $ = (sel) => document.querySelector(sel);
  const ID = /\bEU\.\d+(?:\.\d+)?\b/gi;
  const DATES = ["added", "date_added", "loaded", "first_seen"];
  const NUM = new Intl.NumberFormat("en-GB");
  const n = (v) => NUM.format(v);
  const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  const long = (d) => DAY.format(new Date(d + "T00:00:00Z"));
  const days = (a, b) => Math.round((Date.parse(a) - Date.parse(b)) / 864e5);
  const count = (k, one, many = one + "s") => `${n(k)} ${k === 1 ? one : many}`;
  let ours = null; // Map of ID to { first, gone, act, published }
  let start = null, end = null, versions = [];
  let last = null; // the file read last, so that a new date compares it again

  function el(tag, attrs = {}, ...kids) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) k.startsWith("on") ? node.addEventListener(k.slice(2), v) : node.setAttribute(k, v);
    node.append(...kids.flat());
    return node;
  }

  async function load() {
    if (ours) return;
    const [list, vs] = await Promise.all(["dataset/listings.csv", "data/versions.json"].map(async (f) => {
      const r = await fetch(f, { cache: "no-cache" });
      if (!r.ok) throw new Error(`${f}: ${r.status}`);
      return f.endsWith("json") ? r.json() : r.text();
    }));
    const map = new Map();
    for (const line of list.trim().split("\n").slice(1)) {
      const [id, first, gone, act, published, asOf] = line.split(",");
      map.set(id, { first, gone, act, published });
      end = asOf.trim();
    }
    versions = vs;
    start = vs[0].day;
    ours = map;
    for (const id of ["#compare-day", "#lookup-day"]) { $(id).min = start; $(id).max = end; }
    if (!$("#compare-day").value) $("#compare-day").value = end;
  }
  const listed = (r, day) => (!r.first || r.first <= day) && !(r.gone && r.gone <= day);

  /* The cells of one line of a CSV file, with quotes. */
  function cells(line, mark) {
    const out = [""];
    let quoted = false;
    for (const c of line) {
      if (c === '"') quoted = !quoted;
      else if (c === mark && !quoted) out.push("");
      else out[out.length - 1] += c;
    }
    return out;
  }

  function readFile(text) {
    const lines = text.split(/\r?\n/);
    const mark = [",", ";", "\t"].reduce((a, b) => (lines[0].split(b).length > lines[0].split(a).length ? b : a));
    const heads = cells(lines[0].replace(/^\uFEFF/, ""), mark).map((h) => h.trim().toLowerCase());
    const column = heads.findIndex((h) => DATES.includes(h));
    const found = new Map();
    let unreadable = 0;
    for (const line of lines) {
      const ids = line.match(ID);
      if (!ids) continue;
      let added = "";
      if (column >= 0) {
        const value = (cells(line, mark)[column] || "").trim().slice(0, 10);
        if (/^\d{4}-\d\d-\d\d$/.test(value) && !Number.isNaN(Date.parse(value))) added = value;
        else if (value) unreadable++;
      }
      for (const raw of ids) {
        const id = raw.toUpperCase();
        const before = found.get(id);
        found.set(id, before && added ? (before < added ? before : added) : before || added);
      }
    }
    return { found, unreadable, dated: column >= 0 };
  }

  function compare(yours, day) {
    const missing = [], removed = [], unknown = [], lags = [];
    let total = 0;
    for (const [id, r] of ours) {
      if (!listed(r, day)) continue;
      total++;
      if (!yours.has(id)) missing.push(id);
    }
    for (const [id, added] of yours) {
      const r = ours.get(id);
      if (!r) { unknown.push(id); continue; }
      if (r.gone && r.gone <= day) removed.push(id);
      if (added && r.first) lags.push(days(added, r.first));
    }
    return { total, missing: missing.sort(), removed: removed.sort(), unknown: unknown.sort(), lags };
  }

  function download(result, yours) {
    const row = (problem) => (id) => {
      const { first = "", gone = "", act = "", published = "" } = ours.get(id) || {};
      return [id, problem, act, published, first, gone, yours.get(id) || ""];
    };
    const rows = [["eu_id", "problem", "act", "act_published", "first_in_eu_list", "left_eu_list", "your_date"],
      ...result.missing.map(row("missing")), ...result.removed.map(row("no longer in the EU list")), ...result.unknown.map(row("in no saved version"))];
    const url = URL.createObjectURL(new Blob([rows.map((r) => r.join(",")).join("\n") + "\n"], { type: "text/csv" }));
    const a = el("a", { href: url, download: "eu-list-comparison.csv" });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function lateness(lags) {
    const sorted = [...lags].sort((a, b) => a - b);
    const half = sorted.length >> 1;
    const median = sorted.length % 2 ? sorted[half] : (sorted[half - 1] + sorted[half]) / 2;
    const groups = [["Before the EU's list", (d) => d < 0], ["The same day or the next", (d) => d >= 0 && d <= 1], ["2 to 7 days later", (d) => d > 1 && d <= 7], ["8 to 30 days later", (d) => d > 7 && d <= 30], ["More than 30 days later", (d) => d > 30]];
    return el("div", {}, el("h3", {}, "When your file got the new records"),
      el("p", {}, `For ${count(lags.length, "record")} added to the EU's list since ${long(start)}. Median: ${median < 0 ? `${n(-median)} days before` : `${n(median)} days after`} the EU's list.`),
      el("ul", { class: "bars" }, groups.map(([label, test]) => {
        const k = lags.filter(test).length;
        return el("li", {}, el("span", {}, label), el("span", { class: "bar" }, el("span", { style: `width:${(100 * k) / lags.length}%` })), el("strong", {}, n(k)));
      })));
  }

  function show() {
    const target = $("#result");
    const { read, name } = last;
    const day = $("#compare-day").value || end;
    if (day < start || day > end) {
      target.replaceChildren(el("p", { class: "missing" }, `Choose a date from ${long(start)} to ${long(end)}.`));
      return;
    }
    if (!read.found.size) {
      target.replaceChildren(el("p", { class: "missing" }, `No EU reference number, such as EU.123.45, was found in ${name}. Ask your supplier whether they can include it.`));
      return;
    }
    const r = compare(read.found, day);
    const ok = !r.missing.length;
    target.replaceChildren(
      el("div", { class: `verdict verdict--${ok ? "complete" : "not"}` },
        el("p", {}, el("strong", {}, ok ? `Your file has all ${n(r.total)} records` : `Your file lacks ${n(r.missing.length)} of ${n(r.total)} records`), ` of the EU's list on ${long(day)}.`),
        el("p", {}, `Read from ${name}: ${count(read.found.size, "record ID")}.`)),
      el("dl", { class: "figures figures--small" },
        ...[[r.missing.length, "missing from your file"], [r.removed.length, "in your file, but no longer in the EU's list"], [r.unknown.length, "in your file, but in no version we saved"]]
          .map(([k, label]) => el("div", {}, el("dt", {}, label), el("dd", {}, n(k))))),
      r.missing.length || r.removed.length || r.unknown.length ? el("p", {}, el("button", { type: "button", class: "btn", onclick: () => download(r, read.found) }, "Download the records as CSV")) : "",
      r.lags.length ? lateness(r.lags) : el("p", { class: "note" }, read.dated ? "No record in your file has a date we can compare." : "Your file has no date column we know, so how late each record was can't be shown."),
      read.unreadable ? el("p", { class: "note" }, `${count(read.unreadable, "date")} could not be read. Use the form 2026-12-31.`) : "",
      el("p", { class: "note" }, "Having every record of the EU's list doesn't mean you have every sanction. ", el("a", { href: "acts.html" }, "See which acts are not in the list yet"), "."));
  }

  async function run(name, text) {
    const target = $("#result");
    target.replaceChildren(el("p", {}, "Comparing…"));
    try {
      await load();
    } catch {
      target.replaceChildren(el("p", { class: "missing" }, "Our copy of the record IDs could not be loaded. Try again later."));
      return;
    }
    last = { name, read: readFile(await text()) };
    show();
  }

  $("#file").addEventListener("change", (e) => { const f = e.target.files[0]; if (f) run(f.name, () => f.text()); e.target.value = ""; });
  const drop = $("#drop");
  for (const type of ["dragover", "dragleave", "drop"]) drop.addEventListener(type, (e) => {
    e.preventDefault();
    drop.classList.toggle("is-over", type === "dragover");
    const f = type === "drop" && e.dataTransfer.files[0];
    if (f) run(f.name, () => f.text());
  });
  /* The example is a file that stopped at the version before the newest, loaded three days after each version. */
  $("#example").addEventListener("click", () => run("the example (an invented file that missed the newest version)", async () => {
    const before = versions[versions.length - 2].day;
    const later = (d) => new Date(Date.parse(d) + 3 * 864e5).toISOString().slice(0, 10);
    return "eu_id,added\n" + [...ours].filter(([, r]) => listed(r, before)).map(([id, r]) => `${id},${r.first ? later(r.first) : ""}`).join("\n");
  }));
  $("#compare-day").addEventListener("change", () => { if (last) show(); });

  $("#lookup-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const target = $("#lookup-result");
    const id = $("#lookup-id").value.trim().toUpperCase();
    const day = $("#lookup-day").value;
    const say = (kind, ...parts) => target.replaceChildren(el("div", { class: `verdict verdict--${kind}` }, ...parts));
    try {
      await load();
    } catch {
      say("none", el("p", {}, "Our copy of the record IDs could not be loaded. Try again later."));
      return;
    }
    if (!/^EU\.\d+(\.\d+)?$/.test(id)) return say("none", el("p", {}, "That isn't an EU reference number. It looks like EU.123.45."));
    if (day < start || day > end) return say("none", el("p", {}, `Choose a date from ${long(start)} to ${long(end)}.`));
    const r = ours.get(id);
    if (!r) return say("none", el("p", {}, el("strong", {}, `${id} is in no version we saved`), `, from ${long(start)} to ${long(end)}.`));
    const version = versions.filter((v) => v.day <= day).pop();
    const on = listed(r, day);
    const history = [r.first ? `First seen on ${long(r.first)}.` : `In the list since ${long(start)} or earlier.`, r.gone ? ` No longer there from ${long(r.gone)}. The EU may have replaced it under a new number.` : ` Still there on ${long(end)}.`];
    const from = r.act ? [el("p", {}, "It is a new listing of ", el("a", { href: `acts/${r.act.replace("/", "-")}.html` }, `act ${r.act}`), `, published on ${long(r.published)}${r.first > r.published ? `, ${count(days(r.first, r.published), "day")} before the first list version with this record` : ". The record was in the list before that act"}.`)] : [];
    const sameDay = version.day === day ? "This version came out on that day itself. Earlier that day, the version before it was still in use." : "";
    const copy = el("button", { type: "button", class: "btn btn-sm", onclick: async () => {
      const text = `${id} was ${on ? "" : "not "}in the EU's consolidated list on ${day}. ${history.join("")} List version of ${version.day}, SHA-1 ${version.version}. ${sameDay}${r.act ? ` New listing of act ${r.act}, published ${r.published}.` : ""} Source: ${location.href.split("#")[0]}, data as of ${end}.`;
      try { await navigator.clipboard.writeText(text); copy.textContent = "Copied"; } catch { copy.textContent = text; }
    } }, "Copy as a note");
    say(on ? "complete" : "not", el("p", {}, el("strong", {}, `${id} was ${on ? "" : "not "}in the EU's list`), ` on ${long(day)}.`), el("p", {}, ...history), ...from, ...(sameDay ? [el("p", {}, sameDay)] : []),
      el("p", { class: "note" }, `List version in use: ${long(version.day)}, SHA-1 `, el("code", {}, version.version)), copy);
  });

  load().catch(() => {}); // sets the range of the dates; an error is shown when the tool is used
}
