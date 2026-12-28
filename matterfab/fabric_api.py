"""The few Fabric REST calls the promotion needs, on the standard library.

None of this has talked to Fabric. tests/test_promote.py runs it against a small server that
answers in the shapes Microsoft documents, read 2026-12-28.
"""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request

API = "https://api.fabric.microsoft.com/v1"
ONELAKE = "https://onelake.dfs.fabric.microsoft.com"


class Fabric:
    def __init__(self, token: str, storage_token: str = "", api: str = API, onelake: str = ONELAKE, sleep=time.sleep):
        # OneLake only takes a token for the storage audience, so there are two.
        self.token, self.storage_token, self.api, self.onelake, self.sleep = token, storage_token, api, onelake, sleep

    def _send(self, method: str, url: str, body: bytes | None, token: str, kind: str):
        headers = {"Authorization": f"Bearer {token}", "Content-Type": kind}
        for _attempt in range(5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, body, headers, method=method), timeout=100) as r:
                    return r.status, r.headers, r.read()
            except urllib.error.HTTPError as e:
                if e.code != 429:
                    raise RuntimeError(f"{method} {url} answered {e.code}: {e.read().decode(errors='replace')[:400]}") from None
                self.sleep(int(e.headers.get("Retry-After", 30)))
        raise RuntimeError(f"{method} {url} was throttled five times")

    def call(self, method: str, path: str, body: dict | None = None, result: bool = False) -> dict:
        """One call. A 202 is followed until the operation ends, and a failed one is an error.
        `result` is for the operations that have something to hand back at the end."""
        # A POST with nothing to say still has to send a length.
        data = json.dumps(body).encode() if body is not None else b"" if method == "POST" else None
        status, headers, raw = self._send(method, f"{self.api}/{path}", data, self.token, "application/json")
        if status != 202:
            return json.loads(raw) if raw else {}
        operation = headers["x-ms-operation-id"]
        while True:
            self.sleep(int(headers.get("Retry-After", 30)))
            _, headers, raw = self._send("GET", f"{self.api}/operations/{operation}", None, self.token, "application/json")
            state = json.loads(raw)
            if state["status"] == "Failed":
                raise RuntimeError(f"{method} {path} failed: {json.dumps(state.get('error'))}")
            if state["status"] == "Succeeded":
                break
        if not result:
            return {}
        return json.loads(self._send("GET", f"{self.api}/operations/{operation}/result", None, self.token, "application/json")[2])

    def every(self, path: str) -> list[dict]:
        out, token = [], ""
        while True:
            page = self.call("GET", path + (f"?continuationToken={token}" if token else ""))
            out += page["value"]
            token = page.get("continuationToken")
            if not token:
                return out

    def definition(self, workspace: str, item: str) -> dict[str, str]:
        """File name to text, without .platform, which holds a logical id and no binding."""
        parts = self.call("POST", f"workspaces/{workspace}/items/{item}/getDefinition", result=True)["definition"]["parts"]
        return {p["path"]: base64.b64decode(p["payload"]).decode("utf-8") for p in parts if not p["path"].endswith(".platform")}

    def replace_definition(self, workspace: str, item: str, files: dict[str, str]) -> None:
        self.call("POST", f"workspaces/{workspace}/items/{item}/updateDefinition", {"definition": {"parts": [
            {"path": p, "payload": base64.b64encode(t.encode()).decode(), "payloadType": "InlineBase64"} for p, t in files.items()]}})

    def upload(self, workspace: str, item: str, path: str, data: bytes) -> None:
        url = f"{self.onelake}/{workspace}/{item}/{path}"
        for method, query, body in (("PUT", "resource=file", b""), ("PATCH", "action=append&position=0", data),
                                    ("PATCH", f"action=flush&position={len(data)}", b"")):
            self._send(method, f"{url}?{query}", body, self.storage_token, "application/octet-stream")
