"""Das Hauptfenster unter Windows: die Seite aus ui/ in WebView2; Nachrichten gehen als geprüftes JSON hin und her."""
from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes as w
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

from .. import NAME, pfade
from ..gemeinsam import FENSTER_B, FENSTER_H, GRUND, SEITE, VIDEO_ANHALTEN, Rechteck, Seitenpost, in_neuer_sprache, mindestmass
from ..sprache import t
from . import dialoge, fensterlage, malen, taskleiste, ziehen
from .schleife import WM_ACTIVATE, WM_CLOSE, WM_DPICHANGED, Fenster, Schleife
from .webview import WebView, WebView2Fehlt
from .win32 import HRESULT, MONITORINFOEXW, dll, funktion

__all__ = ["Hauptfenster", "WebView2Fehlt"]

_log = logging.getLogger(__name__)
_GRUND = tuple(bytes.fromhex(GRUND[1:]))

_WM_MOVE, _WM_SIZE, _WM_SETFOCUS, _WM_ERASEBKGND = 0x0003, 0x0005, 0x0007, 0x0014
_WM_SETICON, _WM_MOVING = 0x0080, 0x0216
_WM_ACTIVATEAPP, _WM_WINDOWPOSCHANGED = 0x001C, 0x0047
_WM_GETMINMAXINFO = 0x0024
_STIL = 0x00CF0000 | 0x02000000  # WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN
_SW_HIDE, _SW_MAXIMIERT, _SW_SHOW, _SW_RESTORE, _MINIMIERT = 0, 3, 5, 9, 1
_SWP_NOZORDER, _SWP_NOACTIVATE = 0x0004, 0x0010
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_RUHE = 1.0  # so lange muss das Fenster stillstehen, bis seine Lage gespeichert wird

_user32, _gdi32, _dwmapi = dll("user32"), dll("gdi32"), dll("dwmapi")
_ShowWindow = funktion(_user32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
_IsIconic = funktion(_user32, "IsIconic", w.BOOL, w.HWND)
_IsZoomed = funktion(_user32, "IsZoomed", w.BOOL, w.HWND)
_GetWindowRect = funktion(_user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_IsWindowVisible = funktion(_user32, "IsWindowVisible", w.BOOL, w.HWND)
_SetForegroundWindow = funktion(_user32, "SetForegroundWindow", w.BOOL, w.HWND)
_GetForegroundWindow = funktion(_user32, "GetForegroundWindow", w.HWND)
_GetWindowThreadProcessId = funktion(_user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
_SetWindowPos = funktion(_user32, "SetWindowPos", w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.c_int, w.UINT)
_GetDpiForWindow = funktion(_user32, "GetDpiForWindow", w.UINT, w.HWND)
_AdjustWindowRectExForDpi = funktion(_user32, "AdjustWindowRectExForDpi", w.BOOL, ctypes.POINTER(w.RECT), w.DWORD, w.BOOL,
                                     w.DWORD, w.UINT)
_MonitorFromPoint = funktion(_user32, "MonitorFromPoint", w.HANDLE, w.POINT, w.DWORD)
_MonitorFromWindow = funktion(_user32, "MonitorFromWindow", w.HANDLE, w.HWND, w.DWORD)
_GetMonitorInfoW = funktion(_user32, "GetMonitorInfoW", w.BOOL, w.HANDLE, ctypes.POINTER(MONITORINFOEXW))
_GetClientRect = funktion(_user32, "GetClientRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_FillRect = funktion(_user32, "FillRect", ctypes.c_int, w.HDC, ctypes.POINTER(w.RECT), w.HBRUSH)
_SendMessageW = funktion(_user32, "SendMessageW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_LoadImageW = funktion(_user32, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT)
_DestroyIcon = funktion(_user32, "DestroyIcon", w.BOOL, w.HICON)
_CreateSolidBrush = funktion(_gdi32, "CreateSolidBrush", w.HBRUSH, w.COLORREF)
_DwmGetWindowAttribute = funktion(_dwmapi, "DwmGetWindowAttribute", HRESULT, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD)
_DwmSetWindowAttribute = funktion(_dwmapi, "DwmSetWindowAttribute", HRESULT, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD)


def fenstermass(dpi: int, rahmen: tuple[int, int], arbeit: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """(x, y, breite, hoehe) des Fensters: die Seite 1360×860 mal Vergrößerung, mittig, höchstens der Arbeitsbereich."""
    links, oben, rechts, unten = arbeit
    breite = min(FENSTER_B * dpi // 96 + rahmen[0], rechts - links)
    hoehe = min(FENSTER_H * dpi // 96 + rahmen[1], unten - oben)
    return links + (rechts - links - breite) // 2, oben + (unten - oben - hoehe) // 2, breite, hoehe


class Hauptfenster(Seitenpost, Fenster):
    KLASSE = "ClipselHauptfenster"

    def __init__(self, schleife: Schleife, bei_nachricht: Callable[[str, dict], None],
                 symbol: Union[int, str, Path, None] = None) -> None:
        """`symbol`: ein HICON oder eine .ico-Datei. Wirft WebView2Fehlt."""
        self._schleife = schleife
        self._bei_nachricht = bei_nachricht
        self.bei_aktiv: Callable[[], None] = lambda: None  # das Fenster kommt nach vorn
        self.bei_verstecken: Callable[[], None] = lambda: None  # der Nutzer hat es geschlossen
        self.bei_lage: Callable[[], None] = lambda: None  # Lage, Sichtbarkeit oder Fokus haben sich geändert
        self._lage_uhr = 0
        self._bereit = False
        self._wartend: list[dict] = []
        self._fehler: Optional[str] = None
        self._webview: Optional[WebView] = None
        self._lage: Optional[fensterlage.Lage] = fensterlage.lies(pfade.fensterlage())
        self._uhr = 0  # läuft, wenn eine neue Lage noch zu speichern ist
        self._symbol: Union[int, str, Path, None] = None
        self._zieht = False  # Clips hängen gerade an der Maus
        self._stellt = False  # das Programm selbst bewegt das Fenster gerade
        self._pinsel = _CreateSolidBrush(_GRUND[0] | _GRUND[1] << 8 | _GRUND[2] << 16)
        super().__init__(NAME, _STIL)
        try:
            dunkel = w.BOOL(True)
            _DwmSetWindowAttribute(self.hwnd, 20, ctypes.byref(dunkel), ctypes.sizeof(dunkel))  # dunkle Titelleiste
            self._setze_mass()
            if symbol is not None:
                self._setze_symbol(symbol)
            if isinstance(symbol, Path):
                taskleiste.beschreibe(self.hwnd, symbol)
            self._webview = WebView(self.hwnd, pfade.webdaten(), SEITE.as_uri(), _GRUND, bei_nachricht=self._nimm,
                                    bei_laden=self._laedt, bei_fehler=self._gescheitert, spaeter=schleife.im_hauptthread,
                                    bei_dateien=self._dateien)
            self._webview.starte()
        except BaseException:
            self.zerstoere()
            raise

    def neue_sprache(self) -> None:
        self._bereit = False  # was jetzt noch kommt, gehört schon der neu geladenen Seite
        self._fuehre(in_neuer_sprache(SEITE.as_uri()))

    def ziehe(self, pfade_: Sequence[Path]) -> None:
        """Die Seite hat einen Zug begonnen. Kehrt nach dem Loslassen zurück, alles andere läuft währenddessen weiter."""
        if self._zieht:  # OLE verteilt auch Nachrichten; ein zweiter Zug im ersten geht nicht
            return
        self._zieht = True
        try:
            ziehen.ziehe(pfade_, lambda: not self.hwnd)
        finally:
            self._zieht = False
            if self.hwnd:
                self.sende({"typ": "gezogen"})

    def zeige(self) -> None:
        if not self.hwnd:
            return
        wieder = not self._ist_sichtbar()
        if _IsIconic(self.hwnd):
            _ShowWindow(self.hwnd, _SW_RESTORE)
        elif self._ist_sichtbar():
            _ShowWindow(self.hwnd, _SW_SHOW)
        else:
            self._zeige_wie_zuletzt()
        _SetForegroundWindow(self.hwnd)
        if self._webview:
            self._webview.sichtbar(True)
            self._webview.groesse()
            self._webview.fokus()
        if wieder:
            self._bei_nachricht("gezeigt", {})
        if self._fehler:
            self._schleife.im_hauptthread(self._melde_fehler)

    def schliesse(self) -> None:
        self._merke_lage()
        if self._webview:
            self._webview.schliesse()
        self._bereit = False
        if self.hwnd:
            taskleiste.vergiss(self.hwnd)
        self.zerstoere()

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        ansicht = getattr(self, "_webview", None)  # die ersten Nachrichten kommen schon beim Erzeugen
        if msg == _WM_GETMINMAXINFO and getattr(self, "hwnd", 0):
            self._begrenze(lparam)
            return 0
        if msg == WM_CLOSE:
            self._verstecke()
            self.bei_verstecken()
            return 0
        if msg == _WM_ERASEBKGND:
            r = w.RECT()
            _GetClientRect(self.hwnd, ctypes.byref(r))
            _FillRect(wparam, ctypes.byref(r), self._pinsel)
            return 1
        if msg == WM_DPICHANGED:
            if self._symbol is not None:
                self._setze_symbol(self._symbol)
            if self._stellt:  # Lage und Maße sind schon für den neuen Bildschirm gerechnet
                return 0
            r = w.RECT.from_address(lparam)
            _SetWindowPos(self.hwnd, None, r.left, r.top, r.right - r.left, r.bottom - r.top, _SWP_NOZORDER | _SWP_NOACTIVATE)
            return 0
        if ansicht is None:
            return None
        if msg == WM_ACTIVATE and wparam & 0xFFFF:
            self.bei_aktiv()
        # ACTIVATEAPP kommt auch hierher, wenn ein Dialog den Fokus an ein anderes Programm verliert
        if msg in (WM_ACTIVATE, _WM_ACTIVATEAPP, _WM_WINDOWPOSCHANGED):
            self._lage_neu()
        if msg in (_WM_MOVE, _WM_SIZE) and not self._stellt and self._ist_sichtbar():
            self._schleife.stopp(self._uhr)
            self._uhr = self._schleife.nach(_RUHE, self._merke_lage)
        if msg == _WM_SIZE:
            if wparam == _MINIMIERT:
                ansicht.sichtbar(False)
            else:
                ansicht.groesse()
                if self._ist_sichtbar():
                    ansicht.sichtbar(True)
        elif msg in (_WM_MOVE, _WM_MOVING):
            ansicht.verschoben()
        elif msg == _WM_SETFOCUS:
            ansicht.fokus()
        return None

    def _begrenze(self, lparam: int) -> None:
        """Trägt in MINMAXINFO die Mindestgröße ein: sichtbar gemessen, der unsichtbare Rahmen kommt dazu."""
        monitor = MONITORINFOEXW(cbSize=ctypes.sizeof(MONITORINFOEXW))
        _GetMonitorInfoW(_MonitorFromWindow(self.hwnd, 2), ctypes.byref(monitor))  # 2: der nächstgelegene
        a, r = monitor.rcWork, w.RECT()
        _GetWindowRect(self.hwnd, ctypes.byref(r))
        rand = self._rand(r)
        breite, hoehe = mindestmass([(a.right - a.left, a.bottom - a.top)], (_GetDpiForWindow(self.hwnd) or 96) / 96)
        # MINMAXINFO sind fünf Punkte, der vierte ist ptMinTrackSize
        (w.POINT * 5).from_address(lparam)[3] = w.POINT(breite + rand[0] + rand[2], hoehe + rand[1] + rand[3])

    def lage(self) -> tuple[Optional[Rechteck], bool]:
        """(Sichtbares Rechteck, None wenn nicht zu sehen; gehört das Fenster vorn zu Clipsel), für die Marke am Bildschirmrand."""
        prozess = w.DWORD()
        _GetWindowThreadProcessId(_GetForegroundWindow(), ctypes.byref(prozess))
        vorn = prozess.value == os.getpid()
        if not self.hwnd or not self._ist_sichtbar() or _IsIconic(self.hwnd):
            return None, vorn
        r = w.RECT()
        if _DwmGetWindowAttribute(self.hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) < 0:
            _GetWindowRect(self.hwnd, ctypes.byref(r))
        return (r.left, r.top, r.right - r.left, r.bottom - r.top), vorn

    def _lage_neu(self) -> None:
        """Kurz sammeln: Mitten im Wechsel nennt Windows noch kein Fenster vorn, und die Marke soll nicht blinken."""
        if not self._lage_uhr:
            self._lage_uhr = self._schleife.nach(0.08, self._melde_lage)

    def _melde_lage(self) -> None:
        self._lage_uhr = 0
        self.bei_lage()

    def _ist_sichtbar(self) -> bool:
        return bool(_IsWindowVisible(self.hwnd))

    def _stelle(self, x: int, y: int, breite: int, hoehe: int) -> None:
        self._stellt = True
        try:
            _SetWindowPos(self.hwnd, None, x, y, breite, hoehe, _SWP_NOZORDER | _SWP_NOACTIVATE)
        finally:
            self._stellt = False

    def _eingepasst(self) -> Optional[fensterlage.Lage]:
        """Die gemerkte Lage auf den Bildschirmen von jetzt; sie können sich geändert haben, während das Fenster zu war."""
        schirme = malen.schirme()
        return fensterlage.passe_ein(self._lage, schirme) if self._lage and schirme else None

    def _zeige_wie_zuletzt(self) -> None:
        lage = self._eingepasst()
        if lage is None:
            _ShowWindow(self.hwnd, _SW_SHOW)
            return
        if _IsZoomed(self.hwnd):
            r = w.RECT()
            _GetWindowRect(self.hwnd, ctypes.byref(r))
            # Maximiert auf einem Bildschirm, den es nicht mehr gibt? Die Mitte zählt, denn der Rahmen ragt immer auf die Nachbarn
            if not _MonitorFromPoint(w.POINT((r.left + r.right) // 2, (r.top + r.bottom) // 2), 0):
                _ShowWindow(self.hwnd, _SW_RESTORE)
        if not _IsZoomed(self.hwnd):
            self._stelle(*lage[:4])
        self._stellt = True  # auch das Zeigen kann noch eine andere Vergrößerung melden
        try:
            _ShowWindow(self.hwnd, _SW_MAXIMIERT if lage.maximiert else _SW_SHOW)
        finally:
            self._stellt = False

    def _merke_lage(self) -> None:
        """Nur vom sichtbaren Fenster: minimiert oder versteckt sagt seine Lage nichts."""
        self._schleife.stopp(self._uhr)
        self._uhr = 0
        if not self.hwnd or not self._ist_sichtbar() or _IsIconic(self.hwnd):
            return
        r = w.RECT()
        _GetWindowRect(self.hwnd, ctypes.byref(r))
        jetzt = fensterlage.Lage(r.left, r.top, r.right - r.left, r.bottom - r.top, _GetDpiForWindow(self.hwnd) or 96, rand=self._rand(r))
        if _IsZoomed(self.hwnd):
            jetzt = self._lage_dahinter(jetzt)
        if jetzt != self._lage:
            self._lage = jetzt
            fensterlage.schreibe(pfade.fensterlage(), jetzt)

    def _rand(self, ganz: w.RECT) -> tuple[int, int, int, int]:
        sichtbar = w.RECT()
        if _DwmGetWindowAttribute(self.hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(sichtbar), ctypes.sizeof(sichtbar)) < 0:
            return 0, 0, 0, 0
        return fensterlage.unsichtbar(*((q.left, q.top, q.right, q.bottom) for q in (ganz, sichtbar)))

    def _lage_dahinter(self, maximiert: fensterlage.Lage) -> fensterlage.Lage:
        """Maximiert zählen die Maße von vorher, aber auf dem Bildschirm, auf dem das Fenster jetzt ist."""
        vorher = self._lage or maximiert
        schirme = malen.schirme()
        hier = fensterlage.schirm_zu(maximiert, schirme)
        if hier and fensterlage.schirm_zu(vorher, schirme) != hier:
            vorher = fensterlage.passe_ein(vorher, [hier])
        return vorher._replace(maximiert=True)

    def _setze_mass(self) -> None:
        dpi = _GetDpiForWindow(self.hwnd) or 96
        rand = w.RECT(0, 0, 0, 0)
        _AdjustWindowRectExForDpi(ctypes.byref(rand), _STIL, False, 0, dpi)
        monitor = MONITORINFOEXW(cbSize=ctypes.sizeof(MONITORINFOEXW))
        _GetMonitorInfoW(_MonitorFromWindow(self.hwnd, 1), ctypes.byref(monitor))  # 1: Hauptbildschirm als Ersatz
        a = monitor.rcWork
        mass = fenstermass(dpi, (rand.right - rand.left, rand.bottom - rand.top), (a.left, a.top, a.right, a.bottom))
        if self._lage is None:
            self._lage = fensterlage.Lage(*mass, dpi)
        self._stelle(*(self._eingepasst() or self._lage)[:4])

    def _setze_symbol(self, symbol: Union[int, str, Path]) -> None:
        self._symbol = symbol
        for art, kante in ((0, 16), (1, 32)):  # ICON_SMALL, ICON_BIG
            bild = symbol
            if not isinstance(symbol, int):
                mass = kante * (_GetDpiForWindow(self.hwnd) or 96) // 96
                bild = _LoadImageW(None, str(symbol), 1, mass, mass, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if bild:
                alt = _SendMessageW(self.hwnd, _WM_SETICON, art, bild)
                if alt and not isinstance(symbol, int):
                    _DestroyIcon(alt)  # das in der vorigen Größe

    def _am_fenster(self, was: str) -> None:
        """Strg+W. Die übrigen Fensterbefehle gibt es hier nicht, den Rahmen stellt Windows."""
        if was == "close" and self.hwnd:
            self.nachricht(WM_CLOSE, 0, 0)

    def _verstecke(self) -> None:
        self._merke_lage()
        self._fuehre(VIDEO_ANHALTEN)  # ein verstecktes Fenster soll nicht weiterspielen
        _ShowWindow(self.hwnd, _SW_HIDE)
        if self._webview:
            self._webview.sichtbar(False)

    def _fuehre(self, skript: str) -> None:
        if self._webview:
            self._webview.fuehre(skript)

    def _laedt(self) -> None:
        self._bereit = False

    def _dateien(self, pfade_: list[str]) -> None:
        self._bei_nachricht("dateien", {"pfade": pfade_})

    def _gescheitert(self, text: str) -> None:
        """`text` ist noch deutsch. Fehler erst nach dem Start: sofort melden, wenn das Fenster offen ist, sonst beim nächsten Öffnen."""
        _log.error("%s", text)
        self._fehler = text
        if self.hwnd and self._ist_sichtbar():
            self._schleife.im_hauptthread(self._melde_fehler)

    def _melde_fehler(self) -> None:
        text, self._fehler = self._fehler, None
        if text:
            dialoge.meldung(t(text) + "\n\n" + t("Bitte das Programm beenden und neu starten."))
