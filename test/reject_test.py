#!/usr/bin/env python3
"""Rider rejection tests for the food ordering app."""
import json
import sys
import urllib.request
import urllib.error

import os
BASE = os.environ.get("BASE", "http://127.0.0.1:8099")
results = []


def req(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"raw": raw}


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name + (("  -> " + str(detail)) if detail and not cond else ""))


def reset():
    req("POST", "/api/reset")


def place(name, vip=0):
    req("POST", "/api/cart/add", {"id": 105, "quantity": 1})
    st, d = req("POST", "/api/orders", {"customer_name": name, "delivery_address": "Tilakwadi main road", "is_vip": vip})
    assert st == 200, (st, d)
    return d["order"]["order_id"]


def pending_ids():
    return [o["order_id"] for o in req("GET", "/api/agents/state")[1]["pending"]]


def history():
    return req("GET", "/api/admin/history?reverse=0")[1]["orders"]


def reject(oid):
    return req("POST", "/api/agents/reject", {"order_id": oid})


print("\n== Scenario 5: rider rejects an order and it returns to the queue ==")
reset()
a = place("Reject A")
b = place("Reject B", vip=1)
st, d = req("POST", "/api/agents/dispatch")
check("VIP order dispatched first", d["order"]["order_id"] == b, d)
rider1 = d["order"]["assigned_agent_name"]

st, d = reject(b)
check("rider can reject an order", st == 200 and d.get("ok"), (st, d))
check("reject message names the rider", rider1 in d.get("message", ""), d.get("message"))
check("rejected order is QUEUED again", d["order"]["status"] == "QUEUED", d["order"]["status"])
check("rejection counted", d["order"]["rejection_count"] == 1, d["order"]["rejection_count"])
check("rejecting rider recorded", d["order"]["last_rejected_by"] == rider1, d["order"]["last_rejected_by"])
check("order unassigned", d["order"]["assigned_agent_name"] == "Unassigned", d["order"]["assigned_agent_name"])
check("rejected order back in pending queue", b in pending_ids(), pending_ids())

st, d = req("GET", "/api/agents/state")
fleet = {x["name"]: x for x in d["fleet"]}
check("rejecting rider is available again", fleet[rider1]["available"] is True, fleet[rider1])
check("rejected order is not an active delivery", b not in [o["order_id"] for o in d["active_deliveries"]])

hist = history()
rej_rows = [o for o in hist if o["order_id"] == b and o["status"] == "REJECTED"]
check("rejection recorded in history", len(rej_rows) == 1, hist)
check("history rejection names the rider", bool(rej_rows) and rej_rows[0]["last_rejected_by"] == rider1, rej_rows)

st, d = req("POST", "/api/agents/dispatch")
check("re-dispatched after rejection", st == 200 and d["order"]["order_id"] == b, (st, d))
check("another rider takes it", d["order"]["assigned_agent_name"] != rider1, d["order"]["assigned_agent_name"])
rider2 = d["order"]["assigned_agent_name"]

st, d = req("POST", "/api/agents/deliver", {"order_id": b})
check("second rider can deliver it", st == 200, (st, d))
hist = history()
rows = [o for o in hist if o["order_id"] == b]
check("history shows both rejection and delivery", [r["status"] for r in rows] == ["REJECTED", "DELIVERED"], [r["status"] for r in rows])
check("delivered row keeps the rejection count", bool(rows) and rows[-1]["rejection_count"] == 1, rows)

st, d = reject(b)
check("cannot reject a delivered order", st == 400 and "delivered" in d.get("error", ""), (st, d))
st, d = reject(a)
check("cannot reject a queued order", st == 400 and "delivery partner" in d.get("error", ""), (st, d))
st, d = reject(9999)
check("rejecting an unknown order is rejected", st == 400 and "not found" in d.get("error", ""), (st, d))

print("\n== Scenario 6: returned order can be cancelled; repeated rejections stay consistent ==")
reset()
c = place("Cycle C")
st, d = req("POST", "/api/agents/dispatch")
r1 = d["order"]["assigned_agent_name"]
reject(c)
st, d = req("POST", "/api/agents/dispatch")
r2 = d["order"]["assigned_agent_name"]
reject(c)
st, d = req("GET", f"/api/orders/track?id={c}")
check("two rejections recorded", d["order"]["rejection_count"] == 2 and d["order"]["status"] == "QUEUED", d["order"])
check("each rejection used a different rider", r1 != r2, (r1, r2))
st, d = req("POST", "/api/orders/cancel", {"order_id": c, "cancelled_by": "customer"})
check("a returned order can still be cancelled", st == 200 and d["order"]["status"] == "CANCELLED", (st, d))
check("cancelled order left the queue", c not in pending_ids(), pending_ids())
hist = history()
check("history shows reject, reject, cancel", [r["status"] for r in hist if r["order_id"] == c] == ["REJECTED", "REJECTED", "CANCELLED"], [r["status"] for r in hist])
st, d = reject(c)
check("cannot reject a cancelled order", st == 400, (st, d))

print("\n== Scenario 7: dispatch order stays correct through rejections ==")
reset()
ids = [place(f"Mix {i}", vip=1 if i % 2 == 0 else 0) for i in range(6)]
for _ in range(2):
    st, d = req("POST", "/api/agents/dispatch")
    reject(d["order"]["order_id"])
st, d = req("GET", "/api/agents/state")
scores = {o["order_id"]: o["priority_score"] for o in d["pending"]}
check("all six are queued again", sorted(pending_ids()) == sorted(ids), pending_ids())
expected = sorted(ids, key=lambda i: scores[i])
dispatched = []
for _ in range(6):
    st, d = req("POST", "/api/agents/dispatch")
    if st != 200:
        break
    dispatched.append(d["order"]["order_id"])
    req("POST", "/api/agents/deliver", {"order_id": d["order"]["order_id"]})
check("dispatch order matches priority after rejections", dispatched == expected, (dispatched, expected))

print("\n" + "=" * 60)
failed = [r for r in results if not r[1]]
print(f"{len(results) - len(failed)} passed, {len(failed)} failed")
for name, _, detail in failed:
    print("FAILED:", name, detail)
sys.exit(1 if failed else 0)
