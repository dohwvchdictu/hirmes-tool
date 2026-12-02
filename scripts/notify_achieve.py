# SPDX-FileCopyrightText: 2026 Department of Health – Western Visayas Center for Health Development
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tell ACHIEVE that a version was published: one HMAC-signed POST. The publish workflow runs it after it pushes the site.

    python scripts/notify_achieve.py --pages pages --ref v1.1.0 --ref-type tag

It reads the repository variable ACHIEVE_WEBHOOK_URL and the secret CRITERIA_WEBHOOK_SECRET from the environment.
When one is not set, it prints "Webhook not configured; skipped." and ends with exit code 0. It also ends with
exit code 0 when ACHIEVE does not answer, so a publish never fails because of it. It prints the HTTP status only:
never the secret, the signature or the URL.

The receiver is src/apps/criteria/webhook.py in ACHIEVE. It needs the headers X-Achieve-Timestamp (unix seconds,
at most 300 s old) and X-Achieve-Signature: sha256=<hex>, where hex is
HMAC-SHA256(secret, f"{timestamp}.".encode() + body). It ignores the body: the call only asks for a release sync.
The JSON body is for people who read a log.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from publish import folder_for  # noqa: E402


def payload(meta: dict) -> bytes:
    """The body of the request, from the meta.json that publish.py writes: ref, kind (release, candidate, draft or
    branch), the published folder and the full commit."""
    body = {"ref": meta["ref"], "kind": meta["kind"], "folder": meta["path"], "commit": meta["sha"]}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def signature(secret: str, timestamp: int | str, body: bytes) -> str:
    """The value of X-Achieve-Signature, as ACHIEVE computes it."""
    return "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):   # a redirect would carry the signature to another address
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=Path, required=True, help="the gh-pages checkout")
    ap.add_argument("--ref", required=True)
    ap.add_argument("--ref-type", required=True, choices=["branch", "tag"])
    args = ap.parse_args(argv)

    url = os.environ.get("ACHIEVE_WEBHOOK_URL", "").strip()
    secret = os.environ.get("CRITERIA_WEBHOOK_SECRET", "")
    if not url or not secret:
        print("Webhook not configured; skipped.")
        return 0
    if not url.lower().startswith(("https://", "http://")):
        print("Webhook address is not an http or https address; skipped.")
        return 0
    meta_file = args.pages / folder_for(args.ref, args.ref_type) / "meta.json"
    if not meta_file.is_file():
        print(f"No meta.json for {args.ref}; skipped.")
        return 0

    body = payload(json.loads(meta_file.read_text(encoding="utf-8")))
    timestamp = int(time.time())
    request = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "X-Achieve-Timestamp": str(timestamp),
        "X-Achieve-Signature": signature(secret, timestamp, body),
    })
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=10) as response:
            print(f"Webhook: HTTP {response.status}")
    except urllib.error.HTTPError as e:
        print(f"Webhook: HTTP {e.code}")
    except Exception as e:  # noqa: BLE001  the class name only: a message can hold the address
        print(f"Webhook: request failed ({type(e).__name__})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
