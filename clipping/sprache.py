"""Deutsch oder Englisch: Schlüssel ist immer der deutsche Satz, die Übersetzungen stehen in `englisch.py`.

`t` übersetzt in dem Augenblick, in dem etwas gezeigt wird. Was vorher entsteht oder länger stehen bleibt (Konstanten, Texte in
einer Liste), ist ein `Satz` und geht erst beim Zeigen durch `t`. Protokolle bleiben deutsch.
"""
from __future__ import annotations

import os
import sys
from typing import Any

from .englisch import TEXTE

SPRACHEN = ("de", "en")
_aktuell = "de"  # bis `stelle` gerufen wird, also auch in Tests und im Selbsttest


class Satz(str):
    """Ein Satz, den erst `t` übersetzt. Als gewöhnlicher Text gelesen ist er deutsch, etwa im Protokoll."""

    vorlage: str
    werte: dict[str, Any]

    def __new__(cls, vorlage: str, **werte: Any) -> "Satz":
        neu = super().__new__(cls, vorlage.format(**werte) if werte else vorlage)
        neu.vorlage, neu.werte = vorlage, werte
        return neu


def t(satz: str, **werte: Any) -> str:
    """Der Satz in der gewählten Sprache; ohne Übersetzung bleibt er deutsch."""
    if isinstance(satz, Satz):
        satz, werte = satz.vorlage, {**satz.werte, **werte}
    text = TEXTE.get(satz, satz) if _aktuell == "en" else satz
    return text.format(**{n: t(w) if isinstance(w, Satz) else w for n, w in werte.items()}) if werte else text


def zahl(wert: float, stellen: int = 1) -> str:
    text = f"{wert:.{stellen}f}"
    return text if _aktuell == "en" else text.replace(".", ",")


def aktuell() -> str:
    return _aktuell


def stelle(wahl: str) -> bool:
    """`wahl` ist der Wert der Einstellung „sprache“. True, wenn danach eine andere Sprache gilt als vorher."""
    global _aktuell
    vorher, _aktuell = _aktuell, wahl if wahl in SPRACHEN else system()
    return _aktuell != vorher


def system() -> str:
    """Deutsch, wenn die Oberfläche des Systems deutsch ist, sonst Englisch. CLIPSEL_SPRACHE ersetzt die Antwort in Proben."""
    eigen = os.environ.get("CLIPSEL_SPRACHE")
    if eigen in SPRACHEN:
        return eigen
    return "de" if (_windows_deutsch() if sys.platform == "win32" else _umgebung_deutsch()) else "en"


def _windows_deutsch() -> bool:
    from ctypes import wintypes as w

    from .windows.win32 import dll, funktion

    # die Sprache der Oberfläche, nicht das Format für Datum und Zahlen; die unteren zehn Bits sind die Sprache ohne das Land
    return funktion(dll("kernel32"), "GetUserDefaultUILanguage", w.WORD)() & 0x3FF == 0x07


def _umgebung_deutsch() -> bool:
    """Wie gettext: LANGUAGE geht vor, aber nicht, wenn gar keine Sprache eingestellt ist."""
    ort = next((os.environ[n] for n in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(n)), "C")
    if ort.split(".")[0] in ("C", "POSIX"):
        return False
    erste = next((s for s in os.environ.get("LANGUAGE", "").split(":") if s), ort)
    return erste.lower().split(".")[0].split("@")[0].split("_")[0] == "de"
