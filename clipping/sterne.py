"""Welche Clips einen Stern haben. Er steht in einer eigenen Datei, der Clip selbst wird nie angefasst."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import Optional

from .sprache import Satz

_log = logging.getLogger(__name__)
_MARKE = re.compile(r"[0-9a-f]{24}")
NICHT_LESBAR = Satz("Nicht alle Sterne deiner Clips waren lesbar. Setze fehlende bitte neu.")


def marke(name: str, groesse: int) -> str:
    """Name und Größe, ohne Ordner und Änderungszeit: So bleibt der Stern, wenn der Clip-Ordner umzieht."""
    return hashlib.sha256(f"{name}\0{groesse}".encode("utf-8", "surrogatepass")).hexdigest()[:24]


class Sterne:
    """Anders als Dauern lassen sie sich nicht neu berechnen: keine Höchstzahl, und eine unlesbare Datei wird nie überschrieben."""

    def __init__(self, datei: Path) -> None:
        self.hinweis: Optional[str] = None  # ein Satz, erst beim Zeigen übersetzt
        self._datei = datei
        self._sperre = threading.Lock()
        self._marken: frozenset[str] = frozenset()  # wird immer ersetzt, andere Threads lesen ohne Sperre
        self._gelesen = False  # solange die Datei da ist, sich aber nicht lesen lässt
        self._neu = False  # etwas ist noch nicht gespeichert
        with self._sperre:
            self._lies()

    def hat(self, m: str) -> bool:
        return m in self._marken

    def setze(self, m: str, an: bool) -> bool:
        """False, wenn es sich nicht speichern ließ; dann bleibt alles, wie es war."""
        with self._sperre:
            if not self._lies():
                return False
            vorher = self._marken
            self._marken = vorher | {m} if an else vorher - {m}
            if self._marken == vorher or self._schreibe():
                return True
            self._marken = vorher
            return False

    def umbenannt(self, von: str, nach: str) -> None:
        with self._sperre:
            self._lies()  # vielleicht geht es jetzt; ohne die Marken bliebe der Stern am alten Namen hängen
            neu = self._marken - {von, nach} | ({nach} if von in self._marken else set())
            if neu != self._marken:
                self._marken, self._neu = neu, True
                self._sichere()

    def vergiss(self, m: str) -> None:
        """Speichert nicht gleich, denn oft folgen viele; das macht `speichere`."""
        with self._sperre:
            self._lies()
            if m in self._marken:
                self._marken, self._neu = self._marken - {m}, True

    def speichere(self) -> None:
        """Holt nach, was beim Lesen oder Schreiben bisher nicht ging."""
        with self._sperre:
            self._sichere()

    def _sichere(self) -> None:
        if self._lies() and self._neu:
            self._schreibe()

    def _lies(self) -> bool:
        """Liest die Datei einmal. False: Sie ist da, geht aber gerade nicht auf; dann darf sie niemand ersetzen."""
        if self._gelesen:
            return True
        try:
            roh = json.loads(self._datei.read_text("utf-8"))
        except FileNotFoundError:
            self._gelesen = True
            return True
        except OSError as fehler:
            _log.warning("Sterne gerade nicht lesbar: %s", fehler)
            return False
        except (ValueError, RecursionError):
            roh = None
        liste = roh if isinstance(roh, list) else []
        gut = [m for m in liste if isinstance(m, str) and _MARKE.fullmatch(m)]
        self._marken = frozenset(gut)
        if not isinstance(roh, list) or len(gut) < len(liste):
            if not self._lege_beiseite():
                return False
            self.hinweis = NICHT_LESBAR
            self._neu = bool(gut)
        self._gelesen = True
        if self._neu:
            self._schreibe()
        return True

    def _lege_beiseite(self) -> bool:
        """Unter einem freien Namen: Auch eine früher beiseitegelegte Datei bleibt."""
        n, ziel = 1, self._datei.with_suffix(".defekt.json")
        while ziel.exists():
            n += 1
            ziel = self._datei.with_suffix(f".defekt{n}.json")
        try:
            os.rename(self._datei, ziel)
        except OSError as fehler:
            _log.warning("Unlesbare Sterne lassen sich nicht beiseitelegen: %s", fehler)
            return False
        _log.warning("Unlesbare Sterne liegen jetzt in %s", ziel.name)
        return True

    def _schreibe(self) -> bool:
        teil = self._datei.with_suffix(".teil")
        try:
            self._datei.parent.mkdir(parents=True, exist_ok=True)
            with open(teil, "w", encoding="utf-8") as f:
                json.dump(sorted(self._marken), f)
                f.flush()
                os.fsync(f.fileno())  # sonst kann nach einem Stromausfall eine leere Datei dastehen
            os.replace(teil, self._datei)
        except OSError as fehler:
            _log.warning("Sterne nicht gespeichert: %s", fehler)
            return False
        self._neu = False
        return True
