"""Kleines Fenster unten rechts nach dem Speichern eines Clips; nimmt nie den Fokus."""
from __future__ import annotations

import math
from typing import Any, Callable, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from .gemeinsam import (BILD_B, BILD_H, CLIP_BREITE, CLIP_TAKT, DAUER, Ablauf, clip_notiz, dauer_text,  # noqa: E402
                        ecke_unten_rechts, klein_knopf, lesezeit)
from .sprache import Satz, t  # noqa: E402

STIL = b"""
.ct-clip { background: #2a2f33; border: 1px solid #454c51; border-radius: 16px; padding: 14px;
  color: #eceae5; font-family: Ubuntu, sans-serif; font-size: 15px; }
.ct-clip label { color: #eceae5; text-shadow: none; }
.ct-clip .titel { font-weight: 700; }
.ct-clip .leise { color: #c3c7c9; font-size: 14px; }
.ct-clip button { min-height: 42px; padding: 0 12px; border-radius: 10px; border: 1px solid #3a3f43;
  background: #24282b; background-image: none; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none; }
.ct-clip button label { font-weight: 600; }
.ct-clip button:hover { background: #2e3337; background-image: none; }
.ct-clip button.haupt { background: #ffc04d; border-color: #ffc04d; }
.ct-clip button.haupt label { color: #1b1608; }
.ct-clip button.haupt:hover { background: #ffd07a; }
.ct-clip button.leer { background: transparent; border-color: transparent; padding: 0 10px; }
.ct-clip button.leer:hover { background: #3a3f43; }
.ct-clip button.bild { padding: 0; border: 0; min-height: 0; background: transparent; }
.ct-clip button:disabled { opacity: 0.55; background: #24282b; }
"""
_stil_geladen = False


def rundes_rechteck(cr: Any, x: float, y: float, b: float, h: float, r: float) -> None:
    cr.new_sub_path()
    cr.arc(x + b - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + b - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def fenster_ohne_fokus() -> Gtk.Window:
    """Über allen anderen, mit durchsichtigem Grund, wenn der Bildschirm das kann."""
    fenster = Gtk.Window(type=Gtk.WindowType.POPUP)
    fenster.set_accept_focus(False)
    fenster.set_focus_on_map(False)
    fenster.set_app_paintable(True)
    sicht = fenster.get_screen().get_rgba_visual()
    if sicht is not None:
        fenster.set_visual(sicht)
    return fenster


def _lade_stil() -> None:
    global _stil_geladen
    if not _stil_geladen:
        anbieter = Gtk.CssProvider()
        anbieter.load_from_data(STIL)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), anbieter,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        _stil_geladen = True


def _knopf(klasse: str = "") -> Gtk.Button:
    """Noch ohne Beschriftung, die setzt `neue_sprache`."""
    knopf = Gtk.Button()
    knopf.add(Gtk.Label(justify=Gtk.Justification.CENTER))
    knopf.set_can_focus(False)
    if klasse:
        knopf.get_style_context().add_class(klasse)
    return knopf


class Clipfenster:
    def __init__(self, aktion: Callable[[str, dict], None]) -> None:
        _lade_stil()
        self._aktion = aktion
        self._clip: Optional[dict] = None
        self._im_ablage = False  # der gezeigte Clip war schon beim Speichern in der Zwischenablage
        self._kopiert = False  # der Knopf wurde gedrückt
        self._stand_klein: Optional[dict] = None  # wie weit das Verkleinern ist, vielleicht das eines anderen Clips
        self._pixel: Optional[GdkPixbuf.Pixbuf] = None
        self._ablauf = Ablauf()
        self._uhr = 0
        self._arbeit = (0, 0, 0, 0)  # Arbeitsbereich des Bildschirms, auf dem es steht

        self.fenster = fenster_ohne_fokus()

        self.inhalt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.inhalt.get_style_context().add_class("ct-clip")
        self.inhalt.set_size_request(CLIP_BREITE, -1)
        self.fenster.add(self.inhalt)

        kopf = Gtk.Box(spacing=8)
        texte = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self._titel = Gtk.Label(xalign=0, wrap=True, max_width_chars=24)
        self._titel.get_style_context().add_class("titel")
        self._notiz = Gtk.Label(xalign=0, wrap=True, max_width_chars=28)
        self._notiz.get_style_context().add_class("leise")
        texte.pack_start(self._titel, False, False, 0)
        texte.pack_start(self._notiz, False, False, 0)
        zu = _knopf("leer")
        zu.set_valign(Gtk.Align.START)
        zu.connect("clicked", lambda _: self.schliesse())
        kopf.pack_start(texte, True, True, 0)
        kopf.pack_end(zu, False, False, 0)
        self.inhalt.pack_start(kopf, False, False, 0)

        self._koerper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=8)
        vorschau = Gtk.Button()
        vorschau.set_can_focus(False)
        vorschau.get_style_context().add_class("bild")
        self._flaeche = Gtk.DrawingArea()
        self._flaeche.set_size_request(BILD_B, BILD_H)
        self._flaeche.connect("draw", self._male_bild)
        vorschau.add(self._flaeche)
        vorschau.connect("clicked", lambda _: self._tu("ansehen"))
        self._koerper.pack_start(vorschau, False, False, 0)

        raster = Gtk.Grid(row_spacing=8, column_spacing=8, column_homogeneous=True)
        ansehen = _knopf("haupt")
        ansehen.connect("clicked", lambda _: self._tu("ansehen"))
        self._kopieren = _knopf()
        self._kopieren.connect("clicked", lambda _: self._tu("kopieren"))
        raster.attach(ansehen, 0, 0, 1, 1)
        raster.attach(self._kopieren, 1, 0, 1, 1)
        self._vorschau = vorschau
        self._knoepfe: list[tuple[Gtk.Button, Satz]] = [(zu, Satz("Schließen")), (ansehen, Satz("Ansehen"))]
        for spalte, (text, was) in enumerate(((Satz("Bearbeiten"), "bearbeiten"), (Satz("Umwandeln"), "umwandeln"))):
            knopf = _knopf()
            self._knoepfe.append((knopf, text))
            knopf.connect("clicked", lambda _, was=was: self._tu(was))
            raster.attach(knopf, spalte, 1, 1, 1)
        self._umwandeln = knopf
        self._kleiner = _knopf()  # steht an derselben Stelle: „Umwandeln“ gibt es auch im Hauptfenster, ein Knopf mehr machte dieses hier voller
        self._kleiner.connect("clicked", lambda _: self._tu("klein_kopieren"))
        self._kleiner.connect_after("draw", self._male_balken)
        self._kleiner.get_child().show()
        self._kleiner.set_no_show_all(True)
        raster.attach(self._kleiner, 1, 1, 1, 1)
        self._koerper.pack_start(raster, False, False, 0)
        self.inhalt.pack_start(self._koerper, False, False, 0)
        self.neue_sprache()
        self.inhalt.show_all()

    def neue_sprache(self) -> None:
        for knopf, text in self._knoepfe:
            knopf.get_child().set_text(t(text))
        self._vorschau.set_tooltip_text(t("Clip ansehen"))
        self._kopieren.get_child().set_text(t("Kopiert") if self._kopiert else t("Kopieren"))
        if self._clip is not None:
            self._titel.set_text(t("Clip gespeichert"))
            self._notiz.set_text(clip_notiz(self._clip, self._im_ablage))
        self._kleiner.get_child().set_text(klein_knopf(self._stand_klein, self._clip)[0])

    def gezeigt(self) -> Optional[str]:
        """Pfad des Clips, der gerade zu sehen ist."""
        return self._clip["pfad"] if self._clip is not None and self.fenster.get_visible() else None

    def notiz(self, text: str) -> None:
        """Ein Satz zum gezeigten Clip an der Stelle der zweiten Zeile."""
        if self.gezeigt() is not None:
            self._notiz.set_text(text)
            self._ablauf.neu()
            self._lege_hin()

    def klein(self, stand: Optional[dict]) -> None:
        """`stand` ist `klein` aus dem Stand für die Seite; der Knopf zeigt, wie weit es ist."""
        self._stand_klein = stand
        self._kleiner.get_child().set_text(klein_knopf(stand, self._clip)[0])
        self._kleiner.queue_draw()

    def zeige(self, clip: dict, kopiert: bool) -> None:
        self._clip, self._im_ablage, self._kopiert = clip, kopiert, False
        self._pixel = None
        if clip.get("bild"):
            try:
                self._pixel = GdkPixbuf.Pixbuf.new_from_file(GLib.filename_from_uri(clip["bild"])[0])
            except GLib.Error:
                pass  # ohne Vorschaubild bleibt die Fläche dunkel
        self.neue_sprache()
        self._notiz.show()
        self._koerper.show()
        self._umwandeln.set_visible(not clip.get("klein"))
        self._kleiner.set_visible(bool(clip.get("klein")))
        self._flaeche.queue_draw()
        self._oeffne(DAUER)

    def hinweis(self, text: str) -> None:
        self._clip = None
        self._pixel = None
        self._titel.set_text(text)
        self._notiz.hide()
        self._koerper.hide()
        self._oeffne(lesezeit(text))

    def schliesse(self) -> None:
        if self._uhr:
            GLib.source_remove(self._uhr)
            self._uhr = 0
        self.fenster.hide()

    def _tu(self, was: str) -> None:
        clip = self._clip
        if clip is None:
            return
        if was == "klein_kopieren":
            if klein_knopf(self._stand_klein, clip)[1] is not None:
                return  # läuft schon, der Knopf zeigt es
            self._ablauf.neu()
        elif was != "kopieren":
            self.schliesse()
        else:
            self._kopiert = True
            self.neue_sprache()
            self._lege_hin()
            self._ablauf.neu()
        self._aktion(was, clip)

    def _oeffne(self, dauer: float) -> None:
        anzeige = self.fenster.get_display()
        zeiger = anzeige.get_default_seat().get_pointer()
        _, x, y = zeiger.get_position()
        flaeche = anzeige.get_monitor_at_point(x, y).get_workarea()
        self._arbeit = flaeche.x, flaeche.y, flaeche.width, flaeche.height
        self._lege_hin()
        self.fenster.show()
        self.fenster.get_window().raise_()
        self._ablauf = Ablauf(dauer)
        if not self._uhr:
            self._uhr = GLib.timeout_add(int(CLIP_TAKT * 1000), self._takt)

    def _lege_hin(self) -> None:
        hoehe = self.inhalt.get_preferred_height_for_width(CLIP_BREITE)[1]
        self.fenster.resize(CLIP_BREITE, hoehe)
        self.fenster.move(*ecke_unten_rechts(self._arbeit, CLIP_BREITE, hoehe))

    def _maus_darueber(self) -> bool:
        fenster = self.fenster.get_window()
        zeiger = self.fenster.get_display().get_default_seat().get_pointer()
        _, x, y, _ = fenster.get_device_position(zeiger)
        return 0 <= x < fenster.get_width() and 0 <= y < fenster.get_height()

    def _takt(self) -> bool:
        if not self._ablauf.takt(CLIP_TAKT, self._maus_darueber()):
            return True
        self._uhr = 0
        self.fenster.hide()
        return False

    def _male_balken(self, widget: Gtk.Button, cr: Any) -> None:
        anteil = klein_knopf(self._stand_klein, self._clip)[1]
        if anteil is None:
            return
        breite, unten = widget.get_allocated_width() - 24, widget.get_allocated_height()
        for laenge, farbe in ((breite, (0.271, 0.298, 0.318)), (max(3, breite * anteil) if anteil else 0, (1, 0.753, 0.302))):
            if laenge:
                rundes_rechteck(cr, 12, unten - 8, laenge, 3, 1.5)
                cr.set_source_rgb(*farbe)
                cr.fill()

    def _male_bild(self, widget: Gtk.DrawingArea, cr: Any) -> None:
        breite, hoehe = widget.get_allocated_width(), widget.get_allocated_height()
        cr.save()
        rundes_rechteck(cr, 0, 0, breite, hoehe, 10)
        cr.clip()
        cr.set_source_rgb(0.067, 0.075, 0.078)
        cr.paint()
        if self._pixel is not None:  # wie „object-fit: cover“: füllen und mittig beschneiden
            b, h = self._pixel.get_width(), self._pixel.get_height()
            faktor = max(breite / b, hoehe / h)
            cr.translate((breite - b * faktor) / 2, (hoehe - h * faktor) / 2)
            cr.scale(faktor, faktor)
            Gdk.cairo_set_source_pixbuf(cr, self._pixel, 0, 0)
            cr.paint()
        cr.restore()
        if self._clip is None:
            return
        layout = PangoCairo.create_layout(cr)
        schrift = Pango.FontDescription("Ubuntu Semi-Bold")
        schrift.set_absolute_size(13 * Pango.SCALE)
        layout.set_font_description(schrift)
        layout.set_text(dauer_text(self._clip.get("dauer") or 0), -1)
        b, h = layout.get_pixel_size()
        x, y = breite - b - 16 - 8, hoehe - h - 4 - 8
        rundes_rechteck(cr, x, y, b + 16, h + 4, 6)
        cr.set_source_rgb(0.067, 0.075, 0.078)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(x + 8, y + 2)
        PangoCairo.show_layout(cr, layout)
