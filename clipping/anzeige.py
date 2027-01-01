"""Kleine Marke im Vordergrund, die den Zustand von Puffer und Aufnahme zeigt; nimmt nie den Fokus."""
from __future__ import annotations

import math
import time
from typing import Any, Callable

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from .clipfenster import fenster_ohne_fokus, rundes_rechteck  # noqa: E402
from .gemeinsam import MARKE_ABSTAND, MARKE_ANFANG, MARKE_HOEHE, MARKE_PUNKT, beschriftung, platz, verdeckt  # noqa: E402

FARBEN = {"gruen": (0.486, 0.812, 0.584), "rot": (1.0, 0.420, 0.341), "grau": (0.60, 0.62, 0.64),
          "gelb": (1.0, 0.753, 0.302)}


class Anzeige:
    def __init__(self, bei_klick: Callable[[], None]) -> None:
        self._bei_klick = bei_klick
        self.fenster_lage = lambda: (None, False)  # `Hauptfenster.lage`: ihm weicht die Marke
        self._zustand = MARKE_ANFANG
        self._an = False
        self._nur_punkt = False
        self._uhr = 0

        self.fenster = fenster_ohne_fokus()
        self.flaeche = Gtk.DrawingArea()
        self.flaeche.connect("draw", self._male)
        self.flaeche.show()
        self.fenster.add(self.flaeche)
        self.fenster.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.fenster.connect("button-press-event", self._klick)
        self.fenster.connect("realize", lambda f: f.get_window().set_cursor(
            Gdk.Cursor.new_from_name(f.get_display(), "pointer")))
        self.fenster.get_screen().connect("monitors-changed", lambda _: self._aktualisiere())

    def setze(self, zustand: dict) -> None:
        self._zustand = dict(zustand)
        self._aktualisiere()

    def zeige(self, an: bool) -> None:
        self._an = an
        self._aktualisiere()

    def neue_sprache(self) -> None:
        self._aktualisiere()

    def weiche(self) -> None:
        """Das Hauptfenster liegt anders oder hat den Fokus gewechselt."""
        self._aktualisiere()

    def _klick(self, _fenster: Any, ereignis: Any) -> bool:
        if ereignis.button == 1 and ereignis.type == Gdk.EventType.BUTTON_PRESS:
            self._bei_klick()
        return True

    def _layout(self, cr: Any = None) -> Pango.Layout:
        layout = PangoCairo.create_layout(cr) if cr is not None else self.flaeche.create_pango_layout()
        schrift = Pango.FontDescription("Ubuntu Semi-Bold")
        schrift.set_absolute_size(13 * Pango.SCALE)
        layout.set_font_description(schrift)
        layout.set_text(beschriftung(self._zustand, time.time())[1], -1)
        return layout

    def _aktualisiere(self) -> None:
        laeuft = self._an and self._zustand.get("aufnahme_seit") is not None
        if laeuft and not self._uhr:
            self._uhr = GLib.timeout_add(500, self._takt)
        elif not laeuft and self._uhr:
            GLib.source_remove(self._uhr)
            self._uhr = 0
        if not self._an:
            self.fenster.hide()
            return
        anzeige = self.fenster.get_display()
        monitore = [anzeige.get_monitor(i) for i in range(anzeige.get_n_monitors())]
        if not monitore:
            return
        haupt = next((i for i, m in enumerate(monitore) if m.is_primary()), 0)
        ganz = []
        for m in monitore:  # `flaeche` zählt in echten Pixeln, GTK in skalierten
            g, s = m.get_geometry(), m.get_scale_factor()
            ganz.append((g.x * s, g.y * s, g.width * s, g.height * s))
        index, self._nur_punkt = platz(ganz, haupt, self._zustand.get("flaeche"))
        if self._nur_punkt:
            breite = hoehe = MARKE_PUNKT
        else:
            breite, hoehe = self._layout().get_pixel_size()[0] + 38, MARKE_HOEHE
        arbeit = monitore[index].get_workarea()
        x, y = arbeit.x + arbeit.width - breite - MARKE_ABSTAND, arbeit.y + MARKE_ABSTAND
        if verdeckt((x, y, breite, hoehe), *self.fenster_lage()):
            self.fenster.hide()
            return
        self.flaeche.set_size_request(breite, hoehe)
        self.fenster.resize(breite, hoehe)
        self.fenster.move(x, y)
        self.fenster.show()
        self.fenster.get_window().raise_()
        self.flaeche.queue_draw()

    def _takt(self) -> bool:
        self._aktualisiere()
        return True

    def _male(self, widget: Gtk.DrawingArea, cr: Any) -> None:
        breite, hoehe = widget.get_allocated_width(), widget.get_allocated_height()
        farbe = FARBEN[beschriftung(self._zustand, time.time())[0]]
        rundes_rechteck(cr, 0.5, 0.5, breite - 1, hoehe - 1, (hoehe - 1) / 2)
        cr.set_source_rgba(0.09, 0.098, 0.106, 0.92)
        cr.fill_preserve()
        cr.set_source_rgb(0.27, 0.30, 0.32)
        cr.set_line_width(1)
        cr.stroke()
        x = breite / 2 if self._nur_punkt else 15
        cr.set_source_rgb(*farbe)
        cr.arc(x, hoehe / 2, 4.5, 0, 2 * math.pi)
        cr.fill()
        if not self._nur_punkt:
            layout = self._layout(cr)
            cr.set_source_rgb(0.925, 0.918, 0.898)
            cr.move_to(27, (hoehe - layout.get_pixel_size()[1]) / 2)
            PangoCairo.show_layout(cr, layout)
