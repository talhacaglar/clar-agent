import json
import os
import subprocess
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clar_agent import agent, api, model, proposals
from clar_agent import planner as pl
from clar_agent import workspace as ws


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    real_home = Path.home()
    for key in (
        "HOME",
        "XDG_DATA_HOME",
        "XDG_STATE_HOME",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "XDG_RUNTIME_DIR",
    ):
        location = tmp_path / key
        location.mkdir(mode=0o700)
        monkeypatch.setenv(key, str(location))
    for key in (
        "CLAR_GEMINI_FILE",
        "CLAR_PROJECTS_FILE",
        "CLAR_MODEL",
        "CLAR_FALLBACK_MODELS",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "DBUS_SESSION_BUS_ADDRESS",
        "DISPLAY",
        "WAYLAND_DISPLAY",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(ws, "HOME", tmp_path / "HOME")
    monkeypatch.setattr(ws, "DATA", tmp_path / "data")
    cfg = tmp_path / "XDG_CONFIG_HOME/clar-agent"
    cfg.mkdir(parents=True)
    (cfg / "projects.json").write_text(
        json.dumps(
            {
                "agent": {
                    "name": "Clar Agent",
                    "folder": "Projects/Clar-Agent",
                    "note": "Projects/Clar-Agent/Notes.md",
                    "tags": "ajan agent mcp",
                    "hint": "Bir günlük senaryoyu dene.",
                },
                "career": {
                    "name": "Staj ve İME",
                    "folder": None,
                    "note": "Notes/career.md",
                    "tags": "staj ime basvuru kariyer",
                },
                "cv": {
                    "name": "Portfolyo",
                    "folder": "Projects/portfolio",
                    "note": "Notes/portfolio.md",
                    "tags": "cv portfolyo website",
                },
                "lexis": {
                    "name": "Lexis",
                    "folder": "Projects/Lexis",
                    "note": "Projects/Lexis/README.md",
                    "tags": "lexis sozluk",
                },
                "bad": {
                    "name": "Escape",
                    "folder": "../outside",
                    "note": "/etc/hosts",
                    "tags": "escape",
                },
            }
        ),
        encoding="utf8",
    )
    model._cooldown_until.clear()
    proposals.pending.clear()
    return tmp_path, real_home


@pytest.fixture()
def client():
    with TestClient(api.app, base_url="http://" + api.BASE, headers={"X-Clar": "1"}) as c:
        yield c


def _ok_response(url, payload):
    return model.httpx.Response(
        200,
        request=model.httpx.Request("POST", url),
        json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
    )


def _blank_action(**overrides):
    base = {
        "op": "add",
        "title": "",
        "project": "",
        "body": "",
        "slug": "",
        "task_id": 0,
        "minutes": 0,
        "due": "",
        "priority": "medium",
    }
    base.update(overrides)
    return base


def _answer(reply="", actions=None, tool="answer", project=""):
    return {
        "tool": tool,
        "project": project,
        "reply": reply,
        "actions": actions or [],
    }


@pytest.mark.parametrize(
    "query,minutes",
    [
        ("45 dakikam var", 45),
        ("15 dk staj", 15),
        ("yarım saat", 30),
        ("1 saat 20 dakika", 80),
        ("90", 90),
        ("bir saat", 60),
    ],
)
def test_duration(query, minutes):
    assert pl.duration(query, 25) == minutes


def test_limits():
    with pytest.raises(ValueError):
        pl.duration("500 dk", 25)


def test_priorities():
    task = {"title": "Deneme", "project": "", "status": "pending", "due": None, "estimate": None}
    todo = [
        dict(task, id=2, priority="high"),
        dict(task, id=3, priority="low", due="2026-01-03"),
        dict(task, id=4, priority="medium", estimate=15),
    ]
    assert pl.ranked(todo, "", 30, today=date(2026, 1, 3))[0]["id"] == 3
    assert pl.ranked(todo, "", 30, today=date(2025, 1, 1))[-1]["id"] == 3


def test_project_sources():
    p = ws.HOME / "Projects/Clar-Agent/Notes.md"
    p.parent.mkdir(parents=True)
    p.write_text(
        "---\ntitle: test\n---\n# Kayıt\nProjede Git geçmişini kullan.\n# Uygulama\nZamanlayıcı için bir test gerekiyor."
    )
    assert ws.excerpts("agent", "Zamanlayıcı")[0]["title"] == "Uygulama"
    assert ws.detect("İME ve staj") == "career"
    with pytest.raises(ValueError):
        ws.open_project("../secrets", "folder")
    p.unlink()
    p.symlink_to("/etc/hosts")
    assert ws.file_for("agent", "note") is None
    assert ws.file_for("bad", "folder") is None
    assert ws.file_for("bad", "note") is None


def test_note():
    ws.remember("cv", 3, "Yarın düzeltilmiş PDF'yi kontrol et.")
    assert ws.latest("cv")[0]["task"] == 3
    assert ws.latest("", 3)[0]["body"].startswith("Yarın")
    assert not ws.latest("video")


def test_launch(monkeypatch, client):
    (ws.HOME / "Projects/Clar-Agent").mkdir(parents=True)
    seen = []
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: seen.append(cmd))
    assert client.post("/api/open", json={"project": "agent", "kind": "editor"}).is_success
    assert seen == [["code", "--new-window", str(ws.HOME / "Projects/Clar-Agent")]]
    assert client.post("/api/open", json={"project": "agent", "kind": "shell"}).status_code == 422


def test_untrusted(client):
    assert (
        client.post("/api/plan", json={}, headers={"origin": "https://example.org"}).status_code
        == 403
    )
    assert client.get("/api/state", headers={"host": "bad"}).status_code == 403
    assert client.post("/api/action", json={"action": "other"}).status_code == 422
    assert client.post("/api/tasks", json={"title": "\n"}).status_code == 400


def test_focus_integration(client, isolate):
    _, real_home = isolate

    def call(endpoint, **data):
        r = client.post("/api/" + endpoint, json=data)
        assert r.is_success, r.text
        return r.json()

    assert str(Path.home()) == os.environ["HOME"] and Path.home() != real_home
    assert not call("plan")["tasks"]
    task = call(
        "tasks", title="Kitap aramasını doğrula", estimate=20, priority="high", project="agent"
    )["id"]
    assert task == 1
    assert client.post("/api/tasks", json={"title": "KİTAP ARAMASINI DOĞRULA"}).status_code == 400
    call("tasks", title="Kelime tekrarları", project="lexis")
    response = call("plan", q="45 dakikam var")
    assert response["block"] == 20 and response["project"] == "agent"
    assert call("plan", skip=[ws.normalize(response["choice"]["title"])])["project"] == "lexis"
    call("action", action="bind", task=task, project="cv")
    assert call("plan", task=task)["project"] == "cv"
    call("action", action="start", task=task, minutes=20)

    def timer():
        return client.get("/api/state").json()["timer"]

    assert timer()["task_id"] == task
    assert not timer()["auto_focus"]
    assert client.post("/api/action", json={"action": "start", "task": task}).status_code == 400
    for verb, phase in [("pause", "paused"), ("resume", "running"), ("stop", "idle")]:
        call("action", action=verb, started=timer()["started_at_ms"])
        assert timer()["phase"] == phase
    call("note", task=task, project="cv", text="Hatalı kayıtla tekrar dene.")
    assert call("plan", task=task)["first"] == "Hatalı kayıtla tekrar dene."
    call("action", action="done", task=task)
    assert len(call("plan")["tasks"]) == 1


def test_model_fallback_and_cooldown(monkeypatch):
    with pytest.raises(ValueError, match="ayarlanmamış"):
        model.generate("sys", {"message": "selam"}, agent.SCHEMA)

    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs["json"]["generationConfig"]))
        if "gemini-helium" in url:
            return model.httpx.Response(429, request=model.httpx.Request("POST", url))
        if "gemini-3-flash-preview" in url:
            raise model.httpx.ReadTimeout("slow")
        if "gemini-3.8-flash" in url:
            return model.httpx.Response(503, request=model.httpx.Request("POST", url))
        return _ok_response(url, _answer("Merhaba"))

    monkeypatch.setattr(model.httpx, "post", post)
    monkeypatch.setattr(model.time, "sleep", lambda _: None)

    out = model.generate("sys", {"message": "selam"}, agent.SCHEMA)
    assert out["reply"] == "Merhaba"
    assert [u.split("/models/")[1].split(":")[0] for u, _ in calls] == [
        "gemini-helium",
        "gemini-3-flash-preview",
        "gemini-3.8-flash",
        "gemini-2.5-flash",
    ]
    assert "thinkingConfig" in calls[0][1]
    assert "thinkingConfig" not in calls[-1][1]

    # Cooldown skips the exhausted/overloaded models on the immediate follow-up call.
    calls.clear()
    out2 = model.generate("sys", {"message": "devam"}, agent.SCHEMA)
    assert out2["reply"] == "Merhaba"
    assert len(calls) == 1 and "gemini-2.5-flash" in calls[0][0]


def test_retry_busy_single_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("CLAR_FALLBACK_MODELS", "")
    requests = []

    def unavailable(url, **kwargs):
        requests.append(url)
        return model.httpx.Response(503, request=model.httpx.Request("POST", url))

    monkeypatch.setattr(model.httpx, "post", unavailable)
    monkeypatch.setattr(model.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="yoğun"):
        model.generate("sys", {"message": "örnek"}, agent.SCHEMA)
    assert len(requests) == 2
    assert all("gemini-helium" in x for x in requests)


def test_agent_access_gate_and_tool_loop(monkeypatch, client):
    p = ws.HOME / "Projects/Clar-Agent/Notes.md"
    p.parent.mkdir(parents=True)
    p.write_text("# Durum\nAjan döngüsü görevleri ve projeleri okur.\n")
    ws.remember("agent", None, "Son testler geçti.")
    client.post("/api/tasks", json={"title": "Agent döngüsünü test et", "project": "agent"})

    seen_inputs = []

    def fake_generate(prompt, inputs, schema):
        seen_inputs.append(json.loads(json.dumps(inputs)))
        msg = inputs["message"].lower()
        if "nasıl" in msg:
            return _answer("Görevleri somut çıktı ve süreyle ekle.")
        if "projeler" in msg:
            if not inputs["results"]:
                return _answer(tool="projects")
            if len(inputs["results"]) == 1:
                return _answer(tool="project", project="Clar Agent")
            # Duplicate call should recover cleanly instead of raising.
            if "instruction" not in inputs:
                return _answer(tool="project", project="agent")
            return _answer("Clar Agent projesinde son testler geçti.")
        if not inputs["results"]:
            return _answer(tool="tasks")
        first = inputs["results"][0]["data"]["tasks"][0]["title"]
        return _answer(f"Önce şuna başla: {first}")

    monkeypatch.setattr(model, "generate", fake_generate)

    # General question works directly with share=False.
    r = client.post("/api/chat", json={"message": "Konuları nasıl eklemeliyim?"})
    assert r.is_success
    assert "somut çıktı" in r.json()["reply"]
    assert "proposal" not in r.json()

    # Personal query with share=False triggers access prompt without leaking local state.
    r = client.post(
        "/api/chat", json={"message": "50dkm var açık görevlerimden hangisini yapayım?"}
    )
    assert r.is_success and r.json()["needs_access"] is True
    assert "projects" not in seen_inputs[-1]
    assert "share" not in seen_inputs[-1]
    assert seen_inputs[-1]["minutes"] == 50

    # Same query with share=True reads tasks and reports the tool badge.
    r = client.post(
        "/api/chat",
        json={"message": "Açık görevlerimden hangisini yapayım?", "share": True},
    )
    assert r.is_success
    body = r.json()
    assert body["tools"] == ["Görevler"]
    assert "Agent döngüsünü test et" in body["reply"]

    # Projects overview + fuzzy project name + duplicate tool call recovery.
    r = client.post("/api/chat", json={"message": "Projeler ne durumda?", "share": True})
    assert r.is_success
    body = r.json()
    assert body["tools"] == ["Projeler", "Clar Agent"]
    assert "son testler geçti" in body["reply"]


def test_chat_prepare_confirm_cancel_and_guards(monkeypatch, client):
    launched = []
    monkeypatch.setattr(ws, "launch", lambda path, kind: launched.append((path, kind)))

    def fake_generate(prompt, inputs, schema):
        msg = inputs["message"].lower()
        if "hazırla" in msg:
            assert inputs["history"][-1]["role"] == "clar"
            return _answer(
                "Çalışma ortamını onayına hazırladım.",
                actions=[
                    _blank_action(
                        op="prepare",
                        title="Python ile mini agent döngüsü yaz",
                        minutes=25,
                        body="Tek araç çağıran küçük bir Python döngüsü kur.",
                        slug="mini-agent",
                        project="ai-egzersiz",
                    )
                ],
            )
        if "tekrar ekle" in msg:
            return _answer(
                "Bu görevi tekrar ekleyebilirim.",
                actions=[_blank_action(op="add", title="Python ile mini agent döngüsü yaz")],
            )
        return _answer(
            "Onayını bekliyorum.",
            actions=[_blank_action(op="add", title="Kısa okuma", minutes=15)],
        )

    monkeypatch.setattr(model, "generate", fake_generate)

    # Proposal from prepare creates lab + adds task + starts timer upon confirm.
    res = client.post(
        "/api/chat",
        json={
            "message": "Tamam hazırla",
            "history": [{"role": "clar", "text": "25 dakikada mini agent döngüsü yapabilirsin."}],
        },
    )
    assert res.is_success
    data = res.json()
    proposal = data["proposal"]
    assert len(proposal["steps"]) == 3

    applied = client.post("/api/confirm", json={"token": proposal["token"]})
    assert applied.is_success and applied.json()["ok"] is True
    lab_dir = ws.HOME / "Projects/Clar-Agent-Labs/mini-agent"
    assert (lab_dir / "README.md").is_file()
    assert (lab_dir / "AGENTS.md").read_text() == (lab_dir / "CLAUDE.md").read_text()
    assert launched == [(lab_dir, "editor")]

    st = client.get("/api/state").json()
    assert st["timer"]["phase"] == "running"
    assert st["tasks"][0]["title"] == "Python ile mini agent döngüsü yaz"

    # One-use token cannot be replayed.
    assert client.post("/api/confirm", json={"token": proposal["token"]}).status_code == 400

    # Duplicate task proposal preserves Clar's reply and returns proposal_error gracefully.
    dup = client.post("/api/chat", json={"message": "tekrar ekle"})
    assert dup.is_success
    dup_body = dup.json()
    assert "tekrar ekleyebilirim" in dup_body["reply"]
    assert "zaten var" in dup_body["proposal_error"]
    assert "proposal" not in dup_body

    # Cancel invalidates pending proposal, and TOCTOU blocks stale proposals.
    p1 = client.post("/api/chat", json={"message": "ekle"}).json()["proposal"]
    assert client.post("/api/cancel", json={"token": p1["token"]}).is_success
    assert client.post("/api/confirm", json={"token": p1["token"]}).status_code == 400

    p2 = client.post("/api/chat", json={"message": "ekle"}).json()["proposal"]
    client.post("/api/tasks", json={"title": "Kısa okuma"})
    assert client.post("/api/confirm", json={"token": p2["token"]}).status_code == 400


def test_project_without_task(monkeypatch):
    monkeypatch.setattr(pl, "state", lambda: {"tasks": []})
    ws.remember("career", None, "Formu kontrol et.")
    result = pl.plan("staj 30 dakikam var")
    assert result["first"] == "Formu kontrol et."
    assert result["minutes"] == 30
    assert result["choice"] is None
