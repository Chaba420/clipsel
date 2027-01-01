"""Nach einer neuen Version sehen, nur auf den Klick in den Einstellungen, und die Download-Seite im Browser öffnen.

Die einzige Datei des Programms mit Internetadressen, `make check` lässt nur die beiden Zeilen unten zu. Heruntergeladen oder
ausgeführt wird nichts. Aus der Antwort zählt nur die Nummer der Version, unter Windows auch, ob es dafür eine Datei gibt.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
from typing import Optional

from . import NAME, VERSION

API = "https://api.github.com/repos/Chaba420/clipsel/releases/latest"
SEITE = "https://github.com/Chaba420/clipsel/releases/latest"

FRIST = 10.0  # Sekunden für alles zusammen, auch für die Suche nach dem Namen im Netz
GROESSE = 1024 * 1024  # Bytes; GitHub schickt mit allen Anhängen und Notizen weit weniger
# Mehr erfährt GitHub nicht über dieses Programm: keine Version, kein System, keine Kennung
KOPF = {"User-Agent": NAME, "Accept": "application/vnd.github+json"}
FUER_WINDOWS = {f"{NAME}-Setup.exe", f"{NAME}-Windows.zip"}  # so heißen die Dateien aus tools/windows_paket.py
_NUMMER = re.compile(r"v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})")
_log = logging.getLogger(__name__)


def suche(adresse: str = API, frist: float = FRIST) -> tuple[str, Optional[str]]:
    """(Zustand, neue Version) für die Seite; wartet bis zu `frist` Sekunden, also nie im Hauptthread.

    „neu“ nennt die Version, ebenso „woanders“ (es gibt sie nicht für Windows). Sonst: „aktuell“, „leer“ (noch nichts veröffentlicht),
    „offline“ oder „stumm“ (GitHub antwortet nicht oder unverständlich).
    """
    ergebnis: list[tuple[str, Optional[str]]] = []
    # Eigener Thread: Die Zeitgrenze der Verbindung gilt je Schritt, ein tröpfelnder Server käme damit nie zum Ende
    frager = threading.Thread(target=lambda: ergebnis.append(_frage(adresse, frist)), name="update-anfrage", daemon=True)
    frager.start()
    frager.join(frist)
    return ergebnis[0] if ergebnis else ("stumm", None)


def _frage(adresse: str, frist: float) -> tuple[str, Optional[str]]:
    try:
        status, inhalt = _hole(adresse, frist)
        if status == 404:
            return "leer", None
        if status != 200 or len(inhalt) > GROESSE:
            return "stumm", None
        daten = json.loads(inhalt)
        nummer = _NUMMER.fullmatch(daten["tag_name"])
        if not nummer:
            return "stumm", None
        neu = tuple(int(z) for z in nummer.groups())
        if neu <= tuple(int(z) for z in VERSION.split(".")):
            return "aktuell", None
        hier = sys.platform != "win32" or bool(FUER_WINDOWS & {datei["name"] for datei in daten["assets"]})
    except (TimeoutError, ValueError, LookupError, TypeError, RecursionError):
        return "stumm", None  # auch eine Verbindung, die ohne Antwort zugeht
    except OSError as e:
        _log.warning("Die Suche nach Updates fand keine Verbindung: %s", e)
        return "offline", None
    return "neu" if hier else "woanders", ".".join(map(str, neu))


def _hole(adresse: str, frist: float) -> tuple[int, bytes]:
    """(Status, Inhalt). Wirft TimeoutError oder ValueError, wenn keine brauchbare Antwort kommt, und OSError ohne Verbindung."""
    if sys.platform == "win32":
        from .windows import netz

        return netz.hole(adresse, KOPF, frist, GROESSE)
    import http.client  # erst beim Klick: Den Start soll es nicht verzögern
    import urllib.error
    import urllib.request

    class NurHttps(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
            return super().redirect_request(req, fp, code, msg, headers, newurl) if newurl.startswith("https:") else None

    try:
        with urllib.request.build_opener(NurHttps).open(urllib.request.Request(adresse, headers=KOPF), timeout=frist) as antwort:
            return antwort.status, antwort.read(GROESSE + 1)
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, b""
    except http.client.HTTPException as e:
        raise ValueError(str(e)) from e
    except urllib.error.URLError as e:
        raise e.reason if isinstance(e.reason, TimeoutError) else e


def oeffne_seite() -> bool:
    """Die Download-Seite im Browser des Systems: immer die feste Adresse, nie eine aus der Antwort."""
    if sys.platform == "win32":
        try:
            # Nicht im Ordner von Clipsel: Ein so gestarteter Browser hielte ihn fest, und er ließe sich nicht ersetzen oder entfernen
            os.startfile(SEITE, "open", cwd=os.environ.get("SystemRoot", "C:\\"))
        except OSError:
            _log.warning("Die Download-Seite ließ sich nicht öffnen", exc_info=True)
            return False
        return True
    import webbrowser

    return webbrowser.open(SEITE)
