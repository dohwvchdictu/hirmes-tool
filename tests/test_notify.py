# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""The webhook that tells ACHIEVE about a publish (scripts/notify_achieve.py).

    python tests/test_notify.py

ACHIEVE's receiver is src/apps/criteria/webhook.py (module 03, Task 4): POST, the header X-Achieve-Timestamp
(unix seconds), and the header X-Achieve-Signature: sha256=<hex>, where hex is
HMAC-SHA256(CRITERIA_WEBHOOK_SECRET, f"{timestamp}.".encode() + body). The body is ignored there.
Every secret in this file is an obvious fake.
"""
import hashlib
import hmac
import io
import json
import os
import sys
import tempfile
import threading
import time
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import notify_achieve  # noqa: E402
from notify_achieve import payload, signature  # noqa: E402

SECRET = "fake-secret-for-tests"
SHA40 = "0123456789abcdef0123456789abcdef01234567"
META = {"ref": "v1.1.0", "ref_type": "tag", "kind": "release", "path": "releases/v1.1.0", "commit": SHA40[:7], "sha": SHA40}


def receiver_signature(secret: str, timestamp: int, body: bytes) -> str:
    """The signature as src/apps/criteria/webhook.py computes it."""
    return "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


class Stub:
    """A local server that records the request and answers with a fixed status."""

    def __init__(self, status: int):
        outer = self
        outer.seen = []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.seen.append({"path": self.path, "headers": dict(self.headers),
                                   "body": self.rfile.read(int(self.headers.get("Content-Length") or 0))})
                self.send_response(status)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}/criteria/webhook"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def run_main(url: str | None, secret: str | None) -> tuple[int, str]:
    """(exit code, printed text) of notify_achieve.main for the published folder of META."""
    with tempfile.TemporaryDirectory() as t:
        meta_dir = Path(t) / "releases" / "v1.1.0"
        meta_dir.mkdir(parents=True)
        (meta_dir / "meta.json").write_text(json.dumps(META), encoding="utf-8")
        old = {k: os.environ.pop(k, None) for k in ("ACHIEVE_WEBHOOK_URL", "CRITERIA_WEBHOOK_SECRET")}
        if url is not None:
            os.environ["ACHIEVE_WEBHOOK_URL"] = url
        if secret is not None:
            os.environ["CRITERIA_WEBHOOK_SECRET"] = secret
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = notify_achieve.main(["--pages", t, "--ref", "v1.1.0", "--ref-type", "tag"])
        finally:
            for k in ("ACHIEVE_WEBHOOK_URL", "CRITERIA_WEBHOOK_SECRET"):
                os.environ.pop(k, None)
                if old[k] is not None:
                    os.environ[k] = old[k]
        return code, out.getvalue()


def test_signature_known_vector():
    # a fixed fake secret and timestamp, checked against the receiver's own formula and against a literal value
    body, ts = b'{"a":1}', 1_700_000_000
    assert signature(SECRET, ts, body) == receiver_signature(SECRET, ts, body)
    assert signature(SECRET, ts, body) == "sha256=" + hmac.new(SECRET.encode(), b"1700000000." + body, "sha256").hexdigest()
    assert signature(SECRET, ts, body) == "sha256=b0c90b9afaf89c60b1fbb2eb50a4bc34c627875c31108e34bb6564fc2b972154"
    assert signature(SECRET, ts + 1, body) != signature(SECRET, ts, body)       # the timestamp is signed too
    assert signature(SECRET, str(ts), body) == signature(SECRET, ts, body)      # the header value is text


def test_payload_keys_and_order():
    body = payload(META)
    assert json.loads(body) == {"ref": "v1.1.0", "kind": "release", "folder": "releases/v1.1.0", "commit": SHA40}
    assert body == json.dumps(json.loads(body), sort_keys=True, separators=(",", ":")).encode()


def test_no_secret_or_url_exits_zero_without_request():
    stub = Stub(202)
    try:
        for url, secret in ((None, SECRET), (stub.url, None), ("", SECRET), (stub.url, "")):
            code, text = run_main(url, secret)
            assert code == 0 and text.strip() == "Webhook not configured; skipped.", (url, secret, code, text)
        assert not stub.seen
    finally:
        stub.close()


def test_request_matches_the_receiver():
    stub = Stub(202)
    try:
        before = int(time.time())
        code, text = run_main(stub.url, SECRET)
        assert code == 0 and "202" in text, text
        (req,) = stub.seen
        h = {k.lower(): v for k, v in req["headers"].items()}
        ts = int(h["x-achieve-timestamp"])
        assert before - 1 <= ts <= int(time.time()) + 1                                    # inside the 300 s window
        assert h["x-achieve-signature"] == receiver_signature(SECRET, ts, req["body"])    # the receiver would accept it
        assert h["content-type"] == "application/json" and "x-criteria-signature" not in h
        assert req["path"] == "/criteria/webhook" and json.loads(req["body"])["commit"] == SHA40
        assert SECRET not in text and h["x-achieve-signature"] not in text
    finally:
        stub.close()


def test_http_error_exits_zero_and_hides_secret():
    stub = Stub(500)
    try:
        code, text = run_main(stub.url, SECRET)
        assert code == 0 and "500" in text, text
        (req,) = stub.seen
        sig = {k.lower(): v for k, v in req["headers"].items()}["x-achieve-signature"]
        assert SECRET not in text and sig not in text and sig.removeprefix("sha256=") not in text and stub.url not in text
    finally:
        stub.close()
    code, text = run_main("http://127.0.0.1:9/criteria/webhook", SECRET)                 # nothing listens: a connection error
    assert code == 0 and SECRET not in text and "127.0.0.1" not in text, text


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for t in tests:
        t()
    print(f"OK ({len(tests)} tests)")
