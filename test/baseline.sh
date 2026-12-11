#!/bin/bash
# Baseline smoke test for the food ordering app (no cancellation yet).
set -u
cd "$(dirname "$0")/.." || exit 1
pkill -f 'food-ordering-system/server' 2>/dev/null
sleep 0.3
PORT=8099 ./server >/tmp/server.log 2>&1 &
SRV=$!
sleep 0.7
B=http://127.0.0.1:8099

echo "health:      $(curl -s $B/health)"
echo "user page:   $(curl -s -o /dev/null -w '%{http_code}' $B/)"
echo "admin page:  $(curl -s -o /dev/null -w '%{http_code}' $B/admin)"
echo "agents page: $(curl -s -o /dev/null -w '%{http_code}' $B/agents)"
echo "menu:        $(curl -s $B/api/menu | head -c 100)"
echo "add1:        $(curl -s -X POST $B/api/cart/add -H 'Content-Type: application/json' -d '{"id":105,"quantity":2}')"
echo "add2:        $(curl -s -X POST $B/api/cart/add -H 'Content-Type: application/json' -d '{"id":101,"quantity":1}')"
echo "cart:        $(curl -s $B/api/cart)"
echo "place:       $(curl -s -X POST $B/api/orders -H 'Content-Type: application/json' -d '{"customer_name":"Test A","delivery_address":"Tilakwadi main road","is_vip":0}')"
echo "track:       $(curl -s "$B/api/orders/track?id=1001")"
echo "state:       $(curl -s $B/api/agents/state | head -c 300)"
echo "dispatch:    $(curl -s -X POST $B/api/agents/dispatch | head -c 200)"
echo "deliver:     $(curl -s -X POST $B/api/agents/deliver -H 'Content-Type: application/json' -d '{"order_id":1001}')"
echo "history:     $(curl -s "$B/api/admin/history?reverse=0" | head -c 250)"

kill $SRV 2>/dev/null
