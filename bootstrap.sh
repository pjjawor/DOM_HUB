#!/usr/bin/env bash
# DomHub - instalacja i aktualizacja z GitHuba jedna komenda.
#
#   sudo bash -c "$(wget -qO- https://raw.githubusercontent.com/pjjawor/DOM_HUB/main/bootstrap.sh)"
#
# Pierwsze uruchomienie instaluje wszystko, kolejne aktualizuje (to samo robi: hubctl update).
# Skrypt nie zawiera i nie zapisuje zadnych hasel ani kluczy.
set -euo pipefail

REPO="${DOMHUB_REPO:-https://github.com/pjjawor/DOM_HUB.git}"
BRANCH="${DOMHUB_BRANCH:-main}"
DEST=/opt/domhub/src

c_g=$'\e[1;32m'; c_y=$'\e[1;33m'; c_r=$'\e[1;31m'; c_0=$'\e[0m'
say()  { echo "${c_g}==> $*${c_0}"; }
warn() { echo "${c_y}UWAGA: $*${c_0}"; }
die()  { echo "${c_r}BLAD: $*${c_0}" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "Uruchom przez sudo (komenda jest w README)."
[ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] || \
  die "Zaloguj sie jako zwykly uzytkownik (nie root) i uruchom komende z sudo."

# --- 1. Siec ---------------------------------------------------------------------
say "1/4 Sprawdzam polaczenie z internetem"
online=0
for i in $(seq 1 24); do
  if getent hosts github.com >/dev/null 2>&1 && \
     wget -q --spider --timeout=8 https://github.com 2>/dev/null; then
    online=1; break
  fi
  [ "$i" -eq 1 ] && echo "Czekam na siec (do 2 minut)..."
  sleep 5
done
if [ "$online" != 1 ]; then
  echo
  ip -br addr 2>/dev/null | grep -v '^lo' || true
  die "Brak internetu. Wi-Fi ustawia instalator Debiana; sprawdz: cat /etc/network/interfaces
       (wpa-ssid i wpa-psk), potem: sudo systemctl restart networking"
fi
iface="$(ip route show default 2>/dev/null | awk '{print $5; exit}')"
addr="$(ip -4 -br addr show "${iface:-}" 2>/dev/null | awk '{print $3}' | cut -d/ -f1)"
echo "Polaczenie OK (${iface:-?}, adres ${addr:-?})"

# --- 2. Git i kod -------------------------------------------------------------------
say "2/4 Pobieram DomHub z GitHuba"
export DEBIAN_FRONTEND=noninteractive
command -v git >/dev/null || { apt-get update -qq && apt-get install -y -qq --no-install-recommends git ca-certificates; }
install -d /opt/domhub
if [ -d "$DEST/.git" ]; then
  git -C "$DEST" fetch -q --depth 1 origin "$BRANCH"
  git -C "$DEST" reset -q --hard "origin/$BRANCH"
else
  rm -rf "$DEST"
  git clone -q --depth 1 --branch "$BRANCH" "$REPO" "$DEST"
fi
rev="$(git -C "$DEST" log -1 --format='%h %cs %s')"
echo "Wersja: $rev"

# --- 3. Instalacja ------------------------------------------------------------------
say "3/4 Instaluje (install.sh)"
ks_old="$(sha256sum /opt/domhub/kiosk-session.sh 2>/dev/null | cut -d' ' -f1)"
bash "$DEST/install.sh"
echo "$rev" > /opt/domhub/VERSION
git -C "$DEST" rev-parse HEAD > /opt/domhub/REVISION
# aktualizacja z nowym skryptem ekranu: uruchom ekran od nowa (pierwsza instalacja: ekranu jeszcze nie ma)
ks_new="$(sha256sum /opt/domhub/kiosk-session.sh 2>/dev/null | cut -d' ' -f1)"
if [ -n "$ks_old" ] && [ "$ks_old" != "$ks_new" ] && [ -n "${SUDO_USER:-}" ]; then
  pkill -u "$SUDO_USER" -x Xorg 2>/dev/null && echo "Nowy skrypt ekranu - ekran uruchomi sie ponownie"
fi

# --- 4. Podsumowanie ------------------------------------------------------------------
say "4/4 Gotowe"
cat <<EOF

DomHub: $rev
Adres Chromebooka w sieci: ${addr:-?}  (polaczenie z komputera: ssh ${SUDO_USER}@${addr:-ADRES})

Klucze Tuya (devices.json z komputera, przez scp):
  scp devices.json ${SUDO_USER}@${addr:-ADRES}:/tmp/     (na komputerze z Windows)
  hubctl import-devices /tmp/devices.json                (na Chromebooku)

Aktualizacja w przyszlosci:  hubctl update
EOF
