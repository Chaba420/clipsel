"""Welches Programm ist gerade vorn, und füllt es den Bildschirm? Unter X11 sagt es die Fensterklasse; der Fenstertitel bleibt ungelesen."""
from __future__ import annotations

import os
import re
from typing import Callable, Optional

from Xlib import error

from .bildschirm import Bildschirm
from .flaeche import Flaeche

# Dateimanager und Oberflächen: dann war kein Programm gemeint, das im Namen stehen soll
_NIE = {"nautilus", "nemo", "caja", "thunar", "dolphin", "pcmanfm", "gnome-shell", "plasmashell", "xfdesktop", "clipsel"}
_UMGEKEHRT = re.compile(r"[a-z][\w-]*(\.[\w-]+){2,}")  # „org.gnome.Nautilus“


def merke_vorn(art: str = "fenster", bereich: Optional[list[int]] = None) -> Callable[[], str]:
    """Eine Verbindung zu X aufzubauen dauert einige Millisekunden, deshalb fragt erst der Rückgabewert.

    Zeigt der aufgenommene Bildschirm ein Programm im Vollbild, zählt es, auch wenn der Fokus gerade nebenan in einem Chat liegt."""
    return lambda: programm(art, bereich)


def vollbild_vorn(schirm: Bildschirm, art: str, bereich: Optional[list[int]], fenster: Optional[Flaeche] = None) -> bool:
    """Ist auf dem Bildschirm dieser Quelle zuoberst ein Programm im Vollbild zu sehen? Fragt über die Verbindung des Aufrufers.

    Der Fokus darf auf einem anderen Bildschirm liegen, nur bei „Aktives Fenster“ nicht. Mit `fenster` wird dort schon eines
    aufgenommen: hier die Stelle, an der es liegt."""
    if fenster is not None:
        return schirm.vollbild("bereich", [fenster.x, fenster.y, fenster.breite, fenster.hoehe], nur_aktives=True)
    return schirm.vollbild(art, bereich)


def programm(art: str = "fenster", bereich: Optional[list[int]] = None) -> str:
    schirm = Bildschirm()
    try:
        return programm_auf(schirm, art, bereich)
    finally:
        schirm.schliesse()


def programm_auf(schirm: Bildschirm, art: str = "fenster", bereich: Optional[list[int]] = None) -> str:
    try:
        klasse = schirm.klasse_vorn(os.getpid(), art, bereich)
    except error.XError:
        return ""  # das Fenster wurde gerade geschlossen
    if _UMGEKEHRT.fullmatch(klasse):
        klasse = klasse.rpartition(".")[2]
    return "" if klasse.lower() in _NIE else klasse
