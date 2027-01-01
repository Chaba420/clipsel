"""Der Programmname im Clip-Namen: säubert ihn und sucht ihn nebenher heraus, damit das Speichern nie darauf wartet."""
from __future__ import annotations

import logging
import re
import threading
import unicodedata
from typing import Callable

from .verwalten import UNSICHTBAR, VERBOTEN, Hindernis, pruefe_name

_log = logging.getLogger(__name__)
LAENGSTER = 40  # Zeichen; Datum, „(2)“ und Endung sollen immer noch dahinter passen
_ZEICHEN = re.compile(r"[™®©℠]|\((?:TM|R|C)\)", re.IGNORECASE)
_ANHANG = re.compile(r"((-Win(32|64|GDK))?-Shipping)?(\.exe)?$", re.IGNORECASE)  # „Spiel-Win64-Shipping“ heißen viele Spiele mit Unreal

Namensfrage = Callable[[], str]  # gibt sofort Antwort; leer: noch nicht oder gar nicht bekannt


def ohne_programm() -> str:
    return ""


def saeubere(roh: str) -> str:
    """Macht aus der Selbstauskunft eines Programms den Anfang eines Dateinamens; leer, wenn nichts Brauchbares bleibt."""
    name = _ZEICHEN.sub("", unicodedata.normalize("NFC", roh))
    name = UNSICHTBAR.sub(" ", VERBOTEN.sub(" ", name))
    name = "".join(z for z in name if unicodedata.category(z) != "Cf")  # etwa Zeichen, die die Schreibrichtung umdrehen
    name = " ".join(_ANHANG.sub("", name.strip(), count=1).split())[:LAENGSTER].strip(" .")
    try:
        pruefe_name(name)
    except Hindernis:
        return ""
    return name if any(z.isalnum() for z in name) else ""


def mit_programm(name: str, stamm: str) -> str:
    """„Clip 2026-…“ wird zu „Roblox 2026-…“, „Aufnahme 2026-…“ zu „Roblox Aufnahme 2026-…“. „Clip“ heißt in beiden Sprachen so."""
    return f"{name} {stamm.removeprefix('Clip ')}" if name else stamm


def frage_nebenher(merke_vorn: Callable[[], Callable[[], str]]) -> Namensfrage:
    """`merke_vorn` hält sofort fest, welches Fenster vorn ist; das Nachsehen, wozu es gehört, läuft in einem eigenen Thread."""
    gefunden: list[str] = []

    def arbeit() -> None:
        try:
            gefunden.append(saeubere(lies()))
        except Exception:  # ein Name ist nie wichtiger als der Clip
            _log.warning("Programmname nicht lesbar", exc_info=True)
    try:
        lies = merke_vorn()
        threading.Thread(target=arbeit, name="programmname", daemon=True).start()
    except Exception:
        _log.warning("Programm im Vordergrund nicht feststellbar", exc_info=True)
    return lambda: gefunden[0] if gefunden else ""
