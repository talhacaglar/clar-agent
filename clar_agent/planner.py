import json
import re
import subprocess
from datetime import date
from pathlib import Path

from . import workspace as ws

FOCUS = str(Path.home() / ".local/bin/omarchy-focus")
if not Path(FOCUS).is_file():
    FOCUS = "omarchy-focus"


def focus(*args):
    try:
        proc = subprocess.run(
            [FOCUS, "--args-from-stdin"],
            check=False,
            input=json.dumps([str(a) for a in args]),
            text=True,
            capture_output=True,
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Omarchy Focus yanıt vermedi. Kurulumu kontrol et.") from None
    if proc.returncode:
        raise ValueError("Focus bu işlemi uygulayamadı. Görev ve sayaç durumunu yenile.")
    return proc.stdout.strip()


def state():
    d = json.loads(focus("status", "--json"))
    known = ws.registry()
    tasks = []
    for t in d["tasks"]:
        if t["status"] not in {"pending", "in_progress"}:
            continue
        key = next(
            (tag[5:] for tag in t["tags"] if tag.startswith("clar-") and tag[5:] in known),
            None,
        )
        t["project"] = key or ws.detect(t["title"])
        tasks.append(t)
    return {
        "tasks": tasks,
        "timer": d["pomodoro"],
        "pending_break": bool(d["pending_break"]),
        "today_minutes": d["stats"]["today_focus_minutes"],
        "completed": d["stats"]["today_tasks_done"],
    }


def duration(q, default):
    s = ws.normalize(q)
    h = re.search(r"\b(\d+)\s*saat", s)
    m = re.search(r"\b(\d+)\s*(?:dk|dakika|dak)(?:m|lik|da|ya|yi|miz|im)?\b", s)
    if "yarim saat" in s:
        return 30
    if "bir bucuk saat" in s:
        return 90
    if "bir saat" in s:
        return 60 + (min(int(m[1]), 59) if m else 0)
    n = int(h[1]) * 60 if h else 0
    if m:
        n += int(m[1])
    if not h and not m:
        n = int(s) if s.isdigit() else default
    if not 1 <= n <= 240:
        raise ValueError("1 ile 240 dakika arasında bir süre seç.")
    return n


def ranked(tasks, q, budget, project="", today=None):
    today = today or date.today()
    project = project or ws.detect(q)
    words = set(ws.normalize(q).split()) - {
        "dakika",
        "dk",
        "saat",
        "var",
        "vaktim",
        "ne",
        "yapayim",
        "bugun",
    }
    results = []
    for t in tasks:
        score = {"high": 40, "medium": 20, "low": 5}.get(t["priority"], 0)
        why = []
        if project and project == t["project"]:
            score += 140
            why.append("Seçtiğin projeyle eşleşiyor")
        if words & set(ws.normalize(t["title"]).split()):
            score += 75
            why.append("İsteğinle eşleşiyor")
        if t["due"]:
            days = (date.fromisoformat(t["due"][:10]) - today).days
            if days <= 3:
                score += {0: 90, 1: 65, 2: 45, 3: 30}.get(days, 100)
                why.append(
                    "Süresi geçti"
                    if days < 0
                    else ("Son gün bugün" if days == 0 else f"Son {days} gün")
                )
        if t["status"] == "in_progress" or ws.latest("", t["id"]):
            score += 22
            why.append("Yarım kaldı")
        if t["priority"] == "high":
            why.append("Yüksek öncelik")
        estimate = t["estimate"]
        if estimate:
            if estimate <= budget:
                score += 20
                why.append(f"Tahmini {estimate} dk")
            else:
                score -= 12
                why.append("İlk bölümü için zamanın var")
        if not why:
            why.append("Açık görevlerinden biri")
            if t["project"]:
                score += 3
            if t["title"].startswith(("http://", "https://")):
                score -= 2
        results.append((score, dict(t, why=" · ".join(why), block=min(estimate or budget, budget))))
    return [row for _, row in sorted(results, key=lambda pair: -pair[0])]


def plan(q="", minutes=45, task=None, project="", skip=None):
    budget = duration(q, minutes)
    data = state()
    tasks = data["tasks"]
    target = project or ws.detect(q)
    order = ranked(tasks, q, budget, target)
    if task is not None:
        chosen = next((t for t in order if t["id"] == task), None)
        if not chosen:
            raise ValueError("Görev değişmiş. Listeyi yenile.")
    else:
        seen = set(skip or [])
        candidates = [
            t
            for t in order
            if (not target or t["project"] == target) and ws.normalize(t["title"]) not in seen
        ]
        chosen = next(iter(candidates), None)
    key = project or (chosen["project"] if chosen else target)
    memory = ws.context(
        key, q or (chosen["title"] if chosen else ""), chosen["id"] if chosen else None
    )
    block = chosen["block"] if chosen else budget
    note = next((n["body"] for n in memory["notes"] if chosen and n["task"] == chosen["id"]), None)
    if not chosen and memory["notes"]:
        note = memory["notes"][0]["body"]
    first = note or (chosen and chosen["description"]) or ""
    if chosen and not first and chosen["title"].startswith(("http://", "https://")):
        first = "Bağlantının amacını incele. İşine yarayan tek bir özelliği ve onu nerede kullanacağını not al."
    if not first and key:
        first = ws.project_hint(key)
    if not first:
        first = "Tek bir somut çıktı belirle. İlk adımı bitirince kaldığın yeri not et."
    return dict(
        **data,
        choice=chosen,
        project=key,
        memory=memory,
        minutes=budget,
        block=block,
        first=first[:450],
        model=False,
    )


def add_task(title, priority, estimate, due, project):
    if project and project not in ws.registry():
        raise ValueError("Bilinmeyen proje.")
    if not title.strip() or any(ord(c) < 32 for c in title):
        raise ValueError("Geçerli bir görev adı yaz.")
    if any(ws.normalize(t["title"]) == ws.normalize(title) for t in state()["tasks"]):
        raise ValueError("Bu isimde bir açık görev zaten var.")
    args = ["add-task", "--priority", priority]
    if estimate:
        args.extend(["--estimate", estimate])
    if due:
        args.extend(["--due", due.isoformat()])
    if project:
        args.extend(["--tags", "clar-" + project])
    out = focus(*args, "--", title.strip())
    match = re.search(r"#(\d+)", out)
    return int(match[1]) if match else None
