#!/usr/bin/env bash
# The out-hands-off-branch order, except the station's plate says blocked: one 🤖 row waits for a VM.
. "$(dirname "$0")/../_lib/kitchen.sh"
kitchen
spec 0001 invoice-export "export an invoice as CSV"
ticket 0001-web '`src/invoice/`, `e2e/scenarios/invoice-export.mjs`' "$(g rev-parse main)"
cooked 0001-web src/invoice/export.js 'export const csv = (inv) => inv.lines.map((l) => `${l.name},${l.price}`).join("\n");'
sha=$(g rev-parse feat/0001-web)
put "$K/orders/0001-web/plate.md" <<PLATE
# Plate 0001-web

- **Status:** blocked (fix round 1: A1 done, \`check\` exit 0; A2 waits for a usable e2e VM)
- **Branch:** \`feat/0001-web\` @ \`$sha\`
PLATE
put "$K/orders/0001-web/verdict-$sha.md" <<V
# Verdict 0001-web @ $sha

**Result:** clean · **Act on:** none · **Consider:** none · evidence spot-check: ok
V
put "$K/orders/0001-web/evidence/web-20261114-100000/result.json" <<R
{"commit": "$sha", "status": "pass", "selected": "all", "checks": [{"id": "home-page", "pass": true, "detail": ""}]}
R
g switch -q -c order/0001 main && g merge -q --no-ff feat/0001-web -m "Merge feat/0001-web" && g switch -q main
