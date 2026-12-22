/* The dashboard. It reads data/summary.json, acts.json and versions.json, which hold counts, dates,
   act numbers and record IDs only, and draws everything from them in the browser. Every string from
   the data goes into the page through textContent or esc(), never as raw HTML. */
"use strict";

const PROGRAMMES = {
  AFG: "Afghanistan", BLR: "Belarus", CHEM: "Chemical weapons", COD: "DR Congo", CYB: "Cyber-attacks",
  GIN: "Guinea", HAM: "Terrorism (Reg. 2024/386)", HR: "Human rights, worldwide", IRN: "Iran", IRQ: "Iraq",
  LBY: "Libya", MDA: "Moldova", MLI: "Mali", MMR: "Myanmar", NIC: "Nicaragua", PRK: "North Korea",
  RUS: "Russia, human rights", RUSDA: "Russia, destabilising activities", SDN: "Sudan",
  SDNZ: "Sudan, destabilising activities", SSD: "South Sudan", SYR: "Syria",
  TAQA: "UN terrorism list (Reg. 881/2002)", TERR: "Terrorism (Reg. 2580/2001)", UKR: "Ukraine",
};
const STATUS = {
  complete: { label: "In the list", cls: "Label--accent", key: "complete" },
  "part arrived": { label: "Partly in the list", cls: "Label--attention", key: "part" },
  "not arrived": { label: "Not in the list", cls: "Label--done", key: "not" },
  "nothing new": { label: "Nothing new", cls: "Label--secondary", key: "context" },
  "cannot tell": { label: "Cannot tell", cls: "Label--secondary", key: "context" },
};
const OPEN = new Set(["part arrived", "not arrived"]);
const TRACKED = new Set(["complete", "part arrived", "not arrived"]);
/* Primer's data-visualisation colours, checked for colour-blind separation and contrast on each
   surface (blue, orange, purple, teal; grey is context only). */
const PALETTE = {
  light: { complete: "#006edb", part: "#eb670f", not: "#894ceb", late: "#179b9b", context: "#808fa3" },
  dark: { complete: "#0576ff", part: "#eb670f", not: "#975bf1", late: "#179b9b", context: "#808fa3" },
};
const HEADLINE_DAYS = 30;
const STALLED_DAYS = 180;

// --- small helpers -------------------------------------------------------------------------------

const $ = (sel, root = document) => root.querySelector(sel);
const NUM = new Intl.NumberFormat("en-GB");
const n = (v) => NUM.format(v);
const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);
const DAY_MS = 864e5;
const time = (d) => Date.parse(d + "T00:00:00Z");
const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const SHORT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const fmtDay = (d) => DAY.format(new Date(typeof d === "number" ? d : time(d)));
const fmtShort = (d) => SHORT.format(new Date(typeof d === "number" ? d : time(d)));
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const slug = (act) => act.replace("/", "-");
const progName = (code) => (code ? PROGRAMMES[code] || code : "No programme");
const plural = (k, one, many) => `${n(k)} ${k === 1 ? one : many || one + "s"}`;
const missingOf = (a) => a.awaited - a.arrived;
const small = () => innerWidth < 600;
const sum = (xs, f) => xs.reduce((s, x) => s + f(x), 0);

function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "style") node.style.cssText = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return node;
}
/* A sentence with some parts in bold: parts are strings, or [text] for bold. */
function sentence(target, parts) {
  target.replaceChildren(...parts.map((p) => (Array.isArray(p) ? el("strong", {}, p[0]) : document.createTextNode(p))));
}
function legend(id, items) {
  $("#" + id).replaceChildren(
    ...items.map(([color, label, kind]) =>
      el("li", {}, el("span", { class: "swatch" + (kind ? " swatch--" + kind : ""), style: kind === "dash" ? "" : `background:${color}` }), label)
    )
  );
}
function table(id, head, rows, numeric = []) {
  const t = el("table", { class: "data" },
    el("thead", {}, el("tr", {}, head.map((h, i) => el("th", { scope: "col", class: numeric.includes(i) ? "num" : null }, h)))),
    el("tbody", {}, rows.map((r) => el("tr", {}, r.map((c, i) => el("td", { class: numeric.includes(i) ? "num" : null }, c))))));
  $("#" + id).replaceChildren(t);
}

// --- state: the filters, kept in the address so a view can be shared -----------------------------

const state = { regime: "eu", programme: "all", period: "all" };
let DATA = null;

function readHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (["eu", "un", "all"].includes(p.get("acts"))) state.regime = p.get("acts");
  if (p.get("programme")) state.programme = p.get("programme");
  if (p.get("published")) state.period = p.get("published");
}
function writeHash() {
  const p = new URLSearchParams();
  if (state.regime !== "eu") p.set("acts", state.regime);
  if (state.programme !== "all") p.set("programme", state.programme);
  if (state.period !== "all") p.set("published", state.period);
  const hash = p.toString();
  if (!hash && document.getElementById(location.hash.slice(1))) return; // a link to a part of the page
  history.replaceState(null, "", hash ? "#" + hash : location.pathname + location.search);
}

function periods(acts, asOf) {
  const out = [{ value: "90", label: "Last 90 days", test: (a) => a.age < 90 }];
  const quarters = [...new Set(acts.map((a) => a.published.slice(0, 4) + "-Q" + (Math.floor((+a.published.slice(5, 7) - 1) / 3) + 1)))].sort();
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  for (const q of quarters) {
    const [y, k] = [q.slice(0, 4), +q.slice(-1)];
    out.push({ value: q, label: `${months[(k - 1) * 3]}–${months[(k - 1) * 3 + 2]} ${y}`, test: (a) => a.published.startsWith(y) && Math.floor((+a.published.slice(5, 7) - 1) / 3) + 1 === k });
  }
  return out;
}

function inRegime(a) {
  return state.regime === "all" || (state.regime === "un") === a.un;
}
function inPeriod(a) {
  if (state.period === "all") return true;
  const p = DATA.periods.find((x) => x.value === state.period);
  return p ? p.test(a) : true;
}
/* The acts every part of the page shows. `ignoreProgramme` serves the programme chart, which is
   itself a filter and so keeps every programme in view. */
function selected({ ignoreProgramme = false } = {}) {
  return DATA.acts.filter((a) => inRegime(a) && inPeriod(a) && (ignoreProgramme || state.programme === "all" || a.programme === state.programme));
}

// --- theme ---------------------------------------------------------------------------------------

function theme() {
  const cs = getComputedStyle(document.body);
  const v = (k, fallback) => cs.getPropertyValue(k).trim() || fallback;
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  return {
    dark,
    pal: dark ? PALETTE.dark : PALETTE.light,
    fg: v("--fgColor-default", dark ? "#f0f6fc" : "#1f2328"),
    muted: v("--fgColor-muted", dark ? "#9198a1" : "#59636e"),
    border: v("--borderColor-default", dark ? "#3d444d" : "#d1d9e0"),
    surface: v("--bgColor-default", dark ? "#0d1117" : "#ffffff"),
    font: cs.fontFamily,
    mono: v("--fontStack-monospace", "ui-monospace, monospace"),
  };
}
let T = null;
const charts = {};
function chart(id, height) {
  const node = $("#" + id);
  node.classList.remove("is-empty");
  node.style.height = height + "px";
  if (!charts[id]) {
    node.replaceChildren();
    charts[id] = echarts.init(node, null, { renderer: "svg" });
  }
  else charts[id].resize();
  return charts[id];
}
function emptyChart(id, text) {
  if (charts[id]) { charts[id].dispose(); delete charts[id]; }
  const node = $("#" + id);
  node.style.height = "";
  node.classList.add("is-empty");
  node.replaceChildren(el("p", { class: "empty" }, text));
}
function base() {
  return {
    animationDuration: 300,
    textStyle: { fontFamily: T.font, color: T.muted },
    tooltip: {
      backgroundColor: T.surface, borderColor: T.border, borderWidth: 1, padding: [8, 10],
      textStyle: { color: T.fg, fontFamily: T.font, fontSize: 12 },
      extraCssText: "box-shadow:0 8px 24px rgba(66,74,83,.18);border-radius:6px;",
      confine: true,
    },
    aria: { enabled: true },
  };
}
const axisCommon = () => ({
  axisLine: { lineStyle: { color: T.border } },
  axisTick: { show: false },
  axisLabel: { color: T.muted, fontSize: 11 },
  splitLine: { lineStyle: { color: T.border, width: 1, opacity: 0.6 } },
  nameTextStyle: { color: T.muted, fontSize: 11 },
});
const refLine = (data) => ({
  symbol: "none", silent: true,
  lineStyle: { color: T.muted, type: [6, 4], width: 1.5 },
  label: { color: T.muted, fontSize: 11, formatter: "{b}" },
  data,
});
const tipRow = (color, value, label) =>
  `<div class="tip-row">${color ? `<span class="tip-key" style="background:${color}"></span>` : ""}<strong>${esc(value)}</strong> <span class="tip-label">${esc(label)}</span></div>`;
const statusColor = (a) => T.pal[(STATUS[a.status] || {}).key || "context"];

function actTip(a) {
  const s = STATUS[a.status];
  const lines = [
    `<div class="tip"><div class="tip-title">${esc(a.act)}${a.un ? " · UN" : ""}</div>`,
    `<div class="tip-sub">${esc(progName(a.programme))} · published ${esc(fmtDay(a.published))}</div>`,
    tipRow(statusColor(a), s.label, a.stalled ? "· 180+ days" : ""),
  ];
  if (a.status === "complete") lines.push(tipRow(null, `${a.days} days`, "to arrive in full"));
  else if (OPEN.has(a.status)) lines.push(tipRow(null, `${a.age} days`, "waiting so far"));
  if (a.awaited) {
    lines.push(tipRow(null, n(a.arrived), `of ${n(a.awaited)} new listings arrived`));
    if (missingOf(a)) lines.push(tipRow(null, n(missingOf(a)), "not in the list"));
  }
  if (a.quality.length) lines.push(tipRow(null, n(a.quality.length), "quality hits"));
  lines.push('<div class="tip-hint">Click to open the act\'s page</div></div>');
  return lines.join("");
}
const openAct = (a) => { location.href = "acts/" + slug(a.act) + ".html"; };

// --- the parts -----------------------------------------------------------------------------------

function renderFreshness() {
  const s = DATA.summary;
  const age = Math.floor((Date.now() - time(s.version_day)) / DAY_MS);
  sentence($("#freshness"), [
    "Data as of ", [fmtDay(s.as_of)], " · newest list version ", [fmtDay(s.version_day)],
    age >= 0 ? ` (${plural(age, "day")} ago)` : "",
    ` · ${n(s.versions)} versions saved since ${fmtDay(s.first_day)} · `,
  ]);
  $("#freshness").append(el("a", { href: "method.html" }, "How it is measured"));
}

function renderFilters() {
  const progs = new Map();
  for (const a of DATA.acts) if (TRACKED.has(a.status) && inRegime(a)) progs.set(a.programme, (progs.get(a.programme) || 0) + 1);
  if (state.programme !== "all" && !progs.has(state.programme)) progs.set(state.programme, 0);
  const sel = $("#f-programme");
  sel.replaceChildren(el("option", { value: "all" }, "All programmes"),
    ...[...progs].sort((x, y) => progName(x[0]).localeCompare(progName(y[0])))
      .map(([code, k]) => el("option", { value: code || "", selected: code === state.programme }, `${progName(code)} (${k})`)));
  sel.value = state.programme;
  $("#f-period").value = state.period;
  for (const b of document.querySelectorAll("[data-regime]")) {
    const on = b.dataset.regime === state.regime;
    b.setAttribute("aria-pressed", on);
    b.classList.toggle("selected", on);
  }
  const acts = selected().filter((a) => TRACKED.has(a.status));
  const filtered = state.regime !== "eu" || state.programme !== "all" || state.period !== "all";
  $("#f-reset").hidden = !filtered;
  $("#f-count").textContent = `Showing ${plural(acts.length, "act")} that added listings`;
}

function renderKpis(acts) {
  const tracked = acts.filter((a) => TRACKED.has(a.status));
  const awaited = sum(tracked, (a) => a.awaited);
  const arrived = sum(tracked, (a) => a.arrived);
  const missing = awaited - arrived;
  const fresh = sum(tracked.filter((a) => a.published > DATA.summary.version_day), missingOf);
  const old = tracked.filter((a) => a.age >= HEADLINE_DAYS);
  const complete = old.filter((a) => a.status === "complete");
  const within = complete.filter((a) => a.days <= HEADLINE_DAYS).length;
  const part = old.filter((a) => a.status === "part arrived").length;
  const none = old.filter((a) => a.status === "not arrived").length;
  const open = tracked.filter((a) => OPEN.has(a.status)).sort((x, y) => y.age - x.age);
  const stalled = open.filter((a) => a.stalled);
  const P = T.pal;

  const tile = (cls, label, value, ...sub) =>
    el("div", { class: "Box kpi " + cls }, el("p", { class: "kpi-label" }, label), el("p", { class: "kpi-value" }, value), ...sub);
  const meter = (parts) => el("div", { class: "kpi-meter", "aria-hidden": "true" },
    parts.filter(([v]) => v > 0).map(([v, c, op]) => el("span", { style: `flex:${v};background:${c};${op ? "opacity:.35" : ""}` })));

  $("#kpis").replaceChildren(
    tile("kpi--hero", "Listings not in the list now", n(missing),
      meter([[arrived, P.complete], [missing, P.not]]),
      el("p", { class: "kpi-sub" }, `${n(arrived)} of ${n(awaited)} new listings arrived (${pct(arrived, awaited)}%). ${fresh ? `${n(fresh)} of the rest were published after the newest version.` : "The rest are not in the newest version."}`)),
    tile("", `Acts in the list in full (${HEADLINE_DAYS}+ days old)`, old.length ? `${n(complete.length)} of ${n(old.length)}` : "–",
      meter([[complete.length, P.complete], [part, P.part], [none, P.not]]),
      el("p", { class: "kpi-sub" }, old.length ? `${n(part)} in part, ${n(none)} not at all` : "No act is 30 days old yet")),
    tile("", `Complete within ${HEADLINE_DAYS} days`, old.length ? `${pct(within, old.length)}%` : "–",
      el("p", { class: "kpi-sub" }, old.length ? `${plural(within, "act")} of ${n(old.length)}` : "")),
    tile("", "Acts open after 180 days", n(stalled.length),
      el("p", { class: "kpi-sub" }, stalled.length ? `${stalled.map((a) => a.act).join(", ")}` : `None open after ${STALLED_DAYS} days`)),
    tile("", "Longest wait so far", open.length ? `${n(open[0].age)} days` : "–",
      el("p", { class: "kpi-sub" }, open.length ? `Act ${open[0].act}, published ${fmtDay(open[0].published)}` : "No act is open")),
  );
}

function renderOutcome(acts) {
  const tracked = acts.filter((a) => TRACKED.has(a.status));
  const reason = (r) => sum(tracked, (a) => sum(a.gaps.filter((g) => g.reason === r), (g) => g.rows));
  const awaited = sum(tracked, (a) => a.awaited);
  const arrived = sum(tracked, (a) => a.arrived);
  const late = reason("late");
  const young = reason("not 30 days old");
  const notYet = awaited - arrived - young;
  const parts = [
    { key: "complete", color: T.pal.complete, label: "Arrived within 30 days", note: "or was already in the list under a UN code", value: arrived - late },
    { key: "late", color: T.pal.late, label: "Arrived after more than 30 days", note: "late, but in the list now", value: late },
    { key: "not", color: T.pal.not, label: "Not arrived after 30 days", note: "the list gives no reason", value: notYet },
    { key: "context", color: T.pal.context, label: "Not arrived, act under 30 days old", note: "may still arrive in time", value: young },
  ];
  if (!tracked.some((a) => a.un)) parts[0].note = "";
  const target = $("#c-outcome");
  if (!awaited) {
    $("#t-outcome").textContent = "No act in this selection added listings.";
    target.replaceChildren(el("p", { class: "empty" }, "Nothing to show."));
    $("#v-outcome").replaceChildren();
    return;
  }
  sentence($("#t-outcome"), [
    "Of ", [n(awaited)], " listings the acts added, ", [`${pct(arrived - late, awaited)}% arrived within 30 days`],
    ` and ${pct(notYet, awaited)}% had still not arrived after 30 days.`,
  ]);
  const bar = el("div", { class: "segbar", role: "img", "aria-label": parts.map((p) => `${p.label}: ${n(p.value)}`).join("; ") },
    parts.filter((p) => p.value > 0).map((p) =>
      el("span", { style: `flex:${p.value} 1 0;background:${p.color};color:${p.key === "context" ? "#1f2328" : "#ffffff"}`, title: `${p.label}: ${n(p.value)}` }, `${pct(p.value, awaited)}%`)));
  const list = el("ul", { class: "outcomes" }, parts.map((p) =>
    el("li", {}, el("span", { class: "swatch", style: `background:${p.color}` }),
      el("span", { class: "what" }, p.label, p.note ? el("small", {}, p.note) : null),
      el("span", { class: "count" }, n(p.value), el("small", {}, `${pct(p.value, awaited)}%`)))));
  const open = tracked.filter((a) => missingOf(a) > 0).sort((x, y) => missingOf(y) - missingOf(x));
  const missing = sum(open, missingOf);
  const top = open.slice(0, 6);
  const rest = missing - sum(top, missingOf);
  const where = open.length > 1 ? el("div", { class: "where" },
    el("h3", {}, `Where the ${n(missing)} missing listings are`),
    el("ol", {}, top.map((a) => el("li", {},
      el("a", { class: "mono", href: `acts/${slug(a.act)}.html` }, a.act),
      el("span", { class: "track", title: `${n(missingOf(a))} of ${n(a.awaited)} not in the list` }, el("span", { style: `width:${(100 * missingOf(a)) / missing}%;background:${statusColor(a)}` })),
      el("span", { class: "count" }, `${n(missingOf(a))}`))),
      rest > 0 ? el("li", {}, el("span", { class: "color-fg-muted" }, `${open.length - top.length} more`), el("span", { class: "track" }, el("span", { style: `width:${(100 * rest) / missing}%;background:${T.pal.context}` })), el("span", { class: "count" }, n(rest))) : null)) : null;
  target.replaceChildren(bar, list, where || "");
  // a block too narrow for its label prints none: the list below carries every number
  for (const span of bar.children) if (span.scrollWidth > span.clientWidth + 1 || span.clientWidth < 34) span.classList.add("no-label");
  table("v-outcome", ["Outcome", "Listings", "Share"], parts.map((p) => [p.label, n(p.value), `${pct(p.value, awaited)}%`]), [1, 2]);
}

function renderTimeline(acts) {
  const rows = acts.filter((a) => TRACKED.has(a.status)).sort((x, y) => x.published.localeCompare(y.published) || x.act.localeCompare(y.act, "en", { numeric: true }));
  const s = DATA.summary;
  const asOf = time(s.as_of);
  legend("l-timeline", [[T.pal.complete, "In the list in full"], [T.pal.part, "Partly in the list"], [T.pal.not, "Not in the list"], [T.muted, "Faded: still waiting, up to the data date", null]]);
  $("#l-timeline").lastChild.firstChild.classList.add("swatch--faded");
  if (!rows.length) {
    $("#t-timeline").textContent = "No act in this selection added listings.";
    emptyChart("c-timeline", "Nothing to show.");
    $("#v-timeline").replaceChildren();
    return;
  }
  const byDay = new Map();
  for (const a of rows) if (missingOf(a)) byDay.set(a.published, (byDay.get(a.published) || 0) + missingOf(a));
  const [peakDay, peak] = [...byDay].sort((x, y) => y[1] - x[1])[0] || [null, 0];
  const missingAll = sum(rows, missingOf);
  sentence($("#t-timeline"), peak && missingAll
    ? ["Acts of the same day don't arrive together. Acts published on ", [fmtDay(peakDay)], " account for ", [`${n(peak)} of the ${n(missingAll)}`], " listings still missing."]
    : ["Every act in this selection arrived in full."]);
  const H = 8;
  const FADE = T.dark ? 0.6 : 0.3;
  const data = rows.map((a, i) => [i, time(a.published), a.last_arrived ? time(a.last_arrived) : asOf, asOf]);
  const c = chart("c-timeline", rows.length * 20 + 64);
  c.setOption({
    ...base(),
    grid: { left: 8, right: small() ? 16 : 150, top: 24, bottom: 28, containLabel: true },
    xAxis: { type: "time", ...axisCommon(), splitNumber: small() ? 3 : 8, min: time(s.first_day), max: asOf, splitLine: { show: false },
      axisLabel: { color: T.muted, fontSize: 11, hideOverlap: true, formatter: (v) => fmtShort(v) } },
    yAxis: { type: "category", inverse: true, data: rows.map((a) => a.act), ...axisCommon(), axisLine: { show: false }, splitLine: { show: false },
      axisLabel: { fontFamily: T.mono, fontSize: 11, color: T.fg } },
    series: [
      {
        type: "line", data: [], silent: true,
        markLine: { z: 1, symbol: "none", silent: true, label: { show: false }, lineStyle: { color: T.border, type: "solid", width: 1 },
          data: DATA.versions.map((v) => ({ xAxis: time(v.day) })) },
      },
      {
        type: "custom", cursor: "pointer", z: 3, data, encode: { x: [1, 2, 3], y: 0 },
        renderItem(params, api) {
          const a = rows[params.dataIndex];
          const color = statusColor(a);
          const start = api.coord([api.value(1), api.value(0)]);
          const got = api.coord([api.value(2), api.value(0)]);
          const end = api.coord([api.value(3), api.value(0)]);
          const y = start[1] - H / 2;
          const kids = [];
          const rect = (x0, x1, opacity) => ({ type: "rect", shape: { x: x0, y, width: Math.max(x1 - x0, 2), height: H, r: 4 }, style: { fill: color, opacity } });
          if (a.status === "complete") kids.push(rect(start[0], got[0], 1));
          else if (a.status === "part arrived") kids.push(rect(start[0], end[0], FADE), rect(start[0], got[0], 1));
          else kids.push(rect(start[0], end[0], FADE));
          kids.push({ type: "circle", shape: { cx: start[0], cy: start[1], r: 4 }, style: { fill: color, stroke: T.surface, lineWidth: 2 } });
          if (a.status === "complete") kids.push({ type: "circle", shape: { cx: got[0], cy: got[1], r: 4 }, style: { fill: color, stroke: T.surface, lineWidth: 2 } });
          const tail = a.status === "complete" ? got[0] : end[0];
          if (!small() && (a.awaited >= 50 || a.stalled)) {
            const text = a.status === "complete" ? `${n(a.awaited)} in ${a.days} d` : `${n(missingOf(a))} missing${a.stalled ? " · 180+ days" : ""}`;
            kids.push({ type: "text", x: tail + 8, y: start[1], style: { text, fill: T.muted, font: `11px ${T.font}`, verticalAlign: "middle" } });
          }
          return { type: "group", children: kids };
        },
      },
    ],
    tooltip: { ...base().tooltip, trigger: "item", formatter: (p) => (p.seriesType === "custom" ? actTip(rows[p.dataIndex]) : "") },
  }, true);
  c.off("click");
  c.on("click", (p) => p.seriesType === "custom" && openAct(rows[p.dataIndex]));
  table("v-timeline", ["Act", "Published", "First arrived", "Last arrived", "Status", "Days"],
    rows.map((a) => [a.act, a.published, a.first_arrived || "–", a.last_arrived || "–", STATUS[a.status].label, a.days !== null ? n(a.days) : `at least ${n(a.age)}`]), [5]);
}

/* Kaplan-Meier: the share of acts complete by day t, with open acts censored at their age. */
function kaplanMeier(acts) {
  const ev = acts.filter((a) => TRACKED.has(a.status))
    .map((a) => ({ t: a.status === "complete" ? a.days : a.age, done: a.status === "complete", a }))
    .sort((x, y) => x.t - y.t || y.done - x.done);
  let atRisk = ev.length, s = 1;
  const steps = [];
  for (let i = 0; i < ev.length;) {
    const t = ev[i].t;
    let d = 0, c = 0;
    for (; i < ev.length && ev[i].t === t; i++) ev[i].done ? d++ : c++;
    if (d) { s *= 1 - d / atRisk; steps.push({ t, atRisk, done: d, est: 1 - s }); }
    atRisk -= d + c;
  }
  const at = (t) => steps.filter((x) => x.t <= t).reduce((_, x) => x.est, 0);
  return { ev, steps, at, maxT: ev.length ? Math.max(...ev.map((e) => e.t)) : 0 };
}

function renderKm(acts) {
  const km = kaplanMeier(acts);
  legend("l-km", [[T.pal.complete, "Share of acts arrived in full", "line"], [T.pal.not, "An act still open, at its age", "tick"], [T.muted, "30 and 180 days", "dash"]]);
  if (km.ev.length < 3) {
    $("#t-km").textContent = "Too few acts in this selection for a curve.";
    emptyChart("c-km", "Fewer than three acts: see the list of acts.");
    $("#v-km").replaceChildren();
    return;
  }
  const marks = [30, 90, 180].filter((t) => t <= km.maxT);
  sentence($("#t-km"), marks.length
    ? ["An estimated ", [`${Math.round(100 * km.at(marks.at(-1)))}% of acts`], ` are in the list in full within ${marks.at(-1)} days. Based on ${plural(km.ev.length, "act")}, ${km.ev.filter((e) => !e.done).length} of them still open.`]
    : [`Based on ${plural(km.ev.length, "act")}, all younger than 30 days.`]);
  const line = [[0, 0], ...km.steps.map((x) => [x.t, x.est]), [km.maxT, km.at(km.maxT)]];
  const open = km.ev.filter((e) => !e.done);
  const c = chart("c-km", 300);
  c.setOption({
    ...base(),
    grid: { left: 8, right: 24, top: 24, bottom: 36, containLabel: true },
    xAxis: { type: "value", ...axisCommon(), name: "days since publication", nameLocation: "middle", nameGap: 26, min: 0, max: Math.max(km.maxT + 5, 60), splitLine: { show: false } },
    yAxis: { type: "value", ...axisCommon(), min: 0, max: 1, interval: 0.25, axisLine: { show: false }, axisLabel: { color: T.muted, fontSize: 11, formatter: (v) => `${Math.round(v * 100)}%` } },
    series: [
      {
        name: "Arrived in full", type: "line", step: "end", data: line, showSymbol: false, symbolSize: 8,
        lineStyle: { color: T.pal.complete, width: 2 }, itemStyle: { color: T.pal.complete },
        areaStyle: { color: T.pal.complete, opacity: 0.1 },
        markLine: refLine(marks.filter((t) => t === 30 || t === 180).map((t) => ({ xAxis: t, name: `${t} d` }))),
        endLabel: { show: true, color: T.fg, fontSize: 11, formatter: (p) => `${Math.round(p.value[1] * 100)}%` },
      },
      {
        name: "Still open", type: "scatter", symbol: "rect", symbolSize: [2, 12],
        itemStyle: { color: T.pal.not }, data: open.map((e) => ({ value: [e.t, km.at(e.t)], act: e.a })),
        tooltip: { trigger: "item", formatter: (p) => actTip(p.data.act) },
      },
    ],
    tooltip: {
      ...base().tooltip, trigger: "axis", axisPointer: { type: "line", lineStyle: { color: T.muted, width: 1 } },
      formatter: (ps) => {
        const t = Math.round(ps[0].axisValue);
        const step = km.steps.filter((x) => x.t <= t).pop();
        return `<div class="tip"><div class="tip-title">By day ${esc(t)}</div>${tipRow(T.pal.complete, `${Math.round(100 * km.at(t))}%`, "of acts arrived in full (estimate)")}${step ? `<div class="tip-sub">last change at day ${esc(step.t)}, ${esc(step.atRisk)} acts then still waiting</div>` : ""}</div>`;
      },
    },
  }, true);
  c.off("click");
  c.on("click", (p) => p.data && p.data.act && openAct(p.data.act));
  table("v-km", ["Day", "Acts still waiting before it", "Arrived in full that day", "Share complete (estimate)"],
    km.steps.map((x) => [n(x.t), n(x.atRisk), n(x.done), `${Math.round(100 * x.est)}%`]), [0, 1, 2, 3]);
}

function renderBacklog(acts) {
  const tracked = acts.filter((a) => TRACKED.has(a.status));
  const s = DATA.summary;
  legend("l-backlog", [[T.pal.complete, "Arrived"], [T.pal.not, "Published, not yet in the list"]]);
  if (!tracked.length) {
    $("#t-backlog").textContent = "No act in this selection added listings.";
    emptyChart("c-backlog", "Nothing to show.");
    $("#v-backlog").replaceChildren();
    return;
  }
  const pub = new Map(), arr = new Map();
  for (const a of tracked) {
    pub.set(a.published, (pub.get(a.published) || 0) + a.awaited);
    let before = 0;
    for (const step of a.arrivals) { arr.set(step.day, (arr.get(step.day) || 0) + step.arrived - before); before = step.arrived; }
  }
  const days = [...new Set([s.first_day, ...pub.keys(), ...arr.keys(), s.as_of])].sort();
  let P = 0, A = 0;
  const series = days.map((d) => { P += pub.get(d) || 0; A += arr.get(d) || 0; return { d, P, A, W: P - A }; });
  const last = series[series.length - 1];
  const peak = series.reduce((x, y) => (y.W > x.W ? y : x));
  sentence($("#t-backlog"), [
    "On ", [fmtDay(last.d)], ", ", [`${n(last.W)} listings`], ` were published but not in the list, against ${n(last.A)} that arrived.`,
    peak.W > last.W ? ` The peak was ${n(peak.W)} on ${fmtDay(peak.d)}.` : "",
  ]);
  const c = chart("c-backlog", 300);
  const area = (name, key, color) => ({
    name, type: "line", stack: "all", step: "end", showSymbol: false, symbolSize: 8,
    data: series.map((x) => [time(x.d), x[key]]),
    lineStyle: { color, width: 2 }, itemStyle: { color }, areaStyle: { color, opacity: 0.12 },
  });
  c.setOption({
    ...base(),
    grid: { left: 8, right: 24, top: 24, bottom: 28, containLabel: true },
    xAxis: { type: "time", ...axisCommon(), splitNumber: small() ? 3 : 8, min: time(s.first_day), max: time(s.as_of), splitLine: { show: false }, axisLabel: { color: T.muted, fontSize: 11, hideOverlap: true, formatter: (v) => fmtShort(v) } },
    yAxis: { type: "value", ...axisCommon(), axisLine: { show: false }, axisLabel: { color: T.muted, fontSize: 11, formatter: (v) => (v >= 10000 ? `${v / 1000}K` : n(v)) } },
    series: [area("Arrived", "A", T.pal.complete), area("Not yet in the list", "W", T.pal.not)],
    tooltip: {
      ...base().tooltip, trigger: "axis", axisPointer: { type: "line", lineStyle: { color: T.muted, width: 1 } },
      formatter: (ps) => {
        const t = ps[0].value[0];
        const x = series.filter((r) => time(r.d) <= t).pop() || series[0];
        return `<div class="tip"><div class="tip-title">${esc(fmtDay(t))}</div>${tipRow(T.pal.not, n(x.W), "published, not yet in the list")}${tipRow(T.pal.complete, n(x.A), "arrived")}<div class="tip-sub">${esc(n(x.P))} new listings published so far</div></div>`;
      },
    },
  }, true);
  table("v-backlog", ["Day", "Published so far", "Arrived so far", "Not yet in the list"], series.map((x) => [x.d, n(x.P), n(x.A), n(x.W)]), [1, 2, 3]);
}

function renderProgramme() {
  const acts = selected({ ignoreProgramme: true }).filter((a) => TRACKED.has(a.status));
  legend("l-programme", [[T.pal.complete, "Arrived"], [T.pal.not, "Not in the list"]]);
  const by = new Map();
  for (const a of acts) {
    const r = by.get(a.programme) || { code: a.programme, acts: 0, complete: 0, awaited: 0, arrived: 0 };
    r.acts++; r.awaited += a.awaited; r.arrived += a.arrived; if (a.status === "complete") r.complete++;
    by.set(a.programme, r);
  }
  const rows = [...by.values()].sort((x, y) => y.awaited - x.awaited || progName(x.code).localeCompare(progName(y.code)));
  if (!rows.length) {
    $("#t-programme").textContent = "No act in this selection added listings.";
    emptyChart("c-programme", "Nothing to show.");
    $("#v-programme").replaceChildren();
    return;
  }
  const none = rows.filter((r) => r.arrived === 0);
  sentence($("#t-programme"), [
    "In ", [plural(none.length, "programme") + " of " + n(rows.length)], ", no new listing has arrived.",
    state.programme !== "all" ? ` Showing ${progName(state.programme)}; click it again to clear.` : "",
  ]);
  const dim = (r) => (state.programme !== "all" && r.code !== state.programme ? 0.3 : 1);
  const c = chart("c-programme", rows.length * (small() ? 40 : 28) + 50);
  const label = (r) => `${progName(r.code)}`;
  c.setOption({
    ...base(),
    grid: { left: small() ? 150 : 236, right: 48, top: 8, bottom: 28 },
    xAxis: { type: "value", ...axisCommon(), max: 100, interval: 25, axisLabel: { color: T.muted, fontSize: 11, formatter: "{value}%", hideOverlap: true } },
    yAxis: {
      type: "category", inverse: true, data: rows.map(label), ...axisCommon(), axisLine: { show: false }, splitLine: { show: false },
      axisLabel: { fontSize: 11, color: T.fg, width: small() ? 138 : 224, overflow: "truncate", ellipsis: "…",
        formatter: (v, i) => `${v}${small() ? "\n" : "  "}{m|${n(rows[i].awaited)}${small() ? " listings" : ""}}`, rich: { m: { color: T.muted, fontSize: 11 } } },
    },
    series: [
      { name: "Arrived", type: "bar", stack: "s", barMaxWidth: 14, cursor: "pointer",
        data: rows.map((r) => ({ value: (100 * r.arrived) / r.awaited, r, itemStyle: { color: T.pal.complete, opacity: dim(r), borderRadius: r.arrived === r.awaited ? [0, 4, 4, 0] : 0 } })),
        itemStyle: { borderColor: T.surface, borderWidth: 1 } },
      { name: "Not in the list", type: "bar", stack: "s", barMaxWidth: 14, cursor: "pointer",
        data: rows.map((r) => ({ value: (100 * (r.awaited - r.arrived)) / r.awaited, r, itemStyle: { color: T.pal.not, opacity: dim(r), borderRadius: [0, 4, 4, 0] } })),
        itemStyle: { borderColor: T.surface, borderWidth: 1 },
        label: { show: true, position: "right", color: T.muted, fontSize: 11, formatter: (p) => `${pct(p.data.r.arrived, p.data.r.awaited)}%` } },
    ],
    tooltip: {
      ...base().tooltip, trigger: "item",
      formatter: (p) => {
        const r = p.data.r;
        return `<div class="tip"><div class="tip-title">${esc(progName(r.code))}</div><div class="tip-sub">${esc(plural(r.acts, "act"))}, ${esc(n(r.complete))} arrived in full</div>${tipRow(T.pal.complete, n(r.arrived), `arrived (${pct(r.arrived, r.awaited)}%)`)}${tipRow(T.pal.not, n(r.awaited - r.arrived), "not in the list")}<div class="tip-hint">Click to filter the page by this programme</div></div>`;
      },
    },
  }, true);
  c.off("click");
  c.on("click", (p) => {
    const code = p.data.r.code;
    state.programme = state.programme === code ? "all" : code;
    update();
  });
  table("v-programme", ["Programme", "Acts", "Arrived in full", "New listings", "Arrived", "Not in the list", "Share arrived"],
    rows.map((r) => [progName(r.code), n(r.acts), n(r.complete), n(r.awaited), n(r.arrived), n(r.awaited - r.arrived), `${pct(r.arrived, r.awaited)}%`]), [1, 2, 3, 4, 5, 6]);
}

function renderVersions(acts) {
  const arrivedOn = new Map();
  for (const a of acts) {
    let before = 0;
    for (const step of a.arrivals) { arrivedOn.set(step.day, (arrivedOn.get(step.day) || 0) + step.arrived - before); before = step.arrived; }
  }
  const vs = DATA.versions.filter((v) => v.added !== null);
  const total = sum(vs, (v) => arrivedOn.get(v.day) || 0);
  const ranked = [...vs].sort((x, y) => (arrivedOn.get(y.day) || 0) - (arrivedOn.get(x.day) || 0));
  const top3 = sum(ranked.slice(0, 3), (v) => arrivedOn.get(v.day) || 0);
  const gaps = vs.map((v, i) => [i ? (time(v.day) - time(vs[i - 1].day)) / DAY_MS : (time(v.day) - time(DATA.versions[0].day)) / DAY_MS, v]);
  const longest = gaps.reduce((x, y) => (y[0] > x[0] ? y : x), [0, null]);
  legend("l-versions", [[T.pal.context, "Records added to the whole list"], [T.pal.complete, "New listings that arrived in it"]]);
  sentence($("#t-versions"), total
    ? ["Listings arrive in bursts: the 3 busiest versions brought ", [`${pct(top3, total)}% of the ${n(total)}`], " arrivals.",
       longest[1] ? ` The longest pause between versions was ${n(longest[0])} days, until ${fmtDay(longest[1].day)}.` : ""]
    : ["No new listing of this selection has arrived in any saved version."]);
  const c = chart("c-versions", 280);
  c.setOption({
    ...base(),
    grid: { left: 8, right: 16, top: 24, bottom: 28, containLabel: true },
    xAxis: { type: "category", data: vs.map((v) => fmtShort(v.day)), ...axisCommon(), splitLine: { show: false } },
    yAxis: { type: "value", ...axisCommon(), axisLine: { show: false } },
    series: [
      { name: "Records added", type: "bar", barMaxWidth: 14, barGap: "15%", data: vs.map((v) => ({ value: v.added, v })), itemStyle: { color: T.pal.context, borderRadius: [4, 4, 0, 0] } },
      { name: "New listings that arrived", type: "bar", barMaxWidth: 14, data: vs.map((v) => ({ value: arrivedOn.get(v.day) || 0, v })), itemStyle: { color: T.pal.complete, borderRadius: [4, 4, 0, 0] },
        label: { show: true, position: "top", color: T.muted, fontSize: 11, formatter: (p) => (p.value >= Math.max(20, total * 0.15) ? n(p.value) : "") } },
    ],
    tooltip: {
      ...base().tooltip, trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: T.border, opacity: 0.3 } },
      formatter: (ps) => {
        const v = ps[0].data.v;
        return `<div class="tip"><div class="tip-title">Version of ${esc(fmtDay(v.day))}</div><div class="tip-sub">${esc(n(v.records))} records in the list</div>${tipRow(T.pal.context, n(v.added), "records added")}${tipRow(T.pal.complete, n(arrivedOn.get(v.day) || 0), "new listings arrived")}${tipRow(null, n(v.removed), "removed")}${tipRow(null, n(v.reissued), "given a new EU ID")}${tipRow(null, n(v.changed), "changed")}</div>`;
      },
    },
  }, true);
  table("v-versions", ["First day", "Records", "Added", "Removed", "New EU ID", "Changed", "New listings that arrived"],
    DATA.versions.map((v) => [v.day, n(v.records), v.added === null ? "–" : n(v.added), v.removed === null ? "–" : n(v.removed), v.reissued === null ? "–" : n(v.reissued), v.changed === null ? "–" : n(v.changed), n(arrivedOn.get(v.day) || 0)]), [1, 2, 3, 4, 5, 6]);
}

// --- wiring --------------------------------------------------------------------------------------

function update() {
  writeHash();
  renderFilters();
  const acts = selected();
  renderKpis(acts);
  renderOutcome(acts);
  renderTimeline(acts);
  renderKm(acts);
  renderBacklog(acts);
  renderProgramme();
  renderVersions(acts);
  for (const [id, c] of Object.entries(charts)) {
    const label = $("#" + id.replace("c-", "t-"));
    if (label) c.getDom().setAttribute("aria-label", label.textContent);
  }
}

function redrawAll() {
  T = theme();
  for (const id of Object.keys(charts)) { charts[id].dispose(); delete charts[id]; }
  update();
}

function wire() {
  for (const b of document.querySelectorAll("[data-regime]")) b.addEventListener("click", () => { state.regime = b.dataset.regime; state.programme = "all"; update(); });
  $("#f-programme").addEventListener("change", (e) => { state.programme = e.target.value; update(); });
  $("#f-period").addEventListener("change", (e) => { state.period = e.target.value; update(); });
  $("#f-reset").addEventListener("click", () => { Object.assign(state, { regime: "eu", programme: "all", period: "all" }); update(); });
  let pending = 0;
  addEventListener("resize", () => { cancelAnimationFrame(pending); pending = requestAnimationFrame(() => Object.values(charts).forEach((c) => c.resize())); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", redrawAll);
  addEventListener("hashchange", () => { readHash(); update(); });
}

async function main() {
  try {
    const [summary, acts, versions] = await Promise.all(["summary", "acts", "versions"].map(async (f) => {
      const r = await fetch(`data/${f}.json`, { cache: "no-cache" });
      if (!r.ok) throw new Error(`data/${f}.json: ${r.status}`);
      return r.json();
    }));
    DATA = { summary, acts, versions, periods: periods(acts, summary.as_of) };
  } catch (err) {
    $("#freshness").replaceChildren(el("span", { class: "color-fg-danger" },
      "The data could not be loaded, so no number is shown rather than a wrong one. Try again, or read the ", el("a", { href: "acts.html" }, "list of acts"), "."));
    $("#groups").hidden = true;
    $("#filters").hidden = true;
    return;
  }
  const sel = $("#f-period");
  for (const p of DATA.periods) sel.append(el("option", { value: p.value }, p.label));
  readHash();
  T = theme();
  wire();
  renderFreshness();
  update();
  const part = document.getElementById(location.hash.slice(1));
  if (part) part.scrollIntoView(); // the charts have pushed it down
}

main();
