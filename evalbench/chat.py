"""Adapter for the non-streaming chat completions wire format."""

import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .cases import decode
from .providers import ProviderError, Reply, TransientError


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _count(usage, key):
    value = usage.get(key)
    return value if type(value) is int and value >= 0 else None


def unpack(raw: bytes) -> Reply:
    try:
        payload = decode(raw.decode("utf-8"))
        choice = payload["choices"][0]
        text = choice["message"]["content"]
        if not isinstance(text, str):
            raise ValueError()
        usage = payload.get("usage") or {}
        return Reply(text, _count(usage, "prompt_tokens"), _count(usage, "completion_tokens"))
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise ProviderError("invalid chat response") from None


class Chat:
    def __init__(self, endpoint: str, model: str, *, key=None, system="", timeout=30):
        url = urlsplit(endpoint)
        local = url.hostname in ("localhost", "127.0.0.1", "::1")
        if not url.hostname or url.username is not None or url.query or url.fragment:
            raise ValueError("provide a full endpoint without credentials, query or fragment")
        if url.scheme != "https" and not (local and url.scheme == "http"):
            raise ValueError("HTTPS required outside loopback")
        if not model.strip() or not 0 < timeout <= 600:
            raise ValueError("provide a model and a timeout in (0, 600]")
        self.endpoint, self.model = endpoint, model
        self.key, self.system, self.timeout = key, system, timeout

    def __call__(self, key: str, prompt: str, trial: int) -> Reply:
        messages = []
        if self.system:
            messages.append({"role": "system", "content": self.system})
        messages.append({"role": "user", "content": prompt})
        body = json.dumps({"model": self.model, "messages": messages}).encode()
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        request = Request(self.endpoint, data=body, headers=headers)
        try:
            with build_opener(_NoRedirect()).open(request, timeout=self.timeout) as response:
                raw = response.read(4_194_305)
                if len(raw) > 4_194_304:
                    raise ProviderError("response exceeds 4 MiB")
                return unpack(raw)
        except HTTPError as exc:
            exc.close()
            kind = TransientError if exc.code in {408, 429, 500, 502, 503, 504} else ProviderError
            raise kind(f"HTTP {exc.code}") from None
        except (OSError, HTTPException):
            raise TransientError("transport error") from None
        except ValueError:
            raise ProviderError("transport error") from None
