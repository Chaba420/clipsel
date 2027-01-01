"""Die Nachrichtenschleife des Hauptthreads mit Uhren und Aufrufen aus anderen Threads; dazu die Grundlage aller Fenster."""
from __future__ import annotations

import collections
import ctypes
import logging
import threading
from ctypes import wintypes as w
from typing import Any, Callable, Optional

from .win32 import LRESULT, WNDCLASSEXW, WNDPROC, dll, funktion

_log = logging.getLogger(__name__)
_user32, _kernel32 = dll("user32"), dll("kernel32")

WM_DESTROY, WM_ACTIVATE, WM_CLOSE, WM_ENDSESSION = 0x0002, 0x0006, 0x0010, 0x0016
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0200, 0x0201, 0x0202
WM_NCDESTROY, WM_DISPLAYCHANGE, WM_TIMER, WM_APP = 0x0082, 0x007E, 0x0113, 0x8000
WM_SETTINGCHANGE, WM_DPICHANGED, _SPI_SETWORKAREA = 0x001A, 0x02E0, 0x002F

_RegisterClassExW = funktion(_user32, "RegisterClassExW", w.ATOM, ctypes.POINTER(WNDCLASSEXW))
_CreateWindowExW = funktion(_user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
_DefWindowProcW = funktion(_user32, "DefWindowProcW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_SetWindowTextW = funktion(_user32, "SetWindowTextW", w.BOOL, w.HWND, w.LPCWSTR)
_DestroyWindow = funktion(_user32, "DestroyWindow", w.BOOL, w.HWND)
_LoadCursorW = funktion(_user32, "LoadCursorW", w.HANDLE, w.HINSTANCE, ctypes.c_void_p)
_GetMessageW = funktion(_user32, "GetMessageW", ctypes.c_int, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
_TranslateMessage = funktion(_user32, "TranslateMessage", w.BOOL, ctypes.POINTER(w.MSG))
_DispatchMessageW = funktion(_user32, "DispatchMessageW", LRESULT, ctypes.POINTER(w.MSG))
_PostMessageW = funktion(_user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_PostQuitMessage = funktion(_user32, "PostQuitMessage", None, ctypes.c_int)
_SetTimer = funktion(_user32, "SetTimer", ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p)
_KillTimer = funktion(_user32, "KillTimer", w.BOOL, w.HWND, ctypes.c_size_t)
_GetModuleHandleW = funktion(_kernel32, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)

ZEIGER_PFEIL, ZEIGER_HAND, ZEIGER_KREUZ = 32512, 32649, 32515


def bildschirme_anders(msg: int, wparam: int) -> bool:
    """WM_DISPLAYCHANGE meldet nur eine neue Auflösung. Vergrößerung und Taskleiste kommen als eigene Nachrichten."""
    return msg in (WM_DISPLAYCHANGE, WM_DPICHANGED) or msg == WM_SETTINGCHANGE and wparam == _SPI_SETWORKAREA


class Fenster:
    """Ein Win32-Fenster. Unterklassen überschreiben `nachricht`; None heißt: Windows soll sie wie üblich behandeln."""

    KLASSE = "ClipselFenster"
    ZEIGER = ZEIGER_PFEIL
    _klassen: dict[str, Any] = {}  # Klassenname -> Rückruf; er muss leben, solange es die Klasse gibt
    _alle: dict[int, "Fenster"] = {}
    _entsteht: Optional["Fenster"] = None

    def __init__(self, titel: str = "", stil: int = 0, zusatzstil: int = 0, x: int = 0, y: int = 0,
                 breite: int = 0, hoehe: int = 0, eltern: Optional[int] = None) -> None:
        self.hwnd = 0
        instanz = _GetModuleHandleW(None)
        if self.KLASSE not in Fenster._klassen:
            rueckruf = WNDPROC(_verteile)
            k = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), lpfnWndProc=rueckruf, hInstance=instanz,
                            hCursor=_LoadCursorW(None, self.ZEIGER), lpszClassName=self.KLASSE)
            if not _RegisterClassExW(ctypes.byref(k)):
                raise ctypes.WinError(ctypes.get_last_error())
            Fenster._klassen[self.KLASSE] = rueckruf
        Fenster._entsteht = self  # die ersten Nachrichten kommen, bevor CreateWindowEx zurückkehrt
        try:
            hwnd = _CreateWindowExW(zusatzstil, self.KLASSE, titel, stil, x, y, breite, hoehe, eltern, None, instanz, None)
        finally:
            Fenster._entsteht = None
        if not hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        return None

    def betitle(self, titel: str) -> None:
        """Auch ein Fenster ohne Titelleiste hat einen Titel: Screenreader lesen ihn vor."""
        if self.hwnd:
            _SetWindowTextW(self.hwnd, titel)

    def zerstoere(self) -> None:
        if self.hwnd:
            _DestroyWindow(self.hwnd)


def _verteile(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
    fenster = Fenster._alle.get(hwnd)
    if fenster is None and Fenster._entsteht is not None:
        fenster, Fenster._entsteht = Fenster._entsteht, None
        fenster.hwnd = hwnd
        Fenster._alle[hwnd] = fenster
    ergebnis = None
    if fenster is not None:
        try:
            ergebnis = fenster.nachricht(msg, wparam, lparam)
        except Exception:  # eine Ausnahme darf nicht durch Windows hindurch
            _log.exception("Fehler in der Fensternachricht 0x%04X", msg)
        if msg == WM_NCDESTROY:
            Fenster._alle.pop(hwnd, None)
            fenster.hwnd = 0
    return _DefWindowProcW(hwnd, msg, wparam, lparam) if ergebnis is None else ergebnis


class Schleife(Fenster):
    """Unsichtbares Fenster des Hauptthreads. Seine Nachrichten kommen auch an, während ein Dialog offen ist."""

    KLASSE = "ClipselSchleife"

    def __init__(self) -> None:
        self._auftraege: collections.deque[tuple[Callable[..., None], tuple[Any, ...]]] = collections.deque()
        self._uhren: dict[int, tuple[Callable[[], None], bool]] = {}
        self._naechste = 1
        self.bei_monitorwechsel: Callable[[], None] = lambda: None
        self.bei_abmeldung: Callable[[], None] = lambda: None  # muss fertig sein, wenn er zurückkehrt
        self.thread = threading.get_ident()
        super().__init__("Clipsel-Schleife")  # kein Nur-Nachrichten-Fenster: das bekäme keine Bildschirmwechsel mit

    def im_hauptthread(self, f: Callable[..., None], *werte: Any) -> None:
        """Aus jedem Thread erlaubt; `f` läuft später im Hauptthread, in der Reihenfolge der Aufrufe."""
        self._auftraege.append((f, werte))
        _PostMessageW(self.hwnd, WM_APP, 0, 0)

    def nach(self, sekunden: float, f: Callable[[], None]) -> int:
        """Ruft `f` einmal; gibt die Nummer für `stopp` zurück. Nur im Hauptthread."""
        return self._uhr(sekunden, f, True)

    def wiederhole(self, sekunden: float, f: Callable[[], None]) -> int:
        return self._uhr(sekunden, f, False)

    def _uhr(self, sekunden: float, f: Callable[[], None], einmal: bool) -> int:
        nummer, self._naechste = self._naechste, self._naechste + 1
        self._uhren[nummer] = (f, einmal)
        _SetTimer(self.hwnd, nummer, max(1, int(sekunden * 1000)), None)
        return nummer

    def stopp(self, nummer: int) -> None:
        """Unbekannte und abgelaufene Nummern sind erlaubt."""
        if self._uhren.pop(nummer, None):
            _KillTimer(self.hwnd, nummer)

    def laufe(self) -> None:
        nachricht = w.MSG()
        while _GetMessageW(ctypes.byref(nachricht), None, 0, 0) > 0:
            _TranslateMessage(ctypes.byref(nachricht))
            _DispatchMessageW(ctypes.byref(nachricht))

    def beende(self) -> None:
        _PostQuitMessage(0)

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        if msg == WM_APP:
            while self._auftraege:
                f, werte = self._auftraege.popleft()
                try:
                    f(*werte)
                except Exception:  # der nächste Auftrag soll trotzdem laufen
                    _log.exception("Fehler im Hauptthread")
            return 0
        if msg == WM_TIMER and wparam in self._uhren:
            f, einmal = self._uhren[wparam]
            if einmal:
                self.stopp(wparam)
            f()
            return 0
        if bildschirme_anders(msg, wparam):
            self.bei_monitorwechsel()
        elif msg == WM_ENDSESSION and wparam:
            self.bei_abmeldung()
        return None
