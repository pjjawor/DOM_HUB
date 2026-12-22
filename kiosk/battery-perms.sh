#!/bin/sh
# DomHub: grupa video moze przelaczac ladowanie baterii (charge_behaviour). Uruchamia root: domhub-battery.service.
# Plik tworzy sterownik cros_charge-control, czasem chwile po starcie systemu - stad kilka prob.
# Sciezke da sie podmienic zmienna DOMHUB_POWER_DIR tylko w tescie.
dir="${DOMHUB_POWER_DIR:-/sys/class/power_supply}"
for _ in $(seq 1 "${DOMHUB_TRIES:-15}"); do
  for f in "$dir"/BAT*/charge_behaviour; do
    [ -e "$f" ] || continue
    chgrp "${DOMHUB_GROUP:-video}" "$f" && chmod g+w "$f" && echo "Ladowanie baterii: DomHub moze sterowac ($f)" && exit 0
  done
  sleep "${DOMHUB_SLEEP:-2}"
done
echo "Ladowanie baterii: ten komputer nie ma przelacznika charge_behaviour"
exit 0
