#!/bin/bash
# Test script for the mailarchive message worker

set -e

WORKER_URL="${WORKER_URL:-http://localhost:8787}"
LIST="dnsop"
HASH="aBcDeFgHiJkLmNoPqRsTuVwXyZ1"

echo "Testing Mailarchive Message Worker"
echo "===================================="
echo ""

echo "1. Public message (served from R2 if available, X-Worker-Cache: MISS)"
curl -s -i "${WORKER_URL}/arch/msg/${LIST}/${HASH}/" | head -20
echo ""
echo ""

echo "2. Same message again, with a query string (X-Worker-Cache: HIT)"
curl -s -i "${WORKER_URL}/arch/msg/${LIST}/${HASH}?qid=test" | head -20
echo ""
echo ""

echo "3. With authentication (should proxy to origin, never cached)"
curl -s -i -H "Cookie: sessionid=test" "${WORKER_URL}/arch/msg/${LIST}/${HASH}/" | head -15
echo ""
echo ""

echo "4. Invalid URL (should proxy to origin)"
curl -s -i "${WORKER_URL}/arch/msg/${LIST}/tooshort/" | head -15
echo ""
echo ""

echo "5. Non-message path (should proxy to origin)"
curl -s -i "${WORKER_URL}/arch/browse/${LIST}/" | head -15
echo ""
echo ""

echo "Tests complete!"
echo ""
echo "Check the X-Served-By, X-Worker-Cache and X-Worker-Action headers to see how each request was handled."
