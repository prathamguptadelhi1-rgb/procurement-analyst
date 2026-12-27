export default function ({ data, parentElement, setTriggerValue }) {
  const el = parentElement.querySelector("#p");
  const me = (el._me ??= { sort: {} });
  const go = (what) => setTriggerValue("go", { ...what, n: Date.now() });
  if (!data?.page) {
    if (el.matches(":popover-open")) el.hidePopover();
    me.key = null;
    return;
  }
  if (me.key === data.key) return;
  me.key = data.key;
  const d = data.page;
  const shut = () => { el.hidePopover(); go({ close: true }); };

  const copy = h("button", { type: "button", onclick: async () => {
    try { await navigator.clipboard.writeText(d.brief); copy.textContent = "Copied"; } catch { copy.textContent = "Couldn't copy"; }
    setTimeout(() => (copy.textContent = "Copy as a message"), 1800);
  } }, "Copy as a message");
  el.setAttribute("aria-label", d.title);
  el.replaceChildren(
    h("div", { class: "top" }, data.back ? h("button", { type: "button", onclick: () => go({ back: true }) }, "Back") : "", h("span"),
      d.vendor ? h("button", { type: "button", onclick: (e) => { e.currentTarget.disabled = true; go({ spoke: d.vendor }); } }, d.since ? "I spoke to them again" : "I spoke to them") : "", d.brief ? copy : "",
      h("button", { type: "button", class: "x", "aria-label": "Close", title: "Close (Esc)", onclick: shut }, "×")),
    h("h1", { tabindex: -1 }, d.title), h("p", { class: "sub" }, d.sub),
    h("dl", {}, d.facts.map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v)))),
    ...d.say.map((t) => h("p", { class: "line" }, t)),
    d.since ? h("section", { class: "since" }, h("h2", {}, d.since.title), ...d.since.say.map((t) => h("p", { class: "line" }, t)),
      d.since.table ? drawTable(d.since.table, { sort: me.sort, id: "since" + d.title }, go) : "") : "",
    d.spots?.length ? chart(d) : "",
    ...d.tables.map((t, i) => h("section", {}, h("h2", {}, t.title), drawTable(t, { sort: me.sort, id: d.kind + d.title + i }, go))));
  if (!el.matches(":popover-open")) el.showPopover();
  el.scrollTop = 0;
  el.querySelector("h1").focus({ preventScroll: true });
  el.onkeydown = (e) => { if (e.key === "Escape") { e.stopPropagation(); shut(); } };

  // every comparable purchase: when, at what price, how big, and from whom
  function chart(d) {
    const W = 520, H = 210, L = 58, R = 12, T = 12, B = 26;
    const xs = d.spots.map((s) => (d.dated ? (s[0] ? Date.parse(s[0]) : null) : s[0])), ps = d.spots.map((s) => s[1]);
    const known = xs.filter((x) => x != null);
    let [x0, x1] = [Math.min(...known), Math.max(...known)], [p0, p1] = [Math.min(...ps), Math.max(...ps)];
    if (x0 === x1) (x0 -= 1), (x1 += 1);
    const pad = (p1 - p0) * 0.08 || p1 * 0.05;
    p0 -= pad; p1 += pad;
    const big = Math.max(...d.spots.map((s) => s[2]));
    const X = (x) => L + ((x - x0) / (x1 - x0)) * (W - L - R), Y = (p) => T + ((p1 - p) / (p1 - p0)) * (H - T - B);
    const note = h("p", { class: "note", "aria-live": "polite" }, `Each dot is a purchase, larger for bigger orders. Red is bought abroad. A ring marks one that cost more than ${d.dated ? "you had already paid" : "a comparable order"}.`);
    const plain = note.textContent;
    const c = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Prices paid for ${d.title}, from ${price(Math.min(...ps))} to ${price(Math.max(...ps))}` });
    for (let i = 0; i <= 3; i++) {
      const p = p0 + ((p1 - p0) * i) / 3, y = Y(p), t = svg("text", { x: L - 8, y: y + 4, "text-anchor": "end" });
      t.textContent = price(p);
      c.append(svg("line", { x1: L, x2: W - R, y1: y, y2: y, class: "grid" }), t);
    }
    if (d.dated) for (const [x, a] of [[x0, "start"], [x1, "end"]]) {
      const t = svg("text", { x: X(x), y: H - 6, "text-anchor": a });
      t.textContent = new Date(x).toLocaleDateString("en-GB", { month: "short", year: "numeric" });
      c.append(t);
    }
    d.spots.forEach((s, i) => {
      if (xs[i] == null) return;
      c.append(svg("circle", { cx: X(xs[i]), cy: Y(s[1]), r: 3 + 7 * Math.sqrt(s[2] / big), class: `${s[4] ? "abroad" : ""}${s[5] ? " over" : ""}`,
        onmouseenter: () => (note.textContent = `${s[3]}: ${price(s[1])} for ${group(s[2])}${d.dated ? `, ${day(s[0])}` : ""}`), onmouseleave: () => (note.textContent = plain) }));
    });
    return h("figure", {}, c, note);
  }
}
