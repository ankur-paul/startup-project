#!/usr/bin/env bash
# End-to-end check of a running backend (T26). Prints one line per step, exits non-zero on the first failure.
#
#   SMOKE_EMAIL=smoke@example.com SMOKE_PASSWORD=... scripts/smoke.sh http://localhost:8000
#   SMOKE_EMAIL=... SMOKE_PASSWORD=... scripts/smoke.sh https://<host>/api     # production, behind Caddy
#
# API_URL is where the API routes live (/auth/login, /papers, ...). File links the API returns (/files/...) are
# fetched from that URL's origin. Use a separate smoke Teacher, never the real one: the script imports a fixture
# file and builds a Paper in that Teacher's bank. Needs curl and python3. It calls the model, so it costs a little.
set -euo pipefail

API_URL="${1:?usage: scripts/smoke.sh API_URL}"
API_URL="${API_URL%/}"
ORIGIN="$(python3 -c 'import sys,urllib.parse as u; p=u.urlsplit(sys.argv[1]); print(f"{p.scheme}://{p.netloc}")' "$API_URL")"
: "${SMOKE_EMAIL:?set SMOKE_EMAIL}" "${SMOKE_PASSWORD:?set SMOKE_PASSWORD}"
FIXTURE="${SMOKE_FIXTURE:-$(dirname "$0")/../tests/fixtures/imports/numbered_with_answers.docx}"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
JAR="$WORK/cookies"

ok() { printf 'OK    %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1" >&2; [ -s "$WORK/body" ] && head -c 500 "$WORK/body" >&2 && echo >&2; exit 1; }

# call METHOD PATH [curl args...]: the body goes to $WORK/body, the status code to stdout.
call() {
  local method="$1" path="$2"; shift 2
  curl -sS -o "$WORK/body" -w '%{http_code}' -b "$JAR" -c "$JAR" -X "$method" "$@" "$API_URL$path"
}
json() { python3 -c "import json,sys; d=json.load(open('$WORK/body')); print($1)"; }

[ "$(call GET /health)" = 200 ] || fail "health"
ok "health"

code=$(call POST /auth/login -H 'Content-Type: application/json' \
  -d "$(python3 -c 'import json,sys; print(json.dumps({"email":sys.argv[1],"password":sys.argv[2]}))' "$SMOKE_EMAIL" "$SMOKE_PASSWORD")")
[ "$code" = 200 ] || fail "log in ($code)"
ok "log in as $(json 'd["email"]')"

code=$(call POST /imports -F "files=@$FIXTURE" -F 'ownCheckedWork=false')
[ "$code" = 200 ] || fail "import upload ($code)"
import_id=$(json 'd["imports"][0]["id"]')
ok "import queued ($import_id)"

state=queued
for _ in $(seq 1 90); do
  [ "$(call GET "/imports/$import_id")" = 200 ] || fail "import status"
  state=$(json 'd["state"]')
  [ "$state" = done ] || [ "$state" = failed ] && break
  sleep 2
done
[ "$state" = done ] || fail "import job ended as $state: $(json 'd.get("error")')"
ok "import done: $(json 'd["summary"]')"

# A file that isn't the Teacher's own checked work goes to Review; accept what this import found, as the Teacher would.
[ "$(call GET /review)" = 200 ] || fail "review"
accepted=0
for result_id in $(json "' '.join(r['id'] for r in d['importResults'] if r['importId'] == '$import_id')"); do
  code=$(call POST "/import-results/$result_id/accept" -H 'Content-Type: application/json' -d '{}')
  [ "$code" = 200 ] || fail "accept import result ($code)"
  accepted=$((accepted + 1))
done
ok "accepted $accepted imported Questions from Review"

[ "$(call GET '/questions?q=the&limit=20')" = 200 ] || fail "search"
count=$(json 'len(d)')
[ "$count" -gt 0 ] || fail "search found nothing"
ok "search found $count Questions"
# The first Question with an Answer, as a Paper item.
item=$(json 'next(({"questionId": q["id"], "answerStyle": q["answers"][0]["style"]} for q in d if q["answers"]), None)')
[ "$item" != None ] || fail "no searched Question has an Answer"
item=$(python3 -c 'import ast,json,sys; print(json.dumps(ast.literal_eval(sys.argv[1])))' "$item")

[ "$(call POST /conversations)" = 201 ] || fail "new chat"
chat_id=$(json 'd["id"]')
curl -sS -N --max-time 300 -b "$JAR" -X POST -H 'Content-Type: application/json' -H 'Accept: text/event-stream' \
  -d '{"text":"Find me a question about moles in my bank. Reply in one line."}' \
  "$API_URL/conversations/$chat_id/messages" > "$WORK/sse" || true
grep -q '^event: done' "$WORK/sse" || { cp "$WORK/sse" "$WORK/body"; fail "chat stream didn't reach done"; }
! grep -q '^event: error' "$WORK/sse" || { cp "$WORK/sse" "$WORK/body"; fail "chat stream sent an error"; }
ok "chat streamed $(grep -c '^event:' "$WORK/sse") events to done"

code=$(call POST /papers -H 'Content-Type: application/json' -d "{\"title\":\"Smoke test\",\"items\":[$item]}")
[ "$code" = 200 ] || fail "build Paper ($code)"
paper_id=$(json 'd["id"]')
ok "Paper built ($paper_id)"

[ "$(call GET "/papers/$paper_id/export-check")" = 200 ] || fail "export check"
ok "export check: $(json 'len(d["unverified"])') unverified"

for format in docx pdf; do
  code=$(call POST "/papers/$paper_id/export" -H 'Content-Type: application/json' \
    -d "{\"acceptUnverified\":true,\"format\":\"$format\"}")
  [ "$code" = 200 ] || fail "export $format ($code)"
  for key in questionPaperUrl answerKeyUrl; do
    url=$(json "d['$key']")
    code=$(curl -sS -o "$WORK/file" -w '%{http_code}' -b "$JAR" "$ORIGIN$url")
    [ "$code" = 200 ] && [ -s "$WORK/file" ] || fail "download $format $key ($code)"
  done
  ok "export $format, both files downloaded"
done

echo "smoke passed"
