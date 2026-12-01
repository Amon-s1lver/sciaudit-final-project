"""Export model prompts to JSONL and replay manually supplied responses."""

import hashlib
import json
import tempfile
from pathlib import Path


class PendingResponse(Exception):
    """The exchange lacks a response for this prompt."""


def _digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


class BrowserClient:
    temperature = None
    seed = None

    def __init__(self, path, model):
        self.path = path
        self.model = model
        self.calls = []
        self.pending = set()
        self._new_requests = {}
        self._initial = self._read()
        self._records = {}
        contents = self._initial.decode("utf-8-sig")
        for line_number, line in enumerate(contents.split("\n"), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line, object_pairs_hook=_unique_keys)
                required = {"id", "model", "system", "user", "response"}
                if not isinstance(row, dict) or not required <= set(row) <= required | {"executor"}:
                    raise ValueError("expected id, model, system, user, response and optional executor")
                if "executor" in row:
                    if not isinstance(row["executor"], dict):
                        raise ValueError("executor must be a JSON object")
                    _digest(row["executor"])
                if any(not isinstance(row[key], str) for key in ("id", "model", "system", "user")):
                    raise ValueError("id, model, system and user must be strings")
                request_id = _digest([row["model"], row["system"], row["user"]])
                if row["id"] != request_id:
                    raise ValueError("request ID does not match model and prompts")
                if request_id in self._records:
                    raise ValueError(f"duplicate request ID {request_id}")
                if row["response"] is not None:
                    if not isinstance(row["response"], dict):
                        raise ValueError("response must be a JSON object or null")
                    _digest(row["response"])
            except ValueError as error:
                raise ValueError(f"{self.path}:{line_number}: {error}") from error
            self._records[request_id] = row

    def _read(self):
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return b""

    def _unchanged(self):
        if self._read() != self._initial:
            raise ValueError(f"{self.path}: exchange changed during the run, rerun with the current file")

    def __call__(self, system, user):
        request_id = _digest([self.model, system, user])
        row = self._records.get(request_id)
        if row is None:
            row = {
                "id": request_id, "model": self.model,
                "system": system, "user": user, "response": None,
            }
            self._new_requests[request_id] = row
        if row["response"] is None:
            self.pending.add(request_id)
            raise PendingResponse(request_id)
        response = row["response"]
        call = {
            "source": "external_exchange",
            "requested_model": self.model,
            "request_id": request_id,
            "response_sha256": _digest(response),
        }
        if "executor" in row:
            call["executor"] = row["executor"]
        self.calls.append(call)
        return response

    def export_pending(self):
        if not self._new_requests:
            self._unchanged()
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = self.path.with_name(self.path.name + ".lock")
        try:
            lock_file = lock.open("xb")
        except FileExistsError:
            raise ValueError(f"{self.path}: another exchange update holds {lock}") from None
        temporary = None
        try:
            with lock_file:
                self._unchanged()
                with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
                    temporary = Path(file.name)
                    file.write(self._initial)
                    if self._initial and not self._initial.endswith(b"\n"):
                        file.write(b"\n")
                    for row in self._new_requests.values():
                        file.write((json.dumps(row, allow_nan=False) + "\n").encode("ascii"))
                self._unchanged()
                temporary.replace(self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            lock.unlink()

    def exchange_sha256(self):
        self._unchanged()
        return hashlib.sha256(self._initial).hexdigest()
