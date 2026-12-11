"""AI providers: NVIDIA / OpenAI-compatible / Google Gemini / custom.
Streaming chat with tool-calling, automatic fallback across providers,
and full error reporting through the activity bus."""
import json
import threading
import time

import requests

from . import activity

TOOL_PROTOCOL_NOTE = (
    "\n\n[TOOL PROTOCOL] This endpoint does not accept native function tools. "
    "To call a tool, reply with a single fenced block exactly like this:\n"
    "```tool\n{\"name\": \"tool_name\", \"arguments\": {...}}\n```\n"
    "You may emit several such blocks (one per line) when multiple tools are needed. "
    "Do not write prose inside the block. If no tool is needed, just answer normally."
)


class ProviderError(Exception):
    def __init__(self, message, provider="", retryable=False, status=0):
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.retryable = retryable
        self.status = status


def _sse_lines(resp):
    for raw in resp.iter_lines(decode_unicode=True):
        if not raw:
            continue
        raw = raw.strip()
        if raw.startswith("data:"):
            raw = raw[5:].strip()
        if raw == "[DONE]":
            break
        if raw:
            yield raw


def _tool_calls_accum():
    return {}


def _apply_delta_tool_calls(acc, deltas):
    """Accumulate OpenAI-style streamed tool_calls deltas -> list of calls."""
    for d in deltas:
        if not isinstance(d, dict):
            continue
        idx = d.get("index", 0)
        slot = acc.setdefault(idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
        if d.get("id"):
            slot["id"] = d["id"]
        fn = d.get("function") or {}
        if fn.get("name"):
            slot["function"]["name"] += fn["name"]
        if fn.get("arguments"):
            slot["function"]["arguments"] += fn["arguments"]
    return [acc[k] for k in sorted(acc.keys())]


class BaseProvider:
    kind = "base"

    def __init__(self, cfg):
        self.cfg = dict(cfg)

    def chat(self, messages, tools, on_token, stop_flag):
        raise NotImplementedError


def _sleep_backoff(attempt, resp=None, stop_flag=None):
    """Exponential backoff (2/5/12/30s) honoring Retry-After. Stop-aware."""
    delays = (2, 5, 12, 30)
    wait = delays[min(attempt - 1, len(delays) - 1)]
    status = resp.status_code if resp is not None else "?"
    if resp is not None:
        ra = resp.headers.get("Retry-After") or resp.headers.get("retry-after")
        try:
            if ra:
                wait = max(wait, min(int(float(ra)), 60))
        except (TypeError, ValueError):
            pass
    kind = "rate limit (429)" if status == 429 else f"transient error (HTTP {status})"
    activity.activity(
        f"AI {kind} — waiting {wait}s before retry {attempt}/4 …", "warn")
    for _ in range(int(wait)):
        if stop_flag is not None and stop_flag.is_set():
            break
        time.sleep(1)
    return wait


class OpenAIProvider(BaseProvider):
    """NVIDIA / OpenAI / Groq / LM Studio / Ollama / custom OpenAI-compatible."""
    kind = "openai"

    def chat(self, messages, tools, on_token, stop_flag):
        cfg = self.cfg
        base = (cfg.get("base_url") or "").rstrip("/")
        if not base:
            raise ProviderError("Base URL is empty", cfg.get("label", ""), False)
        url = base + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {cfg.get('api_key', '')}",
            "Content-Type": "application/json",
        }
        payload = {
            "messages": messages,
            "model": cfg.get("model") or "",
            "max_tokens": int(cfg.get("max_tokens") or 4096),
            "temperature": float(cfg.get("temperature", 0.7)),
            "top_p": float(cfg.get("top_p", 0.95)),
            "stream": bool(cfg.get("stream", True)),
        }
        if cfg.get("seed") is not None:
            payload["seed"] = cfg["seed"]
        use_native_tools = bool(tools) and not cfg.get("_no_tools")
        if use_native_tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        text_buffer = ""
        tool_acc = _tool_calls_accum()
        tool_mode = False          # streaming in text-tool protocol mode
        saw_tool_block = False

        def emit_text(t):
            nonlocal text_buffer
            if t:
                text_buffer += t
                on_token(t)

        def parse_protocol_blocks(full):
            """Extract ```tool ... ``` blocks from assistant text."""
            calls, cleaned = [], []
            i = 0
            while True:
                start = full.find("```tool", i)
                if start == -1:
                    cleaned.append(full[i:])
                    break
                cleaned.append(full[i:start])
                end = full.find("```", start + 7)
                if end == -1:
                    cleaned.append(full[start:])
                    break
                block = full[start + 7:end].strip()
                try:
                    obj = json.loads(block)
                    if isinstance(obj, dict) and obj.get("name"):
                        calls.append({
                            "id": f"call_{len(calls)}_{int(time.time()*1000)}",
                            "type": "function",
                            "function": {"name": obj["name"],
                                         "arguments": json.dumps(obj.get("arguments") or {})},
                        })
                except Exception:
                    cleaned.append(full[start:end + 3])
                i = end + 3
            return calls, "".join(cleaned)

        last_err = None
        for attempt in (1, 2, 3, 4):
            if stop_flag is not None and stop_flag.is_set():
                raise ProviderError("Stopped by user", cfg.get("label", ""), False)
            try:
                resp = requests.post(url, headers=headers, json=payload, stream=True,
                                     timeout=(15, 300))
            except requests.RequestException as e:
                last_err = ProviderError(f"Network error: {e}", cfg.get("label", ""), True)
                if attempt < 4:
                    _sleep_backoff(attempt, None, stop_flag)
                    continue
                raise last_err

            if resp.status_code >= 400:
                body = ""
                try:
                    body = resp.text[:600]
                except Exception:
                    pass
                retryable = resp.status_code in (408, 409, 429, 500, 502, 503, 504)
                # Some gateways reject the `tools` param -> retry with text protocol
                if use_native_tools and ("tool" in body.lower() or resp.status_code == 400) \
                        and "tools" in body.lower():
                    cfg["_no_tools"] = True
                    use_native_tools = False
                    payload.pop("tools", None)
                    payload.pop("tool_choice", None)
                    for m in payload["messages"]:
                        if m.get("role") == "system":
                            m["content"] = (m["content"] or "") + TOOL_PROTOCOL_NOTE
                            break
                    else:
                        payload["messages"] = [{"role": "system",
                                                "content": "You are a helpful agent." + TOOL_PROTOCOL_NOTE}] + payload["messages"]
                    continue
                if retryable and attempt < 4:
                    last_err = ProviderError(f"HTTP {resp.status_code}: {body}",
                                             cfg.get("label", ""), True, resp.status_code)
                    _sleep_backoff(attempt, resp, stop_flag)
                    continue
                raise ProviderError(f"HTTP {resp.status_code}: {body}",
                                    cfg.get("label", ""), retryable, resp.status_code)

            # ---- stream ----
            text_buffer = ""
            tool_acc = _tool_calls_accum()
            tool_mode = False
            saw_tool_block = False
            protocol_buffer = ""
            try:
                for raw in _sse_lines(resp):
                    if stop_flag is not None and stop_flag.is_set():
                        break
                    try:
                        obj = json.loads(raw)
                    except Exception:
                        continue
                    if obj.get("error"):
                        raise ProviderError(str(obj["error"]), cfg.get("label", ""), False)
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if content:
                        if use_native_tools:
                            emit_text(content)
                        else:
                            # text-tool protocol: withhold ```tool``` blocks from display
                            protocol_buffer += content
                            while True:
                                bstart = protocol_buffer.find("```tool")
                                if bstart == -1:
                                    # keep a small tail in case the marker is split,
                                    # but never drop anything when buffer <= tail size
                                    if len(protocol_buffer) > 8:
                                        emit_text(protocol_buffer[:-8])
                                        protocol_buffer = protocol_buffer[-8:]
                                    break
                                emit_text(protocol_buffer[:bstart])
                                protocol_buffer = protocol_buffer[bstart:]
                                bend = protocol_buffer.find("```", 7)
                                if bend == -1:
                                    break  # wait for more data
                                saw_tool_block = True
                                protocol_buffer = protocol_buffer[bend + 3:]
                    tcs = delta.get("tool_calls")
                    if tcs:
                        _apply_delta_tool_calls(tool_acc, tcs)
            except ProviderError:
                raise
            except Exception as e:
                raise ProviderError(f"Stream error: {e}", cfg.get("label", ""), True)

            if use_native_tools:
                calls = [c for c in tool_acc.values() if c["function"].get("name")]
                return {"role": "assistant", "content": text_buffer or None,
                        "tool_calls": calls or None}
            else:
                if protocol_buffer:
                    emit_text(protocol_buffer)
                calls, cleaned = parse_protocol_blocks(text_buffer)
                return {"role": "assistant", "content": cleaned.strip() or None,
                        "tool_calls": calls or None}

        raise last_err or ProviderError("Unknown provider error", cfg.get("label", ""), True)


class GoogleProvider(BaseProvider):
    """Google Gemini (generativelanguage) with SSE streaming + function calling."""
    kind = "google"

    def chat(self, messages, tools, on_token, stop_flag):
        cfg = self.cfg
        base = (cfg.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        model = cfg.get("model") or "gemini-2.5-flash"
        url = f"{base}/models/{model}:streamGenerateContent"
        params = {"alt": "sse", "key": cfg.get("api_key", "")}

        system_parts, contents = [], []
        for m in messages:
            role = m.get("role")
            content = m.get("content")
            if isinstance(content, list):  # openai-style multimodal -> flatten text
                content = "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
            if role == "system":
                system_parts.append(str(content or ""))
            elif role == "user":
                contents.append({"role": "user", "parts": [{"text": str(content or "")}]})
            elif role == "assistant":
                parts = []
                if content:
                    parts.append({"text": str(content)})
                for tc in (m.get("tool_calls") or []):
                    fn = tc.get("function", {})
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except Exception:
                        args = {}
                    fcp = {"functionCall": {"name": fn.get("name", ""), "args": args}}
                    # Gemini 3.x requires replaying thought signatures with
                    # function calls — missing it → HTTP 400 "Function call
                    # is missing a thought_signature".
                    sig = tc.get("thought_signature")
                    if sig:
                        fcp["thoughtSignature"] = sig
                    parts.append(fcp)
                if parts:
                    contents.append({"role": "model", "parts": parts})
            elif role == "tool":
                contents.append({"role": "user", "parts": [{
                    "functionResponse": {
                        "name": m.get("name", "tool"),
                        "response": _safe_json(m.get("content")),
                    }}]})

        payload = {
            "contents": contents,
            "generationConfig": {
                "maxOutputTokens": int(cfg.get("max_tokens") or 8192),
                "temperature": float(cfg.get("temperature", 0.7)),
                "topP": float(cfg.get("top_p", 0.95)),
            },
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n".join(system_parts)}]}
        if cfg.get("seed") is not None:
            payload["generationConfig"]["seed"] = int(cfg["seed"])
        if tools:
            payload["tools"] = [{"functionDeclarations": [
                {"name": t["function"]["name"],
                 "description": t["function"].get("description", ""),
                 "parameters": t["function"].get("parameters", {})}
                for t in tools
            ]}]

        text = ""
        fn_calls = []
        last_err = None
        for attempt in (1, 2, 3, 4):
            if stop_flag is not None and stop_flag.is_set():
                raise ProviderError("Stopped by user", cfg.get("label", ""), False)
            try:
                resp = requests.post(url, params=params, json=payload, stream=True,
                                     timeout=(15, 300))
            except requests.RequestException as e:
                last_err = ProviderError(f"Network error: {e}", cfg.get("label", ""), True)
                if attempt < 4:
                    _sleep_backoff(attempt, None, stop_flag)
                    continue
                raise last_err
            if resp.status_code >= 400:
                body = ""
                try:
                    body = resp.text[:600]
                except Exception:
                    pass
                retryable = resp.status_code in (408, 429, 500, 502, 503, 504)
                if retryable and attempt < 4:
                    _sleep_backoff(attempt, resp, stop_flag)
                    continue
                raise ProviderError(f"HTTP {resp.status_code}: {body}",
                                    cfg.get("label", ""), retryable, resp.status_code)
            try:
                for raw in _sse_lines(resp):
                    if stop_flag is not None and stop_flag.is_set():
                        break
                    try:
                        obj = json.loads(raw)
                    except Exception:
                        continue
                    if obj.get("error"):
                        raise ProviderError(str(obj["error"]), cfg.get("label", ""), False)
                    for cand in obj.get("candidates") or []:
                        for part in (cand.get("content") or {}).get("parts") or []:
                            if part.get("text"):
                                text += part["text"]
                                on_token(part["text"])
                            fc = part.get("functionCall")
                            if fc:
                                call = {
                                    "id": f"call_{len(fn_calls)}_{int(time.time()*1000)}",
                                    "type": "function",
                                    "function": {"name": fc.get("name", ""),
                                                 "arguments": json.dumps(fc.get("args") or {})},
                                }
                                sig = part.get("thoughtSignature")
                                if sig:
                                    call["thought_signature"] = sig
                                fn_calls.append(call)
            except ProviderError:
                raise
            except Exception as e:
                raise ProviderError(f"Stream error: {e}", cfg.get("label", ""), True)
            return {"role": "assistant", "content": text.strip() or None,
                    "tool_calls": fn_calls or None}
        raise last_err or ProviderError("Unknown provider error", cfg.get("label", ""), True)


def _safe_json(s):
    try:
        return json.loads(s)
    except Exception:
        return {"result": str(s)}


PROVIDER_TYPES = {"openai": OpenAIProvider, "google": GoogleProvider}


def make_provider(cfg):
    cls = PROVIDER_TYPES.get(cfg.get("type") or "openai", OpenAIProvider)
    return cls(cfg)


def run_with_fallback(messages, tools, on_token, stop_flag, note=None):
    """Try the enabled provider chain in order. Emits activity on fallback.
    Returns (assistant_message, provider_label)."""
    from . import settings_store
    chain, settings = settings_store.provider_chain()
    if not chain:
        raise ProviderError(
            "No AI provider configured. Open Settings (gear, bottom-right) and add an API key.",
            "", False)

    fallback_on = bool(settings.get("fallback_enabled", True))
    errors = []
    tried = []
    for i, cfg in enumerate(chain):
        label = cfg.get("label") or cfg.get("id")
        if tried:
            if not fallback_on:
                break
            activity.activity(f"Falling back to provider: {label}", "warn")
        tried.append(label)
        if note:
            note(f"Provider: {label}")
        provider = make_provider(cfg)
        try:
            result = provider.chat(messages, tools, on_token, stop_flag)
            if tried and len(tried) > 1:
                activity.activity(f"Provider {label} succeeded after fallback", "ok")
            return result, label
        except ProviderError as e:
            errors.append(f"{label}: {e.message}")
            level = "warn" if e.retryable or e.status in (401, 403, 404, 429) else "err"
            activity.activity(f"Provider {label} failed -> {e.message[:300]}", level)
            if not fallback_on:
                break
            if stop_flag is not None and stop_flag.is_set():
                break
        except Exception as e:
            errors.append(f"{label}: {e}")
            activity.activity(f"Provider {label} failed -> {e}", "err")
            if not fallback_on:
                break
    raise ProviderError("All providers failed:\n" + "\n".join(errors), "", False)


def test_provider(cfg):
    """Quick non-stream ping used by the Settings 'Test' button."""
    try:
        provider = make_provider(cfg)
        msgs = [{"role": "user", "content": "Reply with exactly one word: PONG"}]
        stop = threading.Event()
        tokens = []
        result = provider.chat(msgs, None, lambda t: tokens.append(t), stop)
        reply = (result.get("content") or "".join(tokens)).strip()
        if not reply:
            reply = "connected (endpoint OK, model returned no text)"
        return True, reply[:200]
    except ProviderError as e:
        return False, e.message[:400]
    except Exception as e:
        return False, str(e)[:400]
