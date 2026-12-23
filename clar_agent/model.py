"""Gemini transport with structured output and automatic quota/load fallback."""

import json
import os
import re
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

DEFAULT_MODEL = "gemini-helium"
DEFAULT_FALLBACKS = ("gemini-3-flash-preview", "gemini-3.8-flash", "gemini-2.5-flash")
MODEL_NAME_RE = re.compile(r"[a-zA-Z0-9.-]+")
COOLDOWN_SECONDS = {429: 300.0, 503: 60.0, "timeout": 60.0}
_cooldown_until: dict[str, float] = {}


def config():
    path = Path(os.environ.get("CLAR_GEMINI_FILE", Path.home() / ".config/clar-agent/gemini.env"))
    values = dotenv_values(path, interpolate=False) if path.is_file() else {}
    return (
        os.getenv("GEMINI_API_KEY") or values.get("GEMINI_API_KEY"),
        os.getenv("CLAR_MODEL", DEFAULT_MODEL),
    )


def candidates(primary):
    raw = os.getenv("CLAR_FALLBACK_MODELS")
    extras = DEFAULT_FALLBACKS if raw is None else [m.strip() for m in raw.split(",") if m.strip()]
    ordered = []
    for name in (primary, *extras):
        if name and MODEL_NAME_RE.fullmatch(name) and name not in ordered:
            ordered.append(name)
    now = time.monotonic()
    ready = [name for name in ordered if _cooldown_until.get(name, 0.0) <= now]
    return ready or ordered


def _generation_config(model_name, schema):
    cfg = {
        "responseMimeType": "application/json",
        "responseSchema": schema,
    }
    if not model_name.startswith("gemini-2.5"):
        cfg["thinkingConfig"] = {"thinkingLevel": "LOW"}
    return cfg


def _request(token, model_name, prompt, inputs, schema, read_timeout):
    return httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
        headers={"x-goog-api-key": token},
        json={
            "systemInstruction": {"parts": [{"text": prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": json.dumps(inputs, ensure_ascii=False)}],
                }
            ],
            "generationConfig": _generation_config(model_name, schema),
        },
        timeout=httpx.Timeout(read_timeout, connect=8),
        trust_env=False,
    )


def generate(prompt, inputs, schema):
    token, primary = config()
    if not token or not MODEL_NAME_RE.fullmatch(primary):
        raise ValueError("Model bağlantısı ayarlanmamış. Yerel görevleri kullanabilirsin.")
    models = candidates(primary)
    last_error = None
    try:
        for index, model_name in enumerate(models):
            is_last = index == len(models) - 1
            attempts = 2 if is_last else 1
            read_timeout = 35 if is_last else 15
            for attempt in range(attempts):
                try:
                    response = _request(token, model_name, prompt, inputs, schema, read_timeout)
                except httpx.TimeoutException:
                    _cooldown_until[model_name] = time.monotonic() + COOLDOWN_SECONDS["timeout"]
                    last_error = "timeout"
                    if is_last:
                        raise
                    break
                code = response.status_code
                if code in (429, 503):
                    _cooldown_until[model_name] = time.monotonic() + COOLDOWN_SECONDS[code]
                    last_error = code
                    if code == 503 and is_last and attempt == 0:
                        time.sleep(1.0)
                        continue
                    break
                response.raise_for_status()
                _cooldown_until.pop(model_name, None)
                parts = response.json()["candidates"][0]["content"]["parts"]
                return json.loads(
                    next(p["text"] for p in reversed(parts) if "text" in p and not p.get("thought"))
                )
        if last_error == 429:
            raise ValueError("Model kotası şimdilik doldu. Biraz sonra tekrar dene.")
        if last_error == "timeout":
            raise ValueError("Yanıt zaman aşımına uğradı. Mesajı tekrar gönderebilirsin.")
        raise ValueError("Model şu anda yoğun. Biraz sonra tekrar dene.")
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        reason = {
            400: "İstek veya anahtar kabul edilmedi.",
            401: "Anahtar geçersiz.",
            403: "Bu model için erişim yok.",
            404: "Model bulunamadı.",
            429: "API kotası veya istek sınırı doldu.",
            503: "Model şu anda yoğun. Biraz sonra tekrar dene.",
        }
        raise ValueError(f"Model ({code}) · {reason.get(code, 'Servis yanıt vermedi.')}") from None
    except httpx.TimeoutException:
        raise ValueError("Yanıt zaman aşımına uğradı. Mesajı tekrar gönderebilirsin.") from None
    except httpx.RequestError:
        raise ValueError("Model bağlantısı kurulamadı. Yerel görevleri kullanabilirsin.") from None
    except (KeyError, IndexError, ValueError, TypeError, StopIteration) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith(("Model ", "Yanıt ")):
            raise
        raise ValueError("Model yanıtı okunamadı. Yeniden dene.") from None
