"""Remember registers between visits, on this computer only.

Off unless SOURCING_SAVE names a folder, which run.cmd does. A site shared on the internet must leave it off: anything saved
there would be on a server that other people use."""
import hashlib
import json
import os
import shutil
import time
from pathlib import Path


def folder():
    f = os.environ.get("SOURCING_SAVE", "").strip()
    return Path(f) if f else None


def digest(files):
    h = hashlib.sha256()
    for name, data in sorted(files):
        h.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()[:24]


def _put(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def save(key, files, about):
    if not (root := folder()):
        return
    d = root / key
    (d / "files").mkdir(parents=True, exist_ok=True)
    for i, (name, data) in enumerate(files):
        f = d / "files" / str(i)
        if not f.exists():
            f.write_bytes(data)
    note(key, names=[n for n, _ in files], **about)


def note(key, **about):
    """Add to what is remembered about one register."""
    if not (root := folder()) or not (root / key).is_dir():
        return
    f = root / key / "about.json"
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    _put(f, json.dumps(old | about | {"opened": time.time()}, ensure_ascii=False))


def about(key):
    root = folder()
    f = root / key / "about.json" if root and key.isalnum() else None
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f and f.exists() else None
    except ValueError:
        return None


def files(key):
    info, root = about(key), folder()
    return [(n, (root / key / "files" / str(i)).read_bytes()) for i, n in enumerate(info["names"])] if info else None


def recent():
    root = folder()
    if not root or not root.is_dir():
        return []
    found = [(d.name, about(d.name)) for d in root.iterdir() if d.is_dir()]
    return sorted([x for x in found if x[1]], key=lambda x: -x[1].get("opened", 0))


def forget(key):
    root = folder()
    if root and key.isalnum() and (root / key / "about.json").exists():
        shutil.rmtree(root / key)


def columns(layout, picks=None):
    """The columns chosen for a file layout, so next month's export with the same headings needs no setting up."""
    root = folder()
    if not root:
        return None
    f = root / "columns.json"
    try:
        known = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        known = {}
    k = hashlib.sha256("\x1f".join(map(str, layout)).encode()).hexdigest()[:24]
    if picks is not None:
        root.mkdir(parents=True, exist_ok=True)
        _put(f, json.dumps(known | {k: picks}, ensure_ascii=False))
    return known.get(k)


# ── conversations with vendors ────────────────────────────────────────────────
# Kept apart from any one register: the call happens this month, and the prices that show its result arrive in a later file.
def talks():
    root = folder()
    f = root / "talks.json" if root else None
    if not f or not f.exists():
        return []
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except ValueError:  # damaged: set it aside so nothing written by hand is lost, and start again
        f.replace(root / f"talks damaged {int(time.time())}.json")
        return []


def put_talks(change):
    """Read the list, change it, and write it back, so two open pages don't overwrite each other's notes."""
    if root := folder():
        root.mkdir(parents=True, exist_ok=True)
        _put(root / "talks.json", json.dumps(change(talks()), ensure_ascii=False, indent=1))
