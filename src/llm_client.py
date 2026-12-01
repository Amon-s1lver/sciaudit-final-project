"""Small JSON client for an OpenAI-compatible Chat Completions endpoint."""

import json
import math
import os
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


class JSONClient:
    temperature = 0

    def __init__(self, model=None):
        self.model = (model if model is not None else os.getenv("SCIAUDIT_MODEL", "")).strip()
        self.base_url = os.getenv("SCIAUDIT_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        key_name = os.getenv("SCIAUDIT_API_KEY_ENV", "OPENAI_API_KEY")
        self._key = os.getenv(key_name, "").strip()
        if not self.model or not self._key:
            raise ValueError(f"Set --model or SCIAUDIT_MODEL, and the key environment variable {key_name}")
        parsed = urlparse(self.base_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("SCIAUDIT_BASE_URL must be an HTTPS URL without credentials")
        self.timeout = float(os.getenv("SCIAUDIT_TIMEOUT", "120"))
        if not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("SCIAUDIT_TIMEOUT must be a positive finite number")
        seed = os.getenv("SCIAUDIT_SEED")
        self.seed = int(seed) if seed is not None else None
        self.calls = []

    def __call__(self, system, user):
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
        }
        if self.seed is not None:
            payload["seed"] = self.seed
        request = Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload, allow_nan=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + self._key, "Content-Type": "application/json"},
        )
        started = time.monotonic()
        try:
            with urlopen(request, timeout=self.timeout) as response:
                envelope = json.loads(response.read())
        except HTTPError as error:
            # Never include the response body: providers can echo credentials or prompts.
            raise RuntimeError(f"Model request failed: HTTP {error.code}; no automatic retry") from None
        except (URLError, TimeoutError, OSError):
            raise RuntimeError("Model request failed: network error or timeout; no automatic retry") from None
        except (ValueError, UnicodeError):
            raise RuntimeError("Model endpoint returned invalid JSON") from None
        try:
            choice = envelope["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise ValueError("Model response did not finish normally")
            result = json.loads(choice["message"]["content"])
            if not isinstance(result, dict):
                raise ValueError("Model response must be a JSON object")
            try:
                json.dumps(result, allow_nan=False)
            except ValueError:
                raise ValueError("Model response contains a nonfinite number") from None
        except (AttributeError, KeyError, IndexError, TypeError, json.JSONDecodeError):
            raise RuntimeError("Model endpoint returned an invalid completion object") from None
        usage = envelope.get("usage")
        if isinstance(usage, dict):
            usage = {
                key: count for key, count in usage.items()
                if key in {"prompt_tokens", "completion_tokens", "total_tokens"} and type(count) is int
            }
        else:
            usage = None
        returned_model = envelope.get("model")
        if not isinstance(returned_model, str) or self._key in returned_model:
            returned_model = None
        self.calls.append({
            "source": "api",
            "requested_model": self.model,
            "returned_model": returned_model,
            "usage": usage,
            "seconds": round(time.monotonic() - started, 6),
            "temperature": self.temperature,
            "seed": self.seed,
        })
        return result


def create_client(model=None):
    return JSONClient(model)
