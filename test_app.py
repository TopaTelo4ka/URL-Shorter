import json
import sqlite3
import tempfile
import io
from types import SimpleNamespace
import unittest
from http.client import HTTPResponse
from pathlib import Path
from unittest.mock import patch

import app


class ServiceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "links.db"
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        self.db = sqlite3.connect(self.path)
        app.init_db(self.db)

    def stop(self):
        self.db.close()

    def request(self, path, target=None):
        body = json.dumps({"url": target}).encode() if target is not None else b""
        method = "POST" if body else "GET"
        headers = (f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:8000\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n")
        output = io.BytesIO()
        connection = SimpleNamespace(makefile=lambda *args: io.BytesIO(headers.encode() + body),
                                     sendall=output.write)
        server = SimpleNamespace(db=self.db, base="http://127.0.0.1:8000")
        app.Handler(connection, ("127.0.0.1", 1), server)
        response = HTTPResponse(SimpleNamespace(makefile=lambda *args: io.BytesIO(output.getvalue())))
        response.begin()
        return response.status, response.headers.get("Location"), response.read()

    def test_roundtrip(self):
        target = "https://example.org/Catalog/Books?item=45&source=poster#Page"
        with patch.object(app.qrcode, "make", wraps=app.qrcode.make) as qr:
            status, _, data = self.request("/links", target)
            self.assertEqual(status, 201)
            result = json.loads(data)
            self.assertEqual(qr.call_args.args, (result["short"],))
        self.assertNotIn(b"example.org", data)
        self.assertIn(b"<svg", app.base64.b64decode(result["qr"]))
        path = app.urlsplit(result["short"]).path
        self.assertEqual(self.request(path), (302, target, b""))
        self.stop()
        self.start()
        self.assertEqual(self.request(path)[1], target)

    def test_case_and_collision(self):
        keys = ["Ab1234567890", "Ab1234567890", "ab1234567890"]
        with patch.object(app.secrets, "token_urlsafe", side_effect=keys):
            for suffix in ["A", "B"]:
                self.assertEqual(self.request("/links", "https://example.org/" + suffix)[0], 201)
        self.assertEqual(self.request("/" + keys[0])[1], "https://example.org/A")
        self.assertEqual(self.request("/" + keys[2])[1], "https://example.org/B")
        self.assertEqual(self.request("/AB1234567890")[0], 404)

    def test_invalid(self):
        for value in ["javascript:void(0)", "http://", "https://me:pw@example.org", "https://example.org/\r\n"]:
            self.assertEqual(self.request("/links", value)[0], 400)


if __name__ == "__main__":
    unittest.main()
