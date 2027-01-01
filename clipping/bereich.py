"""Aufnahmebereich mit der Maus aufziehen: halbdurchsichtiges Vollbild über alle Bildschirme."""
from __future__ import annotations

from typing import Any, Callable, Optional, Sequence

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from .clipfenster import rundes_rechteck  # noqa: E402
from .gemeinsam import ANLEITUNG, HOECHSTENS, VERSUCHE, gross_genug, mass_text, rechteck  # noqa: E402
from .sprache import t  # noqa: E402

_laufend: Optional["_Auswahl"] = None


def _schild(cr: Any, text: str, x: float, y: float, breite: int, hoehe: int) -> None:
    """Dunkles Schild mit Text; x ist die Mitte, alles bleibt in der Fläche."""
    layout = PangoCairo.create_layout(cr)
    schrift = Pango.FontDescription("Ubuntu Semi-Bold")
    schrift.set_absolute_size(15 * Pango.SCALE)
    layout.set_font_description(schrift)
    layout.set_text(text, -1)
    b, h = layout.get_pixel_size()
    b, h = b + 24, h + 12
    x = min(max(x - b / 2, 0), breite - b)
    y = min(max(y, 0), hoehe - h)
    rundes_rechteck(cr, x, y, b, h, 8)
    cr.set_source_rgb(0.09, 0.098, 0.106)
    cr.fill()
    cr.set_source_rgb(0.925, 0.918, 0.898)
    cr.move_to(x + 12, y + 6)
    PangoCairo.show_layout(cr, layout)


def zeichne(cr: Any, breite: int, hoehe: int, auswahl: Optional[Sequence[int]],
            monitore: Sequence[Sequence[int]]) -> None:
    """Abdunkeln, Auswahl freilassen, Maß und Anleitung zeigen (auch ohne Fenster nutzbar)."""
    import cairo

    cr.save()
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_rgba(0, 0, 0, 0.45)
    cr.paint()
    if auswahl and auswahl[2] > 0 and auswahl[3] > 0:
        cr.set_source_rgba(0, 0, 0, 0.0)
        cr.rectangle(*auswahl)
        cr.fill()
    cr.restore()
    for x, y, b, _ in monitore:
        _schild(cr, t(ANLEITUNG), x + b / 2, y + 48, breite, hoehe)
    if not auswahl:
        return
    x, y, b, h = auswahl
    cr.set_source_rgb(1.0, 0.753, 0.302)
    cr.set_line_width(2)
    cr.rectangle(x - 1, y - 1, b + 2, h + 2)
    cr.stroke()
    unter = y + h + 8
    _schild(cr, mass_text(auswahl), x + b / 2, unter if unter + 36 <= hoehe else y + h - 40, breite, hoehe)


class _Auswahl:
    def __init__(self, fertig: Callable[[Optional[list[int]]], None]) -> None:
        self._fertig = fertig
        self._start: Optional[tuple[float, float]] = None
        self._auswahl: Optional[list[int]] = None
        self._uhren: list[int] = []
        self._vorbei = False

        self.fenster = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.fenster.set_app_paintable(True)
        schirm = self.fenster.get_screen()
        sicht = schirm.get_rgba_visual()
        if sicht is not None and schirm.is_composited():
            self.fenster.set_visual(sicht)
        else:
            self.fenster.set_opacity(0.45)
        anzeige = self.fenster.get_display()
        self._monitore = []
        for i in range(anzeige.get_n_monitors()):
            g = anzeige.get_monitor(i).get_geometry()
            self._monitore.append((g.x, g.y, g.width, g.height))
        self._breite = max(x + b for x, _, b, _ in self._monitore)
        self._hoehe = max(y + h for _, y, _, h in self._monitore)
        self.fenster.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                                | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        for name, funktion in (("draw", self._male), ("button-press-event", self._druck),
                               ("motion-notify-event", self._bewegung), ("button-release-event", self._los),
                               ("key-press-event", self._taste), ("grab-broken-event", self._gestoert)):
            self.fenster.connect(name, funktion)
        self.fenster.move(0, 0)
        self.fenster.resize(self._breite, self._hoehe)
        self.fenster.show()
        self.fenster.get_window().raise_()
        self._versuch = 0
        if self._greife():
            self._uhren.append(GLib.timeout_add(100, self._greife))
        self._uhren.append(GLib.timeout_add_seconds(HOECHSTENS, self._zu_lange))

    def _greife(self) -> bool:
        """Maus und Tastatur holen (sonst kommt Esc nicht an); True heißt: gleich noch einmal."""
        anzeige = self.fenster.get_display()
        stand = anzeige.get_default_seat().grab(
            self.fenster.get_window(), Gdk.SeatCapabilities.ALL, False,
            Gdk.Cursor.new_from_name(anzeige, "crosshair"), None, None, None)
        if stand == Gdk.GrabStatus.SUCCESS:
            return False
        self._versuch += 1
        if self._versuch < VERSUCHE:
            return True
        self._ende(None)
        return False

    def _zu_lange(self) -> bool:
        self._ende(None)
        return False

    def _ende(self, ergebnis: Optional[list[int]]) -> None:
        global _laufend
        if self._vorbei:
            return
        self._vorbei = True
        kontext = GLib.MainContext.default()
        for uhr in self._uhren:
            quelle = kontext.find_source_by_id(uhr)
            if quelle is not None:
                quelle.destroy()
        skala = self.fenster.get_scale_factor()
        self.fenster.get_display().get_default_seat().ungrab()
        self.fenster.destroy()
        _laufend = None
        self._fertig(None if ergebnis is None else [z * skala for z in ergebnis])

    def _male(self, _widget: Any, cr: Any) -> bool:
        zeichne(cr, self._breite, self._hoehe, self._auswahl, self._monitore)
        return True

    def _druck(self, _widget: Any, e: Any) -> bool:
        if e.button == 1:
            self._start = (e.x_root, e.y_root)
            self._auswahl = None
            self.fenster.queue_draw()
        elif e.button == 3:
            self._ende(None)
        return True

    def _bewegung(self, _widget: Any, e: Any) -> bool:
        if self._start is not None:
            self._auswahl = rechteck(*self._start, e.x_root, e.y_root, self._breite, self._hoehe)
            self.fenster.queue_draw()
        return True

    def _los(self, _widget: Any, e: Any) -> bool:
        if e.button != 1 or self._start is None:
            return True
        r = rechteck(*self._start, e.x_root, e.y_root, self._breite, self._hoehe)
        self._start = None
        if gross_genug(r):
            self._ende(r)
        else:  # zu klein: stehen lassen, Maß mit Hinweis zeigen, neu ziehen
            self._auswahl = r
            self.fenster.queue_draw()
        return True

    def _taste(self, _widget: Any, e: Any) -> bool:
        if e.keyval == Gdk.KEY_Escape:
            self._ende(None)
        return True

    def _gestoert(self, *_: Any) -> bool:
        self._ende(None)
        return True


def waehle_bereich(fertig: Callable[[Optional[list[int]]], None]) -> None:
    """Ruft `fertig` genau einmal mit [x, y, breite, hoehe] oder None (abgebrochen)."""
    global _laufend
    if _laufend is not None:
        fertig(None)
        return
    auswahl = _Auswahl(fertig)
    if not auswahl._vorbei:
        _laufend = auswahl
