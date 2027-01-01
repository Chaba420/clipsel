"""Das Programm unter Linux: Fenster, Dialoge und Hauptschleife mit GTK."""
from __future__ import annotations

import os
import signal
import sys
from pathlib import Path
from typing import Any, Callable, Optional

from . import linuxstart

linuxstart.sperre_auflegen()  # vor `import gi`: GLib startet schon dabei Threads, und die sollen die Sperre erben

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import NAME, papierkorb  # noqa: E402
from .ablauf import Ablauf  # noqa: E402
from .anzeige import Anzeige  # noqa: E402
from .bereich import waehle_bereich  # noqa: E402
from .clipfenster import Clipfenster  # noqa: E402
from .deinstallieren import Deinstallation  # noqa: E402
from .hauptfenster import Hauptfenster  # noqa: E402
from .sprache import Satz, t  # noqa: E402
from .tasten import Tasten  # noqa: E402
from .zwischenablage import Zwischenablage  # noqa: E402


class Programm(Ablauf):
    AUTOSTART_FEHLT = Satz("„Beim Anmelden starten“ ließ sich nicht ändern.")

    def __init__(self, anwendung: Gtk.Application) -> None:
        self.anwendung = anwendung
        self._dialog: Any = None
        super().__init__()
        self.deinstallation = Deinstallation(self)

    def im_hauptthread(self, f: Callable[..., None], *werte: Any) -> None:
        def einmal() -> bool:
            f(*werte)
            return False
        GLib.idle_add(einmal, priority=GLib.PRIORITY_HIGH)

    def baue_fenster(self) -> None:
        self.ablage = Zwischenablage()
        self.fenster = Hauptfenster(self.nachricht)
        self.clipfenster = Clipfenster(self.clip_aktion)
        self.anzeige = Anzeige(self.fenster.zeige)
        self.anzeige.fenster_lage, self.fenster.bei_lage = self.fenster.lage, self.anzeige.weiche
        self.tasten = Tasten(self.taste_gedrueckt)
        Gdk.Screen.get_default().connect("monitors-changed", lambda _: self.sende_stand("monitore"))

    def zeige_ordner(self, ordner: Path) -> bool:
        try:
            return bool(Gio.AppInfo.launch_default_for_uri(ordner.as_uri(), None))
        except GLib.Error:
            return False

    def frage_ordner(self, fertig: Callable[[Optional[Path]], None]) -> None:
        dialog = Gtk.FileChooserNative.new(t("Ordner für Clips"), None, Gtk.FileChooserAction.SELECT_FOLDER, t("Auswählen"), t("Abbrechen"))

        def antwort(d: Gtk.FileChooserNative, code: int) -> None:
            self._dialog = None
            fertig(Path(d.get_filename()) if code == Gtk.ResponseType.ACCEPT and d.get_filename() else None)
        dialog.connect("response", antwort)
        self._dialog = dialog  # sonst räumt Python den Dialog weg
        dialog.show()

    def frage_dateien(self, fertig: Callable[[list[str]], None]) -> None:
        dialog = Gtk.FileChooserNative.new(t("Dateien umwandeln"), self.fenster.fenster, Gtk.FileChooserAction.OPEN, t("Auswählen"), t("Abbrechen"))
        dialog.set_select_multiple(True)
        medien, alle = Gtk.FileFilter(), Gtk.FileFilter()
        medien.set_name(t("Video und Ton"))
        medien.add_mime_type("video/*")
        medien.add_mime_type("audio/*")
        medien.add_mime_type("image/gif")
        alle.set_name(t("Alle Dateien"))
        alle.add_pattern("*")
        dialog.add_filter(medien)
        dialog.add_filter(alle)

        def antwort(d: Gtk.FileChooserNative, code: int) -> None:
            self._dialog = None
            fertig(d.get_filenames() if code == Gtk.ResponseType.ACCEPT else [])
        dialog.connect("response", antwort)
        self._dialog = dialog
        dialog.show()

    def frage_bereich(self, fertig: Callable[[Optional[list[int]]], None]) -> None:
        waehle_bereich(fertig)

    def wirf_weg(self, pfad: Path) -> bool:
        return papierkorb.wirf_weg(pfad)

    def verlasse(self) -> None:
        self.anwendung.quit()

    def nachricht(self, typ: str, daten: dict[str, Any]) -> None:
        super().nachricht(typ, daten)
        self.deinstallation.nachricht(typ, daten)

    def umgewandelt(self, art: str, daten: dict[str, Any]) -> None:
        super().umgewandelt(art, daten)
        self.deinstallation.auftrag_neu()

    def bitte_beenden(self) -> None:
        if self.deinstallation.laeuft():
            self.fenster.zeige()  # dort steht, worauf es wartet; abbrechen lässt es sich in der Frage nach dem Passwort
        else:
            super().bitte_beenden()

    def schliesse_seite(self) -> None:
        self.clipfenster.schliesse()
        self.anzeige.zeige(False)  # ein Klick darauf öffnete ein leeres Fenster
        self.fenster.fenster.hide()
        self.fenster.sicht.terminate_web_process()

    def sage_zuletzt(self, text: str) -> None:
        """Ein Fenster des Systems, denn die Seite gibt es vielleicht nicht mehr. Erst danach endet das Programm."""
        dialog = Gtk.MessageDialog(text=NAME, secondary_text=text, message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.NONE,
                                   window_position=Gtk.WindowPosition.CENTER)
        dialog.add_button(t("Schließen"), Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda *_: self.verlasse())
        self._dialog = dialog
        dialog.show()

    def autostart(self) -> Optional[bool]:
        return linuxstart.stand("autostart")

    def stelle_autostart(self, an: bool) -> bool:
        return linuxstart.stelle("autostart", an)

    def menue(self) -> Optional[bool]:
        return linuxstart.stand("menue")

    def stelle_menue(self, an: bool) -> bool:
        return linuxstart.stelle("menue", an)

    def sende_stand(self, *namen: str) -> None:
        if "menue" in namen and linuxstart.aus_paket():  # vorweg: `menue` ist dann null wie unter Windows, der Autostart heißt aber anders
            self.fenster.sende({"typ": "stand", "paket": True})
        super().sende_stand(*namen)

    def zeige_einstellungen(self, offen: bool) -> None:
        super().zeige_einstellungen(offen)
        if offen:
            self.sende_stand("autostart", "menue")  # inzwischen können ihn die Systemeinstellungen geändert haben


def starte() -> int:
    def signal_ende() -> bool:
        if laufend:
            laufend[0].beende()
        return True

    linuxstart.beim_auflegen(lambda: GLib.idle_add(lambda: not signal_ende(), priority=GLib.PRIORITY_HIGH))
    leise = "--leise" in sys.argv[1:]  # beim Anmelden: ohne Hauptfenster
    linuxstart.uebernimm_eintraege()  # vor der Suche nach einer laufenden Instanz: Das kann die alte aus dem Quelltext sein
    GLib.set_prgname("clipsel")
    GLib.set_application_name(NAME)
    art = Gio.ApplicationFlags.NON_UNIQUE if os.environ.get("CLIPSEL_ORDNER") else Gio.ApplicationFlags.FLAGS_NONE
    anwendung = Gtk.Application(application_id="lokal.clipsel.Programm", flags=art)
    laufend: list[Programm] = []

    def aktiviert(a: Gtk.Application) -> None:
        if laufend:  # zweiter Start: nur das Fenster des ersten zeigen
            laufend[0].fenster.zeige()
            return
        a.hold()  # läuft weiter, wenn das Fenster zu ist
        laufend.append(Programm(a))
        laufend[0].starte(leise)

    anwendung.connect("activate", aktiviert)
    for s in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, s, signal_ende)
    if leise:
        anwendung.register(None)
        if anwendung.get_is_remote():
            return 0  # läuft schon; ein leiser zweiter Start holt dessen Fenster nicht nach vorn
    return anwendung.run(None)
