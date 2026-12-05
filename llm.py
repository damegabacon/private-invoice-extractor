"""Minimal Ollama client: send a document, get back JSON that matches a schema."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

_host = os.environ.get("OLLAMA_HOST", "127.0.0.1:11434").strip().rstrip("/").replace("0.0.0.0", "127.0.0.1")
HOST = _host if _host.startswith("http") else "http://" + _host
MODEL = os.environ.get("INVOICE_MODEL", "qwen3.5:9b")
NUM_CTX = int(os.environ.get("INVOICE_CTX", "16384"))


class LLMError(RuntimeError):
    pass


def _post(path: str, payload: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        HOST + path, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        raise LLMError(f"Ollama HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from e
    except urllib.error.URLError as e:
        raise LLMError(f"Can't reach Ollama at {HOST}: {e.reason}. Is Ollama running?") from e
    except TimeoutError as e:
        raise LLMError(f"Ollama took longer than {timeout}s") from e


_caps: dict[str, list[str]] = {}


def check_model(model: str = MODEL) -> list[str]:
    """Fail early with a clear message if the model isn't installed; return its capabilities."""
    if model not in _caps:
        try:
            info = _post("/api/show", {"model": model}, timeout=30)
        except LLMError as e:
            if "404" in str(e) or "not found" in str(e).lower():
                raise LLMError(f"Model {model} is not installed. Run: ollama pull {model}") from e
            raise
        _caps[model] = info.get("capabilities") or []
    return _caps[model]


def skeleton(schema: dict):
    """An empty example object with the schema's exact keys, to show the model the shape."""
    t = schema.get("type")
    if t == "object":
        return {k: skeleton(v) for k, v in schema.get("properties", {}).items()}
    if t == "array":
        return [skeleton(schema.get("items", {}))]
    return 0 if t in ("number", "integer") else ""


def missing_keys(value, schema: dict, path: str = "") -> list[str]:
    """Required keys the reply left out, as dotted paths (line_items[0].amount)."""
    if schema.get("type") == "object":
        if not isinstance(value, dict):
            return [path or "(top level)"]
        out = [f"{path}{k}" for k in schema.get("required", []) if k not in value]
        for k, sub in schema.get("properties", {}).items():
            if k in value:
                out += missing_keys(value[k], sub, f"{path}{k}.")
        return out
    if schema.get("type") == "array" and isinstance(value, list):
        return [m for i, v in enumerate(value)
                for m in missing_keys(v, schema.get("items", {}), f"{path.rstrip('.')}[{i}].")]
    return []


def parse_json_reply(content: str) -> dict:
    """Accept a bare object or one wrapped in ``` fences or stray text."""
    start, end = content.find("{"), content.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in the reply")
    return json.loads(content[start:end + 1])


def extract_json(
    system: str,
    prompt: str,
    schema: dict,
    *,
    images: list[str] | None = None,
    model: str = MODEL,
    timeout: float = 900,
    retries: int = 1,
) -> dict:
    """Ask the model for a JSON object matching `schema`; validate it and retry once if needed.

    The exact keys go in the prompt and the reply is checked here, because Ollama doesn't
    enforce `format` schemas for every model (Qwen3.5 with thinking off ignores it).
    Images are base64-encoded PNG/JPEG.
    """
    caps = check_model(model)
    if images and "vision" not in caps:
        raise LLMError(f"{model} can't read images; use a vision model for scans and photos.")
    shape = json.dumps(skeleton(schema))
    user: dict = {"role": "user", "content": (
        f"{prompt}\n\nReply with only one JSON object, no code fences, with exactly these keys "
        f"(the values here are just placeholders):\n{shape}"
    )}
    if images:
        user["images"] = images
    messages = [{"role": "system", "content": system}, user]
    payload: dict = {
        "model": model,
        "stream": False,
        "format": schema,  # honoured by some models; harmless where it isn't
        "keep_alive": "15m",
        "options": {"temperature": 0, "num_ctx": NUM_CTX, "num_predict": 3000},
    }
    if "thinking" in caps:
        payload["think"] = False  # with thinking on, schema output can run on for many minutes

    problem = ""
    for _ in range(retries + 1):
        data = _post("/api/chat", {**payload, "messages": messages}, timeout)
        content = data.get("message", {}).get("content", "")
        try:
            result = parse_json_reply(content)
            missing = missing_keys(result, schema)
            if not missing:
                return result
            problem = "it is missing these keys: " + ", ".join(missing[:10])
        except ValueError as e:  # JSONDecodeError is a ValueError
            problem = f"it isn't valid JSON ({e})"
        messages = messages + [
            {"role": "assistant", "content": content},
            {"role": "user", "content": f"That reply can't be used because {problem}. "
                                        f"Reply again with only the JSON object, using exactly these keys:\n{shape}"},
        ]
    raise LLMError(f"Model reply unusable after {retries + 1} tries: {problem}")
