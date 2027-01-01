"""Nach einer neuen Version sehen, nur auf den Klick in den Einstellungen, und die Download-Seite im Browser öffnen.

Die einzige Datei des Programms mit Internetadressen, `make check` lässt nur die beiden Zeilen unten zu. Heruntergeladen oder
ausgeführt wird nichts, und aus der Antwort zählt nur die Nummer der Version.
"""
from __future__ import annotations

import json
import logging
import re
import sys
import threading
from typing import Optional

from . import NAME, VERSION

API = "https://api.github.com/repos/Chaba420/clipsel/releases/latest"
SEITE = "https://github.com/Chaba420/clipsel/releases/latest"

MOEGLICH = sys.platform != "win32"  # das Paket für Windows bringt kein `ssl` mit; dort gibt es die Zeile noch nicht
FRIST = 10.0  # Sekunden für alles zusammen, auch für die Suche nach dem Namen im Netz
GROESSE = 1024 * 1024  # Bytes; GitHub schickt mit allen Anhängen und Notizen weit weniger
# Mehr erfährt GitHub nicht über dieses Programm: keine Version, kein System, keine Kennung
KOPF = {"User-Agent": NAME, "Accept": "application/vnd.github+json"}
_NUMMER = re.compile(r"v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})")
_log = logging.getLogger(__name__)


def suche(adresse: str = API, frist: float = FRIST) -> tuple[str, Optional[str]]:
    """(Zustand, neue Version) für die Seite; wartet bis zu `frist` Sekunden, also nie im Hauptthread.

    „neu“ nennt die Version, sonst: „aktuell“, „leer“ (noch nichts veröffentlicht), „offline“ oder „stumm“ (GitHub antwortet nicht
    oder unverständlich).
    """
    ergebnis: list[tuple[str, Optional[str]]] = []
    # Eigener Thread: Die Zeitgrenze der Verbindung gilt je Schritt, ein tröpfelnder Server käme damit nie zum Ende
    frager = threading.Thread(target=lambda: ergebnis.append(_frage(adresse, frist)), name="update-anfrage", daemon=True)
    frager.start()
    frager.join(frist)
    return ergebnis[0] if ergebnis else ("stumm", None)


def _frage(adresse: str, frist: float) -> tuple[str, Optional[str]]:
    import http.client  # erst beim Klick: Den Start soll es nicht verzögern
    import urllib.error
    import urllib.request

    class NurHttps(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
            return super().redirect_request(req, fp, code, msg, headers, newurl) if newurl.startswith("https:") else None

    try:
        with urllib.request.build_opener(NurHttps).open(urllib.request.Request(adresse, headers=KOPF), timeout=frist) as antwort:
            status, inhalt = antwort.status, antwort.read(GROESSE + 1)
        if status != 200 or len(inhalt) > GROESSE:
            return "stumm", None
        nummer = _NUMMER.fullmatch(json.loads(inhalt)["tag_name"])
        if not nummer:
            return "stumm", None
    except urllib.error.HTTPError as e:
        e.close()
        return "leer" if e.code == 404 else "stumm", None
    except (TimeoutError, http.client.HTTPException, ValueError, LookupError, TypeError, RecursionError):
        return "stumm", None  # auch eine Verbindung, die ohne Antwort zugeht
    except OSError as e:
        if isinstance(getattr(e, "reason", None), TimeoutError):
            return "stumm", None
        _log.warning("Die Suche nach Updates fand keine Verbindung: %s", e)
        return "offline", None
    neu = tuple(int(z) for z in nummer.groups())
    if neu <= tuple(int(z) for z in VERSION.split(".")):
        return "aktuell", None
    return "neu", ".".join(map(str, neu))


def oeffne_seite() -> bool:
    """Die Download-Seite im Browser des Systems: immer die feste Adresse, nie eine aus der Antwort."""
    import webbrowser

    return webbrowser.open(SEITE)
