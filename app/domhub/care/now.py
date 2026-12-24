"""Sprawy do karty "Na teraz": jedna funkcja = jedno zrodlo. Nowa sprawa: funkcja nizej i wpis w SOURCES (okno: NOW_GO w panelu)."""
from __future__ import annotations

import time
from datetime import datetime

from domhub.care import battery
from domhub.care.attention import item
from domhub.energy import report

ALARMS = ("smoke", "gas", "co", "water")
LOST = {"outage": "Brak prądu w domu", "charger": "Ładowarka DomHuba odłączona"}


def clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def alarms(hub):
    for s in hub.sensors.list():
        for k in ALARMS:
            if s["online"] and s["values"].get(k) is True:
                yield item(f"alarm:{s['id']}:{k}", "bad", "🚨", f"{s['name']}: {s['text'].get(k, 'alarm')}", "", "sensors")


def power(hub):
    bat = hub.battery
    if bat.open:
        kind = bat.open["kind"]
        yield item("power:lost", "warn" if kind == "charger" else "bad", "🔋", LOST.get(kind, "DomHub działa na baterii"),
                   f"Od {clock(bat.open['from'])}. Bateria {bat.state.get('pct', '?')}%.", "battery")
        return
    last = bat.history[-1] if bat.history else None
    if last and last["kind"] == "outage" and time.time() - last["to"] < 12 * 3600:
        yield item(f"power:{last['from']}", "info", "⚡", f"Prądu nie było {battery.minutes(last['to'] - last['from'])}",
                   f"{clock(last['from'])}–{clock(last['to'])}. Sprawdź zegary i lodówkę.", "battery")


def weather(hub):
    for w in hub.imgw.current():
        yield item(f"imgw:{w['id']}", "bad" if w["level"] >= 3 else "warn", w["icon"], f"{w['name']} (stopień {w['level']})",
                   w["when"][0].upper() + w["when"][1:] + ".", "warnings", True)


def devices(hub):
    if not hub.devices.demo:
        yield from hub.attention.offline(hub.catalog.entities(), bool(hub.battery.open))


def energy(hub):
    if not hub.energy:
        return
    yield from hub.attention.long_runs(hub.energy.live)
    yield from hub.attention.usage_items
    e = hub.energy.brief()
    if e["disk_low"]:
        yield item("disk", "bad", "💾", "Mało miejsca na dysku", "Pomiary mogą przestać się zapisywać.", "status")
    if e["sheet_set"] and not e["sheet_ok"] and time.time() - (e["sheet_last_ok"] or 0) > 2 * 3600:      # "arkusz zajety" mija samo
        yield item("sheet", "warn", "📄", "Arkusz nie przyjmuje danych", "Nic nie ginie, dane czekają na Chromebooku.", "status")


def internet(hub):
    net = hub.health.state
    if net.get("internet") in ("down", "dns") and time.time() - net.get("since", 0) > 120 and not hub.battery.open:
        yield item("net", "bad", "🌐", "Brak internetu", "Światła i pomiar prądu działają dalej.", "status")


def phones(hub):
    for n in hub.presence.state.get("stale") or []:
        yield item(f"phone:{n}", "info", "📱", f"{n}: niewidoczny od ponad doby", "Włącz Wi-Fi w telefonie, inaczej DomHub nie zauważy powrotu.", "presence")


def update(hub):
    u = hub.updater.brief()
    if u.get("runner") == "error":
        yield item("update:err", "bad", "⬆️", "Aktualizacja się nie udała", "Działa poprzednia wersja.", "update")
    elif u.get("available"):
        yield item(f"update:{u.get('latest')}", "info", "⬆️", "Jest nowa wersja DomHuba", "⚙ → Aktualizacje.", "update")


def settings_backup(hub):
    m = hub.backup.meta
    if m.get("drive") == "old_script":
        yield item("backup:script", "info", "🗄️", "Kopia ustawień nie trafia na Dysk", "Trzeba wkleić nowy skrypt. Dotknij, pokażę jak.", "backup")
    elif m.get("error") or (m.get("drive") == "error" and time.time() - (m.get("drive_at") or 0) > 3 * 86400):
        yield item("backup:err", "warn", "🗄️", "Kopia ustawień się nie udaje", str(m.get("error") or m.get("drive_error") or "")[:80], "backup")


def weekly_report(hub):
    r = hub.reports.unseen()
    if r:
        cost = f", {report.zl(r['zl'])}" if r.get("zl") else ""
        yield item(f"report:{r['id']}", "info", "📊", "Raport tygodniowy jest gotowy", f"{r['title']}: {report.pl(r['kwh'])} kWh{cost}", "report")


def night_lights(hub):
    lit = [e["name"] for e in hub.catalog.entities() if e["kind"] == "bulb" and e["on"] and e.get("online")]
    if 1 <= datetime.now().hour < 6 and lit:
        yield item("night", "info", "💡", "Światło w nocy", ", ".join(lit), "")


SOURCES = (alarms, power, weather, devices, energy, internet, phones, update, settings_backup, weekly_report, night_lights)


def collect(hub) -> list[dict]:
    return [x for source in SOURCES for x in source(hub)]
