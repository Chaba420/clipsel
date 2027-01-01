"""Das Programm unter Windows: Fenster, Dialoge, Hauptschleife und alles, was vor dem ersten Fenster geregelt sein muss."""
from __future__ import annotations

import ctypes
import logging
import logging.handlers
import os
import shutil
import sys
import threading
from ctypes import wintypes as w
from pathlib import Path
from typing import Any, Callable, Optional

from .. import NAME, VERSION, pfade, sprache, tastennamen
from ..ablauf import Ablauf
from ..einstellungen import lies_sprache
from ..protokoll import Schreiber
from ..sprache import t
from . import autostart, dialoge, papierkorb, taskleiste
from .anzeige import Anzeige
from .bereich import waehle_bereich
from .clipfenster import Clipfenster
from .deinstallieren import Deinstallation
from .hauptfenster import Hauptfenster, WebView2Fehlt
from .leiste import Leiste
from .schleife import WM_CLOSE, Schleife
from .tasten import Tasten
from .win32 import com_start, dll, funktion
from .zwischenablage import Zwischenablage

_log = logging.getLogger(__name__)
_user32, _kernel32 = dll("user32"), dll("kernel32")
_CreateMutexW = funktion(_kernel32, "CreateMutexW", w.HANDLE, ctypes.c_void_p, w.BOOL, w.LPCWSTR)
_FindWindowW = funktion(_user32, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
_PostMessageW = funktion(_user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_RegisterWindowMessageW = funktion(_user32, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)
_GetWindowThreadProcessId = funktion(_user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
_AllowSetForegroundWindow = funktion(_user32, "AllowSetForegroundWindow", w.BOOL, w.DWORD)
_ChangeWindowMessageFilterEx = funktion(_user32, "ChangeWindowMessageFilterEx", w.BOOL, w.HWND, w.UINT, w.DWORD, ctypes.c_void_p)
_SetProcessDpiAwarenessContext = funktion(_user32, "SetProcessDpiAwarenessContext", w.BOOL, ctypes.c_void_p)
_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
_GIBT_ES_SCHON = 183  # ERROR_ALREADY_EXISTS
SYMBOL = Path(__file__).resolve().parent.parent / "ui" / "clipsel.ico"
_KENNUNG = "lokal.clipsel.Programm"


class Hauptschleife(Schleife):
    """Nimmt zusätzlich die Bitte eines zweiten Programmstarts entgegen, das Fenster zu zeigen."""

    def __init__(self) -> None:
        self._zeigen = _RegisterWindowMessageW(_KENNUNG + ".zeigen")
        self.bei_zeigen: Callable[[], None] = lambda: None
        self.bei_schluss: Callable[[], None] = lambda: None
        super().__init__()
        _ChangeWindowMessageFilterEx(self.hwnd, self._zeigen, 1, None)  # läuft Clipsel als Administrator, käme die Bitte sonst nicht an

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        if msg == self._zeigen:
            self.bei_zeigen()
            return 0
        if msg == WM_CLOSE:  # so bittet das Installationsprogramm vor dem Ersetzen der Dateien um ein sauberes Ende
            self.bei_schluss()
            return 0
        return super().nachricht(msg, wparam, lparam)


class Programm(Ablauf):
    def __init__(self, schleife: Hauptschleife) -> None:
        self.schleife = schleife
        super().__init__()
        self.deinstallation = Deinstallation(self)

    def im_hauptthread(self, f: Callable[..., None], *werte: Any) -> None:
        self.schleife.im_hauptthread(f, *werte)

    def baue_fenster(self) -> None:
        self.fenster = Hauptfenster(self.schleife, self.nachricht, SYMBOL)  # zuerst: ohne WebView2 endet das Programm hier
        self.ablage = Zwischenablage(self.schleife.hwnd)
        self.clipfenster = Clipfenster(self.schleife, self.clip_aktion)
        self.anzeige = Anzeige(self.schleife, self.fenster.zeige)
        self.anzeige.fenster_lage, self.fenster.bei_lage = self.fenster.lage, self.anzeige.weiche
        self.tasten = Tasten(self.taste_gedrueckt)
        self.leiste = Leiste(self.schleife, SYMBOL, lambda: self.einstellungen["laenge"], self.fenster.zeige, self.nachricht,
                             lambda: self.einstellungen["anzeige"])
        self.fenster.bei_aktiv = self._nach_vorn
        self.fenster.bei_verstecken = self._fenster_zu
        self.schleife.bei_monitorwechsel = self._monitore_geaendert
        self.schleife.bei_abmeldung = self._abmelden
        self.schleife.bei_zeigen = self.fenster.zeige
        self.schleife.bei_schluss = self.beende

    def starte(self, leise: bool = False) -> None:
        self.leiste.zeige()
        autostart.melde_neustart_an()
        super().starte(leise)

    def ereignis(self, art: str, daten: dict[str, Any]) -> None:
        if art == "zustand":
            self.leiste.setze(daten)
        super().ereignis(art, daten)

    def nachricht(self, typ: str, daten: dict[str, Any]) -> None:
        super().nachricht(typ, daten)
        self.deinstallation.nachricht(typ, daten)

    def umgewandelt(self, art: str, daten: dict[str, Any]) -> None:
        super().umgewandelt(art, daten)
        self.deinstallation.auftrag_neu()

    def autostart(self) -> Optional[bool]:
        return autostart.stand()

    def stelle_autostart(self, an: bool) -> bool:
        return autostart.stelle(an)

    def _nach_vorn(self) -> None:
        self.sende_stand("autostart")  # inzwischen kann ihn der Task-Manager geändert haben
        self.versuche_tasten()

    def _fenster_zu(self) -> None:
        """Beim ersten Schließen sagt das Symbol, dass das Programm weiterläuft; danach nie wieder."""
        if self.endet or self.einstellungen["hinweis_gezeigt"]:
            return
        if self.konflikte.get("taste_clip"):
            satz = t("Clipsel läuft weiter. Über dieses Symbol speicherst du deine Clips.")
        else:
            satz = t("Clipsel läuft weiter. {taste} speichert deine Clips.", taste=tastennamen.anzeige(self.einstellungen["taste_clip"], " + "))
        if self.leiste.hinweis(satz):
            self.einstellungen.setze("hinweis_gezeigt", True)

    def neue_sprache(self) -> None:
        self.leiste.neue_sprache()
        super().neue_sprache()

    def _monitore_geaendert(self) -> None:
        self.anzeige.monitore_geaendert()
        self.clipfenster.monitore_geaendert()
        self.sende_stand("monitore")

    def _abmelden(self) -> None:
        """Windows wartet nur wenige Sekunden; was nicht fertig wird, holt der nächste Start nach."""
        self.endet = True
        self.motor.beende()  # zuerst, eine Aufnahme ist wichtiger als halbe Dateien
        self.beende_umwandler()
        self.arbeiter.shutdown(wait=False, cancel_futures=True)
        self.bildner.shutdown(wait=False, cancel_futures=True)
        # Beim Abmelden beendet Windows den Prozess, ein Installationsprogramm (Restart Manager) verlangt es von ihm selbst. Sonst liefe
        # Clipsel unsichtbar und ohne Aufnahme weiter und stünde dem nächsten Start im Weg.
        self.verlasse()

    def beende(self) -> None:
        if not self.endet:
            autostart.melde_neustart_ab()
            self.leiste.beende()
        super().beende()

    def zeige_ordner(self, ordner: Path) -> bool:
        return dialoge.oeffne_ordner(ordner)

    def frage_ordner(self, fertig: Callable[[Optional[Path]], None]) -> None:
        # Der Dialog hat eine eigene Schleife. Erst nach dieser Nachricht öffnen, sonst steckt WebView2 mitten in ihr fest.
        self.im_hauptthread(lambda: fertig(dialoge.waehle_ordner(self.fenster.hwnd, t("Ordner für Clips"), self.einstellungen.ordner())))

    def frage_dateien(self, fertig: Callable[[list[str]], None]) -> None:
        self.im_hauptthread(lambda: fertig([str(p) for p in dialoge.waehle_dateien(self.fenster.hwnd, t("Dateien umwandeln"))]))

    def frage_bereich(self, fertig: Callable[[Optional[list[int]]], None]) -> None:
        waehle_bereich(self.schleife, fertig)

    def wirf_weg(self, pfad: Path) -> bool:
        return papierkorb.wirf_weg(pfad, self.fenster.hwnd)

    def verlasse(self) -> None:
        self.leiste.schliesse()
        self.clipfenster.schliesse()
        self.anzeige.schliesse()
        self.fenster.schliesse()
        self.schleife.beende()


def _protokolliere() -> None:
    """Ohne Konsole gingen Fehler verloren; die Datei bleibt auf diesem Computer und klein."""
    datei = pfade.protokoll()
    try:
        datei.parent.mkdir(parents=True, exist_ok=True)
        ziel: logging.Handler = logging.handlers.RotatingFileHandler(datei, maxBytes=500_000, backupCount=1, encoding="utf-8", delay=True)
    except OSError:
        ziel = logging.NullHandler()
    ziel.setFormatter(Schreiber("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[ziel])
    sys.excepthook = lambda art, wert, spur: _log.critical("Unerwarteter Fehler", exc_info=(art, wert, spur))
    threading.excepthook = lambda a: _log.error("Fehler im Thread %s", a.thread and a.thread.name,
                                                exc_info=(a.exc_type, a.exc_value, a.exc_traceback))  # type: ignore[arg-type]


def bereite_vor() -> None:
    """Muss vor dem ersten Fenster und vor der ersten Frage nach Bildschirmmaßen laufen."""
    _SetProcessDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
    taskleiste.melde_prozess_an()
    os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"  # Windows sucht Programme sonst zuerst im aktuellen Ordner, vor dem Suchpfad
    beigelegt = Path(__file__).resolve().parents[2] / "ffmpeg"
    if beigelegt.is_dir():
        os.environ["PATH"] = f"{beigelegt}{os.pathsep}{os.environ.get('PATH', '')}"
        os.chdir(beigelegt)  # auch DLLs sollen nicht aus einem fremden Ordner kommen
    com_start()


def _wecke_erstes() -> None:
    hwnd = _FindWindowW(Schleife.KLASSE, None)
    if hwnd:
        nummer = w.DWORD()
        _GetWindowThreadProcessId(hwnd, ctypes.byref(nummer))
        _AllowSetForegroundWindow(nummer.value)  # sonst blinkt das Fenster nur in der Taskleiste
        _PostMessageW(hwnd, _RegisterWindowMessageW(_KENNUNG + ".zeigen"), 0, 0)


def starte() -> int:
    leise = "--leise" in sys.argv[1:]  # so startet Windows das Programm beim Anmelden: ohne Hauptfenster
    if not os.environ.get("CLIPSEL_ORDNER"):  # Proben dürfen neben dem echten Programm laufen
        starte.sperre = _CreateMutexW(None, False, "Local\\" + _KENNUNG)  # type: ignore[attr-defined]  # lebt bis zum Ende
        # Ohne Sperre läuft das erste als Administrator, dieses nicht: Sie gehört ihm, und öffnen darf dieses sie nicht
        if not starte.sperre or ctypes.get_last_error() == _GIBT_ES_SCHON:  # type: ignore[attr-defined]
            if not leise:
                _wecke_erstes()
            return 0
    _protokolliere()
    bereite_vor()
    # Nicht `platform.version`: Das fragt den WMI-Dienst oder startet eigens eine Eingabeaufforderung
    _log.info("%s %s, Windows %d.%d.%d", NAME, VERSION, *sys.getwindowsversion()[:3])
    if not shutil.which("ffmpeg"):
        sprache.stelle(lies_sprache(pfade.einstellungsdatei()))  # sonst tut es erst der Ablauf
        dialoge.meldung(t("FFmpeg fehlt. Bitte den ganzen Programmordner neu entpacken, nicht nur einzelne Dateien."))
        return 1
    schleife = Hauptschleife()
    try:
        programm = Programm(schleife)
    except WebView2Fehlt:
        _log.exception("WebView2 fehlt")
        dialoge.meldung(t("Auf diesem Computer fehlt die „WebView2 Runtime“ von Microsoft. Sie gehört sonst zu Windows 10 und 11. "
                          "Bitte installiere sie von der Microsoft-Seite und starte Clipsel neu."))
        return 1
    except Exception:
        _log.exception("Start gescheitert")
        dialoge.meldung(t("Clipsel konnte nicht starten. Einzelheiten stehen in {datei}", datei=pfade.protokoll()))
        return 1
    try:
        programm.starte(leise)
        schleife.laufe()
    finally:
        programm.leiste.schliesse()  # auch nach einem Fehler soll kein totes Symbol zurückbleiben
    _log.info("Beendet")
    return 0
