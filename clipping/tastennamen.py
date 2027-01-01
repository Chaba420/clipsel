"""Schreibweise der Tasten, zum Beispiel „Strg+Alt+F9“, ohne X11."""
from __future__ import annotations

import sys
from typing import Optional

from .sprache import Satz, t

REIHE = ("Strg", "Alt", "Umschalt", "Super")
# Anzeige -> X-Keysym
SONDER = {"Druck": "Print", "Pause": "Pause", "Rollen": "Scroll_Lock", "Einfg": "Insert", "Entf": "Delete", "Pos1": "Home",
          "Ende": "End", "Bild auf": "Prior", "Bild ab": "Next"}
# Wo der gespeicherte Name nicht der ist, den der Nutzer lesen soll. Gespeichert wird immer die deutsche Schreibweise.
_ANZEIGE = {n: n for n in (Satz("Strg"), Satz("Umschalt"), Satz("Druck"), Satz("Rollen"), Satz("Einfg"), Satz("Entf"), Satz("Pos1"),
                           Satz("Ende"), Satz("Bild auf"), Satz("Bild ab"))}
if sys.platform == "win32":
    _ANZEIGE["Super"] = Satz("Windows-Taste")
ALLEIN = {f"F{i}" for i in range(1, 25)} | {"Druck", "Pause", "Rollen"}


# Die braucht fast jedes Programm selbst, angemeldet fehlten sie überall
_GEBRAUCHT = {(("Strg",), k) for k in "acvxzyswftnpq"} | {(("Alt",), "F4")}


def gebraucht(text: str) -> bool:
    """Darf diese Taste nicht neu gewählt werden? `zerlege` lässt sie durch: Eine gespeicherte gilt weiter."""
    return zerlege(text) in _GEBRAUCHT


def anzeige(text: str, trenner: str = "+") -> str:
    """Eine gespeicherte Taste, wie sie in der gewählten Sprache heißt."""
    return trenner.join(t(_ANZEIGE.get(teil, teil)) for teil in text.split("+"))


def zerlege(text: str) -> Optional[tuple[tuple[str, ...], str]]:
    """(Zusatztasten, Keysym) oder None. Buchstaben und Ziffern brauchen Strg, Alt oder Super."""
    *zusatz, taste = text.split("+")
    if len(set(zusatz)) != len(zusatz) or any(z not in REIHE for z in zusatz):
        return None
    if taste in SONDER:
        keysym = SONDER[taste]
    elif taste.startswith("F") and taste in ALLEIN:
        keysym = taste
    elif len(taste) == 1 and taste.isascii() and taste.isalnum():
        keysym = taste.lower()
    else:
        return None
    if taste not in ALLEIN and not {"Strg", "Alt", "Super"} & set(zusatz):
        return None
    return tuple(z for z in REIHE if z in zusatz), keysym
