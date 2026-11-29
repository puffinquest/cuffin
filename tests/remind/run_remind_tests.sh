#!/usr/bin/env bash
# Checks the prize-alert part of scripts/remind.mjs against FAKE data (a stand-in firebase-admin).
# Nothing real is read, written or sent. Run: bash tests/remind/run_remind_tests.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
mkdir -p "$W/scripts" "$W/src/js" "$W/node_modules/firebase-admin" "$W/tests/remind"
cp "$ROOT/scripts/remind.mjs" "$W/scripts/"; cp "$ROOT/src/js/06-school-lists.js" "$W/src/js/"
cp "$HERE/fake-firebase-admin/"* "$W/node_modules/firebase-admin/"; cp "$HERE/cases.mjs" "$W/tests/remind/"
run(){ (cd "$W" && FAKE_STATE="$(node tests/remind/cases.mjs "$1")" SA='{}' MODE=prizes node scripts/remind.mjs 2>&1); }
fail=0
o=$(run now);        if grep -q "SEND" <<<"$o" || ! grep -q "cleared early prize alerts" <<<"$o"; then echo "FAIL now: $o"; fail=1; else echo "PASS 142 Leader words + Rabbit words: no alert, early 150 alert cleared"; fi
o=$(run at150);      if [ "$(grep -c "SEND to TOKEN-G" <<<"$o")" != 1 ] || grep -q "TOKEN-KID" <<<"$o"; then echo "FAIL at150: $o"; fail=1; else echo "PASS 150 Leader words: one alert, grown-up phone only"; fi
o=$(run rabbitOnly); if grep -q "SEND" <<<"$o"; then echo "FAIL rabbitOnly: $o"; fail=1; else echo "PASS Rabbit words never trigger a prize alert"; fi
o=$(run wobbleDip);  if grep -q "SEND\|cleared early" <<<"$o"; then echo "FAIL wobbleDip: $o"; fail=1; else echo "PASS one wobbly word after the alert: record kept, nothing sent"; fi
o=$(run wobbleBack); if grep -q "SEND" <<<"$o"; then echo "FAIL wobbleBack: $o"; fail=1; else echo "PASS back to 150 after a wobble: no repeat alert"; fi
o=$(run sameThreshold); if [ "$(grep -c "SEND to TOKEN-G" <<<"$o")" != 2 ]; then echo "FAIL sameThreshold: $o"; fail=1; else echo "PASS two prizes at the same count: one alert each"; fi
o=$(run gameCountLower); if grep -q "SEND" <<<"$o"; then echo "FAIL gameCountLower: $o"; fail=1; else echo "PASS never counts above the game's own Leader count"; fi
o=$(cd "$W" && mv src/js/06-school-lists.js src/js/x.bak && FAKE_STATE="$(cd "$HERE/../.." && node tests/remind/cases.mjs at150)" SA='{}' MODE=prizes node scripts/remind.mjs 2>&1; mv src/js/x.bak src/js/06-school-lists.js)
if grep -q "SEND" <<<"$o" || ! grep -q "prize check skipped" <<<"$o"; then echo "FAIL missing list: $o"; fail=1; else echo "PASS can't read the Rabbit list: no alert at all (safe)"; fi
exit $fail
