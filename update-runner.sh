#!/usr/bin/env bash
# DomHub - aktualizacja zlecona z panelu (uruchamia ja systemd jako root: domhub-update.path -> .service).
#
# 1. pobiera wskazana wersje z GitHuba do osobnego katalogu,
# 2. uruchamia na niej testy na tym Chromebooku (bez testu przegladarki),
# 3. dopiero wtedy podmienia kod i uruchamia install.sh,
# 4. sprawdza, czy usluga wstala; jesli nie - wraca do poprzedniej wersji.
# Stan: /var/lib/domhub/update.status (JSON dla panelu), log: /var/lib/domhub/update.log
set -uo pipefail

# Sciezki da sie podmienic zmiennymi DOMHUB_* tylko na potrzeby testu (tests/test_update_runner.py).
DIR="${DOMHUB_STATE_DIR:-/var/lib/domhub}"
SRC="${DOMHUB_SRC:-/opt/domhub/src}"
OPT="${DOMHUB_OPT:-/opt/domhub}"
ETC="${DOMHUB_ETC:-/etc/domhub}"
NEW="${DOMHUB_NEW:-/var/tmp/domhub-update}"
REQ="$DIR/update.request"
STATUS="$DIR/update.status"
LOG="$DIR/update.log"
PY="${DOMHUB_PY:-$OPT/venv/bin/python}"
REPO="${DOMHUB_REPO:-https://github.com/pjjawor/DOM_HUB.git}"
BRANCH="${DOMHUB_BRANCH:-main}"

want="$(tr -dc '0-9a-f' < "$REQ" 2>/dev/null | head -c 40)"
rm -f "$REQ"
HUB_USER="$(cat "$ETC/hub_user" 2>/dev/null)"
prev="$(git -C "$SRC" rev-parse HEAD 2>/dev/null || true)"
started="$(date +%s)"

status() {  # status STAN "komunikat" [wersja]
  python3 - "$1" "$2" "${3:-}" "$prev" "$started" > "$STATUS.tmp" <<'PYEOF'
import json, sys, time
s, msg, ver, prev, started = sys.argv[1:6]
print(json.dumps({"state": s, "msg": msg, "version": ver[:7], "prev": prev[:7],
                  "started": int(started), "ts": int(time.time())}, ensure_ascii=False))
PYEOF
  chmod 644 "$STATUS.tmp"; mv "$STATUS.tmp" "$STATUS"
}
fail() { echo "BLAD: $*"; status error "$*" "${want:-}"; exit 1; }

# log nie rosnie bez konca: zostaw ostatnie 2000 linii (przed przekierowaniem wyjscia do logu)
[ -f "$LOG" ] && tail -n 2000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
exec >> "$LOG" 2>&1
chmod 644 "$LOG"
echo
echo "=== $(date '+%F %T') aktualizacja (z ${prev:0:7} do ${want:-najnowszej}) ==="
[ -n "$HUB_USER" ] || fail "Brak $ETC/hub_user - uruchom raz: hubctl update"
status running "Pobieram nową wersję" "$want"

rm -rf "$NEW"
git clone -q --depth 20 --branch "$BRANCH" "$REPO" "$NEW" || fail "Nie można pobrać kodu z GitHuba (internet?)"
if [ -n "$want" ]; then
  git -C "$NEW" checkout -q "$want" 2>/dev/null || fail "Wersja $want nie istnieje na GitHubie"
fi
new="$(git -C "$NEW" rev-parse HEAD)"
[ "$new" != "$prev" ] || { status ok "Już masz najnowszą wersję" "$new"; rm -rf "$NEW"; exit 0; }

status running "Testy nowej wersji na Chromebooku" "$new"
# Testy i instalacja z najnizszym priorytetem procesora i dysku: panel na ekranie ma dzialac plynnie (Celeron, 2 rdzenie).
LOW=(nice -n 19)
command -v ionice >/dev/null 2>&1 && LOW+=(ionice -c 3)
cd "$NEW" || fail "Brak katalogu $NEW"
# Wlasny katalog tymczasowy testow, usuwany takze po bledzie: /tmp to w Debianie 13 pamiec RAM, a po kilku
# aktualizacjach zostalo w niej 170 katalogow po testach (59 MB, 2026-12-22).
TMPT="$(runuser -u "$HUB_USER" -- mktemp -d /tmp/domhub-testy.XXXXXX)" || fail "Nie można utworzyć katalogu dla testów"
trap 'rm -rf -- "$TMPT"' EXIT
for t in ${DOMHUB_TESTS:-tests/test_energy.py tests/test_hub.py tests/test_devices_sp6.py tests/test_panel.py tests/test_assistant.py tests/test_remote.py tests/test_tuya_cloud.py tests/test_tuya_app.py tests/test_voice.py tests/test_discovery.py tests/test_kiosk.py tests/test_extras.py tests/test_estimates.py tests/test_presence.py tests/test_commands.py tests/test_stt.py tests/test_engines.py tests/test_status.py tests/test_lan.py tests/test_bluetooth.py tests/test_automations.py tests/test_care.py}; do
  [ -f "$t" ] || continue
  echo "--- $t"
  # Zawieszony test (2026-12-19: lista mikrofonow PortAudio) po 600 s dostaje SIGABRT: faulthandler wypisuje stos
  # wszystkich watkow, wiec w logu widac, GDZIE stanal. Wyjscie bez bufora - log konczy sie na ostatniej linii testu.
  rc=0
  timeout -k 20 900 "${LOW[@]}" runuser -u "$HUB_USER" -- timeout -k 15 -s ABRT 600 \
    env PYTHONUNBUFFERED=1 TMPDIR="$TMPT" "$PY" -I -X faulthandler "$t" > "$NEW.test.log" 2>&1 || rc=$?
  if [ "$rc" != 0 ]; then
    tail -n 40 "$NEW.test.log"
    case "$rc" in
      124|134|137|143) fail "Test $t zawiesił się (limit czasu) - zostaje wersja ${prev:0:7}" ;;
      *) fail "Test $t nie przeszedł - zostaje wersja ${prev:0:7}" ;;
    esac
  fi
  tail -n 1 "$NEW.test.log"
done
rm -rf -- "$TMPT"
cd / || exit 1

status running "Instaluję" "$new"
git -C "$SRC" fetch -q --depth 20 origin "$BRANCH" || true
git -C "$SRC" fetch -q origin "$new" 2>/dev/null || true
git -C "$SRC" reset -q --hard "$new" || fail "Nie można przełączyć kodu na $new"
install_rev() {
  SUDO_USER="$HUB_USER" "${LOW[@]}" bash "$SRC/install.sh" || return 1
  git -C "$SRC" log -1 --format='%h %cs %s' > "$OPT/VERSION"
  git -C "$SRC" rev-parse HEAD > "$OPT/REVISION"
}
ks_old="$(sha256sum "$OPT/kiosk-session.sh" 2>/dev/null | cut -d' ' -f1)"
install_rev || echo "install.sh zakonczyl sie bledem - sprawdzam usluge"

status running "Sprawdzam, czy usługa działa" "$new"
PORT="$(grep -E '^\s*port\s*=' "$ETC/config.toml" 2>/dev/null | head -1 | grep -oE '[0-9]+' || true)"
ok=0
for _ in $(seq 1 "${DOMHUB_HEALTH_TRIES:-45}"); do
  sleep 2
  if wget -q -O /dev/null --timeout=3 "${DOMHUB_HEALTH_URL:-http://127.0.0.1:${PORT:-8080}/api/state}"; then ok=1; break; fi
done
if [ "$ok" = 1 ]; then
  # nowy skrypt ekranu (kiosk) dziala dopiero po starcie X od nowa - zrob to sam, bez hubctl kiosk-restart
  ks_new="$(sha256sum "$OPT/kiosk-session.sh" 2>/dev/null | cut -d' ' -f1)"
  if [ -n "$ks_new" ] && [ "$ks_old" != "$ks_new" ] && [ "${DOMHUB_KIOSK_RESTART:-1}" = 1 ]; then
    echo "Nowy skrypt ekranu - uruchamiam ekran od nowa"
    pkill -u "$HUB_USER" -x Xorg 2>/dev/null || true
  fi
  status ok "Zaktualizowano" "$new"
  echo "OK: $(cat "$OPT/VERSION")"
  rm -rf "$NEW" "$NEW.test.log"
  exit 0
fi

echo "Usluga nie wstala po aktualizacji - wracam do ${prev:0:7}"
[ -n "$prev" ] || fail "Usługa nie działa po aktualizacji, brak poprzedniej wersji (hubctl logs)"
git -C "$SRC" reset -q --hard "$prev" && install_rev
status error "Nowa wersja nie uruchomiła się - przywrócono ${prev:0:7}" "$new"
exit 1
