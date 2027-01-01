"""Das Hauptfenster: die Seite aus ui/ in WebKitGTK; Nachrichten gehen als geprüftes JSON hin und her."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Callable, Optional, Sequence
from urllib.parse import unquote_to_bytes, urlsplit

if Path("/proc/driver/nvidia/version").exists():  # muss vor dem Import von WebKit gesetzt sein
    os.environ.setdefault("WEBKIT_DMABUF_RENDERER_FORCE_SHM", "1")

import cairo  # noqa: E402
import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GdkX11, Gio, GLib, GObject, Gtk, WebKit2  # noqa: E402, F401  GdkX11 bringt `get_xid`
from Xlib import display  # noqa: E402
from Xlib.error import DisplayError, XError  # noqa: E402

from . import NAME, pfade  # noqa: E402
from .gemeinsam import FENSTER_B, FENSTER_H, GRUND, SEITE, VIDEO_ANHALTEN, Rechteck, Seitenpost, in_neuer_sprache, ist_seite, mindestmass, mit_sprache  # noqa: E402
from .sprache import Satz, t  # noqa: E402
from .zwischenablage import inhalte  # noqa: E402

_ADRESSLISTE = "text/uri-list"
_NUR_LOKAL = Satz("Nur Dateien von diesem Computer lassen sich hineinziehen.")
# So lange darf das Fenster zu sein, bis der Webprozess mit seinen 140 bis 500 MB endet. Neu laden dauert eine Viertelsekunde.
RUHE = 600
HAENGT = 10  # Sekunden ohne Lebenszeichen der Seite, dann lädt sie neu; WebKit bemerkt es drei Sekunden nach einem Klick oder Tastendruck
# Der offene Schnitt ist sonst erst beim Verlassen der Seite gemerkt. `sessionStorage` kommt nicht sicher beim Netzprozess an,
# wenn der Webprozess gleich danach endet, deshalb trägt Python den Stand selbst hinüber.
_MERKEN = "document.dispatchEvent(new Event('merken')); sessionStorage.getItem('schnitte') || '[]'"


def lokale_pfade(adressen: Sequence[str]) -> list[str]:
    """Die Pfade der `file://`-Adressen dieses Rechners; alles andere (Netz, fremder Rechnername) fällt weg."""
    pfade_ = []
    for adresse in adressen:
        try:
            teile = urlsplit(adresse)
        except ValueError:
            continue
        if teile.scheme != "file" or teile.netloc not in ("", "localhost"):
            continue
        pfad = os.fsdecode(unquote_to_bytes(teile.path))
        if os.path.isabs(pfad) and "\0" not in pfad:
            pfade_.append(pfad)
    return pfade_


def rund(zustand: Gdk.WindowState, durchsichtig: bool) -> bool:
    """Runde Ecken nur, wenn das Fenster frei steht und dahinter etwas durchscheinen kann."""
    return durchsichtig and not zustand & _ANGELEHNT


def _bringt_dateien(kontext: Gdk.DragContext) -> bool:
    return any(ziel.name() == _ADRESSLISTE for ziel in kontext.list_targets())


_x: Optional[display.Display] = None


def _tastatur_bei(fenster: set[int]) -> bool:
    """Solange das Fenstermenü offen ist, hält der Fensterverwalter die Tastatur: GTK nennt dann kein Fenster aktiv, der
    Eingabefokus von X bleibt aber, wo er war."""
    global _x
    try:
        _x = _x or display.Display()
        fokus = _x.get_input_focus().focus  # GTK setzt ihn auf ein Kind des Fensters
        return fokus.id in fenster or fokus.query_tree().parent.id in fenster
    except (AttributeError, XError, DisplayError):  # kein Fenster hat ihn, oder es ist eben verschwunden
        return False


class Hauptfenster(Seitenpost):
    def __init__(self, bei_nachricht: Callable[[str, dict], None]) -> None:
        self._bei_nachricht = bei_nachricht
        self._bereit = False
        self._wartend: list[dict] = []
        self._schwebt = False  # Dateien werden gerade darüber gezogen
        self._abgelegt = False  # losgelassen, die Adressen sind angefordert
        self._druck: Optional[Gdk.Event] = None  # der letzte Druck auf die linke Maustaste; ohne ihn beginnt GTK keinen Zug
        self._gezogen: Sequence[Path] = ()  # diese Clips hängen gerade an der Maus
        self._ruht = True  # ohne Seite und Webprozess, so lange, bis jemand das Fenster sehen will
        self._uhr = 0  # läuft, solange das Fenster zu ist
        self._haenger_uhr = 0  # läuft, solange der Webprozess nicht antwortet
        self.bei_lage: Callable[[], None] = lambda: None  # Lage, Sichtbarkeit oder Fokus haben sich geändert
        self._lage_uhr = 0

        ordner = pfade.webdaten()
        daten = WebKit2.WebsiteDataManager(base_data_directory=str(ordner), base_cache_directory=str(ordner / "cache"))
        verwalter = self._verwalter = WebKit2.UserContentManager()
        verwalter.connect("script-message-received::app", self._empfange)
        verwalter.register_script_message_handler("app")
        self.sicht = WebKit2.WebView(
            web_context=WebKit2.WebContext.new_with_website_data_manager(daten), user_content_manager=verwalter,
            website_policies=WebKit2.WebsitePolicies(autoplay=WebKit2.AutoplayPolicy.ALLOW))
        grund = Gdk.RGBA()
        grund.parse(GRUND)
        self.sicht.set_background_color(grund)  # sonst blitzt es beim Laden weiß auf
        self.sicht.connect("decide-policy", self._entscheide)
        self.sicht.connect("create", lambda *_: None)
        self.sicht.connect("context-menu", lambda *_: True)
        self.sicht.connect("load-changed", self._laedt)
        self.sicht.connect("web-process-terminated", self._beendet)
        self.sicht.connect("notify::is-web-process-responsive", self._antwortet)
        # vor WebKit abfangen: die Seite bekäme nur Inhalte, keine Pfade
        self.sicht.connect("drag-motion", self._zieht)
        self.sicht.connect("drag-leave", self._verlaesst)
        self.sicht.connect("drag-drop", self._legt_ab)
        self.sicht.connect("drag-data-received", self._empfange_adressen)
        self.sicht.connect("button-press-event", self._merke_druck)

        self.fenster = Gtk.Window()
        self.fenster.set_title(NAME)
        self.fenster.set_icon_from_file(str(SEITE.parent / "clipsel.png"))
        self.fenster.set_default_size(FENSTER_B, FENSTER_H)
        self.fenster.connect("delete-event", self._schliessen)
        self.fenster.add(self.sicht)
        for signal in ("configure-event", "window-state-event", "map-event", "unmap-event"):
            self.fenster.connect(signal, self._lage_neu)
        # Fokus aller Fenster: Auch ein Dialog ist Clipsel, und verliert er ihn, erfährt das Hauptfenster davon nichts
        haken = [(s, GObject.add_emission_hook(Gtk.Window, s, self._fokus_neu)) for s in ("focus-in-event", "focus-out-event")]
        self.fenster.connect("destroy", lambda *_: [GObject.remove_emission_hook(Gtk.Window, s, nummer) for s, nummer in haken])
        self._begrenze()
        schirm = self.fenster.get_screen()
        haken_schirm = schirm.connect("monitors-changed", self._begrenze)  # auch, wenn sich nur der Arbeitsbereich ändert
        self.fenster.connect("destroy", lambda *_: schirm.disconnect(haken_schirm))
        # nicht die Sicht: An der hängt WebKit mit seinen eigenen Zügen
        self.fenster.connect("drag-data-get", self._liefere)
        self.fenster.connect("drag-end", self._zug_endet)

    def sende(self, nachricht: dict) -> None:
        if not self._ruht:  # sonst fällt sie weg: Den Stand bringt „bereit“, und alte Meldungen will niemand gesammelt sehen
            super().sende(nachricht)

    def neue_sprache(self) -> None:
        if self._ruht:
            return  # beim Laden gilt sie von selbst
        self._bereit = False  # was jetzt noch kommt, gehört schon der neu geladenen Seite
        self._fuehre(in_neuer_sprache(SEITE.as_uri()))

    def zeige(self) -> None:
        if self._uhr:
            GLib.source_remove(self._uhr)
            self._uhr = 0
        wieder = not (self._ruht or self.fenster.get_visible())
        if self._ruht:
            self._ruht = False
            self._lade()
        self._begrenze()  # beim Anmelden steht die Leiste des Systems manchmal erst später
        self.fenster.show_all()
        self.fenster.present()
        if wieder:  # eine neu geladene Seite fragt selbst mit „bereit“ nach der Liste
            self._bei_nachricht("gezeigt", {})

    def _begrenze(self, *_: object) -> None:
        """Die Mindestgröße, der kleinste Bildschirm zählt."""
        anzeige = Gdk.Display.get_default()
        flaechen = [anzeige.get_monitor(i).get_workarea() for i in range(anzeige.get_n_monitors())] if anzeige else []
        self.sicht.set_size_request(*mindestmass([(a.width, a.height) for a in flaechen]))

    def ziehe(self, pfade_: Sequence[Path]) -> None:
        """Die Seite hat einen Zug begonnen; GTK führt ihn weiter und meldet das Ende mit „drag-end“."""
        if self._gezogen:
            return
        kontext = None
        if self._druck is not None and self._haelt():  # sonst schon losgelassen: Für die Seite war es dann ein Klick
            self._gezogen = tuple(pfade_)
            ziele = Gtk.TargetList.new([Gtk.TargetEntry.new(_ADRESSLISTE, 0, 0)])
            kontext = self.fenster.drag_begin_with_coordinates(ziele, Gdk.DragAction.COPY, 1, self._druck, -1, -1)
        if kontext is None:
            self._zug_endet()
        else:
            Gtk.drag_set_icon_name(kontext, "video-x-generic", 0, 0)
            self._lass_los()

    def _merke_druck(self, _: WebKit2.WebView, ereignis: Gdk.Event) -> bool:
        if ereignis.get_button()[1] == 1:
            self._druck = ereignis.copy()
        return False

    def _haelt(self) -> bool:
        """Hält der Nutzer die linke Maustaste noch?"""
        maus = self._druck.get_device() if self._druck else None
        return maus is not None and bool(self.fenster.get_window().get_device_position(maus)[3] & Gdk.ModifierType.BUTTON1_MASK)

    def _lass_los(self) -> None:
        """Das echte Loslassen bekommt jetzt GTK. WebKit hielte die Taste weiter für gedrückt und überhörte den nächsten Druck."""
        assert self._druck
        ereignis = self._druck.copy()
        ereignis.type, ereignis.button.state = Gdk.EventType.BUTTON_RELEASE, Gdk.ModifierType.BUTTON1_MASK
        ereignis.button.x = ereignis.button.y = -1  # neben der Seite, sonst wäre es dort ein Klick
        self.sicht.event(ereignis)

    def _liefere(self, _: Gtk.Window, _kontext: Gdk.DragContext, daten: Gtk.SelectionData, _info: int, _zeit: int) -> None:
        if self._gezogen:
            daten.set(daten.get_target(), 8, inhalte(self._gezogen)[_ADRESSLISTE])

    def _zug_endet(self, *_: object) -> None:
        self._gezogen = ()
        self.sende({"typ": "gezogen"})

    # Lage: Die Marke am Bildschirmrand weicht diesem Fenster

    def lage(self) -> tuple[Optional[Rechteck], bool]:
        """(Rechteck der Seite, None wenn nicht zu sehen; hat ein Fenster, Dialog oder Menü von Clipsel den Fokus)."""
        alle = Gtk.Window.list_toplevels()
        vorn = any(f.is_active() for f in alle) or _tastatur_bei({f.get_window().get_xid() for f in alle if f.get_window()})
        gdk = self.fenster.get_window()
        if gdk is None or not self.fenster.get_visible() or gdk.get_state() & Gdk.WindowState.ICONIFIED:
            return None, vorn
        _, x, y = gdk.get_origin()
        a = self.sicht.get_allocation()
        return (x + a.x, y + a.y, a.width, a.height), vorn

    def _fokus_neu(self, *_: object) -> bool:
        self._lage_neu()
        return True  # der Haken bleibt

    def _lage_neu(self, *_: object) -> bool:
        """Kurz sammeln: Wandert der Fokus zum Dialog, hat ihn dazwischen keiner, und die Marke soll nicht blinken."""
        if not self._lage_uhr:
            self._lage_uhr = GLib.timeout_add(80, self._melde_lage)
        return False

    def _melde_lage(self) -> bool:
        self._lage_uhr = 0
        self.bei_lage()
        return False

    def _am_fenster(self, was: str) -> None:
        if was == "close":
            self._schliessen()

    def _lade(self) -> None:
        self.sicht.load_uri(mit_sprache(SEITE.as_uri()))

    def _fuehre(self, skript: str) -> None:
        self.sicht.evaluate_javascript(skript, -1, None, None, None, None, None)

    def _schliessen(self, *_: object) -> bool:
        self._fuehre(VIDEO_ANHALTEN)  # ein verstecktes Fenster soll nicht weiterspielen
        self.fenster.hide()
        if not (self._ruht or self._uhr):
            self._uhr = GLib.timeout_add_seconds(RUHE, self._merke_schnitte)
        return True

    # Lange zu: Der Webprozess endet, Fenster und Sicht bleiben

    def _merke_schnitte(self) -> bool:
        self._uhr = 0
        if self._bereit:  # eine Seite, die nie kam, hat auch nichts zu merken; dann bleibt alles, wie es ist
            self.sicht.evaluate_javascript(_MERKEN, -1, None, None, None, self._beende_seite, None)
        return False

    def _beende_seite(self, sicht: WebKit2.WebView, ergebnis: Gio.AsyncResult, _: object) -> None:
        try:
            schnitte = sicht.evaluate_javascript_finish(ergebnis).to_string()
        except GLib.Error:
            return  # lieber den Speicher behalten als einen Schnitt verlieren
        if self.fenster.get_visible():
            return
        self._verwalter.add_script(WebKit2.UserScript.new(
            f"sessionStorage.setItem('schnitte', {json.dumps(schnitte)})", WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START, None, None))
        self._schlafe()
        sicht.terminate_web_process()

    def _schlafe(self) -> None:
        self._ruht, self._bereit, self._schwebt, self._wartend = True, False, False, []
        # Das sagt die Seite jetzt nicht mehr selbst. Sonst bliebe die Taste gesperrt oder das Mikrofon offen
        self._bei_nachricht("tasten_pause", {"an": False})
        self._bei_nachricht("einstellungen_offen", {"an": False})

    def _beendet(self, _: WebKit2.WebView, grund: WebKit2.WebProcessTerminationReason) -> None:
        if grund == WebKit2.WebProcessTerminationReason.TERMINATED_BY_API:
            return  # das waren wir selbst
        if self.fenster.get_visible():
            self._lade()
        else:
            self._schlafe()  # abgestürzt, während es zu war: Laden genügt beim Öffnen

    def _antwortet(self, *_: object) -> None:
        if self._haenger_uhr:
            GLib.source_remove(self._haenger_uhr)
            self._haenger_uhr = 0
        if not self.sicht.get_is_web_process_responsive():
            self._haenger_uhr = GLib.timeout_add_seconds(HAENGT, self._beende_haenger)

    def _beende_haenger(self) -> bool:
        """Wie nach einem Absturz. Ohne das bliebe das Fenster tot, bis Clipsel endet: Nur der Rahmen ginge noch."""
        self._haenger_uhr = 0
        self.sicht.terminate_web_process()
        self._beendet(self.sicht, WebKit2.WebProcessTerminationReason.CRASHED)
        return False

    # Hineinziehen; True oder stop_emission heißt: WebKit erfährt nichts davon

    def _zieht(self, _: WebKit2.WebView, kontext: Gdk.DragContext, x: int, y: int, zeit: int) -> bool:
        if not _bringt_dateien(kontext):
            return False
        if self._gezogen:  # ein Clip aus der Übersicht, der das Fenster noch nicht verlassen hat
            Gdk.drag_status(kontext, Gdk.DragAction(0), zeit)
            return True
        Gdk.drag_status(kontext, Gdk.DragAction.COPY, zeit)
        self._schwebe(True)
        return True

    def _verlaesst(self, sicht: WebKit2.WebView, kontext: Gdk.DragContext, zeit: int) -> None:
        if _bringt_dateien(kontext):
            sicht.stop_emission_by_name("drag-leave")
            self._schwebe(False)

    def _legt_ab(self, sicht: WebKit2.WebView, kontext: Gdk.DragContext, x: int, y: int, zeit: int) -> bool:
        if not _bringt_dateien(kontext):
            return False
        if self._gezogen:
            Gtk.drag_finish(kontext, False, False, zeit)
            return True
        self._abgelegt = True
        sicht.drag_get_data(kontext, Gdk.Atom.intern(_ADRESSLISTE, False), zeit)
        return True

    def _empfange_adressen(self, sicht: WebKit2.WebView, kontext: Gdk.DragContext, x: int, y: int,
                           daten: Gtk.SelectionData, info: int, zeit: int) -> None:
        if not _bringt_dateien(kontext):
            return
        sicht.stop_emission_by_name("drag-data-received")
        if not self._abgelegt:
            return
        self._abgelegt = False
        gefunden = lokale_pfade(daten.get_uris())
        Gtk.drag_finish(kontext, bool(gefunden), False, zeit)
        self._schwebe(False)
        if gefunden:
            self.sende({"typ": "gehe", "seite": "umwandeln"})
            self._bei_nachricht("dateien", {"pfade": gefunden})
        else:
            self.sende({"typ": "toast", "text": t(_NUR_LOKAL)})

    def _schwebe(self, an: bool) -> None:
        if self._bereit and an != self._schwebt:
            self._schwebt = an
            self._fuehre(f"App.ziehen({json.dumps(an)})")

    def _laedt(self, _: WebKit2.WebView, ereignis: WebKit2.LoadEvent) -> None:
        if ereignis == WebKit2.LoadEvent.STARTED:
            self._bereit = False
            self._schwebt = False
        elif ereignis == WebKit2.LoadEvent.FINISHED:
            self._verwalter.remove_all_scripts()  # der Schnitt ist drüben; ein späteres Laden brächte sonst den alten Stand

    def _empfange(self, _: WebKit2.UserContentManager, ergebnis: WebKit2.JavascriptResult) -> None:
        self._nimm(ergebnis.get_js_value().to_string())

    def _entscheide(self, _: WebKit2.WebView, entscheidung: WebKit2.PolicyDecision, art: WebKit2.PolicyDecisionType) -> bool:
        """Nur die eigene Seite wird geladen: keine fremden Adressen, keine neuen Fenster, keine hineingezogenen Dateien."""
        if art == WebKit2.PolicyDecisionType.RESPONSE:
            return False
        adresse = entscheidung.get_navigation_action().get_request().get_uri()
        if art == WebKit2.PolicyDecisionType.NAVIGATION_ACTION and ist_seite(adresse, SEITE.as_uri()):
            return False
        entscheidung.ignore()
        return True
