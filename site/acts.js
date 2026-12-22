/* The list of acts: filters and orders the rows that are already in the page. The choice is kept in the
   address, so a view can be shared. Without this script every act is shown. */
"use strict";

{
  const $ = (sel) => document.querySelector(sel);
  const body = $("#acts-table tbody");
  const rows = [...body.rows];
  const tabs = [...document.querySelectorAll(".filter-tab")];
  const state = { kind: "waiting", programme: "", q: "", sort: "published" };

  function read() {
    const p = new URLSearchParams(location.hash.slice(1));
    const kind = p.get("status");
    state.kind = tabs.some((t) => t.dataset.kind === kind) ? kind : "waiting";
    state.programme = p.get("programme") || "";
    state.q = p.get("q") || "";
    state.sort = ["days", "missing"].includes(p.get("sort")) ? p.get("sort") : "published";
    $("#act-programme").value = state.programme;
    $("#act-search").value = state.q;
    $("#act-sort").value = state.sort;
  }

  function write() {
    const p = new URLSearchParams();
    if (state.kind !== "waiting") p.set("status", state.kind);
    if (state.programme) p.set("programme", state.programme);
    if (state.q) p.set("q", state.q);
    if (state.sort !== "published") p.set("sort", state.sort);
    history.replaceState(null, "", p.size ? "#" + p : location.pathname + location.search);
  }

  function show() {
    const q = state.q.trim().toLowerCase();
    const fits = rows.filter((r) => (!state.programme || r.dataset.programme === state.programme) && (!q || r.dataset.words.includes(q)));
    const per = (kind) => fits.filter((r) => r.dataset.kind === kind).length;
    // a search looks for one act, so it goes to the status that has it
    if (q && !per(state.kind)) state.kind = (tabs.find((t) => per(t.dataset.kind)) || { dataset: state }).dataset.kind;
    for (const t of tabs) {
      t.setAttribute("aria-pressed", t.dataset.kind === state.kind);
      t.querySelector(".Counter").textContent = per(t.dataset.kind);
    }
    const shown = fits.filter((r) => r.dataset.kind === state.kind);
    const key = state.sort;
    shown.sort((a, b) => (key === "published" ? 0 : b.dataset[key] - a.dataset[key]) || b.dataset.published.localeCompare(a.dataset.published) || rows.indexOf(a) - rows.indexOf(b));
    body.replaceChildren(...shown);
    $("#acts-empty").hidden = shown.length > 0;
    $("#acts-table").hidden = !shown.length;
    $("#acts-count").textContent = `${shown.length} ${shown.length === 1 ? "act" : "acts"} shown`;
    write();
  }

  for (const t of tabs) t.addEventListener("click", () => { state.kind = t.dataset.kind; show(); });
  $("#act-search").addEventListener("input", (e) => { state.q = e.target.value; show(); });
  $("#act-programme").addEventListener("change", (e) => { state.programme = e.target.value; show(); });
  $("#act-sort").addEventListener("change", (e) => { state.sort = e.target.value; show(); });
  addEventListener("hashchange", () => { read(); show(); });
  $("#acts-tools").hidden = false;
  read();
  show();
}
