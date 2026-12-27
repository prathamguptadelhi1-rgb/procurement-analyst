"""Sourcing Intelligence Hub: the site. Reading and arithmetic live in sourcing/, what the page looks like in web/."""
import datetime as dt
import time
import uuid
from pathlib import Path

import streamlit as st

from sourcing import findings, screen, store
from sourcing.analyse import analyse, new_talk, prepare, redate
from sourcing.clean import combine, survey, usable
from sourcing.columns import FIELDS, REQUIRED, label
from sourcing.export_excel import build_excel
from sourcing.export_ppt import build_presentation
from sourcing.numbers import inr
from sourcing.read import UnreadableFile, read_file
from sourcing.sample import TALKS, sample_register

HERE = Path(__file__).parent
KINDS = ["csv", "txt", "tsv", "xlsx", "xlsm", "xlsb", "xls", "ods"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"

st.set_page_config(page_title="Sourcing Intelligence Hub", layout="wide", initial_sidebar_state="collapsed")
st.html(HERE / "style.css")
ss = st.session_state


def web(*names):
    return "\n".join((HERE / "web" / n).read_text(encoding="utf-8") for n in names)


WORK = st.components.v2.component("sourcing_workspace", html="<div id='w'></div>", css=web("common.css", "workspace.css"), js=web("common.js", "workspace.js"))
PANEL = st.components.v2.component("sourcing_panel", html="<aside id='p' popover='manual' role='dialog'></aside>", css=web("common.css", "panel.css"),
                                   js=web("common.js", "panel.js"))


# ── opening registers ─────────────────────────────────────────────────────────
def close():
    for k in ("key", "files", "found", "use", "maps", "fill", "done", "report", "lines", "cache", "rev", "category", "period", "open", "talks", "keep"):
        ss.pop(k, None)


def open_files(files, keep=True):
    """Read files once and work everything out. It all stays in this visitor's session."""
    key = store.digest(files)
    if ss.get("key") == key:
        return
    sheets = []
    for name, data in files:
        try:
            got = read_file(data, name)
        except UnreadableFile as e:
            raise UnreadableFile(f"{name}: {e}" if len(files) > 1 else str(e)) from e
        if len(files) > 1:
            for s in got:
                s.name = Path(name).stem + ("" if len(got) == 1 else f", {s.name}")
        sheets += got
    found = survey(sheets)
    close()
    old = store.about(key) or {}
    maps = {}
    for s, m, _, _ in found:
        known = None if s.df.empty else store.columns(s.df.columns)
        maps[s.name] = {f: c for f, c in (known or m).items() if c in s.df.columns}
    use = [s.name for s, _, u, _ in found if u]
    if not use:  # columns remembered from last time can make a sheet usable
        use = [s.name for s, _, _, why in found if usable(maps[s.name]) and why.startswith("No column")]
    names = {s.name for s, *_ in found}
    ss.update(key=key, files=[n for n, _ in files], found=found, maps=maps, use=[n for n in old.get("use", use) if n in names],
              fill=old.get("fill", False), done=set(old.get("done", [])), rev=0, keep=keep, talks=[])
    work_out()
    if keep:
        store.save(key, files, {"use": ss.use, "fill": ss.fill, "spend": spend(), "done": sorted(ss.done)})
        if store.folder():
            st.query_params["r"] = key


def spend():
    return float(ss.lines["value"].sum()) if ss.get("lines") is not None else None


def work_out():
    """Clean and judge the lines with the sheets and columns chosen now."""
    chosen = [(s, ss.maps[s.name]) for s, *_ in ss.found if s.name in ss.use and all(f in ss.maps[s.name] for f in REQUIRED)]
    ss.update(lines=None, cache={}, category=None, period=None, open=[], rev=ss.rev + 1)
    if chosen:
        df, rep = combine(chosen, ss.fill)
        rep.sheets = [(s.name, len(s.df), s.name in ss.use, "" if s.name in ss.use else why or "Switched off") for s, _, _, why in ss.found]
        ss.report = rep
        if not df.empty:
            ss.lines = prepare(df)


# ── conversations with vendors ────────────────────────────────────────────────
def remembers():
    """Are conversations kept on this computer? Not for the made-up register, and not on a site shared with others."""
    return bool(ss.keep and store.folder())


def my_talks():
    return store.talks() if remembers() else ss.talks


def change_talks(change):
    if remembers():
        store.put_talks(change)
    else:
        ss.talks[:] = change(ss.talks)  # in place, so the Reports menu sees it too


def log_talk(vendor, day=None, instead_of=None):
    """Note that we spoke to a vendor. instead_of: the note this one corrects, when only its date was wrong."""
    try:
        on = dt.date.fromisoformat(day) if day else dt.date.today()
    except ValueError:
        return
    if not dt.date(1990, 1, 1) <= on <= dt.date.today() or vendor not in set(ss.lines["vendor"]):
        return
    old = next((x for x in my_talks() if x["id"] == instead_of), None)
    t = (redate(ss.lines, vendor, old, on) if old else new_talk(ss.lines, vendor, on)) | {"id": old["id"] if old else uuid.uuid4().hex[:12]}
    change_talks(lambda ts: [x for x in ts if x["id"] != t["id"]] + [t])


def results(category=None, period=None):
    k = (category, period)
    if k not in ss.cache:
        ss.cache[k] = analyse(ss.lines, category, period)
    return ss.cache[k]


# ── what the page tells us ────────────────────────────────────────────────────
def heard(which):
    g = dict(ss[which].get("go") or {})
    if "done" in g:
        a, yes = g["done"]
        (ss.done.add if yes else ss.done.discard)(a)
        store.note(ss.key, done=sorted(ss.done))
    if vendor := g.get("spoke"):
        log_talk(vendor, g.get("on"), g.get("instead_of"))
    if gone := g.get("unspoke"):
        change_talks(lambda ts: [x for x in ts if x["id"] != gone])
    if "period" in g:
        ss.period = g["period"]
    if "category" in g:
        ss.category = g["category"]
    if g.get("close"):
        ss.open = []
    if g.get("back"):
        ss.open = ss.open[:-1]
    if target := g.get("open"):
        if target[0] == "category":
            ss.category, ss.open = target[1], []
        else:
            ss.open = (ss.open if which == "panel" else []) + [target]


@st.fragment
def desk():
    """The page itself. Only this part redraws when something is picked."""
    r, every = results(ss.category, ss.period), results(None, ss.period)
    if r.lines.empty:  # nothing of this category in this quarter
        ss.category = None
        r = every
    v = f"{ss.key}/{ss.rev}/{ss.category}/{ss.period}"
    if v not in ss.cache:
        ss.cache[v] = screen.workspace(ss.lines, r, every, ss.report, ss.category, ss.period, ss.done, v)
    talks = my_talks()
    said = "/".join(sorted(t["id"] + t["on"] for t in talks))
    if ss.cache.get("todo_for") != (v, said):  # only this view changes when a conversation is noted
        ss.cache.update(todo_for=(v, said), todo=screen.work_list(ss.lines, r, talks, remembers()))
    page = ss.cache[v]
    WORK(data=page | {"version": v + said, "tabs": [ss.cache["todo"], *page["tabs"]], "done": sorted(ss.done), "today": dt.date.today().isoformat()},
         key="work", on_go_change=lambda: heard("work"))
    page = None
    if ss.open:
        kind, name = ss.open[-1]
        page = screen.item_page(ss.lines, results(), name) if kind == "item" else screen.vendor_page(ss.lines, results(), name, talks)
        if page and ss.period is not None:
            page["sub"] += ". These figures cover the whole period, not just the quarter picked"
    PANEL(data={"page": page, "back": len(ss.open) > 1, "key": repr(ss.open) + v + said if page else None}, key="panel", on_go_change=lambda: heard("panel"))


# ── sheets, columns and files ─────────────────────────────────────────────────
def choose():
    """Say which sheets to use and which column is which."""
    with st.form("choose", border=False):
        names = [s.name for s, *_ in ss.found if not s.df.empty]
        use = st.multiselect("Sheets to use", names, default=[n for n in ss.use if n in names])
        layouts = {}
        for s, *_ in ss.found:  # sheets with the same columns are set together
            if not s.df.empty:
                layouts.setdefault(tuple(s.df.columns), []).append(s.name)
        picks, remember = {}, {}
        for n, (cols, sheets) in enumerate(sorted(layouts.items(), key=lambda kv: not any(x in ss.use for x in kv[1]))):
            if len(layouts) > 1:
                st.markdown(f"**Columns in {findings.listed([md(x) for x in sheets], 4)}**")
            grid = st.columns(4)
            mine = {}
            for i, f in enumerate(FIELDS):
                now = ss.maps[sheets[0]].get(f)
                c = grid[i % 4].selectbox(label(f) + (" (needed)" if f in REQUIRED else ""), cols, index=cols.index(now) if now in cols else None,
                                          placeholder="Not in this file", key=f"map_{ss.key}_{n}_{f}")
                if c:
                    mine[f] = c
            remember[cols] = mine
            for x in sheets:
                picks[x] = mine
        fill = st.checkbox("Fill names down", ss.fill, help="For files that write the vendor or category only on the first line of each group.")
        if st.form_submit_button("Update the figures", type="primary"):
            bad = [x for x in use if any(f not in picks.get(x, {}) for f in REQUIRED)]
            if not use:
                st.error("Pick at least one sheet.")
            elif bad:
                st.error(f"Pick the value and vendor columns for {findings.listed(bad)}.")
            else:
                ss.use, ss.fill = use, fill
                ss.maps = {x: picks.get(x, {}) for x in ss.maps}
                for cols, mine in remember.items():
                    store.columns(cols, mine)
                work_out()
                store.note(ss.key, use=ss.use, fill=ss.fill, spend=spend())
                st.rerun()


@st.dialog("Sheets and columns", width="large")
def choose_dialog():
    choose()


def md(t):
    """Text from the file, safe to put inside markdown."""
    return "".join("\\" + ch if ch in "\\`*_{}[]()#+-.!|<>~$:" else ch for ch in str(t))


def ago(t):
    d = int((time.time() - t) // 86400)
    return "today" if d <= 0 else "yesterday" if d == 1 else f"{d} days ago"


def saved_list():
    """Registers kept on this computer. One click opens them."""
    for key, a in store.recent()[:8]:
        if key == ss.get("key"):
            continue
        row = st.columns([6, 1], vertical_alignment="center")
        amount = f", {inr(a['spend'], 1)}" if a.get("spend") else ""
        if row[0].button(f"{md(findings.listed([Path(n).stem for n in a['names']], 2))}{amount}, opened {ago(a.get('opened', 0))}", key=f"open_{key}", type="tertiary"):
            ss.want = store.files(key)
            st.rerun()
        if row[1].button("Remove", key=f"drop_{key}", type="tertiary", help="Removes the copy kept by this site. Your own file isn't touched."):
            store.forget(key)
            st.rerun()


def upload(k):
    up = st.file_uploader("Purchase registers", type=KINDS, key=k, accept_multiple_files=True,
                          help="Add several files, such as one for each month, and they are read as one register. "
                          + ("Kept on this computer, so you can come back to it." if store.folder() else "Read in memory for this session, and not saved."))
    return [(f.name, f.getvalue()) for f in up or []]


def try_open(files, keep=True):
    try:
        with st.spinner("Reading the register…"):
            open_files(files, keep)
        return True
    except UnreadableFile as e:
        st.error(str(e))
        return False


# ── the page ──────────────────────────────────────────────────────────────────
if want := ss.pop("want", None):
    try_open(want)
elif not ss.get("key") and (r := st.query_params.get("r")) and (kept := store.files(r)):  # the page was reloaded
    try_open(kept)

if not ss.get("key"):
    st.html("<header class='top'>Sourcing Intelligence Hub</header><h1 class='lead'>See where your purchase money goes, and what to do about it.</h1>"
            "<p class='sub'>Upload a purchase register from SAP, Tally or Excel. You get a work list, ranked by rupees, and the evidence behind each line.</p>")
    if (files := upload("first")) and try_open(files):
        st.rerun()
    if store.recent():
        st.html("<h2 class='kept'>Open again</h2>")
        saved_list()
    if st.button("Try it with a made-up register"):
        if try_open([sample_register()], keep=False):
            for vendor, day in TALKS:
                log_talk(vendor, day)
        st.rerun()
    st.stop()

bar = st.container(horizontal=True, vertical_alignment="center", gap="small")
bar.html("<header class='top'>Sourcing Intelligence Hub</header>")
with bar.popover("Files", type="tertiary"):
    st.markdown(f"**Open now:** {md(findings.listed(ss.files))}")
    if ss.lines is not None and st.button("Change sheets or columns"):
        choose_dialog()
    if (files := upload(f"more_{ss.key}")) and try_open(files):
        st.rerun()
    saved_list()
    if st.button("Close this register"):
        close()
        st.query_params.clear()
        st.rerun()

if ss.lines is None:
    tables = [ss.maps[s.name] for s, *_ in ss.found if not s.df.empty]
    if not tables:
        st.error("No table found in this file. It needs a row of column names with purchase lines under it.")
        st.stop()
    if ss.use:
        st.error("The value column has no numbers in it. Pick another one below.")
    elif any(usable(m) for m in tables):
        st.warning("No sheet was picked automatically. Choose which ones to use below.")
    else:
        st.warning("We couldn't tell which columns hold the value and the vendor. Pick them below. This is only needed once for each kind of file."
                   if store.folder() else "We couldn't tell which columns hold the value and the vendor. Pick them below.")
    choose()
    st.stop()

with bar.popover("Reports", type="tertiary"):
    title = st.text_input("Title", value=f"Purchases in {findings.listed([Path(n).stem for n in ss.files], 2)}", key=f"title_{ss.key}")
    st.caption("Both cover the whole register, whatever is picked on the page.")
    whole, rep, done, talked, stem = results(), ss.report, ss.done, ss.talks, "".join(c if c.isalnum() or c in " -_" else "_" for c in title).strip() or "Sourcing analysis"
    kept = remembers()
    # Read at the moment of the click: jobs are ticked without this menu being drawn again.
    notes = lambda: (frozenset(done), store.talks() if kept else list(talked))  # noqa: E731
    st.download_button("Download Excel report", lambda: build_excel(whole, rep, title, *notes()), f"{stem}.xlsx", XLSX, on_click="ignore", width="stretch")
    st.download_button("Download slides", lambda: build_presentation(whole, title, *notes()), f"{stem}.pptx", PPTX, on_click="ignore", width="stretch")

desk()
