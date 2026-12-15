#!/usr/bin/env bash
# Sesja X: obrot ekranu, dotyk, Chromium na pelnym ekranie.
ROTATE=normal; DISABLE_KEYBOARD=0; URL="http://127.0.0.1:8080/"; CHROMIUM_FLAGS=""
KIOSK_ENV="${KIOSK_ENV:-/etc/domhub/kiosk.env}"
# shellcheck disable=SC1090
[ -f "$KIOSK_ENV" ] && . "$KIOSK_ENV"

# wygaszaniem steruje panel/usluga (podswietlenie + xset dpms force off); X sam nie wygasza nigdy
xset s off; xset s noblank; xset dpms 0 0 0; xset -dpms

OUT="$(xrandr | awk '/ connected/{print $1; exit}')"
if [ -n "$OUT" ]; then
  xrandr --output "$OUT" --rotate "${ROTATE:-normal}"
  xinput list --name-only | grep -i -E 'touch|elan|atmel|goodix|raydium' | grep -v -i -E 'pad|keyboard' |
  while read -r name; do
    for id in $(xinput list --id-only "pointer:$name" 2>/dev/null); do
      xinput map-to-output "$id" "$OUT" 2>/dev/null
    done
  done
fi

if [ "${DISABLE_KEYBOARD:-0}" = "1" ]; then
  xinput list --name-only | grep -i -E 'AT Translated|cros.ec.*keyb|chromeos.*keyb' |
  while read -r name; do xinput disable "keyboard:$name" 2>/dev/null; done
fi

openbox &

# Ekran startowy (ciemny, z licznikiem): Chromium startuje od razu, bez czekania na usluge przy czarnym ekranie.
# Strona startowa sama sprawdza usluge co sekunde i przechodzi do panelu. Bez pliku - od razu adres panelu.
SPLASH="${KIOSK_SPLASH:-/opt/domhub/kiosk-splash.html}"
APP_URL="$URL"
[ -f "$SPLASH" ] && APP_URL="file://$SPLASH#$URL"

PROFILE="$HOME/.config/domhub-chromium"
LOAD_SECONDS="${KIOSK_LOAD_SECONDS:-90}"     # tyle czeka na panel po starcie Chromium (zimny start z eMMC bywa dlugi)
CHECK_SECONDS="${KIOSK_CHECK_SECONDS:-20}"   # co tyle sprawdza, czy panel dalej jest na ekranie
log() { echo "[$(date '+%F %T')] kiosk: $*"; }

# Chromium bierze tylko OSTATNIE --disable-features: wlasne z CHROMIUM_FLAGS dolaczamy do naszej listy
FEATURES="Translate,TranslateUI,Vulkan,OptimizationGuideModelDownloading,OptimizationHintsFetching,OptimizationTargetPrediction,OptimizationHints,MediaRouter"
EXTRA=()
for f in ${CHROMIUM_FLAGS}; do
  case "$f" in
    --disable-features=*) FEATURES="$FEATURES,${f#--disable-features=}" ;;
    *) EXTRA+=("$f") ;;
  esac
done

# Stan panelu z uslugi: down (usluga nie odpowiada) | 0 (Chromium nie ma panelu) | 1 (panel dziala)
kiosk_state() {
  local out
  out="$(curl -fs -m 3 "${URL}api/kiosk" 2>/dev/null)" || { echo down; return; }
  if echo "$out" | grep -Eq '"clients": *[1-9]'; then echo 1; else echo 0; fi
}

stop_chromium() {
  kill "$CPID" 2>/dev/null
  for _ in $(seq 10); do kill -0 "$CPID" 2>/dev/null || break; sleep 0.5; done
  kill -9 "$CPID" 2>/dev/null
  pkill -9 -u "$(id -u)" -f -- "--user-data-dir=$PROFILE" 2>/dev/null
  wait "$CPID" 2>/dev/null
}

fails=0
while true; do
  # po twardym wylaczeniu Chromium pokazuje dymek "przywroc strony" - kasujemy flage
  sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"Crashed"/"exit_type":"Normal"/' \
    "$PROFILE/Default/Preferences" 2>/dev/null
  chromium --kiosk --app="$APP_URL" --user-data-dir="$PROFILE" \
    --no-first-run --noerrdialogs --disable-infobars --disable-session-crashed-bubble \
    --disable-translate --disable-features="$FEATURES" \
    --disable-background-networking --disable-component-update --disable-sync --no-default-browser-check \
    --overscroll-history-navigation=0 --disable-pinch --touch-events=enabled \
    --autoplay-policy=no-user-gesture-required --password-store=basic \
    --check-for-update-interval=31536000 --force-device-scale-factor=1 --lang=pl \
    --disk-cache-size=104857600 \
    "${EXTRA[@]}" &
  CPID=$!

  # Straznik bialego ekranu: panel musi polaczyc sie z usluga w ciagu LOAD_SECONDS (liczone, gdy usluga dziala).
  # Potem: 3 kolejne kontrole co 20 s bez panelu = restart Chromium. Dotad trzeba bylo recznie: hubctl kiosk-restart.
  ok=0; waited=0
  while kill -0 "$CPID" 2>/dev/null && [ "$waited" -lt "$LOAD_SECONDS" ]; do
    sleep 1
    st="$(kiosk_state)"
    [ "$st" = 1 ] && { ok=1; break; }
    [ "$st" = down ] || waited=$((waited + 1))
  done
  if [ "$ok" = 1 ]; then
    [ "$fails" -gt 0 ] && log "panel dziala (po $fails nieudanych probach)"
    fails=0; miss=0
    while kill -0 "$CPID" 2>/dev/null; do
      sleep "$CHECK_SECONDS"
      case "$(kiosk_state)" in
        1|down) miss=0 ;;                       # usluga w restarcie to nie wina Chromium
        0) miss=$((miss + 1)) ;;
      esac
      if [ "$miss" -ge 3 ]; then log "panel zniknal z ekranu (3 kontrole) - restart Chromium"; break; fi
    done
  elif kill -0 "$CPID" 2>/dev/null; then
    fails=$((fails + 1))
    log "bialy ekran: panel nie zaladowal sie w $LOAD_SECONDS s (proba $fails) - restart Chromium"
  else
    fails=$((fails + 1))
    log "Chromium zakonczyl sie (proba $fails)"
  fi
  stop_chromium
  if [ "$fails" -ge 2 ]; then   # zepsuta pamiec podreczna potrafi dawac bialy ekran przy kazdym starcie
    log "czyszcze pamiec podreczna Chromium"
    rm -rf "$PROFILE/Default/Cache" "$PROFILE/Default/Code Cache" "$PROFILE/Default/GPUCache" \
      "$PROFILE/GPUCache" "$PROFILE/ShaderCache" "$PROFILE/GrShaderCache" "$PROFILE/Default/Service Worker/CacheStorage"
  fi
  if [ "$fails" -ge 4 ]; then
    log "4 nieudane proby - uruchamiam caly ekran (X) od nowa"
    exit 1
  fi
  sleep 2
done
