"""Das Wasserzeichen „made with Clipsel“ unten links: ob es in ein Bild passt, wo es sitzt und der Filter für FFmpeg.

Das Bild dazu erzeugt tools/wasserzeichen.py. Die Vorschau beim Bearbeiten rechnet in bearbeiten.js genauso.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

DATEI = Path(__file__).resolve().parent / "ui" / "wasserzeichen.png"  # bei der Seite, die zeigt es auch
BREITE, HOEHE, SCHRIFT, SAUM = 833, 133, 96, 18  # der Datei, in Bildpunkten: ganz, Schriftgrad und der weiche Rand um die Buchstaben
_ANTEIL = 0.025  # Schriftgrad und Abstand zum Rand, von der kürzeren Bildseite
_KLEINSTE = 11  # Bildpunkte; darunter laufen die Buchstaben ineinander. In kleinen Bildern ist das Zeichen deshalb verhältnismäßig größer
_HOECHSTENS = 0.4  # der Bildbreite; passt es auch in der kleinsten Schrift nicht, entfällt es
_ZEILEN = 10  # so viele Zeilen in dieser Schrift müssen in das Bild passen, sonst entfällt es auch
# Als eigene Eingabe statt mit dem Filter `movie`: Pfade mit Doppelpunkt, Komma oder Klammer müsste man dort mehrfach maskieren. „png_pipe“,
# weil der übliche Leser ein „%d“ im Pfad für eine Bildnummer hält. Eine ganze Zahl als Rate lässt die Zeiten des Videos, wie sie sind
EINGABE = ["-f", "png_pipe", "-framerate", "1", "-i", f"file:{DATEI}"]


def lage(breite: int, hoehe: int) -> Optional[tuple[int, int, int, int]]:
    """(Breite, Höhe, x, y) des Zeichens in einem Bild dieser Größe; None: Es wäre zu klein zum Lesen oder zu groß für das Bild. Immer gerade
    Zahlen, weil sich zwei Bildpunkte einen Farbwert teilen."""
    kurz = min(breite, hoehe)
    schrift = max(_KLEINSTE, kurz * _ANTEIL)
    faktor = schrift / SCHRIFT
    if BREITE * faktor > breite * _HOECHSTENS or schrift * _ZEILEN > hoehe:
        return None
    b, h = (round(x * faktor / 2) * 2 for x in (BREITE, HOEHE))
    abstand = max(0.0, kurz * _ANTEIL - SAUM * faktor)  # bis zu den Buchstaben, der weiche Rand darf näher heran
    return b, h, round(abstand / 2) * 2, round((hoehe - h - abstand) / 2) * 2


def filter_dazu(eingabe: int, breite: int, hoehe: int, rgb: bool = False) -> str:
    """Kommt ohne Komma hinter einen Filter, dessen Bild diese Größe hat; `eingabe` ist die Nummer von `EINGABE`. Leer: Es passt nicht."""
    stelle = lage(breite, hoehe)
    if not stelle:
        return ""
    b, h, x, y = stelle
    return f"[ohne];[{eingabe}:v]scale={b}:{h}:flags=area[zeichen];[ohne][zeichen]overlay={x}:{y}:format={'rgb' if rgb else 'yuv420'}"
