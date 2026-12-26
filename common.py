"""Small HTTP + signing helpers shared by every process. Standard library only."""
import hashlib, hmac, json, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def sign(key: str, obj) -> str:
    return hmac.new(bytes.fromhex(key), canon(obj), hashlib.sha256).hexdigest()


def digest(entry) -> str:
    return hashlib.sha256(canon({k: v for k, v in entry.items() if k != "hash"})).hexdigest()


def first_break(log):
    """Position of the first entry that does not fit the chain, or None if the chain is intact."""
    prev = "0" * 64
    for i, e in enumerate(log, 1):
        if e["seq"] != i or e["prev"] != prev or digest(e) != e["hash"]:
            return i
        prev = e["hash"]


def post(url: str, body: dict, timeout: float = 2.0, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, canon(body), {"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')}") from None


def serve(port: int, routes: dict, page: bytes | None = None):
    """routes: {path: fn(body, headers) -> dict}. Binds to loopback only."""

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, data, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/" and page is not None:
                return self._send(200, page, "text/html; charset=utf-8")
            self._send(404, b"{}")

        def do_POST(self):
            fn = routes.get(self.path)
            if not fn:
                return self._send(404, b"{}")
            if self.headers.get("Content-Type") != "application/json":
                return self._send(415, b"{}")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                self._send(200, canon(fn(json.loads(self.rfile.read(n) or b"{}"), self.headers)))
            except PermissionError as e:
                self._send(403, canon({"error": str(e)}))
            except Exception as e:  # a demo should show its errors, not swallow them
                self._send(500, canon({"error": f"{type(e).__name__}: {e}"}))

        def log_message(self, *_):
            pass

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
