export default function ({ data, parentElement, setTriggerValue }) {
  const root = parentElement.querySelector("#w");
  const me = (root._me ??= { tab: "todo", blocks: new Map(), sort: {} });
  const go = (what) => setTriggerValue("go", { ...what, n: Date.now() });
  if (me.version === data.version) return;
  const first = !me.version;
  me.version = data.version;
  me.data = data;

  if (first) {
    me.parts = Object.fromEntries(["title", "tools", "trend", "map", "tabs", "body"].map((k) => [k, h("div", { class: k })]));
    const { title, tools, trend, map, tabs, body } = me.parts;
    root.replaceChildren(h("div", { class: "head" }, title, h("div", {}, tools, trend)), map, tabs, body);
    // "/" jumps to search from anywhere on the page
    me.keys = (e) => {
      const at = e.composedPath()[0];
      if (e.key === "/" && !/^(INPUT|TEXTAREA|SELECT)$/.test(at.tagName) && !at.isContentEditable) { e.preventDefault(); me.search?.focus(); }
    };
    document.addEventListener("keydown", me.keys);
  }
  const { title, tools, trend, map, tabs, body } = me.parts;

  // ── headline and search ────────────────────────────────────────────────
  const typed = me.search?.value ?? "";
  title.replaceChildren(h("h1", {}, data.headline), h("p", { class: "sub" }, data.sub),
    h("p", { class: "trust" }, h("button", { type: "button", onclick: () => pickTab("checks", true) }, data.trust)));
  tools.replaceChildren(searchBox(typed));

  function searchBox(value) {
    const kinds = { vendor: "Vendor", item: "Item", category: "Category" };
    let hits = [], at = 0;
    const list = h("ul", { role: "listbox", id: "hits", hidden: true });
    const input = h("input", { type: "search", value, placeholder: "Find a vendor, item or category", "aria-label": "Find a vendor, item or category", role: "combobox",
      "aria-controls": "hits", "aria-expanded": "false", autocomplete: "off", spellcheck: "false",
      oninput: () => { at = 0; look(); }, onfocus: () => input.value && look(), onblur: () => setTimeout(close, 150),
      onkeydown: (e) => {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); at = (at + (e.key === "ArrowDown" ? 1 : -1) + hits.length) % (hits.length || 1); paint(); }
        else if (e.key === "Enter" && hits[at]) choose(hits[at]);
        else if (e.key === "Escape") { input.value = ""; close(); }
      } });
    const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); };
    const choose = (x) => { input.value = ""; close(); input.blur(); go({ open: [x[0], x[3] ?? x[1]] }); };
    const look = () => {
      const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
      hits = !words.length ? [] : data.find.map((x) => {
        const name = `${x[1]} ${x[4] ?? ""}`.toLowerCase();
        return words.every((w) => name.includes(w)) ? [x, (name.startsWith(words[0]) ? 2 : name.includes(" " + words[0]) ? 1 : 0)] : null;
      }).filter(Boolean).sort((a, b) => b[1] - a[1] || b[0][2] - a[0][2]).slice(0, 9).map((x) => x[0]);
      paint();
    };
    const paint = () => {
      list.hidden = !input.value.trim();
      input.setAttribute("aria-expanded", String(!list.hidden));
      list.replaceChildren(...(hits.length ? hits.map((x, i) => h("li", { role: "option", "aria-selected": String(i === at), onmousedown: (e) => { e.preventDefault(); choose(x); } },
        h("span", {}, x[1]), h("small", {}, kinds[x[0]]), h("b", {}, inr(x[2], 1)))) : [h("li", { class: "none" }, "Nothing by that name")]));
    };
    me.search = input;
    return h("div", { class: "search" }, input, h("kbd", { "aria-hidden": "true" }, "/"), list);
  }

  // ── months, grouped by quarter: pick one to see only that ──────────────
  trend.replaceChildren();
  if (data.trend.length > 1) {
    const high = Math.max(...data.trend.map((t) => t[1]), 1);
    const names = new Map(data.periods.map(([k, n]) => [k, n]));
    const groups = new Map();
    for (const t of data.trend) (groups.get(t[2]) ?? groups.set(t[2], []).get(t[2])).push(t);
    trend.append(...[...groups].map(([k, ms]) => h("button", { type: "button", "aria-pressed": String(data.period === k), class: data.period != null && data.period !== k ? "dim" : "",
      style: { flexGrow: ms.length }, title: ms.map((t) => `${t[0]}: ${inr(t[1])}`).join("\n"), onclick: () => go({ period: data.period === k ? null : k }) },
      h("span", { class: "bars" }, ms.map((t) => h("i", { style: { height: `${Math.max(2, (Math.max(t[1], 0) / high) * 100)}%` } }))),
      h("span", { class: "when" }, names.get(k) ?? ms[0][0]))));
  }

  // ── the map: what you buy above, who you buy it from below ─────────────
  if (first) {
    me.stage = h("div", { class: "stage" });
    me.crumb = h("p", { class: "crumb" });
    map.append(me.crumb, me.stage);
  }
  const zoom = (name) => {
    const total = data.map.reduce((a, c) => a + c.value, 0) || 1;
    let x = 0, from = 0, wide = 1;
    const spots = data.map.map((c) => { const s = { c, x: x / total, w: c.value / total }; x += c.value; if (c.name === name) (from = s.x), (wide = s.w); return s; });
    const seen = new Set();
    const put = (key, make, left, width, row) => {
      seen.add(key);
      let e = me.blocks.get(key);
      if (!e) { e = make(); me.blocks.set(key, e); me.stage.append(e); }
      const l = ((left - from) / wide) * 100, w = (width / wide) * 100;
      e.style.left = `${l}%`;
      e.style.width = `${w}%`;
      const off = l > 99.9 || l + w < 0.1;
      e.toggleAttribute("inert", off);
      e.dataset.row = row;
      return e;
    };
    spots.forEach((s, i) => {
      const share = s.w * 100;
      const e = put("c:" + s.c.name, () => h("button", { type: "button", class: "block cat" }), s.x, s.w, 0);
      e.className = `block cat s${s.c.rest ? 9 : Math.min(i, 9)}`;
      e.title = `${s.c.name}: ${inr(s.c.value)}, ${share.toFixed(share < 10 ? 1 : 0)}% of spend`;
      e.replaceChildren(h("span", { class: "n" }, s.c.name), h("span", { class: "a" }, inr(s.c.value, 1)));
      e.onclick = s.c.rest ? () => pickTab("categories", true) : () => { const to = data.category === s.c.name ? null : s.c.name; zoom(to); go({ category: to }); };
      let y = s.x;
      const sum = s.c.vendors.reduce((a, v) => a + v.value, 0) || 1;
      for (const v of s.c.vendors) {
        const w = (s.w * v.value) / sum;
        const b = put(`v:${s.c.name}:${v.name}:${v.abroad}`, () => h("button", { type: "button" }), y, w, 1);
        b.className = `block ven${v.abroad ? " abroad" : ""}${v.rest ? " rest" : ""}`;
        b.title = `${v.name}: ${inr(v.value)}, ${Math.round((v.value / sum) * 100)}% of ${s.c.name}${v.abroad ? ", bought abroad" : ""}`;
        b.tabIndex = name === s.c.name ? 0 : -1;
        b.replaceChildren(h("span", { class: "n" }, v.name), h("span", { class: "a" }, inr(v.value, 1)));
        b.onclick = v.rest ? null : () => go({ open: ["vendor", v.name] });
        y += w;
      }
    });
    for (const [k, e] of me.blocks) if (!seen.has(k)) { e.remove(); me.blocks.delete(k); }
    me.crumb.replaceChildren(name ? h("button", { type: "button", onclick: () => { zoom(null); go({ category: null }); } }, "All categories") : "",
      name ? h("span", {}, name) : h("span", {}, "What you buy is on top, who you buy it from is below. Wider means more money. ", h("em", {}, "Red"), " is bought abroad. Pick a category to look inside."),
      data.period == null ? "" : h("span", { class: "only" }, `${new Map(data.periods).get(data.period)} only`, h("button", { type: "button", onclick: () => go({ period: null }) }, "Show the whole period")));
  };
  zoom(data.category);

  // ── views ──────────────────────────────────────────────────────────────
  const pickTab = (id, scroll) => { me.tab = id; drawTabs(); drawBody(); if (scroll) tabs.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); };
  const done = new Set(data.done);
  function drawTabs() {
    const list = data.tabs;
    tabs.setAttribute("role", "tablist");
    tabs.replaceChildren(...list.map((t, i) => h("button", { type: "button", role: "tab", "aria-selected": String(t.id === me.tab), tabindex: t.id === me.tab ? 0 : -1,
      onclick: () => pickTab(t.id), onkeydown: (e) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (step) { pickTab(list[(i + step + list.length) % list.length].id); tabs.querySelector('[aria-selected="true"]').focus(); }
      } }, t.name, t.todo && h("span", { class: "count" }, String(t.todo.filter((a) => !done.has(a.id)).length)))));
  }
  function drawBody() {
    const t = data.tabs.find((x) => x.id === me.tab) ?? data.tabs[0];
    if (t.todo) return body.replaceChildren(todo(t));
    body.replaceChildren(...(t.say?.length ? [say(t.say)] : []), ...t.tables.map((x, i) => h("section", {}, x.title && h("h2", {}, x.title), x.say && say(x.say),
      drawTable(x, { sort: me.sort, id: `${t.id}${i}` }, go))));
  }
  const say = (lines) => h("div", { class: "say" }, lines.map((l) => h("p", {}, l)));

  // a vendor we've spoken to, and what its prices did next
  function spoken(a) {
    const when = h("input", { type: "date", value: a.on, max: data.today, min: "1990-01-01", "aria-label": `Day you spoke to ${a.vendor}` });
    let wait;
    const save = () => { clearTimeout(wait); if (when.value && when.validity.valid && when.value !== a.on) go({ spoke: a.vendor, on: when.value, instead_of: a.id }); };
    when.onchange = () => { clearTimeout(wait); wait = setTimeout(save, 1200); };  // typing a date passes through several others
    when.onblur = save;
    when.onkeydown = (e) => e.key === "Enter" && save();
    const drop = h("button", { type: "button", onclick: () => {
      if (drop.dataset.sure) return go({ unspoke: a.id });
      drop.dataset.sure = 1;
      drop.textContent = "Remove this note?";
      setTimeout(() => { delete drop.dataset.sure; drop.textContent = "Remove"; }, 3500);
    } }, "Remove");
    return h("li", { class: `spoke ${a.state}` },
      h("div", {}, h("button", { type: "button", class: "job", onclick: () => go({ open: a.open }) }, h("span", { class: "do" }, a.vendor), h("span", { class: "why" }, a.line),
        a.others && h("span", { class: "why" }, a.others)), h("p", { class: "noted" }, h("label", {}, "Spoke on ", when), drop)),
      a.worth == null ? "" : h("span", { class: "worth" }, h("b", {}, inr(a.worth, 1)), h("small", {}, a.what)));
  }

  function todo(t) {
    const all = t.todo;
    const follow = t.spoken.length ? [h("h2", {}, "Spoken to"), t.note ? h("p", { class: "result" }, t.note) : "", h("ol", {}, t.spoken.map(spoken))] : "";
    const small = t.small ? h("p", { class: "quiet" }, t.small) : "";
    if (!all.length && !t.spoken.length) return h("p", { class: "quiet" }, "Nothing stands out. No order cost more than a comparable one, no price rose, and no line looks entered twice.");
    const row = (a) => {
      const box = h("input", { type: "checkbox", "aria-label": a.vendor ? `I've spoken to ${a.vendor}` : `Done: ${a.do}`, title: a.vendor ? "Tick once you've spoken to them" : "Tick when done" });
      box.checked = done.has(a.id);
      box.onchange = a.vendor ? () => { box.disabled = true; go({ spoke: a.vendor }); } : () => { box.checked ? done.add(a.id) : done.delete(a.id); go({ done: [a.id, box.checked] }); drawTabs(); drawBody(); };
      return h("li", { class: done.has(a.id) ? "done" : "" }, h("label", { class: "tick" }, box),
        h("button", { type: "button", class: "job", onclick: () => go({ open: a.open }) }, h("span", { class: "do" }, a.do), h("span", { class: "why" }, a.why)),
        h("span", { class: "worth" }, h("b", {}, inr(a.worth, 1)), h("small", {}, a.what)));
    };
    const open = all.filter((a) => !done.has(a.id)), money = open.filter((a) => !a.risk), risk = open.filter((a) => a.risk), over = all.filter((a) => done.has(a.id));
    const shown = me.allJobs ? money : money.slice(0, 12);
    return h("div", { class: "todo" },
      money.some((a) => a.vendor) ? h("p", { class: "hint" }, "Tick a vendor once you've spoken to them. From then on, this page tracks what their prices do.") : "",
      money.length ? h("ol", {}, shown.map(row)) : "",
      money.length > shown.length ? h("button", { type: "button", class: "more", onclick: () => { me.allJobs = true; drawBody(); } }, `Show ${money.length - shown.length} more`) : "",
      follow,
      risk.length ? [h("h2", {}, "Relying on one vendor"), h("ol", {}, risk.map(row))] : "",
      over.length ? [h("h2", {}, "Done"), h("ol", {}, over.map(row))] : "",
      h("p", { class: "quiet" }, "Largest first. One item can appear for two reasons, so these amounts don't add up to one saving."), small);
  }
  drawTabs();
  drawBody();
  return () => { if (!root.isConnected) document.removeEventListener("keydown", me.keys); };
}
