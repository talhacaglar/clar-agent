# Clar Agent

[English](#english) · [Türkçe](#türkçe)

![Clar Agent conversational loop and one-click proposal card with isolated sample data / Örnek verilerle Clar Agent sohbet döngüsü ve onay kartı](assets/clar-agent-chat.png)

## English

A local-first conversational work agent for Linux desktops. Clar Agent pairs a bounded Gemini tool loop with [Omarchy Focus](https://github.com/talhacaglar/omarchy-focus), per-project SQLite FTS5 recall, Git context, and a read-only MCP stdio server.

The model decides when to answer directly, when to inspect your tasks, timer, or local project notes, and when to stage concrete actions—such as creating a new practice lab folder, opening VS Code, adding a Focus task, and starting a timed session. Every side effect requires an explicit click on a one-use server proposal.

### What it does

- **Conversational tool loop (`clar_agent/agent.py`):** Natural-language Turkish chat backed by structured JSON responses (`responseSchema`) and up to three bounded read turns (`tasks`, `timer`, `projects`, `project`).
- **Opt-in local context:** General questions work without reading local state. When a question needs personal tasks, timer state, Git commits, or Markdown notes, Clar pauses and offers a one-click **Paylaşımı aç ve yanıtla** button scoped to the current browser tab.
- **One-use confirmed proposals (`clar_agent/proposals.py`):** Adding/completing tasks, controlling the Focus timer, saving local continuation notes, opening project folders/VS Code/source notes, or preparing a new lab (`~/Projects/Clar-Agent-Labs/<slug>`) never run automatically. The server holds a 10-minute single-use token and re-validates live state (TOCTOU check) before applying.
- **Offline fallback workspace:** Even without an API key or network access, the focus timer, deterministic task ranker, local SQLite continuation notes, and per-project FTS5 search stay usable.
- **Automatic quota/load fallback (`clar_agent/model.py`):** Uses `gemini-helium` by default and automatically falls back across `gemini-3-flash-preview`, `gemini-3.8-flash`, and `gemini-2.5-flash` on `429`, `503`, or timeout, with a short per-model cooldown so the primary model recovers once quota resets.
- **Read-only MCP server (`clar_agent/mcp_server.py`):** Exposes `open_tasks`, `projects`, `recall`, and `recommend` over stdio for trusted local MCP clients.

### Architecture

```text
Browser (127.0.0.1:8765)
  │  POST /api/chat · /api/confirm · /api/cancel
  ▼
FastAPI (clar_agent/api.py)  ── Host/Origin/X-Clar/CSP checks
  ├── Read loop (agent.py)
  │     ├── Gemini API (model.py: structured JSON + 429/503/timeout fallback)
  │     └── Opt-in local tools: tasks · timer · projects · project (SQLite FTS5 + Git HEAD)
  ├── Proposal engine (proposals.py)
  │     └── One-use token + TOCTOU re-check ─▶ Omarchy Focus CLI · SQLite notes · VS Code · Clar-Agent-Labs
  └── Offline planner (planner.py) & stdio MCP server (mcp_server.py)
```

![Active Focus session, task queue, and project memory with isolated sample data / Örnek verilerle aktif odak oturumu, görev listesi ve proje hafızası](assets/clar-agent-focus.png)

### Security & privacy boundaries

- **Loopback only:** Binds strictly to `127.0.0.1`, validates `Host`, `Origin`, `X-Clar: 1`, and `application/json`, and sets a strict `Content-Security-Policy`. Designed for a trusted single-user desktop—do not expose to a network.
- **No arbitrary shell execution:** The model returns typed Pydantic-validated action enums (`add`, `start`, `pause`, `resume`, `stop`, `done`, `note`, `editor`, `folder`, `source`, `lab`, `prepare`). Paths are checked against symlinks and home-directory traversal.
- **Bounded file scope:** Only project directories and `.md` files listed in `~/.config/clar-agent/projects.json` are read on demand. Full note vaults are never indexed or written to.
- **Explicit data disclosure:** The UI states that the current message and up to 8 recent turns go to the Gemini API; local tasks, timer, and project notes are only included when tab sharing is enabled.

### Setup

Requirements: Linux desktop, Python 3.12+, [uv](https://docs.astral.sh/uv/), [Omarchy Focus](https://github.com/talhacaglar/omarchy-focus) CLI (`omarchy-focus`), and a Google AI Studio API key (optional for offline Focus + recall mode).

```bash
git clone https://github.com/talhacaglar/clar-agent.git
cd clar-agent
uv sync --frozen

mkdir -p ~/.config/clar-agent
cp projects.example.json ~/.config/clar-agent/projects.json
cp .env.example ~/.config/clar-agent/gemini.env
chmod 600 ~/.config/clar-agent/gemini.env
# Edit ~/.config/clar-agent/gemini.env and projects.json

uv run uvicorn clar_agent.api:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765/`. Desktop launcher and systemd user service templates live under [`desktop/`](desktop/).

#### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | — | Gemini Developer API key (overrides `CLAR_GEMINI_FILE`) |
| `CLAR_GEMINI_FILE` | `~/.config/clar-agent/gemini.env` | `.env` file holding `GEMINI_API_KEY` |
| `CLAR_PROJECTS_FILE` | `~/.config/clar-agent/projects.json` | User-defined local project map (`folder`, `note`, `tags`, `hint`) |
| `CLAR_MODEL` | `gemini-helium` | Primary Gemini model |
| `CLAR_FALLBACK_MODELS` | `gemini-3-flash-preview,gemini-3.8-flash,gemini-2.5-flash` | Comma-separated fallback list on `429`/`503`/timeout |
| `CLAR_PORT` | `8765` | Loopback HTTP port |

#### MCP client usage

Connect any trusted local stdio MCP client to:

```bash
uv run --directory /path/to/clar-agent python -m clar_agent.mcp_server
```

Available read-only tools: `open_tasks`, `projects`, `recall`, `recommend`.

### Tests & verification

**18 automated tests** in [`tests/test_core.py`](tests/test_core.py) isolate `HOME` and `XDG_*` into temporary directories so real Focus data is never modified. They cover duration parsing, ranking, FTS5 excerpts, symlink and path-traversal rejection, full `omarchy-focus` CLI integration, 429/503/timeout model fallback and cooldowns, access gating, multi-turn `prepare` proposals, one-use token replay, and TOCTOU state guards.

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

### License

[MIT](LICENSE)

---

## Türkçe

Linux masaüstü için yerel öncelikli, sohbet merkezli çalışma asistanı. Clar Agent; sınırlı bir Gemini araç döngüsünü [Omarchy Focus](https://github.com/talhacaglar/omarchy-focus), proje bazlı SQLite FTS5 arama, Git özeti ve salt okunur bir MCP stdio sunucusuyla birleştirir.

Model ne zaman doğrudan yanıt vereceğine, ne zaman görevlerini, sayacını veya proje notlarını okuyacağına ve ne zaman somut bir eylem planı önereceğine (yeni deney klasörü açma, VS Code başlatma, Focus görevi ekleme ve odak sayacı başlatma gibi) kendisi karar verir. Gerçek dünyayı değiştiren hiçbir adım kullanıcı **Uygula** düğmesine basmadan çalışmaz.

### Neler yapar?

- **Sohbet merkezli araç döngüsü (`clar_agent/agent.py`):** Yapılandırılmış JSON şemasıyla (`responseSchema`) doğrudan Türkçe sohbet eder; gerektiğinde en fazla üç okuma adımıyla `tasks`, `timer`, `projects` ve `project` araçlarını çağırır.
- **İzinli yerel bağlam:** Genel sorular yerel verilerine bakmadan yanıtlanır. Görevler, sayaç, Git geçmişi veya proje notları gerektiğinde Clar durur ve o sekmeye özel tek tık **Paylaşımı aç ve yanıtla** seçeneğini sunar.
- **Tek kullanımlık onay planları (`clar_agent/proposals.py`):** Görev ekleme/tamamlama, sayaç kontrolü, yerel devam notu, proje klasörü/VS Code/kaynak notu açma ve yeni deney klasörü kurma (`~/Projects/Clar-Agent-Labs/<slug>`) işlemleri sunucu taraflı 10 dakikalık tek kullanımlık belirteçle onaylanır; uygulama anında durum değişmişse işlem iptal edilir (TOCTOU koruması).
- **Çevrimdışı odak alanı:** API anahtarı veya internet olmadan da odak sayacı, yerel görev sıralayıcı, SQLite devam notları ve proje FTS5 araması çalışır.
- **Otomatik kota/yoğunluk yedeği (`clar_agent/model.py`):** Birincil model olarak `gemini-helium` kullanır; `429`, `503` veya zaman aşımı durumunda aynı anahtarla `gemini-3-flash-preview` → `gemini-3.8-flash` → `gemini-2.5-flash` sırasına geçer, kısa bekleme süresi dolunca tekrar birincil modeli dener.
- **Salt okunur MCP sunucusu (`clar_agent/mcp_server.py`):** Güvendiğin yerel MCP istemcileri için stdio üzerinden `open_tasks`, `projects`, `recall` ve `recommend` araçlarını sunar.

### Güvenlik ve gizlilik sınırları

- **Yalnızca geri döngü (`127.0.0.1`):** `Host`, `Origin`, `X-Clar: 1` ve `application/json` başlıklarını doğrular, sıkı `Content-Security-Policy` uygular. Tek kullanıcılı yerel masaüstü içindir; ağa açılmamalıdır.
- **Serbest kabuk komutu yok:** Model yalnızca Pydantic ile doğrulanan sabit işlem türleri döndürür. Klasör ve not yolları sembolik bağlantı ve ev dizini dışına çıkma girişimlerine karşı denetlenir.
- **Sınırlı dosya kapsamı:** Yalnızca `~/.config/clar-agent/projects.json` içinde tanımladığın klasörler ve `.md` dosyaları istek üzerine okunur. Not kasasının tamamı indekslenmez ve hiçbir kaynak dosyaya yazılmaz.

### Kurulum

Gereksinimler: Linux masaüstü, Python 3.12+, [uv](https://docs.astral.sh/uv/), [Omarchy Focus](https://github.com/talhacaglar/omarchy-focus) CLI (`omarchy-focus`) ve isteğe bağlı Google AI Studio API anahtarı.

```bash
git clone https://github.com/talhacaglar/clar-agent.git
cd clar-agent
uv sync --frozen

mkdir -p ~/.config/clar-agent
cp projects.example.json ~/.config/clar-agent/projects.json
cp .env.example ~/.config/clar-agent/gemini.env
chmod 600 ~/.config/clar-agent/gemini.env
# ~/.config/clar-agent/gemini.env ve projects.json dosyalarını kendine göre düzenle

uv run uvicorn clar_agent.api:app --host 127.0.0.1 --port 8765
```

Tarayıcıda `http://127.0.0.1:8765/` adresini aç. Masaüstü başlatıcısı ve systemd kullanıcı servisi şablonları [`desktop/`](desktop/) klasöründedir.

### Testler

[`tests/test_core.py`](tests/test_core.py) içindeki **18 otomatik test**, gerçek Focus verisine dokunmamak için geçici `HOME` ve `XDG_*` dizinleri kullanır. Süre ayrıştırma, öncelik sıralama, FTS5 arama, sembolik bağlantı/yol güvenliği, `omarchy-focus` CLI entegrasyonu, `429`/`503`/zaman aşımı model yedeği, paylaşım izni, `prepare` onay planı, tek kullanımlık belirteç ve TOCTOU koruması kapsanır.

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```
