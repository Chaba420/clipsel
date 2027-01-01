"""Legt Dateien in die Zwischenablage, sodass Dateimanager, Chats und Textfelder sie einfügen können."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional, Sequence
from urllib.parse import quote_from_bytes

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402


def inhalte(pfade: Sequence[Path]) -> dict[str, bytes]:
    """Je Zielformat die Bytes, die ein einfügendes Programm bekommt."""
    voll = [os.fsencode(os.path.abspath(p)) for p in pfade]
    adressen = ["file://" + quote_from_bytes(p) for p in voll]  # wie `Path.as_uri`, nur schneller: Es können Tausende sein
    text = b"\n".join(voll)
    return {
        "x-special/gnome-copied-files": ("copy\n" + "\n".join(adressen)).encode("ascii"),
        "text/uri-list": "".join(f"{a}\r\n" for a in adressen).encode("ascii"),
        "UTF8_STRING": text,
        "text/plain;charset=utf-8": text,
        "text/plain": text,
    }


class Zwischenablage:
    _stand = 0

    def __init__(self, auswahl: str = "CLIPBOARD") -> None:
        """`auswahl` ist nur für Proben anders, damit die echte Zwischenablage unberührt bleibt."""
        self._auswahl = Gdk.Atom.intern(auswahl, False)
        self._besitzer: Any = None
        self._ziele: list[str] = []
        self._daten: dict[str, bytes] = {}
        self._pfade: tuple[Path, ...] = ()  # leer, sobald ein anderes Programm etwas hineingelegt hat
        Gtk.Clipboard.get(self._auswahl).connect("owner-change", self._gewechselt)

    def stand(self) -> int:
        """Ist diese Zahl eine andere als vorhin, liegt inzwischen etwas anderes in der Zwischenablage. Läuft in jedem Thread."""
        return self._stand

    def _gewechselt(self, _ablage: Any, _ereignis: Any) -> None:
        # Die Meldung kommt später als der Wechsel. Gehört sie jetzt uns, hat `lege` schon gezählt, auch wenn vorher jemand anderes dran war
        if self._besitzer is None or Gdk.selection_owner_get(self._auswahl) != self._besitzer.get_window():
            self._stand += 1
            self._pfade = ()

    def enthaelt(self, pfad: Path) -> bool:
        """Liegt gerade diese Datei darin? Läuft in jedem Thread. Mit dem Programm endet hier auch, was es hineingelegt hat."""
        return pfad in self._pfade

    @staticmethod
    def lies_bild(pfad: Path) -> Optional[bytes]:
        """Was neben der Datei als Bild hineinkommt; darf in jedem Thread laufen."""
        try:
            return pfad.read_bytes()
        except OSError:
            return None

    def lege(self, pfade: Sequence[Path], bild: Optional[bytes] = None) -> bool:
        """`bild` aus `lies_bild`: für Bildbearbeitung und Chats, die mit einer Datei nichts anfangen."""
        if not pfade or not all(os.path.isfile(p) for p in pfade):
            return False
        return self._uebernimm({**inhalte(pfade), **({"image/png": bild} if bild else {})}, tuple(pfade))

    def lege_text(self, text: str) -> bool:
        daten = text.encode()
        return self._uebernimm({ziel: daten for ziel in ("UTF8_STRING", "text/plain;charset=utf-8", "text/plain")}, ())

    def _uebernimm(self, daten: dict[str, bytes], pfade: tuple[Path, ...]) -> bool:
        self._daten = daten
        self._ziele = list(self._daten)
        if self._besitzer is None:
            self._besitzer = Gtk.Invisible()
            self._besitzer.connect("selection-get", self._liefere)
        Gtk.selection_clear_targets(self._besitzer, self._auswahl)
        for nummer, ziel in enumerate(self._ziele):
            Gtk.selection_add_target(self._besitzer, self._auswahl, Gdk.Atom.intern(ziel, False), nummer)
        self._stand += 1
        self._pfade = pfade
        return bool(Gtk.selection_owner_set(self._besitzer, self._auswahl, Gdk.CURRENT_TIME))

    def _liefere(self, _widget: Any, auswahl: Any, nummer: int, _zeit: int) -> None:
        if 0 <= nummer < len(self._ziele):
            auswahl.set(auswahl.get_target(), 8, self._daten[self._ziele[nummer]])
