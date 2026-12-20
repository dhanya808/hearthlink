"""Run:  python test_backend.py
Proves: the double-claim race, PIN delivery, and the mid-route 'shelter full' redirect."""
import threading

import app as server  # starts the fake DynamoDB + seeds data

c = server.app.test_client()
ok = True


def check(label, cond):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond


def post(path, body):
    r = c.post(path, json=body)
    return r.status_code, r.get_json()


# 1. DOUBLE CLAIM: two volunteers hit Claim on b1 at the same instant
results = []
gate = threading.Barrier(2)


def go(name):
    gate.wait()
    results.append(post("/api/claim", {"bundleId": "b1", "who": name}))


ts = [threading.Thread(target=go, args=(n,)) for n in ("Dhanya", "Arjun")]
[t.start() for t in ts]
[t.join() for t in ts]
codes = sorted(r[0] for r in results)
print("claim results:", codes)
check("exactly one 200 and one 409", codes == [200, 409])
loser = [r for r in results if r[0] == 409][0][1]
check("loser is told who won", loser["winner"] in ("Dhanya", "Arjun"))
check("loser gets alternative bundles", len(loser["alternatives"]) == 2)
d = c.get("/api/dispatch?temp=4").get_json()
check("trips-prevented counter went to 1", d["stats"]["tripsPrevented"] == 1)
winner = loser["winner"]

# 2. DELIVERY: wrong PIN rejected, right PIN accepted, shelter numbers move
pins = c.get("/api/dispatch?temp=4&pins=1").get_json()
b1 = [b for b in pins["bundles"] if b["bundleId"] == "b1"][0]
s1_before = [s for s in pins["shelters"] if s["shelterId"] == b1["shelterId"]][0]
code, _ = post("/api/deliver", {"bundleId": "b1", "who": winner, "pin": "0000"})
check("wrong PIN rejected (403)", code == 403)
code, _ = post("/api/deliver", {"bundleId": "b1", "who": winner, "pin": b1["pin"]})
check("right PIN accepted (200)", code == 200)
d = c.get("/api/dispatch?temp=4").get_json()
s1_after = [s for s in d["shelters"] if s["shelterId"] == b1["shelterId"]][0]
check("delivery moves 25 from in-transit to delivered", s1_after["delivered"] == s1_before["delivered"] + 25 and s1_after["inTransit"] == s1_before["inTransit"] - 25)

# 3. NEED CHANGES MID-ROUTE: claim b3 (12 jackets -> s1), then coordinator cuts s1's need, delivery is blocked
post("/api/claim", {"bundleId": "b3", "who": "Priya"})
post("/api/shelters/s1/need", {"need": 26})  # 25 already delivered -> only 1 still needed
pins = c.get("/api/dispatch?pins=1").get_json()
b3 = [b for b in pins["bundles"] if b["bundleId"] == "b3"][0]
code, body = post("/api/deliver", {"bundleId": "b3", "who": "Priya", "pin": b3["pin"]})
check("shelter now full -> 409 shelter_full", code == 409 and body["error"] == "shelter_full")
check("volunteer gets redirect suggestions", len(body["suggestions"]) >= 1)
alt = body["suggestions"][0]["shelterId"]
code, _ = post("/api/deliver", {"bundleId": "b3", "who": "Priya", "pin": b3["pin"], "shelterId": alt})
check("redirected delivery succeeds", code == 200)
d = c.get("/api/dispatch?temp=4").get_json()
s1 = [s for s in d["shelters"] if s["shelterId"] == "s1"][0]
check("old shelter's in-transit released (no ghost stock)", s1["inTransit"] == 0)

# 4. WARMTH GAP: colder weather -> higher priority
cold = c.get("/api/dispatch?temp=3").get_json()["shelters"][0]["priority"]
mild = c.get("/api/dispatch?temp=15").get_json()["shelters"][0]["priority"]
check("cold factor raises priority (x2 at 3C vs x1 at 15C)", cold == mild * 2)

# 5. PASTE INTAKE
code, p = post("/api/parse", {"text": "We have 25 blankets available near Sector 12, Delhi. Can someone collect them tonight?"})
check("paste parser: qty 25, blankets, urgent", p["qty"] == 25 and p["type"] == "blankets" and p["urgency"] == "urgent")
print("parsed pickup:", p["pickup"])

print("\nALL TESTS PASSED" if ok else "\nSOME TESTS FAILED")
