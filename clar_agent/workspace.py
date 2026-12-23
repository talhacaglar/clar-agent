"""Local, bounded project context. Nothing here invokes a model."""

import json
import os
import re
import sqlite3
import subprocess
import unicodedata
from contextlib import closing
from datetime import datetime
from pathlib import Path

HOME = Path.home()
DATA = Path(os.getenv("XDG_DATA_HOME", HOME / ".local/share")) / "clar-agent"
KEY_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


def _projects_file():
    custom = os.getenv("CLAR_PROJECTS_FILE")
    if custom:
        return Path(custom).expanduser()
    config_root = Path(os.getenv("XDG_CONFIG_HOME", HOME / ".config"))
    return config_root / "clar-agent/projects.json"


def registry():
    """Load user-defined project mappings from local JSON config."""
    path = _projects_file()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    items = {}
    for key, entry in raw.items():
        if not isinstance(key, str) or not KEY_RE.fullmatch(key) or not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        folder = str(entry["folder"]).strip() if entry.get("folder") else None
        note = str(entry["note"]).strip() if entry.get("note") else None
        tags = str(entry.get("tags") or "").strip()
        hint = str(entry.get("hint") or "").strip()
        items[key] = {
            "name": name,
            "folder": folder,
            "note": note,
            "tags": tags,
            "hint": hint,
        }
    return items


def project_name(key):
    entry = registry().get(key)
    return entry["name"] if entry else ""


def project_hint(key):
    entry = registry().get(key)
    return entry["hint"] if entry else ""


def normalize(s):
    s = unicodedata.normalize("NFKD", s.casefold().replace("ı", "i"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in s if not unicodedata.combining(c))))


def detect(text):
    words = set(normalize(text).split())
    best = max(
        (
            (len(words.intersection(normalize(entry["tags"]).split())), key)
            for key, entry in registry().items()
            if entry["tags"]
        ),
        default=(0, ""),
    )
    return best[1] if best[0] else ""


def file_for(key, kind):
    projects_map = registry()
    if key not in projects_map or kind not in {"folder", "note", "editor"}:
        raise ValueError("Bu proje veya işlem bulunamadı.")
    rel = projects_map[key]["note" if kind == "note" else "folder"]
    if not rel:
        return None
    p = HOME / rel
    expected = HOME.resolve() / rel
    if (
        not p.exists()
        or p.is_symlink()
        or p.resolve() != expected
        or not p.resolve().is_relative_to(HOME.resolve())
        or (kind == "note" and p.suffix != ".md")
    ):
        return None
    return p


def projects():
    return [
        {
            "key": key,
            "name": entry["name"],
            "actions": [a for a in ("folder", "editor", "note") if file_for(key, a)],
        }
        for key, entry in registry().items()
    ]


def open_project(key, kind):
    p = file_for(key, kind)
    if not p:
        raise ValueError("Kaynak bu cihazda bulunamadı.")
    launch(p, kind)


def launch(p, kind):
    args = ["code", "--new-window", str(p)] if kind == "editor" else ["xdg-open", str(p)]
    subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def database():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "memory.sqlite", timeout=3)
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY,project TEXT,task INTEGER,body TEXT,created TEXT)"
    )
    return db


def remember(key, task, text):
    if key and key not in registry():
        raise ValueError("Bilinmeyen proje.")
    if not text.strip() or not (key or task):
        raise ValueError("Bir görev veya proje ve kısa bir not gerekli.")
    with closing(database()) as db, db:
        db.execute(
            "INSERT INTO notes(project,task,body,created) VALUES(?,?,?,?)",
            (key, task, text.strip(), datetime.now().isoformat(timespec="seconds")),
        )


def latest(key="", task=None):
    if not key and not task:
        return []
    with closing(database()) as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT * FROM notes WHERE (project=? AND project!='') OR task=? ORDER BY id DESC LIMIT 6",
                (key, task),
            )
        ]


def git_head(key):
    folder = file_for(key, "folder")
    if not folder or not (folder / ".git").exists():
        return ""
    try:
        return subprocess.check_output(
            ["git", "--no-pager", "-C", str(folder), "log", "-1", "--format=%cs · %h · %s"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        ).strip()[:220]
    except (OSError, subprocess.SubprocessError):
        return ""


def excerpts(key, question):
    """Rebuild a small, per-project FTS index in memory. Never index the full vault."""
    p = file_for(key, "note")
    if not p or p.stat().st_size > 600000:
        return []
    raw = re.sub(r"\A---\n.*?\n---\n", "", p.read_text(errors="replace"), flags=re.DOTALL)
    rows = []
    heading = ""
    for line in raw.splitlines():
        if line.startswith("#"):
            heading = line.strip("# ")
            continue
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line.strip(" -*"))
        if len(line) < 18 or line.startswith(("<", "|", "\x60\x60", "![")):
            continue
        excerpt = line if len(line) <= 300 else line[:299].rsplit(" ", 1)[0] + "…"
        rows.append((heading, excerpt, normalize(heading + " " + line)))
    words = [
        w
        for w in normalize(question).split()
        if len(w) > 2
        and w not in {"dakika", "var", "vaktim", "saat", "bugun", "kadar", "icin", "zamanim"}
    ][:12]
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(title UNINDEXED,body UNINDEXED,words)")
        db.executemany("INSERT INTO docs VALUES(?,?,?)", rows)
        hits = (
            db.execute(
                "SELECT title,body FROM docs WHERE words MATCH ? ORDER BY rank LIMIT 3",
                (" OR ".join(w + "*" for w in words),),
            ).fetchall()
            if words
            else []
        )
    return [{"title": h, "body": b} for h, b in (hits or [(r[0], r[1]) for r in rows[:3]])]


def context(key, question="", task=None):
    result = {"notes": latest(key, task), "head": "", "sources": [], "project": key}
    if key:
        result.update(head=git_head(key), sources=excerpts(key, question))
    return result


def projects_overview():
    rows = []
    for key, entry in registry().items():
        notes = latest(key)
        rows.append(
            {
                "key": key,
                "name": entry["name"],
                "git": git_head(key),
                "last_note": notes[0]["body"][:200] if notes else "",
            }
        )
    return rows


def lab_path(slug):
    root = HOME / "Projects/Clar-Agent-Labs"
    expected = HOME.resolve() / "Projects/Clar-Agent-Labs"
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or root.resolve() != expected:
        raise ValueError("Çalışma klasörü yolu geçersiz.")
    path = root / slug
    if path.is_symlink() or path.exists():
        raise ValueError("Bu çalışma klasörü zaten var. Farklı bir isim seç.")
    return path


def create_lab(slug, goal):
    path = lab_path(slug)
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    (path / "reports").mkdir()
    rules = "# Çalışma kuralları\n\nÖnce README.md, Notes.md ve Backlog.md dosyalarını oku. Değişiklikleri test et. AGENTS.md ve CLAUDE.md eş kalmalı.\n"
    files = {
        "AGENTS.md": rules,
        "CLAUDE.md": rules,
        "Notes.md": "# Notlar\n",
        "Backlog.md": "# Sıradaki işler\n",
        "Backlog-Log.md": "# İş günlüğü\n",
        "README.md": f"# {slug}\n\n{goal}\n",
    }
    for name, body in files.items():
        with (path / name).open("x", encoding="utf8") as f:
            f.write(body)
    return path
