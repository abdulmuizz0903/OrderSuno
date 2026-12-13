"""One JSON-in, JSON-out call with a failover chain built for free API tiers.

Chain (each link optional except the first):
  1. Gemini models from GEN_MODELS / VERIFY_MODELS, e.g.
     "gemini-3.8-flash:5,gemini-3.5-flash-lite:15"  (model:RPM[:RPD])
  2. Any OpenAI-compatible endpoint (Groq, OpenRouter, a local server):
     FALLBACK_BASE_URL, FALLBACK_API_KEY, FALLBACK_MODEL, FALLBACK_RPM, FALLBACK_RPD

Per provider: requests are spaced to its RPM (the spacing survives restarts),
transient 429/5xx errors back off exponentially (honouring the server's
retry delay), and a daily-quota error marks the provider spent until the
quota resets (midnight Pacific for Gemini). When every provider is spent the
call raises QuotaExhausted; the scripts checkpoint and exit so the next run
resumes where this one stopped.

LLM_MOCK=1 swaps in an offline provider (see mock.py) for dry runs.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import env, env_float, env_int, paths
from .store import read_json, write_json_atomic

log = logging.getLogger("llm")

MAX_ATTEMPTS = env_int("LLM_MAX_ATTEMPTS", 5)
TIMEOUT_S = env_float("LLM_TIMEOUT_S", 180)


class QuotaExhausted(RuntimeError):
    """Every provider in the chain is out of quota (or failing) for now."""


class _DailyQuota(Exception):
    pass


class _RateLimited(Exception):
    def __init__(self, retry_after: float | None, text: str = ""):
        super().__init__(f"rate limited, retry after {retry_after}", text)
        self.retry_after = retry_after


class _Transient(Exception):
    pass


class _BadOutput(Exception):
    pass


class _Fatal(Exception):
    """Wrong key, unknown model, bad request: retrying will not help."""


@dataclass
class Provider:
    kind: str  # gemini | openai | mock
    model: str
    rpm: float
    rpd: int | None = None
    base_url: str = ""
    api_key: str = ""

    @property
    def name(self) -> str:
        return f"{self.kind}:{self.model}"

    @property
    def family(self) -> str:
        """Rough model family, to prefer a different one for blind verification."""
        low = self.model.lower()
        for fam in ("gemini", "gemma", "qwen", "llama", "mistral", "deepseek", "gpt", "mock"):
            if fam in low:
                return fam
        return self.kind


def _parse_models(spec: str, api_key: str) -> list[Provider]:
    out = []
    for part in [p.strip() for p in spec.split(",") if p.strip()]:
        bits = part.split(":")
        model = bits[0]
        rpm = float(bits[1]) if len(bits) > 1 and bits[1] else 5
        rpd = int(bits[2]) if len(bits) > 2 and bits[2] else None
        out.append(Provider("gemini", model, rpm, rpd, api_key=api_key))
    return out


def _fallback() -> Provider | None:
    base, model = env("FALLBACK_BASE_URL"), env("FALLBACK_MODEL")
    if not base or not model:
        return None
    rpd = env_int("FALLBACK_RPD", 0) or None
    return Provider("openai", model, env_float("FALLBACK_RPM", 20), rpd,
                    base_url=base.rstrip("/"), api_key=env("FALLBACK_API_KEY"))


def build_chain(role: str) -> list[Provider]:
    """Providers for "generate" or "verify", in the order they are tried."""
    if env("LLM_MOCK") in {"1", "true", "yes"}:
        return [Provider("mock", "mock-primary", 6000),
                Provider("mock", "mock-fallback", 6000)]
    key = env("GEMINI_API_KEY")
    default = "gemini-3.8-flash:5,gemini-3.5-flash-lite:15"
    if role == "verify":
        gemini = _parse_models(env("VERIFY_MODELS") or env("GEN_MODELS") or default, key) if key else []
    else:
        gemini = _parse_models(env("GEN_MODELS") or default, key) if key else []
    fb = _fallback()
    chain = list(gemini)
    if fb:
        # Blind verification is worth more from a different model family.
        prefer_fb = role == "verify" and env("VERIFY_PREFER_FALLBACK", "1") in {"1", "true", "yes"}
        chain = [fb, *chain] if prefer_fb else [*chain, fb]
    if not chain:
        raise SystemExit("No LLM configured: set GEMINI_API_KEY (and/or FALLBACK_BASE_URL + FALLBACK_MODEL), "
                         "or LLM_MOCK=1 for an offline dry run.")
    return chain


# ---------------------------------------------------------------- quota book

def _quota_day() -> str:
    """Gemini's daily quotas reset at midnight Pacific time."""
    return datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")


class QuotaBook:
    """Requests made today, spent providers and last-call times, on disk."""

    def __init__(self) -> None:
        self.path = paths.quota
        self.data = read_json(self.path, {}) or {}
        self._roll()

    def _roll(self) -> None:
        if self.data.get("day") != _quota_day():
            last = self.data.get("last_call", {})
            self.data = {"day": _quota_day(), "providers": {}, "last_call": last}

    def _p(self, name: str) -> dict:
        self._roll()
        return self.data["providers"].setdefault(name, {"requests": 0, "exhausted": False})

    def usable(self, prov: Provider) -> bool:
        p = self._p(prov.name)
        if p["exhausted"] and time.time() < p.get("retry_at", float("inf")):
            return False
        return prov.rpd is None or p["requests"] < prov.rpd

    def spend(self, prov: Provider) -> None:
        self._p(prov.name)["requests"] += 1
        self.data["last_call"][prov.name] = time.time()
        self.save()

    def exhaust(self, prov: Provider) -> None:
        """Bench a provider that reported a spent daily quota. It is tried again after a
        cooldown that doubles each time (15 min, 30, 60...), in case the error was not
        really the daily limit; the day's book resets at midnight Pacific anyway."""
        p = self._p(prov.name)
        p["strikes"] = p.get("strikes", 0) + 1
        p["exhausted"] = True
        p["retry_at"] = time.time() + COOLDOWN_S * 2 ** (p["strikes"] - 1)
        self.save()

    def wait_turn(self, prov: Provider) -> None:
        gap = 60.0 / max(prov.rpm, 0.01) * 1.05
        last = self.data.get("last_call", {}).get(prov.name, 0)
        delay = last + gap - time.time()
        if delay > 0:
            time.sleep(delay)

    def save(self) -> None:
        write_json_atomic(self.path, self.data)


# ---------------------------------------------------------------- transports

_RETRY_RE = re.compile(r"retry(?:Delay)?[\"' :]*(?:in )?([\d.]+)\s*s", re.I)
_QUOTA_ID_RE = re.compile(r"quota_?id[\"' :]+([A-Za-z0-9_-]+)", re.I)
_DAILY_TEXT_RE = re.compile(r"per ?day|requests_per_day|daily limit", re.I)
COOLDOWN_S = env_float("LLM_DAILY_COOLDOWN_S", 900)


def _is_daily(text: str) -> bool:
    """Google names each quota (GenerateRequestsPerDayPerProjectPerModel-FreeTier,
    ...PerMinute...). Only a violated per-day quota with no per-minute one counts."""
    ids = _QUOTA_ID_RE.findall(text)
    if ids:
        return any("perday" in i.lower() for i in ids) and not any("perminute" in i.lower() for i in ids)
    return bool(_DAILY_TEXT_RE.search(text))


def _retry_after(text: str) -> float | None:
    m = _RETRY_RE.search(text)
    return float(m.group(1)) if m else None


_gemini_clients: dict[str, object] = {}


def _call_gemini(prov: Provider, system: str, user: str, temperature: float, max_tokens: int,
                 thinking: str) -> str:
    from google import genai
    from google.genai import errors, types

    client = _gemini_clients.get(prov.api_key)
    if client is None:
        client = genai.Client(api_key=prov.api_key, http_options=types.HttpOptions(timeout=int(TIMEOUT_S * 1000)))
        _gemini_clients[prov.api_key] = client

    def config(with_thinking: bool):
        level = getattr(types.ThinkingLevel, thinking.upper(), None) if thinking else None
        return types.GenerateContentConfig(
            system_instruction=system, response_mime_type="application/json", temperature=temperature,
            max_output_tokens=max_tokens,
            thinking_config=types.ThinkingConfig(thinking_level=level) if with_thinking and level else None)

    try:
        try:
            resp = client.models.generate_content(model=prov.model, contents=user, config=config(True))
        except errors.ClientError as exc:
            if exc.code == 400 and "think" in str(exc).lower():
                resp = client.models.generate_content(model=prov.model, contents=user, config=config(False))
            else:
                raise
    except errors.ClientError as exc:
        text = str(exc)
        if exc.code == 429:
            if _is_daily(text):
                raise _DailyQuota(text) from exc
            raise _RateLimited(_retry_after(text), text) from exc
        if exc.code in (408, 409):
            raise _Transient(text) from exc
        raise _Fatal(text) from exc
    except errors.ServerError as exc:
        raise _Transient(str(exc)) from exc
    except Exception as exc:  # timeouts, connection resets
        if any(w in str(exc).lower() for w in ("timeout", "timed out", "connect", "reset")):
            raise _Transient(str(exc)) from exc
        raise
    if not resp.text:
        reason = resp.candidates[0].finish_reason if resp.candidates else "no candidates"
        raise _BadOutput(f"empty response ({reason})")
    return resp.text


def _call_openai(prov: Provider, system: str, user: str, temperature: float, max_tokens: int) -> str:
    import httpx

    body = {"model": prov.model, "temperature": temperature, "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    headers = {"Authorization": f"Bearer {prov.api_key}"} if prov.api_key else {}
    try:
        r = httpx.post(f"{prov.base_url}/chat/completions", json=body, headers=headers, timeout=TIMEOUT_S)
    except httpx.HTTPError as exc:
        raise _Transient(str(exc)) from exc
    if r.status_code == 429:
        if _is_daily(r.text):
            raise _DailyQuota(r.text[:300])
        ra = r.headers.get("retry-after")
        raise _RateLimited(float(ra) if ra and ra.replace(".", "").isdigit() else _retry_after(r.text))
    if r.status_code >= 500 or r.status_code in (408, 409):
        raise _Transient(f"{r.status_code} {r.text[:200]}")
    if r.status_code >= 400:
        raise _Fatal(f"{r.status_code} {r.text[:300]}")
    try:
        content = r.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, ValueError) as exc:
        raise _BadOutput(f"unexpected body: {r.text[:200]}") from exc
    if not content:
        raise _BadOutput("empty content")
    # Reasoning models (Qwen3 and others) may prefix their thinking.
    return re.sub(r"<think>.*?</think>", "", content, flags=re.S)


def parse_json(text: str):
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
        if start >= 0:
            try:
                return json.JSONDecoder().raw_decode(text[start:])[0]
            except json.JSONDecodeError:
                pass
        raise _BadOutput(f"not JSON: {text[:160]!r}")


# ---------------------------------------------------------------- the client

class LLM:
    def __init__(self, role: str, thinking: str | None = None) -> None:
        self.role = role
        self.chain = build_chain(role)
        self.quota = QuotaBook()
        self.thinking = thinking if thinking is not None else env(
            "VERIFY_THINKING" if role == "verify" else "GEN_THINKING", "low")
        self.disabled: set[str] = set()  # fatal errors this session
        self.calls = 0

    def describe(self) -> str:
        return " → ".join(f"{p.name} ({p.rpm:g} rpm)" for p in self.chain)

    def families(self) -> list[str]:
        return [p.family for p in self.chain]

    def call(self, task: str, system: str, user: str, *, temperature: float = 0.9,
             max_tokens: int = 16000, avoid_family: str | None = None) -> tuple[object, str]:
        """Parsed JSON and the provider that produced it. Raises QuotaExhausted."""
        chain = self.chain
        if avoid_family:
            chain = sorted(chain, key=lambda p: p.family == avoid_family)  # stable: others first
        errors_seen = []
        for prov in chain:
            if prov.name in self.disabled or not self.quota.usable(prov):
                continue
            for attempt in range(MAX_ATTEMPTS):
                self.quota.wait_turn(prov)
                self.quota.spend(prov)  # a failed request still counts against free quotas
                self.calls += 1
                try:
                    if prov.kind == "gemini":
                        text = _call_gemini(prov, system, user, temperature, max_tokens, self.thinking)
                    elif prov.kind == "openai":
                        text = _call_openai(prov, system, user, temperature, max_tokens)
                    else:
                        from . import mock
                        text = mock.respond(prov, task, system, user)
                    return parse_json(text), prov.name
                except _DailyQuota as exc:
                    log.warning("%s: daily quota spent (%s); switching provider",
                                prov.name, ", ".join(_QUOTA_ID_RE.findall(str(exc))) or str(exc)[:200])
                    self.quota.exhaust(prov)
                    break
                except _RateLimited as exc:
                    delay = max(exc.retry_after or 0, 2 ** attempt * 5) + random.uniform(0, 2)
                    log.info("%s: rate limited (%s), waiting %.0f s", prov.name,
                             ", ".join(_QUOTA_ID_RE.findall(str(exc.args))) or "per-minute", delay)
                    time.sleep(delay)
                except (_Transient, _BadOutput) as exc:
                    errors_seen.append(f"{prov.name}: {exc}")
                    delay = 2 ** attempt * 2 + random.uniform(0, 1)
                    log.info("%s: %s; retry in %.0f s", prov.name, str(exc)[:160], delay)
                    time.sleep(delay)
                except _Fatal as exc:
                    log.error("%s: %s; not using it this run", prov.name, str(exc)[:300])
                    self.disabled.add(prov.name)
                    break
            else:
                log.warning("%s: %d attempts failed; trying the next provider", prov.name, MAX_ATTEMPTS)
        waits = [self.quota._p(p.name).get("retry_at", 0) - time.time() for p in self.chain
                 if p.name not in self.disabled and self.quota._p(p.name)["exhausted"]]
        soon = [w for w in waits if 0 < w <= env_float("LLM_MAX_WAIT_S", 1800)]
        if soon and len(soon) == len(waits) and not errors_seen:
            log.warning("every provider is benched; waiting %.0f s for the first to be retried", min(soon))
            time.sleep(min(soon) + 1)
            return self.call(task, system, user, temperature=temperature, max_tokens=max_tokens,
                             avoid_family=avoid_family)
        raise QuotaExhausted("No provider could answer: " + "; ".join(errors_seen[-3:])
                             if errors_seen else "Every provider is out of quota for now")
