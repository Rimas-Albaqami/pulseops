"""Three small services that you can break on purpose. For development only.

    curl -X POST localhost:9000/shop/down      shop now answers 503
    curl -X POST localhost:9000/shop/slow      shop now needs 1.5 seconds
    curl -X POST localhost:9000/shop/up        shop works again

The names are shop, payments and search.
"""

import random
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

state = {"shop": "up", "payments": "up", "search": "up"}


class Handler(BaseHTTPRequestHandler):
    def answer(self, status: int, text: str) -> None:
        body = f"{text}\n".encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:
        mode = state.get(self.path.strip("/"))
        if mode is None:
            return self.answer(404, "Use /shop, /payments or /search")
        time.sleep(1.5 if mode == "slow" else random.uniform(0.02, 0.12))
        self.answer(*((503, "database: unreachable") if mode == "down" else (200, "database: ok")))

    do_HEAD = do_GET

    def do_POST(self) -> None:
        name, _, mode = self.path.strip("/").partition("/")
        if name not in state or mode not in ("up", "slow", "down"):
            return self.answer(400, "Use /<shop|payments|search>/<up|slow|down>")
        state[name] = mode
        self.answer(200, f"{name} is now {mode}")


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
