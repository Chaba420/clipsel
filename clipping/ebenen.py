"""Text über dem Bild: Die Seite malt ihn (ui/ebenen.js), hier werden PNG und Zeiten geprüft, und FFmpeg legt es darüber."""
from __future__ import annotations

import base64
import binascii
import math
import struct
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Optional, Sequence

MEISTE = 8  # dieselbe Zahl wie in ui/ebenen.js, ebenso die beiden folgenden
GROESSTES = 1 << 20  # Bytes je PNG
LAENGSTE_SEITE = 4096  # Bildpunkte
_KOPF = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
_SCHLUSS = b"IEND\xaeB`\x82"
_KUERZESTE = 1e-3  # Sekunden im Ergebnis; weniger bleibt nur beim Runden übrig
_SPIEL = 0.0006  # Sekunden, wie in umwandler.py: Matroska rundet Bildzeiten auf Millisekunden
_MATRIX = ("bt709", "smpte170m", "bt470bg")  # so heißen sie in den Angaben zur Quelle und bei `scale` gleich


@dataclass(frozen=True)
class Text:
    bild: bytes  # PNG mit Deckkraft
    x: float  # linke obere Ecke und Breite als Anteil am fertigen Bild, 0 bis 1
    y: float
    breite: float
    von: float  # Sekunden in der Quelle, nach `im_ergebnis` im Ergebnis
    bis: float


def lies(roh: Any) -> Optional[tuple[Text, ...]]:
    """Die Texte aus einer Nachricht der Seite; None, wenn etwas daran nicht stimmt."""
    if not isinstance(roh, list) or len(roh) > MEISTE:
        return None
    texte = [_lies_einen(e) for e in roh]
    return None if None in texte else tuple(t for t in texte if t)


def _lies_einen(roh: Any) -> Optional[Text]:
    if not isinstance(roh, dict):
        return None
    zahlen = [roh.get(name) for name in ("x", "y", "b", "von", "bis")]
    if any(isinstance(z, bool) or not isinstance(z, (int, float)) or not 0 <= z <= 1e9 for z in zahlen):  # auch NaN fällt durch
        return None
    x, y, breite, von, bis = map(float, zahlen)
    bild = _lies_png(roh.get("bild"))
    if bild is None or max(x, y, breite) > 1 or breite <= 0 or von >= bis:
        return None
    return Text(bild, x, y, breite, von, bis)


def _lies_png(roh: Any) -> Optional[bytes]:
    if not isinstance(roh, str) or len(roh) > GROESSTES * 4 // 3 + 4:
        return None
    try:
        bild = base64.b64decode(roh, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(bild) > GROESSTES or not bild.startswith(_KOPF) or not bild.endswith(_SCHLUSS):
        return None
    if not all(0 < seite <= LAENGSTE_SEITE for seite in _mass(bild)):
        return None
    stelle, art = len(_KOPF) - 8, b""
    while art != b"IEND" and stelle <= len(bild) - len(_SCHLUSS) - 4:
        laenge, art = struct.unpack_from(">I4s", bild, stelle)
        stelle += 12 + laenge
    # Dahinter könnte ein zweites Bild stehen, das beliebig groß ist: FFmpeg läse es auch
    return bild if art == b"IEND" and stelle == len(bild) else None


def _mass(bild: bytes) -> tuple[int, int]:
    breite, hoehe = struct.unpack_from(">II", bild, len(_KOPF))
    return breite, hoehe


def im_ergebnis(texte: Sequence[Text], stuecke: Sequence[tuple[float, float, float]]) -> tuple[Text, ...]:
    """Dieselben Texte mit Zeiten im Ergebnis. `stuecke`: je Stück, das bleibt, Anfang und Ende in der Quelle und sein Tempo.

    Über eine entfernte Stelle läuft ein Text weiter, ganz im Entfernten fällt er weg. Reicht er bis zum Schluss, endet er nie: Das letzte
    Bild kann durch Runden etwas später kommen."""
    def dort(zeit: float) -> float:
        return sum(max(0.0, min(zeit, bis) - von) / tempo for von, bis, tempo in stuecke)

    aus = []
    for text in texte:
        von, bis = dort(text.von), dort(text.bis)
        if bis - von >= _KUERZESTE:
            aus.append(replace(text, von=von, bis=math.inf if text.bis >= stuecke[-1][1] - _KUERZESTE else bis))
    return tuple(aus)


def eingabe(datei: Path) -> list[str]:
    """Optionen für FFmpeg, aus denselben Gründen wie in wasserzeichen.py."""
    return ["-f", "png_pipe", "-framerate", "1", "-i", f"file:{datei}"]


def filter_dazu(texte: Sequence[Text], erste: int, breite: int, hoehe: int, rgb: bool = False, matrix: str = "", immer: bool = False) -> str:
    """Kommt ohne Komma hinter einen Filter, dessen Bild diese Größe hat. `erste`: Nummer der Eingabe mit dem ersten Text, die anderen folgen.
    `matrix`: die der Quelle. Bis FFmpeg 7 einigen sich die beiden Bilder nicht von selbst darauf, und die Farben des Textes verschöben sich.
    `immer`: ohne Zeiten, für ein einzelnes Bild."""
    aus = ""
    farben = f":out_color_matrix={matrix}" if matrix in _MATRIX and not rgb else ""
    for n, text in enumerate(texte):
        x, y, b = (round(anteil * seite / 2) * 2 for anteil, seite in ((text.x, breite), (text.y, hoehe), (text.breite, breite)))  # gerade wie in wasserzeichen.py
        zeit = f"gte(t,{text.von - _SPIEL:.6f})" + (f"*lt(t,{text.bis - _SPIEL:.6f})" if text.bis < math.inf else "")
        # Höher als das Bild malt die Seite nie. Ein ganz schmales PNG, auf volle Breite gezogen, bräuchte sonst Gigabyte
        im_rahmen = b * _mass(text.bild)[1] <= 2 * hoehe * _mass(text.bild)[0]
        aus += f"[unter{n}];[{erste + n}:v]scale={max(2, b)}:{-2 if im_rahmen else hoehe}:flags=area{farben}[text{n}];[unter{n}][text{n}]overlay={x}:{y}" \
            f":format={'rgb' if rgb else 'yuv420'}" + ("" if immer else f":enable='{zeit}'")
    return aus
