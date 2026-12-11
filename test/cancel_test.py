#!/usr/bin/env python3
"""End-to-end tests for order cancellation against a locally running server."""
import json
import subprocess
import sys
import time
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


def place(name, vip=0, addr="Tilakwadi main road"):
    req("POST", "/api/cart/add", {"id": 105, "quantity": 1})
    st, d = req("POST", "/api/orders", {"customer_name": name, "delivery_address": addr, "is_vip": vip})
    assert st == 200, (st, d)
    return d["order"]["order_id"]


def pending_ids():
    st, d = req("GET", "/api/agents/state")
    return [o["order_id"] for o in d["pending"]]


def history():
    st, d = req("GET", "/api/admin/history?reverse=0")
    return d["orders"]


def cancel(oid, by="customer"):
    return req("POST", "/api/orders/cancel", {"order_id": oid, "cancelled_by": by})


# ---------------------------------------------------------------- scenario 1
print("\n== Scenario 1: cancel a middle order, order of dispatch is preserved ==")
reset()
o1 = place("Std One")            # priority 1001
o2 = place("Vip Two", vip=1)     # priority 101
o3 = place("Std Three")          # priority 1002
o4 = place("Vip Four", vip=1)    # priority 102
o5 = place("Std Five")           # priority 1003

st, d = req("GET", "/api/agents/state")
scores = {o["order_id"]: o["priority_score"] for o in d["pending"]}
check("five orders queued", sorted(pending_ids()) == sorted([o1, o2, o3, o4, o5]), pending_ids())
check("pending view sorted by priority", pending_ids() == [o2, o4, o1, o3, o5], pending_ids())

st, d = cancel(o1)
check("cancel middle order returns 200", st == 200, (st, d))
check("cancel message names the order", d.get("ok") and str(o1) in d.get("message", ""), d)
check("cancel returns CANCELLED status", d["order"]["status"] == "CANCELLED", d.get("order", {}).get("status"))
check("cancel records who cancelled", d["order"]["cancelled_by"] == "customer", d["order"].get("cancelled_by"))

st, d = req("GET", f"/api/orders/track?id={o1}")
check("cancelled order still found in hash table", st == 200 and d["order"]["status"] == "CANCELLED", (st, d))
check("hash probes still work after cancel", d.get("probes", 0) >= 1, d)

check("cancelled order left the pending queue", o1 not in pending_ids(), pending_ids())
check("queue still holds the other four", pending_ids() == [o2, o4, o3, o5], pending_ids())

hist = history()
check("cancelled order appears in history", [o for o in hist if o["order_id"] == o1], hist)
check("history entry marked CANCELLED", hist[-1]["status"] == "CANCELLED", hist[-1]["status"])

# now cancel the root (highest priority) and a leaf
st, d = cancel(o2, by="admin")
check("admin can cancel the queue root", st == 200 and d["order"]["cancelled_by"] == "admin", (st, d))
check("queue after root removal", pending_ids() == [o4, o3, o5], pending_ids())

st, d = cancel(o5)
check("cancel the last leaf", st == 200, (st, d))
check("queue after leaf removal", pending_ids() == [o4, o3], pending_ids())

# dispatch everything left: must come out in priority order o4 (102) then o3 (1002)
st, d = req("POST", "/api/agents/dispatch")
check("dispatch after cancels returns the VIP order", d["order"]["order_id"] == o4, d)
st, d = req("POST", "/api/agents/dispatch")
check("second dispatch returns the remaining standard order", d["order"]["order_id"] == o3, d)
st, d = req("POST", "/api/agents/dispatch")
check("third dispatch finds nothing left", st == 400 and "No pending orders" in d.get("error", ""), (st, d))

# ---------------------------------------------------------------- scenario 2
print("\n== Scenario 2: cancelled orders cannot be dispatched, delivered ones cannot be cancelled ==")
st, d = cancel(o4)
check("cannot cancel an out-for-delivery order", st == 400 and "delivery partner" in d.get("error", ""), (st, d))
check("out-for-delivery order keeps its status", req("GET", f"/api/orders/track?id={o4}")[1]["order"]["status"] == "OUT_FOR_DELIVERY")

st, d = req("POST", "/api/agents/deliver", {"order_id": o4})
check("normal delivery still works", st == 200 and "delivered" in d.get("message", ""), (st, d))
st, d = cancel(o4)
check("cannot cancel a delivered order", st == 400 and "delivered" in d.get("error", ""), (st, d))

st, d = cancel(o1)
check("cannot cancel twice", st == 400 and "already cancelled" in d.get("error", ""), (st, d))
st, d = cancel(9999)
check("unknown order is rejected", st == 400 and "not found" in d.get("error", ""), (st, d))
st, d = req("POST", "/api/orders/cancel", {})
check("missing order_id is rejected", st == 400, (st, d))

# ---------------------------------------------------------------- scenario 3
print("\n== Scenario 3: heap stays valid through many mixed cancels ==")
reset()
ids = []
for i in range(10):
    ids.append(place(f"Bulk {i}", vip=1 if i % 3 == 0 else 0))
# cancel every other order, including first and last inserted
to_cancel = [ids[0], ids[2], ids[4], ids[5], ids[9], ids[7]]
for oid in to_cancel:
    st, d = cancel(oid)
    assert st == 200, (oid, st, d)
remaining = [i for i in ids if i not in to_cancel]
st, d = req("GET", "/api/agents/state")
scores = {o["order_id"]: o["priority_score"] for o in d["pending"]}
check("pending count matches remaining", len(pending_ids()) == len(remaining), (pending_ids(), remaining))
expected = sorted(remaining, key=lambda i: scores[i])
dispatched = []
for _ in range(len(remaining)):
    st, d = req("POST", "/api/agents/dispatch")
    dispatched.append(d["order"]["order_id"])
check("dispatch order equals priority order of the survivors", dispatched == expected, (dispatched, expected))
check("cancelled orders never dispatched", not (set(dispatched) & set(to_cancel)))
check("queue empty at the end", pending_ids() == [], pending_ids())

hist = history()
cancelled_in_hist = [o["order_id"] for o in hist if o["status"] == "CANCELLED"]
delivered_in_hist = [o["order_id"] for o in hist if o["status"] == "DELIVERED"]
check("all cancels recorded in history", sorted(cancelled_in_hist) == sorted(to_cancel), cancelled_in_hist)
check("no delivery events before any delivery happens", delivered_in_hist == [], delivered_in_hist)

st, d = req("GET", "/api/admin/history?reverse=1")
check("reverse history traversal still works", st == 200 and len(d["orders"]) == len(to_cancel), len(d.get("orders", [])))

# ---------------------------------------------------------------- scenario 4
print("\n== Scenario 4: existing behaviour untouched ==")
reset()
st, d = req("GET", "/api/menu")
check("menu loads", st == 200 and len(d["items"]) == 7, len(d.get("items", [])))
st, d = req("POST", "/api/menu", {"id": 108, "name": "Mysore Pak", "category": "Desserts", "price": 60.0})
check("admin can add a dish", st == 200 and d.get("ok"), d)
req("POST", "/api/cart/add", {"id": 105, "quantity": 2})
req("POST", "/api/cart/add", {"id": 101, "quantity": 1})
st, d = req("GET", "/api/cart")
check("cart subtotal correct", abs(d["subtotal"] - 330.0) < 0.01, d)
st, d = req("POST", "/api/cart/undo")
check("undo still works", st == 200 and d.get("ok"), d)
st, d = req("GET", "/api/cart")
check("undo removed one line", d["total_count"] == 2, d)
st, d = req("POST", "/api/orders", {"customer_name": "Final Check", "delivery_address": "Shahapur road", "is_vip": 0})
check("order placement still works", st == 200 and d["order"]["status"] == "QUEUED", d)
oid = d["order"]["order_id"]
st, d = req("POST", "/api/agents/dispatch")
check("dispatch still works", st == 200 and d["order"]["order_id"] == oid, d)
st, d = req("POST", "/api/agents/deliver", {"order_id": oid})
check("deliver still works", st == 200, d)
st, d = req("GET", "/api/admin/history")
check("delivered order in history", d["orders"][0]["order_id"] == oid and d["orders"][0]["status"] == "DELIVERED", d)
for path in ["/", "/user", "/admin", "/agents", "/privacy", "/terms", "/health"]:
    st, _ = req("GET", path) if path == "/health" else (urllib.request.urlopen(BASE + path, timeout=10).status, None)
    check(f"page {path} responds 200", st == 200, st)

# ---------------------------------------------------------------- summary
print("\n" + "=" * 60)
failed = [r for r in results if not r[1]]
print(f"{len(results) - len(failed)} passed, {len(failed)} failed")
for name, _, detail in failed:
    print("FAILED:", name, detail)
sys.exit(1 if failed else 0)
