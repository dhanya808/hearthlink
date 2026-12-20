"""HearthLink core logic.

Pure boto3 code. The same file runs against:
  - moto (fake in-memory DynamoDB) on your laptop, and
  - real DynamoDB inside AWS Lambda.
Nothing here knows which one it is talking to.
"""
import os
import random
import re
import time
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

REGION = os.environ.get("AWS_REGION", "ap-south-1")
T_BUNDLES = os.environ.get("BUNDLES_TABLE", "HearthLinkBundles")
T_SHELTERS = os.environ.get("SHELTERS_TABLE", "HearthLinkShelters")
T_STATS = os.environ.get("STATS_TABLE", "HearthLinkStats")

_ser = TypeSerializer()


def _t(d):
    """Turn a plain dict into DynamoDB's typed format (for transactions)."""
    return {k: _ser.serialize(v) for k, v in d.items()}


def _res():
    return boto3.resource("dynamodb", region_name=REGION)


def _cli():
    return boto3.client("dynamodb", region_name=REGION)


def _clean(x):
    """Decimal -> int/float so Flask/JSON can send it."""
    if isinstance(x, Decimal):
        return int(x) if x == x.to_integral_value() else float(x)
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    return x


# --------------------------------------------------------------------------
# Tables + demo data
# --------------------------------------------------------------------------
def create_tables():
    r = _res()
    existing = {t.name for t in r.tables.all()}
    for name, key in ((T_BUNDLES, "bundleId"), (T_SHELTERS, "shelterId"), (T_STATS, "statId")):
        if name not in existing:
            r.create_table(
                TableName=name,
                KeySchema=[{"AttributeName": key, "KeyType": "HASH"}],
                AttributeDefinitions=[{"AttributeName": key, "AttributeType": "S"}],
                BillingMode="PAY_PER_REQUEST",
            ).wait_until_exists()


SHELTERS = [
    # id, name, area, need, already delivered, lat, lng
    ("s1", "Kashmere Gate Night Shelter", "Kashmere Gate", 60, 0, 28.6676, 77.2285),
    ("s2", "Yamuna Pushta Rain Basera", "Yamuna Pushta", 50, 10, 28.6640, 77.2530),
    ("s3", "Sarai Kale Khan Shelter", "Sarai Kale Khan", 40, 25, 28.5880, 77.2570),
    ("s4", "Jama Masjid Night Shelter", "Old Delhi", 35, 30, 28.6507, 77.2334),
    ("s5", "Anand Vihar Relief Camp", "Anand Vihar", 45, 5, 28.6469, 77.3152),
]

# id, type, qty, pickup, urgency, target shelter, status, claimedBy
BUNDLES = [
    ("b1", "blankets", 25, "Sector 12, Dwarka", "urgent", "s1", "available", None),
    ("b2", "both", 18, "Lajpat Nagar Market", "normal", "s2", "available", None),
    ("b3", "jackets", 12, "Connaught Place", "urgent", "s1", "available", None),
    ("b4", "blankets", 30, "Saket, Select Citywalk", "normal", "s5", "available", None),
    ("b5", "blankets", 14, "Karol Bagh Community Hall", "normal", "s3", "available", None),
    ("b6", "jackets", 20, "Hauz Khas Village", "urgent", "s5", "available", None),
    ("b7", "blankets", 16, "Rohini Sector 7", "normal", "s2", "claimed", "Meera"),
    ("b8", "both", 10, "Nehru Place", "normal", "s4", "claimed", "Rohan"),
    ("b9", "blankets", 22, "Chandni Chowk Gurudwara", "normal", "s4", "delivered", "Kabir"),
]
PICKUP_COORDS = {}  # kept simple: we only need shelter coordinates for the map


def seed(reset=False):
    r = _res()
    if reset:
        for name, key in ((T_BUNDLES, "bundleId"), (T_SHELTERS, "shelterId"), (T_STATS, "statId")):
            tbl = r.Table(name)
            for it in tbl.scan()["Items"]:
                tbl.delete_item(Key={key: it[key]})
    in_transit = {}
    for b in BUNDLES:
        if b[6] == "claimed":
            in_transit[b[5]] = in_transit.get(b[5], 0) + b[2]
    for sid, name, area, need, delivered, lat, lng in SHELTERS:
        r.Table(T_SHELTERS).put_item(Item={
            "shelterId": sid, "name": name, "area": area, "city": "Delhi",
            "need": need, "delivered": delivered, "remaining": need - delivered,
            "inTransit": in_transit.get(sid, 0),
            "lat": Decimal(str(lat)), "lng": Decimal(str(lng)),
        })
    now = int(time.time())
    for bid, typ, qty, pickup, urg, sid, status, who in BUNDLES:
        item = {
            "bundleId": bid, "type": typ, "qty": qty, "pickup": pickup,
            "urgency": urg, "shelterId": sid, "status": status, "city": "Delhi",
            "pin": str(random.randint(1000, 9999)), "createdAt": now,
        }
        if who:
            item["claimedBy"] = who
            item["claimedAt"] = now - 600
        if status == "delivered":
            item["deliveredAt"] = now - 3600
        r.Table(T_BUNDLES).put_item(Item=item)
    r.Table(T_STATS).put_item(Item={"statId": "global", "tripsPrevented": 0, "conflicts": 0})


# --------------------------------------------------------------------------
# Warmth Gap
#   Gap      = max(0, Need - Delivered - InTransit)      (= remaining - inTransit)
#   Priority = Gap x ColdFactor
# --------------------------------------------------------------------------
def cold_factor(temp):
    if temp <= 5:
        return 2.0
    if temp <= 10:
        return 1.5
    return 1.0


def _decorate_shelters(shelters, temp):
    cf = cold_factor(temp)
    for s in shelters:
        s["gap"] = max(0, s["remaining"] - s["inTransit"])
        s["priority"] = round(s["gap"] * cf, 1)
        s["fillPct"] = round(100 * s["delivered"] / s["need"]) if s["need"] else 100
    shelters.sort(key=lambda s: s["priority"], reverse=True)
    for i, s in enumerate(shelters, 1):
        s["rank"] = i
    return shelters


def _all(table):
    return [_clean(i) for i in _res().Table(table).scan()["Items"]]


def dispatch(city="Delhi", temp=4.0, include_pins=False):
    shelters = _decorate_shelters([s for s in _all(T_SHELTERS) if s.get("city") == city], temp)
    by_id = {s["shelterId"]: s for s in shelters}
    bundles = [b for b in _all(T_BUNDLES) if b.get("city") == city]
    order = {"available": 0, "claimed": 1, "delivered": 2}
    for b in bundles:
        s = by_id.get(b["shelterId"], {})
        b["shelterName"] = s.get("name", "Unassigned")
        b["shelterPriority"] = s.get("priority", 0)
        b["shelterRank"] = s.get("rank")
        if not include_pins:
            b.pop("pin", None)
    bundles.sort(key=lambda b: (order[b["status"]], b["urgency"] != "urgent", -b["shelterPriority"]))
    stats = _clean(_res().Table(T_STATS).get_item(Key={"statId": "global"}).get("Item", {}))
    units = lambda st: sum(b["qty"] for b in bundles if b["status"] == st)
    return {
        "city": city, "temp": temp, "coldFactor": cold_factor(temp),
        "bundles": bundles, "shelters": shelters,
        "stats": {
            "available": sum(1 for b in bundles if b["status"] == "available"),
            "inTransit": sum(1 for b in bundles if b["status"] == "claimed"),
            "delivered": sum(1 for b in bundles if b["status"] == "delivered"),
            "availableUnits": units("available"),
            "inTransitUnits": units("claimed"),
            "deliveredUnits": sum(s["delivered"] for s in shelters),
            "unmetNeed": sum(s["gap"] for s in shelters),
            "sheltersServed": sum(1 for s in shelters if s["delivered"] > 0),
            "activeVolunteers": len({b["claimedBy"] for b in bundles if b.get("claimedBy")}),
            "tripsPrevented": stats.get("tripsPrevented", 0),
            "conflicts": stats.get("conflicts", 0),
        },
    }


# --------------------------------------------------------------------------
# Create a bundle
# --------------------------------------------------------------------------
def create_bundle(data):
    typ = data.get("type", "blankets")
    try:
        qty = int(data.get("qty", 0))
    except (TypeError, ValueError):
        qty = 0
    pickup = (data.get("pickup") or "").strip()
    if typ not in ("blankets", "jackets", "both") or not (1 <= qty <= 500) or not pickup:
        return {"error": "invalid_bundle", "message": "Need a type, a quantity from 1-500 and a pickup point."}, 400
    city = data.get("city", "Delhi")
    temp = float(data.get("temp", 4))
    shelter_id = data.get("shelterId")
    if not shelter_id:  # auto-assign the neediest shelter right now
        shelters = _decorate_shelters([s for s in _all(T_SHELTERS) if s.get("city") == city], temp)
        if not shelters:
            return {"error": "no_shelters"}, 400
        shelter_id = shelters[0]["shelterId"]
    item = {
        "bundleId": "b" + uuid.uuid4().hex[:6], "type": typ, "qty": qty, "pickup": pickup,
        "urgency": "urgent" if data.get("urgency") == "urgent" else "normal",
        "shelterId": shelter_id, "status": "available", "city": city,
        "pin": str(random.randint(1000, 9999)), "createdAt": int(time.time()),
        "note": (data.get("note") or "")[:200],
    }
    _res().Table(T_BUNDLES).put_item(Item=item)
    item.pop("pin")
    return {"ok": True, "bundle": item}, 201


# --------------------------------------------------------------------------
# THE CLAIM LOCK
# One transaction: (1) flip the bundle available -> claimed ONLY IF it is still
# available, and (2) add the quantity to the shelter's in-transit count.
# If (1) fails, nothing changes and the loser gets a 409.
# --------------------------------------------------------------------------
def _alternatives(exclude_id, n=2):
    avail = [b for b in _all(T_BUNDLES) if b["status"] == "available" and b["bundleId"] != exclude_id]
    avail.sort(key=lambda b: b["urgency"] != "urgent")
    for b in avail:
        b.pop("pin", None)
    return avail[:n]


def _is_cancel(e):
    return e.response["Error"]["Code"] in ("TransactionCanceledException", "ConditionalCheckFailedException")


def claim(bundle_id, who):
    who = (who or "").strip()
    if not who:
        return {"error": "name_required"}, 400
    got = _res().Table(T_BUNDLES).get_item(Key={"bundleId": bundle_id}).get("Item")
    if not got:
        return {"error": "not_found"}, 404
    b = _clean(got)
    try:
        _cli().transact_write_items(TransactItems=[
            {"Update": {
                "TableName": T_BUNDLES, "Key": _t({"bundleId": bundle_id}),
                "UpdateExpression": "SET #s = :c, claimedBy = :w, claimedAt = :n",
                "ConditionExpression": "#s = :a",
                "ExpressionAttributeNames": {"#s": "status"},
                "ExpressionAttributeValues": _t({":c": "claimed", ":a": "available", ":w": who, ":n": int(time.time())}),
            }},
            {"Update": {
                "TableName": T_SHELTERS, "Key": _t({"shelterId": b["shelterId"]}),
                "UpdateExpression": "ADD inTransit :q",
                "ExpressionAttributeValues": _t({":q": b["qty"]}),
            }},
        ])
    except ClientError as e:
        if not _is_cancel(e):
            raise
        now = _clean(_res().Table(T_BUNDLES).get_item(Key={"bundleId": bundle_id})["Item"])
        _res().Table(T_STATS).update_item(
            Key={"statId": "global"},
            UpdateExpression="ADD tripsPrevented :one, conflicts :one",
            ExpressionAttributeValues={":one": 1},
        )
        return {
            "error": "already_claimed", "winner": now.get("claimedBy"), "status": now["status"],
            "message": f"{now.get('claimedBy', 'Someone')} just claimed this bundle.",
            "alternatives": _alternatives(bundle_id),
        }, 409
    b["status"], b["claimedBy"] = "claimed", who
    b.pop("pin", None)
    return {"ok": True, "bundle": b}, 200


def release(bundle_id, who):
    got = _res().Table(T_BUNDLES).get_item(Key={"bundleId": bundle_id}).get("Item")
    if not got:
        return {"error": "not_found"}, 404
    b = _clean(got)
    try:
        _cli().transact_write_items(TransactItems=[
            {"Update": {
                "TableName": T_BUNDLES, "Key": _t({"bundleId": bundle_id}),
                "UpdateExpression": "SET #s = :a REMOVE claimedBy, claimedAt",
                "ConditionExpression": "#s = :c AND claimedBy = :w",
                "ExpressionAttributeNames": {"#s": "status"},
                "ExpressionAttributeValues": _t({":a": "available", ":c": "claimed", ":w": who}),
            }},
            {"Update": {
                "TableName": T_SHELTERS, "Key": _t({"shelterId": b["shelterId"]}),
                "UpdateExpression": "ADD inTransit :q",
                "ExpressionAttributeValues": _t({":q": -b["qty"]}),
            }},
        ])
    except ClientError as e:
        if not _is_cancel(e):
            raise
        return {"error": "not_yours"}, 409
    return {"ok": True}, 200


# --------------------------------------------------------------------------
# DELIVER (PIN + shelter-need check, all in one transaction)
# Shelter accepts the bundle only if remaining need >= quantity. If the need
# changed mid-route (shelter already full), we return 409 + the next neediest
# shelters so the volunteer can redirect.
# --------------------------------------------------------------------------
def deliver(bundle_id, who, pin, shelter_id=None, temp=4.0):
    got = _res().Table(T_BUNDLES).get_item(Key={"bundleId": bundle_id}).get("Item")
    if not got:
        return {"error": "not_found"}, 404
    b = _clean(got)
    if b["status"] != "claimed" or b.get("claimedBy") != who:
        return {"error": "not_yours", "message": "You haven't claimed this bundle."}, 409
    if str(pin).strip() != str(b["pin"]):
        return {"error": "wrong_pin", "message": "That PIN doesn't match. Ask the shelter for the 4-digit code."}, 403
    orig, target, qty = b["shelterId"], shelter_id or b["shelterId"], b["qty"]
    now = int(time.time())
    items = [{"Update": {
        "TableName": T_BUNDLES, "Key": _t({"bundleId": bundle_id}),
        "UpdateExpression": "SET #s = :d, deliveredAt = :n, shelterId = :t",
        "ConditionExpression": "#s = :c AND claimedBy = :w",
        "ExpressionAttributeNames": {"#s": "status"},
        "ExpressionAttributeValues": _t({":d": "delivered", ":c": "claimed", ":w": who, ":n": now, ":t": target}),
    }}]
    if target == orig:
        items.append({"Update": {
            "TableName": T_SHELTERS, "Key": _t({"shelterId": target}),
            "UpdateExpression": "SET remaining = remaining - :q, delivered = delivered + :q, inTransit = inTransit - :q",
            "ConditionExpression": "remaining >= :q",
            "ExpressionAttributeValues": _t({":q": qty}),
        }})
    else:  # redirected: fill the new shelter, release the old shelter's in-transit
        items.append({"Update": {
            "TableName": T_SHELTERS, "Key": _t({"shelterId": target}),
            "UpdateExpression": "SET remaining = remaining - :q, delivered = delivered + :q",
            "ConditionExpression": "remaining >= :q",
            "ExpressionAttributeValues": _t({":q": qty}),
        }})
        items.append({"Update": {
            "TableName": T_SHELTERS, "Key": _t({"shelterId": orig}),
            "UpdateExpression": "ADD inTransit :nq",
            "ExpressionAttributeValues": _t({":nq": -qty}),
        }})
    try:
        _cli().transact_write_items(TransactItems=items)
    except ClientError as e:
        if not _is_cancel(e):
            raise
        s = _clean(_res().Table(T_SHELTERS).get_item(Key={"shelterId": target})["Item"])
        if s["remaining"] < qty:
            pool = _decorate_shelters([x for x in _all(T_SHELTERS) if x["shelterId"] != target and x["remaining"] >= qty], temp)
            return {
                "error": "shelter_full",
                "message": f"{s['name']} no longer needs this many ({s['remaining']} still needed). Redirect to another shelter.",
                "shelter": s["name"], "remaining": s["remaining"],
                "suggestions": [{"shelterId": x["shelterId"], "name": x["name"], "remaining": x["remaining"], "priority": x["priority"]} for x in pool[:3]],
            }, 409
        return {"error": "state_changed", "message": "This bundle changed. Refresh."}, 409
    return {"ok": True, "delivered": qty, "shelterId": target}, 200


# --------------------------------------------------------------------------
# Coordinator changes a shelter's need (the "needs change mid-route" case)
# --------------------------------------------------------------------------
def update_need(shelter_id, need):
    try:
        need = int(need)
    except (TypeError, ValueError):
        return {"error": "invalid_need"}, 400
    if need < 0:
        return {"error": "invalid_need"}, 400
    t = _res().Table(T_SHELTERS)
    got = t.get_item(Key={"shelterId": shelter_id}).get("Item")
    if not got:
        return {"error": "not_found"}, 404
    delivered = int(got["delivered"])
    t.update_item(
        Key={"shelterId": shelter_id},
        UpdateExpression="SET need = :n, remaining = :r",
        ExpressionAttributeValues={":n": need, ":r": max(0, need - delivered)},
    )
    return {"ok": True, "need": need, "remaining": max(0, need - delivered)}, 200


# --------------------------------------------------------------------------
# Paste intake (rule-based). The coordinator ALWAYS reviews before publishing.
# --------------------------------------------------------------------------
def parse_message(text):
    t = (text or "").strip()
    qm = re.search(r"(\d{1,4})\s*(?:[A-Za-z]+\s+){0,2}?(blankets?|quilts?|jackets?|coats?|sweaters?|woollens?)", t, re.I)
    qty = int(qm.group(1)) if qm else None
    low = t.lower()
    has_b = bool(re.search(r"blanket|quilt", low))
    has_j = bool(re.search(r"jacket|coat|sweater|woollen", low))
    typ = "both" if (has_b and has_j) else "jackets" if has_j else "blankets"
    lm = re.search(r"\b(?:at|near|in|from)\s+([A-Z][\w\-,' ]{2,45}?)(?=[.;!?]|\s+(?:can|could|please|anyone|tonight|today|need)\b|$)", t)
    place = lm.group(1).strip(" ,") if lm else None
    urgent = bool(re.search(r"urgent|asap|immediately|tonight|right now|cold wave", low))
    return {
        "type": typ, "qty": qty, "pickup": place,
        "urgency": "urgent" if urgent else "normal",
        "needsReview": True,
        "missing": [k for k, v in (("quantity", qty), ("pickup", place)) if not v],
    }, 200
