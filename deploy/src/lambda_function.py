"""AWS Lambda entry point (behind a Lambda Function URL).

Same core.py logic as the local server, but talking to REAL DynamoDB.
No lock needed here: DynamoDB's conditional writes are atomic on their own.
"""
import base64
import json
import re
from decimal import Decimal

import core

_ready = False


def _ensure_seeded():
    """First request after deploy: fill the empty tables with demo shelters + bundles."""
    global _ready
    if _ready:
        return
    if not core._res().Table(core.T_SHELTERS).scan(Limit=1)["Items"]:
        core.seed()
    _ready = True


def _num(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    raise TypeError


def _resp(body, status=200):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(body, default=_num)}


def handler(event, context):
    _ensure_seeded()
    method = event["requestContext"]["http"]["method"]
    path = event.get("rawPath", "/")
    q = event.get("queryStringParameters") or {}
    body = {}
    if event.get("body"):
        raw = base64.b64decode(event["body"]).decode() if event.get("isBase64Encoded") else event["body"]
        try:
            body = json.loads(raw)
        except ValueError:
            return _resp({"error": "bad_json"}, 400)
    try:
        if method == "GET" and path == "/api/dispatch":
            return _resp(core.dispatch(q.get("city", "Delhi"), float(q.get("temp", 4)), q.get("pins") == "1"))
        if method == "GET" and path in ("/", "/api/health"):
            return _resp({"ok": True, "service": "hearthlink"})
        if method == "POST":
            if path == "/api/bundles":
                return _resp(*core.create_bundle(body))
            if path == "/api/claim":
                return _resp(*core.claim(body.get("bundleId"), body.get("who")))
            if path == "/api/release":
                return _resp(*core.release(body.get("bundleId"), body.get("who")))
            if path == "/api/deliver":
                return _resp(*core.deliver(body.get("bundleId"), body.get("who"), body.get("pin"),
                                           body.get("shelterId"), float(body.get("temp", 4))))
            if path == "/api/parse":
                return _resp(*core.parse_message(body.get("text", "")))
            if path == "/api/reset":
                core.seed(reset=True)
                return _resp({"ok": True})
            m = re.fullmatch(r"/api/shelters/([\w-]+)/need", path)
            if m:
                return _resp(*core.update_need(m.group(1), body.get("need")))
    except (ValueError, TypeError):
        return _resp({"error": "bad_request"}, 400)
    return _resp({"error": "not_found"}, 404)
