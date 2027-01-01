"""Erzeugt clipping/ui/wasserzeichen.png: „made with Clipsel“, weiß mit weichem dunklem Rand auf durchsichtigem Grund.

Aufruf: python3 tools/wasserzeichen.py [ZIEL]
Läuft unter Linux mit GTK (Pango und Cairo). Die Schrift ist Noto Sans Medium, SIL Open Font License 1.1 (Debian: fonts-noto-core und
fonts-noto-extra). Die Lizenz gilt für die Schrift, nicht für Bilder von Text, der damit gesetzt ist; ein solches Bild darf unter die GPL.
Das Skript gibt die Maße aus, die in clipping/wasserzeichen.py und clipping/ui/bearbeiten.js stehen müssen.
"""
import sys
from pathlib import Path

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

TEXT = "made with Clipsel"
FAMILIE = "Noto Sans"
SCHRIFT = 96  # Bildpunkte; so groß braucht sie erst ein Bild mit 3840 Zeilen, darunter wird nur verkleinert
SAUM = 18  # Bildpunkte rund um die Buchstaben für den weichen Rand
DECKKRAFT = 0.7
RAND = 0.05  # Deckkraft der innersten Lage des Randes; nach außen werden die Lagen schwächer, übereinander ergibt das einen weichen Verlauf


def zeichne(ziel: Path) -> tuple[int, int]:
    art = Pango.FontDescription(f"{FAMILIE} Medium")
    art.set_absolute_size(SCHRIFT * Pango.SCALE)
    layout = PangoCairo.create_layout(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)))
    layout.set_font_description(art)
    layout.set_text(TEXT, -1)
    gefunden = layout.get_context().load_font(art).describe()
    if gefunden.get_family() != FAMILIE or gefunden.get_weight() != Pango.Weight.MEDIUM:
        sys.exit(f"{FAMILIE} Medium fehlt, gefunden: {gefunden.to_string()}")
    tinte = layout.get_pixel_extents()[0]
    breite, hoehe = tinte.width + 2 * SAUM, tinte.height + 2 * SAUM
    bild = cairo.ImageSurface(cairo.FORMAT_ARGB32, breite, hoehe)
    c = cairo.Context(bild)
    c.translate(SAUM - tinte.x, SAUM - tinte.y)
    PangoCairo.layout_path(c, layout)
    umriss = c.copy_path()
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    for weit in range(1, SAUM):
        c.set_source_rgba(0, 0, 0, RAND * (1 - weit / SAUM))
        c.set_line_width(2 * weit)
        c.stroke_preserve()
    # Unter den Buchstaben liegt nichts Dunkles, sonst wäre das Weiß grau
    c.new_path()
    c.append_path(umriss)
    c.set_operator(cairo.OPERATOR_CLEAR)
    c.fill_preserve()
    c.set_operator(cairo.OPERATOR_ADD)
    c.set_source_rgba(1, 1, 1, DECKKRAFT)
    c.fill()
    bild.write_to_png(str(ziel))
    return breite, hoehe


if __name__ == "__main__":
    ort = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "clipping" / "ui" / "wasserzeichen.png"
    print("BREITE, HOEHE, SCHRIFT, SAUM =", ", ".join(map(str, (*zeichne(ort), SCHRIFT, SAUM))))
