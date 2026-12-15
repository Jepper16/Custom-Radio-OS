"""Bediening via telefoon: een webpagina op het thuisnetwerk.

Open het adres dat de radio toont (of scan de QR-code) op een telefoon of laptop in huis. De eerste keer
koppel je de telefoon met de code op het scherm van de radio; daarna onthoudt de telefoon dat (cookie).

Alles wat de app verandert, gebeurt in de hoofdlus van de app: de webserver zet opdrachten in een
wachtrij (run_main) die App.step() afwerkt via process(). Zoeken en wifi lopen in de webserver-thread zelf.
"""

import http.server
import json
import logging
import os
import queue
import secrets
import threading
import time
import urllib.parse

log = logging.getLogger("radio.remote")

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
CODE_TTL = 15 * 60       # een koppelcode is een kwartier geldig
MAX_TRIES = 10           # zoveel foute codes, dan eerst een nieuwe code op de radio nodig
MAX_TOKENS = 20
COOKIE = "radio_token"


class Remote:
    def __init__(self, api, tokens=(), save_tokens=None, ports=(80, 8080), host="0.0.0.0"):
        """api: object met state(), command(naam, gegevens) (hoofdlus) en search/genre/popular/
        wifi_scan/wifi_connect (mogen in een andere thread)."""
        self.api = api
        self.tokens = list(tokens)[-MAX_TOKENS:]
        self.save_tokens = save_tokens
        self.jobs = queue.Queue()
        self.code = None
        self.code_until = 0.0
        self.tries = 0
        self.server = None
        self.port = None
        for port in ports:
            try:
                self.server = _Server((host, port), _Handler)
                self.port = self.server.server_address[1]
                break
            except OSError as exc:
                log.info("webpagina: poort %s niet beschikbaar (%s)", port, exc)
        if self.server:
            self.server.remote = self
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            log.info("bediening via telefoon op poort %s", self.port)

    @property
    def running(self):
        return self.server is not None

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def url(self, ip):
        if not ip or not self.port:
            return None
        return f"http://{ip}" + ("" if self.port == 80 else f":{self.port}")

    # ------------------------------------------------------------ koppelen
    def new_code(self):
        """Nieuwe koppelcode (6 cijfers) voor het scherm van de radio."""
        self.code = f"{secrets.randbelow(1000000):06d}"
        self.code_until = time.monotonic() + CODE_TTL
        self.tries = 0
        return self.code

    def pair(self, code):
        code = str(code or "").strip()
        if not self.code or time.monotonic() > self.code_until or self.tries >= MAX_TRIES:
            return None
        if not secrets.compare_digest(code, self.code):
            self.tries += 1
            return None
        token = secrets.token_urlsafe(24)
        self.tokens = (self.tokens + [token])[-MAX_TOKENS:]
        self.run_main(lambda: self.save_tokens and self.save_tokens(list(self.tokens)), wait=False)
        log.info("telefoon gekoppeld (%d in totaal)", len(self.tokens))
        return token

    def unpair_all(self):
        self.tokens = []
        if self.save_tokens:
            self.save_tokens([])

    def allowed(self, token):
        return bool(token) and any(secrets.compare_digest(token, t) for t in self.tokens)

    # ------------------------------------------------------------ hoofdlus
    def run_main(self, fn, timeout=6.0, wait=True):
        """fn laten uitvoeren in de hoofdlus van de app; geeft het resultaat terug."""
        box = {}
        done = threading.Event()
        self.jobs.put((fn, box, done))
        if not wait:
            return None
        if not done.wait(timeout):
            raise TimeoutError("de radio reageert niet")
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def process(self):
        """Aanroepen vanuit de hoofdlus: wachtende opdrachten van de webpagina uitvoeren."""
        while True:
            try:
                fn, box, done = self.jobs.get_nowait()
            except queue.Empty:
                return
            try:
                box["result"] = fn()
            except Exception as exc:  # noqa: BLE001 - fout terug naar de webpagina
                log.exception("opdracht van de webpagina mislukt")
                box["error"] = exc
            done.set()


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version = "RadioOS"

    def log_message(self, fmt, *args):
        pass

    @property
    def remote(self):
        return self.server.remote

    # ------------------------------------------------------------ antwoorden
    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=()):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return None

    def _authorized(self):
        if self.remote.allowed(self._token()):
            return True
        self._send(401, {"error": "pair"})
        return False

    def _body(self):
        try:
            n = min(int(self.headers.get("Content-Length", "0")), 64 * 1024)
            return json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, OSError):
            return {}

    # ------------------------------------------------------------ GET
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        path = url.path
        if path in ("/", "/index.html"):
            try:
                with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                return self._send(500, {"error": "pagina ontbreekt"})
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        if not path.startswith("/api/"):
            return self._send(404, {"error": "niet gevonden"})
        if not self._authorized():
            return None
        api = self.remote.api
        try:
            if path == "/api/state":
                return self._send(200, self.remote.run_main(api.state))
            if path == "/api/search":
                return self._send(200, {"results": api.search(q.get("q", ""))})
            if path == "/api/genre":
                return self._send(200, {"results": api.genre(q.get("tag", ""))})
            if path == "/api/popular":
                return self._send(200, {"results": api.popular(q.get("cc", "NL"))})
            if path == "/api/genres":
                return self._send(200, {"genres": api.genres()})
            if path == "/api/wifi":
                return self._send(200, {"networks": api.wifi_scan()})
        except Exception as exc:  # noqa: BLE001
            return self._send(502, {"error": str(exc)})
        return self._send(404, {"error": "niet gevonden"})

    # ------------------------------------------------------------ POST
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if self.headers.get("X-Radio") != "1":
            # alleen de eigen pagina stuurt deze kop mee (geen opdrachten vanaf andere websites)
            return self._send(403, {"error": "verboden"})
        data = self._body()
        if path == "/api/pair":
            token = self.remote.pair(data.get("code"))
            if not token:
                return self._send(403, {"error": "Verkeerde of verlopen code"})
            cookie = f"{COOKIE}={token}; Path=/; Max-Age=315360000; HttpOnly; SameSite=Strict"
            return self._send(200, {"ok": True}, headers=[("Set-Cookie", cookie)])
        if not self._authorized():
            return None
        api = self.remote.api
        try:
            if path == "/api/cmd":
                name = str(data.get("cmd", ""))
                return self._send(200, self.remote.run_main(lambda: api.command(name, data)) or {"ok": True})
            if path == "/api/wifi":
                return self._send(200, api.wifi_connect(str(data.get("ssid", "")), data.get("password") or None))
        except Exception as exc:  # noqa: BLE001
            return self._send(502, {"error": str(exc)})
        return self._send(404, {"error": "niet gevonden"})
