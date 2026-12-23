"""Server-owned, one-use proposals. The browser can confirm only a displayed plan."""

import secrets
import time
from dataclasses import dataclass

from . import planner as pl
from . import workspace as ws
from .agent import Action, resolve_project

TIMER = {"start": "Başlat", "pause": "Duraklat", "resume": "Devam et", "stop": "Durdur"}
DESKTOP = {"editor": "VS Code", "folder": "Klasör", "source": "Kaynak notu"}
PRIORITY = {"low": "Düşük", "medium": "Normal", "high": "Yüksek"}


@dataclass
class Pending:
    expires: float
    steps: list[Action]
    labels: list[str]
    started: int | None


pending: dict[str, Pending] = {}


def _clean_project(raw, op):
    text = (raw or "").strip()
    if not text or ws.normalize(text) in ("genel", "general", "none", "yok"):
        return ""
    resolved = resolve_project(text)
    if resolved:
        return resolved
    return "" if op in ("add", "lab", "prepare") else text


def expand(actions, minutes):
    steps = []
    for raw_action in actions:
        a = raw_action.model_copy(
            update={"project": _clean_project(raw_action.project, raw_action.op)}
        )
        if a.op in ("lab", "prepare"):
            slug = "-".join(ws.normalize(a.slug or a.title).split())[:60].strip("-")
            steps.append(Action(op="lab", slug=slug, body=a.body or a.title))
            if a.op == "prepare":
                steps.extend(
                    [
                        Action(
                            op="add",
                            title=a.title,
                            minutes=a.minutes or minutes,
                            priority=a.priority,
                            due=a.due,
                            project=a.project,
                        ),
                        Action(op="start", minutes=a.minutes or minutes),
                    ]
                )
        elif a.op == "start" and not a.minutes:
            prev = steps[-1] if steps and steps[-1].op == "add" else None
            steps.append(a.model_copy(update={"minutes": (prev and prev.minutes) or minutes}))
        else:
            steps.append(a)
    return steps


def preview(steps):
    s = pl.state()
    known = ws.registry()
    tasks = {t["id"]: t["title"] for t in s["tasks"]}
    titles = {ws.normalize(t) for t in tasks.values()}
    timer = s["timer"]
    started = None
    labels = []
    if sum(a.op in TIMER for a in steps) > 1 or sum(a.op == "lab" for a in steps) > 1:
        raise ValueError("Tek seferde bir sayaç veya çalışma klasörü iste.")
    for i, a in enumerate(steps):
        if a.project and a.project not in known:
            raise ValueError("Proje kayıtlı değil. Proje listesinden bir isim kullan.")
        project = known[a.project]["name"] if a.project else ""
        target = tasks.get(a.task_id)
        if a.task_id and not target:
            raise ValueError("O görev artık açık değil.")
        if a.op == "add":
            if not a.title or not a.title.isprintable() or a.title.startswith("-"):
                raise ValueError("Görev için kısa bir başlık gerekli.")
            if ws.normalize(a.title) in titles:
                raise ValueError(f"Bu görev zaten var · {a.title}")
            titles.add(ws.normalize(a.title))
            labels.append(
                " · ".join(
                    filter(
                        None,
                        [
                            "Görev ekle",
                            a.title,
                            project,
                            PRIORITY[a.priority] + " öncelik",
                            f"{a.minutes} dk" if a.minutes else "",
                            a.due.isoformat() if a.due else "",
                        ],
                    )
                )
            )
        elif a.op == "start":
            if timer["phase"] != "idle" or s["pending_break"]:
                raise ValueError("Önce mevcut oturumu veya molayı bitir.")
            if not target and i and steps[i - 1].op == "add":
                target = steps[i - 1].title
            labels.append(f"Sayaç başlat · {a.minutes} dk · {target or 'Serbest odak'}")
        elif a.op in TIMER:
            phase = timer["phase"]
            if (
                phase not in ("running", "paused")
                or (a.op == "resume" and phase != "paused")
                or (a.op == "pause" and phase != "running")
            ):
                raise ValueError("Sayaç şu anda bu işleme uygun değil.")
            started = timer["started_at_ms"]
            labels.append(f"Sayaç · {TIMER[a.op]} · {timer.get('task_title') or 'Mevcut oturum'}")
        elif a.op == "done" and target:
            if timer["phase"] != "idle" and timer["task_id"] == a.task_id:
                raise ValueError("Önce görev sayacını durdur.")
            labels.append(f"Görevi tamamla · #{a.task_id} {target}")
            del tasks[a.task_id]
        elif a.op == "note" and (project or target) and a.body:
            labels.append(" · ".join(filter(None, ["Yerel not kaydet", project, target, a.body])))
        elif a.op in DESKTOP and project:
            if not ws.file_for(a.project, "note" if a.op == "source" else a.op):
                raise ValueError("Bu proje için istediğin kaynak bulunamadı.")
            labels.append(f"{DESKTOP[a.op]} aç · {project}")
        elif a.op == "lab" and a.body:
            path = ws.lab_path(a.slug)
            labels.append(
                f"~/{path.relative_to(ws.HOME)} oluştur ve VS Code’da aç · README ve proje iskeleti\n{a.body}"
            )
        else:
            raise ValueError("İşlem ayrıntıları eksik. Hedefi biraz daha açık yaz.")
    return labels, started


def propose(actions, minutes):
    steps = expand(actions, minutes)
    labels, started = preview(steps)
    token = secrets.token_urlsafe(24)
    now = time.monotonic()
    for t in list(pending):
        if pending[t].expires <= now or len(pending) >= 32:
            del pending[t]
    pending[token] = Pending(now + 600, steps, labels, started)
    return {"token": token, "steps": labels}


def confirm(token, change):
    plan = pending.pop(token, None)
    if not plan or plan.expires <= time.monotonic():
        raise ValueError("Önerinin süresi dolmuş veya daha önce uygulanmış. Yeniden iste.")
    if preview(plan.steps) != (plan.labels, plan.started):
        raise ValueError("Hedef değişti. İşlem yapılmadı, yeniden iste.")
    created = None
    done = []
    for step, label in zip(plan.steps, plan.labels, strict=True):
        a = step
        try:
            if a.op == "lab":
                path = ws.create_lab(a.slug, a.body)
                done.append(f"Klasör oluşturuldu · {a.slug}")
                ws.launch(path, "editor")
            elif a.op == "add":
                created = pl.add_task(a.title, a.priority, a.minutes, a.due, a.project)
                if created is None:
                    raise ValueError("Görev kimliği okunamadı. Listeyi kontrol et.")
            elif a.op == "note":
                ws.remember(a.project, a.task_id, a.body)
            elif a.op in DESKTOP:
                ws.open_project(a.project, "note" if a.op == "source" else a.op)
            else:
                change(
                    action=a.op,
                    task=a.task_id or (created if a.op == "start" else None),
                    started=plan.started,
                    minutes=a.minutes or 45,
                )
            if a.op != "add":
                created = None
            done.append(label)
        except (ValueError, OSError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "Klasör veya uygulama açılamadı."
            return {"ok": False, "done": done, "error": reason}
    return {"ok": True, "done": plan.labels}
