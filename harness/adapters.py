"""Seat adapters use operator-provided credentials and normalized usage receipts."""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from session import deadline, digest, encode

KEYS = {
    "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY", "openrouter": "OPENROUTER_API_KEY",
    "qwen": "QWEN_API_KEY", "ollama": None,
}
MODELS = {
    "openai": "gpt-5.4-mini", "anthropic": "claude-haiku-4-5-20251001",
    "gemini": "gemini-2.5-flash", "openrouter": "qwen/qwen3.8-flash",
    "qwen": "qwen-plus",
}
URLS = {
    "openai": "https://api.openai.com/v1/responses",
    "anthropic": "https://api.anthropic.com/v1/messages",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "qwen": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions",
    "ollama": "http://localhost:11434/api/chat",
}
SCHEMA = dict(type="object", properties={"choice": {"type": "integer"}},
              required=["choice"], additionalProperties=False)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def extract(provider: str, body: dict[str, Any]) -> dict[str, Any]:
    if provider == 'openai':
        text = ''.join(c.get('text', '') for item in body.get('output', [])
                       if item.get('type') == 'message' for c in item.get('content', [])
                       if c.get('type') == 'output_text')
        u = body.get('usage', {})
        return dict(text=text, complete=body.get('status') == 'completed',
                    model=body.get('model'), input=u.get('input_tokens'),
                    output=u.get('output_tokens'), reason=body.get('status'))
    if provider == 'anthropic':
        text = ''.join(c.get('text', '') for c in body.get('content', [])
                       if c.get('type') == 'text')
        u = body.get('usage', {})
        return dict(text=text, complete=body.get('stop_reason') == 'end_turn',
                    model=body.get('model'), input=u.get('input_tokens'),
                    output=u.get('output_tokens'), reason=body.get('stop_reason'))
    if provider == 'gemini':
        c = body.get('candidates', [{}])[0]
        text = ''.join(p.get('text', '') for p in c.get('content', {}).get('parts', [])
                       if not p.get('thought', False))
        u = body.get('usageMetadata', {})
        out = (u["candidatesTokenCount"] + u.get("thoughtsTokenCount", 0)
               if type(u.get("candidatesTokenCount")) is int
               and type(u.get("thoughtsTokenCount", 0)) is int
               and u["candidatesTokenCount"] >= 0 and u.get("thoughtsTokenCount", 0) >= 0
               else None)
        return dict(text=text, complete=c.get('finishReason') == 'STOP',
                    model=body.get('modelVersion'), input=u.get('promptTokenCount'),
                    output=out, reason=c.get('finishReason'))
    c = body.get('choices', [{}])[0]
    u = body.get('usage', {})
    return dict(text=c.get('message', {}).get('content'),
                complete=c.get('finish_reason') == 'stop', model=body.get('model'),
                route=body.get('provider'), input=u.get('prompt_tokens'),
                output=u.get('completion_tokens'), reason=c.get('finish_reason'),
                reported_cost=u.get('cost'))


def request_body(provider, model, prompt, cap):
    messages = [dict(role="user", content=prompt)]
    if provider == "openai":
        fmt = dict(type="json_schema", name="choice", strict=True, schema=SCHEMA)
        return dict(model=model, input=messages, max_output_tokens=cap,
                    store=False, text=dict(format=fmt))
    if provider == "anthropic":
        return dict(model=model, messages=messages, max_tokens=cap)
    if provider == "gemini":
        config = dict(maxOutputTokens=cap, responseMimeType="application/json",
                      responseJsonSchema=SCHEMA)
        return dict(contents=[{"parts": [{"text": prompt}]}], generationConfig=config)
    if provider == "ollama":
        return dict(model=model, messages=messages, stream=False,
                    format=SCHEMA, options=dict(num_predict=cap))
    return dict(model=model, messages=messages, max_tokens=cap,
                response_format=dict(type="json_object"))

def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("DUPLICATE_JSON_KEY")
    return result

class Adapter:
    def __init__(self, profile, environ):
        self.provider = profile["provider"]
        self.label = self.model = profile.get("model", MODELS.get(self.provider))
        if not isinstance(self.model, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]+", self.model):
            raise ValueError("INVALID_MODEL")
        base = URLS.get(self.provider)
        if self.provider == "gemini":
            model = urllib.parse.quote(self.model, safe="")
            base = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        self.url = profile.get("url", base)
        parsed = urllib.parse.urlsplit(self.url)
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
            raise ValueError("ENDPOINT_REQUIRES_HTTPS")
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("INVALID_ENDPOINT")
        self.key_env = profile.get("key_env", KEYS[self.provider])
        self.key = environ.get(self.key_env) if self.key_env else None
        if self.key_env and not self.key:
            raise ValueError("MISSING_SEAT_CREDENTIAL")
        self.route = profile.get("route")

    def prepare(self, prompt, cap):
        body = request_body(self.provider, self.model, prompt, cap)
        if self.route and self.provider == "openrouter":
            body["provider"] = dict(only=[self.route], allow_fallbacks=False,
                                    require_parameters=True)
        return dict(url=self.url, body=body)

    def headers(self):
        headers = {"Content-Type": "application/json"}
        if self.provider == "anthropic":
            headers.update({"x-api-key": self.key, "anthropic-version": "2023-06-01"})
        elif self.provider == "gemini":
            headers["x-goog-api-key"] = self.key
        elif self.key:
            headers["Authorization"] = "Bearer " + self.key
        return headers

    def send(self, request, seconds):
        req = urllib.request.Request(request["url"], encode(request["body"]).encode(),
                                     self.headers(), method="POST")
        try:
            with deadline(seconds, "INFERENCE_DEADLINE"):
                with urllib.request.build_opener(NoRedirect()).open(req, timeout=seconds) as response:
                    raw = response.read(1_048_577)
                if len(raw) > 1_048_576:
                    raise ValueError("RESPONSE_LIMIT")
                return self.parse(json.loads(raw, object_pairs_hook=unique))
        except urllib.error.HTTPError as error:
            raise ValueError(f"HTTP_{error.code}") from None
        except OSError:
            raise ValueError("TRANSPORT_OR_TIMEOUT") from None
        except (TypeError, KeyError, IndexError, json.JSONDecodeError):
            raise ValueError("MALFORMED_RESPONSE") from None

    def parse(self, body):
        if self.provider == "ollama":
            data = dict(text=body.get("message", {}).get("content"),
                        complete=body.get("done") is True and body.get("done_reason") == "stop",
                        model=body.get("model"), input=body.get("prompt_eval_count"),
                        output=body.get("eval_count"), reason=body.get("done_reason"))
        else:
            data = extract(self.provider, body)
        row = dict(input_tokens=data.get("input"), output_tokens=data.get("output"),
                   returned_model=data.get("model"), finish_reason=data.get("reason"),
                   returned_provider=data.get("route"), response_sha256=digest(body))
        if not data["complete"]:
            row["provider_status"] = "INCOMPLETE_OR_REFUSAL"
        elif data["model"] != self.model:
            row["provider_status"] = "MODEL_ID_MISMATCH"
        elif self.route and str(data.get("route")).lower() != self.route.lower():
            row["provider_status"] = "PROVIDER_ROUTE_MISMATCH"
        try:
            answer = json.loads(data["text"], object_pairs_hook=unique)
            if type(answer) is dict and set(answer) == {"choice"}:
                row["choice"] = answer["choice"]
        except (TypeError, ValueError):
            pass
        return row

def load(path):
    environ = dict(os.environ)
    if os.path.isfile(".env"):
        with open(".env") as stream:
            for line in stream:
                line = line.strip()
                if line and not line.startswith("#"):
                    key, _, value = line.partition("=")
                    environ.setdefault(key.strip(), value.strip().strip("\"'"))
    seats = ("p1", "p2", "p3", "p4")
    if path:
        profiles = json.loads(path.read_bytes(), object_pairs_hook=unique)
        if set(profiles) != set(seats):
            raise ValueError("CONFIG_REQUIRES_FOUR_SEATS")
    else:
        active = [p for p, k in KEYS.items() if k and environ.get(k)]
        if len(active) != 1:
            raise ValueError("QUICKSTART_REQUIRES_ONE_PROVIDER_KEY_OR_CONFIG")
        p = active[0]
        profile = dict(provider=p, model=environ.get("WHIZ_MODEL", MODELS[p]))
        profiles = dict.fromkeys(seats, profile)
    return {seat: Adapter(profiles[seat], environ) for seat in seats}
