// Small helpers shared by the page and the side panel. Text from the file is only ever set as text, never as HTML.
const h = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "style") Object.assign(e.style, v);
    else if (k === "class") e.className = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat().filter((k) => k != null && k !== false));
  return e;
};
const svg = (tag, props = {}, ...kids) => {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props)) k.startsWith("on") ? e.addEventListener(k.slice(2), v) : e.setAttribute(k, v);
  e.append(...kids);
  return e;
};
const group = (n) => { // 1234567 -> 12,34,567
  const s = Math.round(Math.abs(n)).toString();
  return s.length <= 3 ? s : s.slice(0, -3).replace(/\B(?=(\d\d)+$)/g, ",") + "," + s.slice(-3);
};
const inr = (x, d = 2) => {
  if (x == null) return "–";
  const a = Math.abs(x), m = x < 0 ? "-" : "";
  if (a >= 1e7) return `${m}₹${(a / 1e7).toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d })} Cr`;
  if (a >= 1e5) return `${m}₹${(a / 1e5).toFixed(d)} L`;
  return `${m}₹${group(a)}`;
};
const price = (x) => (x == null ? "–" : x < 1000 ? `₹${x.toFixed(2)}` : inr(x));
const day = (s) => (s ? new Date(s + "T00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "–");
const show = {
  text: (v) => v ?? "–", wide: (v) => v ?? "", num: (v) => (v == null ? "–" : group(v)), pct: (v) => (v == null ? "–" : `${v < 1 && v > 0 ? "<1" : Math.round(v)}%`),
  money: (v) => (v ? inr(v) : "–"), bar: (v) => inr(v), price, date: day,
  signed: (v) => (v > 0 ? "+" : "") + inr(v), change: (v) => (v == null ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(Math.abs(v) < 10 ? 1 : 0)}%`),
};
const PAGE = 40;

// A sortable table. Rows open things; long tables grow on request.
function drawTable(t, memory, go) {
  const m = (memory.sort ??= {}), id = memory.id;
  const mine = (m[id] ??= { by: -1, up: false, shown: PAGE });
  if (!t.rows.length) return h("p", { class: "quiet" }, t.empty);
  const top = t.cols.map((c, j) => (c.kind === "bar" ? Math.max(...t.rows.map((r) => r[j] || 0), 1e-9) : 0));
  const box = h("div", { class: "scroll" });
  const draw = (focus) => {
    let order = t.rows.map((_, i) => i);
    if (mine.by >= 0) {
      const j = mine.by, s = mine.up ? 1 : -1;
      order.sort((a, b) => {
        const x = t.rows[a][j], y = t.rows[b][j];
        if (x == null || y == null) return (x == null) - (y == null);
        return s * (typeof x === "number" ? x - y : String(x).localeCompare(String(y)));
      });
    }
    const head = h("tr", {}, t.cols.map((c, j) => h("th", { class: c.kind, scope: "col", "aria-sort": mine.by === j ? (mine.up ? "ascending" : "descending") : null },
      h("button", { type: "button", title: c.help || null, "data-j": j, onclick: () => {
        mine.by === j ? (mine.up = !mine.up) : ((mine.by = j), (mine.up = ["text", "wide"].includes(c.kind)));
        draw(j);
      } }, c.label, h("i", { "aria-hidden": "true" }, mine.by === j ? (mine.up ? "▴" : "▾") : "")))));
    const rows = order.slice(0, mine.shown).map((i) => {
      const open = t.open?.[i], pick = open && (() => go({ open }));
      return h("tr", open ? { class: "pick", tabindex: 0, onclick: () => !String(getSelection()) && pick(), onkeydown: (e) => e.key === "Enter" && pick() } : {},
        t.cols.map((c, j) => {
          const v = t.rows[i][j], s = show[c.kind](v);
          return h("td", { class: c.kind, title: c.kind === "text" && String(s).length > 34 ? s : null },
            c.kind === "bar" ? [h("b", {}, s), h("span", { class: "track" }, h("i", { style: { width: `${Math.max(0, (v / top[j]) * 100)}%` } }))] : s);
        }));
    });
    const left = order.length - mine.shown;
    box.replaceChildren(h("table", {}, h("thead", {}, head), h("tbody", {}, rows)),
      left > 0 ? h("button", { type: "button", class: "more", onclick: () => { mine.shown += 200; draw(); } }, `Show ${Math.min(left, 200)} more of ${group(order.length)}`) : "",
      left <= 0 && t.more ? h("p", { class: "quiet" }, `${group(t.more)} smaller ones aren't shown. Search finds the larger items, and the Excel report has all of them.`) : "");
    if (focus != null) box.querySelector(`[data-j="${focus}"]`)?.focus();
  };
  draw();
  return box;
}
