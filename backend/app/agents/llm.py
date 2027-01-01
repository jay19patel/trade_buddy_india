"""The only code that talks to a language model, through LiteLLM: the owner's model, then the fallbacks.

The answer's shape is asked for in words and checked here, not by a provider's own schema feature: so any
model can be put in on the Settings page."""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.errors import AppError, Unavailable
from app.settings import Settings

SECONDS = 180
MOST_TOKENS = 12_000  # thinking is counted in it
LOCAL = "ollama_chat/"  # a model Ollama runs on this machine
LOCAL_SECONDS = 600  # it is slower
LOCAL_CONTEXT = 16_384  # tokens. Left alone Ollama may open 4,096 and silently cut the question off
TRIES = 2  # a model: an answer of the wrong shape is sent back once

log = logging.getLogger(__name__)


class AiError(AppError):
    """No model gave an answer that can be used."""

    status = 502


@dataclass
class Used:
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0  # dollars
    priced: bool = True  # False: LiteLLM has no price for a model that was used
    calls: int = 0


def models(s: Settings) -> list[tuple[str, str]]:
    """(model, key), the first choice first."""
    return [(m, k) for m, k in ((s.ai_model, s.ai_key), (s.ai_model_2, s.ai_key_2), (s.ai_model_3, s.ai_key_3)) if m]


def local() -> list[dict[str, Any]]:
    """The models Ollama has on this machine that can answer a question, named as LiteLLM names them."""
    base = os.environ.get("OLLAMA_API_BASE") or "http://localhost:11434"  # LiteLLM reads the same one
    try:
        found = httpx.get(f"{base.rstrip('/')}/api/tags", timeout=5).raise_for_status().json()["models"]
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError) as exc:
        raise Unavailable(f"Ollama did not answer at {base} ({type(exc).__name__}): is it running?") from None
    return [
        {"model": LOCAL + m["name"], "gb": round(m.get("size", 0) / 1e9, 1)} for m in found
        if "completion" in m.get("capabilities", ["completion"]) and not m.get("remote_host")  # not one that only makes embeddings, nor one in Ollama's cloud
    ]


def _complete(model: str, key: str, messages: list[dict[str, str]], most: int = MOST_TOKENS) -> Any:
    import litellm  # takes a second to load, and only an agent's run needs it

    litellm.suppress_debug_info = True
    litellm.telemetry = False
    logging.getLogger("LiteLLM").setLevel(logging.CRITICAL)
    if model.startswith(LOCAL):  # thinking aloud would take it many minutes; a key meant for another provider is not sent to it
        return litellm.completion(model=model, messages=messages, max_tokens=most, timeout=LOCAL_SECONDS, num_ctx=LOCAL_CONTEXT, reasoning_effort="none")
    return litellm.completion(model=model, api_key=key or None, messages=messages, max_tokens=most, timeout=SECONDS)


def _price(answer: Any) -> float | None:
    import litellm

    try:
        return float(litellm.completion_cost(completion_response=answer))
    except Exception:  # a model it has no price for
        return None


def _safe(exc: Exception, key: str) -> str:
    """What went wrong, without the key some providers repeat."""
    text = f"{type(exc).__name__}: {exc}"
    return (text.replace(key, "***") if key else text)[:300]


def _read[T: BaseModel](text: str, shape: type[T]) -> T:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the answer")
    return shape.model_validate_json(text[start:end + 1])


def _count(used: Used, model: str, answer: Any) -> None:
    usage = getattr(answer, "usage", None)
    used.model = model
    used.calls += 1
    used.tokens_in += getattr(usage, "prompt_tokens", 0) or 0
    used.tokens_out += getattr(usage, "completion_tokens", 0) or 0
    price = _price(answer)
    used.cost += price or 0
    used.priced = used.priced and price is not None


def ask[T: BaseModel](s: Settings, system: str, user: str, shape: type[T], check: Callable[[T], None], used: Used, say: Callable[[str], None]) -> T:
    """The first answer of the right shape that `check` lets through. `used` is filled as it is spent, so
    a run that fails is counted too."""
    if not (choices := models(s)):
        raise AiError("no model is set: choose one under Settings, AI")
    system = f"{system}\n\nAnswer with one JSON object and nothing else. Its JSON Schema:\n{json.dumps(shape.model_json_schema())}"
    why = ""
    for model, key in choices:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        for _ in range(TRIES):
            say(f"Asking {model}")
            began = time.time()
            try:
                answer = _complete(model, key, messages)
            except Exception as exc:  # every provider has its own: whatever it is, the next model is asked
                why = _safe(exc, key)
                say(f"{model} failed: {why}")
                break
            _count(used, model, answer)
            text = answer.choices[0].message.content or ""
            say(f"{model} answered in {time.time() - began:.0f}s")
            try:
                out = _read(text, shape)
                check(out)
                return out
            except (ValidationError, ValueError) as exc:
                why = f"{model}: the answer cannot be used: {str(exc)[:400]}"
                say(why)
                messages += [{"role": "assistant", "content": text or "(empty)"}, {"role": "user", "content": f"That cannot be used: {str(exc)[:800]}\nSend the whole corrected JSON object."}]
    raise AiError(f"no model gave a usable answer. Last: {why}"[:400])


def test(s: Settings) -> list[dict[str, Any]]:
    """One short question to each model that is set."""
    out = []
    for model, key in models(s):
        try:
            _complete(model, key, [{"role": "user", "content": "Reply with the word ok."}], 1_000)
            out.append({"model": model, "error": ""})
        except Exception as exc:
            out.append({"model": model, "error": _safe(exc, key)})
    return out
