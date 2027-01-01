#!/usr/bin/env python3
"""Zeichnet die Seite unsichtbar mit Demodaten in eine PNG-Datei und meldet Skriptfehler.

Aufruf: tools/bildschirmfoto.py BILD.png [--seite clips|einstellungen] [--breite 1360] [--hoehe 860] [--ordner CLIPS] [--js "Code"] [--warte 900]

Mit GDK_BACKEND=broadway (broadwayd läuft) werden auch Videobilder gezeichnet.
Mit --ordner kommen die Karten aus echten Videodateien (Vorschaubilder neben dem Bild), sonst aus erfundenen Demodaten.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("WEBKIT_DMABUF_RENDERER_FORCE_SHM", "1")
WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2  # noqa: E402

from clipping.bibliothek import Bibliothek  # noqa: E402
from clipping.einstellungen import VORGABEN  # noqa: E402


def demo() -> dict:
    namen = [("Clip 2026-12-27 14-02-11", 30, "Heute, 14:02"), ("Aufnahme 2026-12-27 13-47-05", 754, "Heute, 13:47"),
             ("Ein sehr langer Name, der nicht in die Karte passt und gekürzt werden muss", 60, "Gestern, 16:05")]
    clips = [{"pfad": f"/demo/{i}.mp4", "name": n, "dauer": d, "zeit": time.time() - i * 9000, "wann": w,
              "adresse": f"file:///demo/{i}.mp4", "bild": None} for i, (n, d, w) in enumerate(namen)]
    return {"typ": "stand", "einstellungen": dict(VORGABEN), "clips": clips,
            "zustand": {"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None, "flaeche": [0, 0, 2560, 1440]},
            "tasten": {"taste_clip": None, "taste_aufnahme": None},
            "monitore": [{"name": "DP-0", "haupt": True, "breite": 2560, "hoehe": 1440},
                         {"name": "HDMI-0", "haupt": False, "breite": 1920, "hoehe": 1080}]}


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("bild")
    a.add_argument("--seite", default="clips")
    a.add_argument("--breite", type=int, default=1360)
    a.add_argument("--hoehe", type=int, default=860)
    a.add_argument("--ordner")
    a.add_argument("--js", default="")
    a.add_argument("--warte", type=int, default=900, help="Millisekunden vor dem Bild")
    o = a.parse_args()
    stand = demo()
    if o.ordner:
        vorschau = Path(o.bild).resolve().parent / "vorschau"
        stand["clips"] = Bibliothek(vorschau).liste(Path(o.ordner).resolve())
    # Auf einer broadway-Anzeige (unsichtbar) ein echtes Fenster: nur darin zeigt WebKit auch Videobilder.
    if os.environ.get("GDK_BACKEND") == "broadway":
        Gtk.Settings.get_default().set_property("gtk-xft-dpi", 96 * 1024)  # broadwayd ohne Zuschauer nennt keine Auflösung
        fenster = Gtk.Window()
    else:
        fenster = Gtk.OffscreenWindow()
    fenster.set_default_size(o.breite, o.hoehe)
    verwalter = WebKit2.UserContentManager()
    fehler: list[str] = []
    verwalter.connect("script-message-received::fehler", lambda _, m: fehler.append(m.get_js_value().to_string()))
    verwalter.register_script_message_handler("fehler")
    verwalter.add_script(WebKit2.UserScript.new(
        "window.addEventListener('error',e=>webkit.messageHandlers.fehler.postMessage(e.message+' '+(e.filename||'')+':'+e.lineno))",
        WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START, None, None))
    sicht = WebKit2.WebView(user_content_manager=verwalter)
    fenster.add(sicht)
    code = [1]

    def fertig(s: WebKit2.WebView, ergebnis: object) -> None:
        s.get_snapshot_finish(ergebnis).write_to_png(o.bild)
        code[0] = 1 if fehler else 0
        Gtk.main_quit()

    def foto() -> bool:
        sicht.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, fertig)
        return False

    def geladen(_: WebKit2.WebView, ereignis: WebKit2.LoadEvent) -> None:
        if ereignis == WebKit2.LoadEvent.FINISHED:
            skript = f"App.empfange({json.dumps(stand)}); App.gehe({json.dumps(o.seite)}); {o.js}"
            sicht.evaluate_javascript(skript, -1, None, None, None, None, None)
            GLib.timeout_add(o.warte, foto)

    sicht.connect("load-changed", geladen)
    sicht.load_uri((WURZEL / "clipping/ui/index.html").as_uri())
    fenster.show_all()
    GLib.timeout_add_seconds(20, Gtk.main_quit)
    Gtk.main()
    print("Skriptfehler:", fehler)
    return code[0]


if __name__ == "__main__":
    sys.exit(main())
