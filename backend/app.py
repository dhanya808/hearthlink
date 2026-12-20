"""Local dev server: runs the HearthLink API on your laptop with a FAKE DynamoDB (moto).

Run:   python app.py        then open  http://localhost:5000

On AWS the same core.py runs inside Lambda against real DynamoDB.
Note: moto is not perfectly atomic under threads, so locally we take a lock
around the write calls to behave like DynamoDB. Real DynamoDB needs no lock:
its conditional writes are atomic on their own.
"""
import os
import threading

# fake credentials: moto never talks to real AWS
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from moto import mock_aws

import core

_mock = mock_aws()
_mock.start()
core.create_tables()
core.seed()

FRONTEND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend")
app = Flask(__name__, static_folder=FRONTEND, static_url_path="")
CORS(app)
LOCK = threading.Lock()


def reply(result):
    body, status = result
    return jsonify(body), status


@app.get("/")
def home():
    return send_from_directory(FRONTEND, "index.html")


@app.get("/api/dispatch")
def api_dispatch():
    a = request.args
    return jsonify(core.dispatch(a.get("city", "Delhi"), float(a.get("temp", 4)), a.get("pins") == "1"))


@app.post("/api/bundles")
def api_create():
    with LOCK:
        return reply(core.create_bundle(request.get_json(force=True)))


@app.post("/api/claim")
def api_claim():
    d = request.get_json(force=True)
    with LOCK:
        return reply(core.claim(d.get("bundleId"), d.get("who")))


@app.post("/api/release")
def api_release():
    d = request.get_json(force=True)
    with LOCK:
        return reply(core.release(d.get("bundleId"), d.get("who")))


@app.post("/api/deliver")
def api_deliver():
    d = request.get_json(force=True)
    with LOCK:
        return reply(core.deliver(d.get("bundleId"), d.get("who"), d.get("pin"), d.get("shelterId"), float(d.get("temp", 4))))


@app.post("/api/shelters/<shelter_id>/need")
def api_need(shelter_id):
    with LOCK:
        return reply(core.update_need(shelter_id, request.get_json(force=True).get("need")))


@app.post("/api/parse")
def api_parse():
    return reply(core.parse_message(request.get_json(force=True).get("text", "")))


@app.post("/api/reset")
def api_reset():
    with LOCK:
        core.seed(reset=True)
    return jsonify({"ok": True})


if __name__ == "__main__":
    print("\nHearthLink running -> http://localhost:5000\n")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
