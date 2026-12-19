/* The feed page: reads feed.xml, the same file feed readers get, and lists its entries. Text from the
   feed goes into the page through textContent only. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const MONTH = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
const state = { kind: "all", entries: [] };

function el(tag, attrs = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) k === "class" ? (node.className = v) : node.setAttribute(k, v);
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined) node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  return node;
}

function parse(xml, base) {
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  if (doc.querySelector("parsererror")) throw new Error("feed.xml is not valid XML");
  const text = (node, name) => (node.getElementsByTagName(name)[0] || {}).textContent || "";
  const entries = [...doc.getElementsByTagName("entry")].map((e) => {
    const link = [...e.getElementsByTagName("link")].find((l) => (l.getAttribute("rel") || "alternate") === "alternate");
    const id = text(e, "id");
    return {
      kind: id.includes(":stalled:") ? "stalled" : "new",
      title: text(e, "title"),
      summary: text(e, "summary"),
      updated: text(e, "updated"),
      href: link ? new URL(link.getAttribute("href"), base).href : null,
    };
  });
  return { updated: text(doc.documentElement, "updated"), entries };
}

function render() {
  const shown = state.entries.filter((e) => state.kind === "all" || e.kind === state.kind);
  $("#feed-count").textContent = String(shown.length);
  const list = $("#feed-list");
  if (!shown.length) {
    list.replaceChildren(el("li", { class: "Box-row color-fg-muted" }, "No announcements of this kind."));
    return;
  }
  const rows = [];
  let month = null;
  for (const e of shown) {
    const when = new Date(e.updated);
    const m = MONTH.format(when);
    if (m !== month) {
      month = m;
      rows.push(el("li", { class: "Box-row feed-month" }, m));
    }
    const label = e.kind === "stalled"
      ? el("span", { class: "Label Label--severe" }, "Stalled")
      : el("span", { class: "Label Label--accent" }, "New act");
    const title = e.href ? el("a", { class: "feed-title", href: e.href }, e.title) : el("span", { class: "feed-title" }, e.title);
    rows.push(el("li", { class: "Box-row feed-entry" },
      el("div", { class: "feed-meta" }, label, el("time", { datetime: e.updated }, DAY.format(when))),
      el("div", {}, title, el("p", { class: "feed-summary" }, e.summary))));
  }
  list.replaceChildren(...rows);
}

async function main() {
  const url = new URL("feed.xml", location.href);
  $("#feed-url").value = url.href;
  $("#feed-copy").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(url.href); $("#feed-copy").textContent = "Copied"; }
    catch { $("#feed-url").select(); }
    setTimeout(() => { $("#feed-copy").textContent = "Copy"; }, 1500);
  });
  for (const b of document.querySelectorAll("[data-kind]")) b.addEventListener("click", () => {
    state.kind = b.dataset.kind;
    for (const x of document.querySelectorAll("[data-kind]")) {
      x.setAttribute("aria-pressed", x === b);
      x.classList.toggle("selected", x === b);
    }
    render();
  });
  try {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(`feed.xml: ${r.status}`);
    const feed = parse(await r.text(), url);
    state.entries = feed.entries.sort((a, b) => b.updated.localeCompare(a.updated));
    const news = state.entries.filter((e) => e.kind === "new").length;
    $("#feed-updated").textContent = `Updated ${DAY.format(new Date(feed.updated))} · ${news} new acts and ${state.entries.length - news} stalled ones announced`;
    render();
  } catch (err) {
    $("#feed-updated").textContent = "The feed could not be read here.";
    $("#feed-list").replaceChildren(el("li", { class: "Box-row" }, "Open ", el("a", { href: "feed.xml" }, "feed.xml"), " directly, or try again."));
  }
}

main();
