"""Локальный сервис коротких ссылок."""
import base64
import io
import json
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "vendor"))
import qrcode
from qrcode.image.svg import SvgPathFillImage


def normalize(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 4096:
        raise ValueError
    if re.search(r'[\s\x00-\x1f\x7f\\]', value):
        raise ValueError
    url = urlsplit(value)
    if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
        raise ValueError
    host = url.hostname.encode("idna").decode()
    if ":" in host:
        host = f"[{host}]"
    elif not re.fullmatch(r"[a-zA-Z0-9.-]+", host) or ".." in host or host.startswith("."):
        raise ValueError
    if url.port is not None:
        host += f":{url.port}"
    return quote(url._replace(netloc=host).geturl(), safe=":/?#[]@!$&'()*+,;=%~")


def create(db, target):
    while True:
        code = secrets.token_urlsafe(9)
        try:
            with db:
                db.execute("INSERT INTO links VALUES (?, ?)", (code, target))
            return code
        except sqlite3.IntegrityError:
            continue  # При совпадении ключей сохраняем прежнюю запись.


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data=b"", mime="text/plain", location=None):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src data:; frame-ancestors 'none'")
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/ui.js", "/style.css"):
            name, mime = {"/": ("index.html", "text/html"), "/ui.js": ("ui.js", "text/javascript"),
                          "/style.css": ("style.css", "text/css")}[self.path]
            return self.reply(200, (ROOT / name).read_bytes(), mime)
        if re.fullmatch(r"/[A-Za-z0-9_-]{12}", self.path):
            row = self.server.db.execute("SELECT target FROM links WHERE code=?", (self.path[1:],)).fetchone()
            if row:
                return self.reply(302, location=row[0])
        self.reply(404, "Ссылка не найдена".encode())

    def do_POST(self):
        if self.path != "/links":
            return self.reply(404)
        if self.headers.get("Origin", self.server.base) != self.server.base:
            return self.reply(403)
        if self.headers.get_content_type() != "application/json":
            return self.reply(415)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 32768:
                return self.reply(413)
            target = normalize(json.loads(self.rfile.read(size))["url"])
        except (ValueError, KeyError, TypeError, RecursionError):
            return self.reply(400)
        short = self.server.base + "/" + create(self.server.db, target)
        svg = io.BytesIO()
        qrcode.make(short, image_factory=SvgPathFillImage).save(svg)
        result = {"short": short, "qr": base64.b64encode(svg.getvalue()).decode()}
        self.reply(201, json.dumps(result).encode(), "application/json")


def init_db(db):
    db.execute("CREATE TABLE IF NOT EXISTS links(code TEXT PRIMARY KEY COLLATE BINARY, target TEXT NOT NULL)")


def serve(db, port=8000):
    init_db(db)
    server = HTTPServer(("127.0.0.1", port), Handler)
    server.db = db
    server.base = f"http://127.0.0.1:{server.server_port}"
    return server


if __name__ == "__main__":
    with closing(sqlite3.connect(ROOT / "links.db")) as db, serve(db) as server:
        print(server.base, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
