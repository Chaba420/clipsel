"""Bildschirme und aktives Fenster über Win32 abfragen, mit den DXGI-Nummern für die Aufnahme."""
from __future__ import annotations

import ctypes
import logging
import ntpath
import os
from ctypes import wintypes as w
from dataclasses import dataclass
from typing import Callable, Optional

from ..flaeche import Flaeche, Monitor
from ..gemeinsam import MIN_B, MIN_H
from .win32 import GUID, MONITORINFOEXW, Com, dll, funktion, pruefe

_log = logging.getLogger(__name__)
_user32, _dwmapi, _dxgi = dll("user32"), dll("dwmapi"), dll("dxgi")

_MONITORENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
_EnumDisplayMonitors = funktion(_user32, "EnumDisplayMonitors", w.BOOL, w.HDC, ctypes.POINTER(w.RECT), _MONITORENUMPROC, w.LPARAM)
_GetMonitorInfoW = funktion(_user32, "GetMonitorInfoW", w.BOOL, w.HMONITOR, ctypes.POINTER(MONITORINFOEXW))
_MonitorFromWindow = funktion(_user32, "MonitorFromWindow", w.HMONITOR, w.HWND, w.DWORD)
_GetForegroundWindow = funktion(_user32, "GetForegroundWindow", w.HWND)
_GetWindowThreadProcessId = funktion(_user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
_GetClassNameW = funktion(_user32, "GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
_IsWindowVisible = funktion(_user32, "IsWindowVisible", w.BOOL, w.HWND)
_IsWindow = funktion(_user32, "IsWindow", w.BOOL, w.HWND)
_IsIconic = funktion(_user32, "IsIconic", w.BOOL, w.HWND)
_GetWindowRect = funktion(_user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_GetClientRect = funktion(_user32, "GetClientRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_DwmGetWindowAttribute = funktion(_dwmapi, "DwmGetWindowAttribute", ctypes.c_long, w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD)
_CreateDXGIFactory1 = funktion(_dxgi, "CreateDXGIFactory1", ctypes.c_long, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))

MONITORINFOF_PRIMARY, MONITOR_DEFAULTTONEAREST = 1, 2
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
_NICHT_GEDREHT = 1  # DXGI_MODE_ROTATION_IDENTITY; 0 heißt „nicht angegeben“
# Desktop und Taskleiste sind keine Fenster: sonst würde „fenster“ den ganzen Bildschirm aufnehmen
FLAECHIG = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
UMSCHALTER = {"MultitaskingViewFrame", "XamlExplorerHostIslandWindow"}  # Alt+Tab und Taskansicht unter Windows 10 und 11
# Startmenü, Suche und Info-Center liegen als solches Fenster über allem. Ein Spiel aus dem Store könnte auch eines haben, deshalb zählt die Datei
_KERNFENSTER = "Windows.UI.Core.CoreWindow"
_OBERFLAECHE = {"startmenuexperiencehost.exe", "searchhost.exe", "searchapp.exe", "shellexperiencehost.exe", "lockapp.exe"}

Zuordnung = dict[int, tuple[int, int]]  # HMONITOR -> (Adapter, Ausgang); Ausgang -1: nichts für `ddagrab`


@dataclass(frozen=True, eq=False)
class Windowsflaeche(Flaeche):
    art: str = "bildschirm"  # „bildschirm“, „fenster“ oder „bereich“
    hmonitor: int = 0
    hwnd: int = 0
    adapter: int = -1
    ausgang: int = -1
    links: int = 0
    oben: int = 0
    name: str = ""
    rechts: int = 0  # so viel bleibt auf dem Monitor rechts und unten übrig; bei Fenstern immer 0
    unten: int = 0

    def _schluessel(self) -> tuple:
        if self.art == "fenster":  # Verschieben darf die Aufnahme nicht neu starten
            return self.art, self.hwnd, self.breite, self.hoehe
        return (self.art, self.x, self.y, self.breite, self.hoehe, self.hmonitor, self.hwnd, self.adapter, self.ausgang,
                self.links, self.oben, self.name, self.rechts, self.unten)

    def __eq__(self, anderes: object) -> bool:
        if not isinstance(anderes, Windowsflaeche):
            return NotImplemented
        return self._schluessel() == anderes._schluessel()

    def __hash__(self) -> int:
        return hash(self._schluessel())


class _AUSGANG(ctypes.Structure):  # DXGI_OUTPUT_DESC
    _fields_ = [("DeviceName", w.WCHAR * 32), ("DesktopCoordinates", w.RECT), ("AttachedToDesktop", w.BOOL),
                ("Rotation", ctypes.c_int), ("Monitor", w.HMONITOR)]


def _kinder(eltern: Com, methode: int):
    """(Nummer, Objekt) über EnumAdapters1 oder EnumOutputs, bis DXGI „nicht gefunden“ meldet."""
    nummer = 0
    while True:
        neu = ctypes.c_void_p()
        if eltern.rufe(methode, [w.UINT, ctypes.POINTER(ctypes.c_void_p)], nummer, ctypes.byref(neu)) < 0:
            return
        kind = Com(neu)
        try:
            yield nummer, kind
        finally:
            kind.frei()
        nummer += 1


def lies_dxgi() -> Zuordnung:
    zeiger = ctypes.c_void_p()
    iid = GUID("770aae78-f26f-4dba-a829-253c83d1b387")  # IDXGIFactory1
    pruefe(_CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(zeiger)), "CreateDXGIFactory1")
    fabrik, zuordnung = Com(zeiger), {}
    try:
        for adapter, a in _kinder(fabrik, 12):
            for ausgang, o in _kinder(a, 7):
                d = _AUSGANG()
                if o.rufe(7, [ctypes.POINTER(_AUSGANG)], ctypes.byref(d)) >= 0:
                    # Gedreht bekäme `ddagrab` das Bild auf der Seite liegend („Rotating the desktop image“ bei Microsoft): ohne Ausgang nimmt es niemand
                    zuordnung[d.Monitor] = (adapter, ausgang if d.Rotation <= _NICHT_GEDREHT else -1)
    finally:
        fabrik.frei()
    return zuordnung


def als_flaeche(r: w.RECT) -> Flaeche:
    return Flaeche(r.left, r.top, r.right - r.left, r.bottom - r.top)


def _monitore() -> list[tuple[int, Monitor]]:
    """(HMONITOR, Monitor), der Hauptbildschirm zuerst; immer frisch gefragt."""
    alle: list[tuple[int, Monitor]] = []

    def nimm(griff: int, _dc: int, _rechteck: object, _wert: int) -> int:
        info = MONITORINFOEXW(cbSize=ctypes.sizeof(MONITORINFOEXW))
        if _GetMonitorInfoW(griff, ctypes.byref(info)):
            alle.append((griff, Monitor(info.szDevice.removeprefix("\\\\.\\"), bool(info.dwFlags & MONITORINFOF_PRIMARY),
                                        als_flaeche(info.rcMonitor))))
        return 1

    _EnumDisplayMonitors(None, None, _MONITORENUMPROC(nimm), 0)
    return sorted(alle, key=lambda m: not m[1].haupt)


def monitor_zu(bereich: list[int], alle: list[tuple[int, Monitor]]) -> int:
    """Der HMONITOR mit dem größten Teil dieses Bereichs, nur von ihm wird aufgenommen; 0, wenn er nirgends liegt."""
    teile = [(teil.breite * teil.hoehe, griff) for griff, m in alle if (teil := m.flaeche.schnitt(*bereich))]
    return max(teile, key=lambda t: t[0], default=(0, 0))[1]


def _rahmen(hwnd: int) -> Optional[Flaeche]:
    """Lage und Maße ohne Schatten."""
    r = w.RECT()
    if _DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        if not _GetWindowRect(hwnd, ctypes.byref(r)):
            return None
    return als_flaeche(r)


def innenmass(f: Windowsflaeche) -> Flaeche:
    """Das Fenster ohne Rahmen und Titelleiste, so wie `gfxcapture` es liefert; notfalls die ganze Fläche."""
    r = w.RECT()
    if f.hwnd and _GetClientRect(f.hwnd, ctypes.byref(r)) and r.right > 0 and r.bottom > 0:
        return Flaeche(f.x, f.y, r.right, r.bottom)
    return f


def _sichtbar(hwnd: int) -> bool:
    """Falsch auch für geschlossene, minimierte und auf andere virtuelle Desktops gelegte Fenster."""
    if not _IsWindowVisible(hwnd) or _IsIconic(hwnd):
        return False
    versteckt = w.DWORD()
    hr = _DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(versteckt), ctypes.sizeof(versteckt))
    return hr != 0 or not versteckt.value


def _gehoert_zu_windows(klasse: str, prozess: int) -> bool:
    if klasse != _KERNFENSTER:
        return klasse in FLAECHIG or klasse in UMSCHALTER
    from . import vordergrund  # erst hier, denn es darf selbst dieses Modul benutzen
    return ntpath.basename(vordergrund._datei(prozess)).lower() in _OBERFLAECHE


class Bildschirm:
    def __init__(self, zuordnung: Callable[[], Zuordnung] = lies_dxgi) -> None:
        """`zuordnung` ist nur für Proben anders."""
        self._lies_zuordnung = zuordnung
        self._zuordnung: Zuordnung = {}
        self._stand: Optional[list[tuple[int, Monitor]]] = None  # Monitore, zu denen die Zuordnung gehört
        self._eigen = os.getpid()
        self._vordergrund: Callable[[], Optional[int]] = _GetForegroundWindow
        self._zuletzt: Optional[int] = None  # letztes fremdes Fenster im Vordergrund

    def monitore(self) -> list[Monitor]:
        return [m for _, m in _monitore()]

    def _nummern(self, alle: list[tuple[int, Monitor]], griff: int) -> tuple[int, int]:
        if alle != self._stand:
            try:
                self._zuordnung, self._stand = self._lies_zuordnung(), alle
            except OSError:  # beim nächsten Mal wieder versuchen
                _log.warning("DXGI-Zuordnung nicht lesbar", exc_info=True)
                self._zuordnung, self._stand = {}, None
        return self._zuordnung.get(griff, (-1, -1))

    def _flaeche(self, art: str, f: Flaeche, griff: int, alle: list[tuple[int, Monitor]], hwnd: int = 0) -> Optional[Windowsflaeche]:
        monitor = dict(alle).get(griff)
        breite, hoehe = f.breite // 2 * 2, f.hoehe // 2 * 2
        if monitor is None or breite < MIN_B or hoehe < MIN_H:
            return None
        adapter, ausgang = self._nummern(alle, griff)
        m, links, oben = monitor.flaeche, f.x - monitor.flaeche.x, f.y - monitor.flaeche.y
        rechts, unten = (0, 0) if art == "fenster" else (m.breite - links - breite, m.hoehe - oben - hoehe)
        return Windowsflaeche(f.x, f.y, breite, hoehe, art, griff, hwnd, adapter, ausgang, links, oben, monitor.name, rechts, unten)

    def _fremdes_fenster(self) -> Optional[int]:
        """Das Fenster vorn; ist es ein eigenes oder eines der Oberfläche von Windows, das letzte fremde."""
        hwnd = self._vordergrund()
        if hwnd:  # keines gibt es kurz während eines Fensterwechsels
            prozess = w.DWORD()
            _GetWindowThreadProcessId(hwnd, ctypes.byref(prozess))
            klasse = ctypes.create_unicode_buffer(256)
            _GetClassNameW(hwnd, klasse, 256)
            if prozess.value != self._eigen and not _gehoert_zu_windows(klasse.value, prozess.value):
                if not _sichtbar(hwnd):
                    return None
                self._zuletzt = hwnd
                return hwnd
        return self._zuletzt if self._zuletzt and _sichtbar(self._zuletzt) else None

    def aktives_fenster(self) -> Optional[Windowsflaeche]:
        return self._fensterflaeche(self._fremdes_fenster())

    def gibt_es(self, alt: Windowsflaeche) -> bool:
        """Ist das aufgenommene Fenster noch offen?"""
        return bool(_IsWindow(alt.hwnd))

    def wieder(self, alt: Windowsflaeche) -> Optional[Windowsflaeche]:
        """Dasselbe Fenster noch einmal, egal welches jetzt vorn ist; None, solange es nicht zu sehen ist."""
        return self._fensterflaeche(alt.hwnd if _sichtbar(alt.hwnd) else None)

    def _fensterflaeche(self, hwnd: Optional[int]) -> Optional[Windowsflaeche]:
        """Nicht auf den Monitor beschnitten: aufgenommen wird das Fenster selbst, sein Maß hängt nicht von der Lage ab."""
        f = _rahmen(hwnd) if hwnd else None
        if hwnd is None or f is None:
            return None
        alle = _monitore()
        griff = _MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        monitor = dict(alle).get(griff)
        if monitor is not None:
            m = monitor.flaeche
            if f.x <= m.x and f.y <= m.y and f.x + f.breite >= m.x + m.breite and f.y + f.hoehe >= m.y + m.hoehe:
                f = m  # Vollbild: ein überstehender Rand gehört nicht dazu
        return self._flaeche("fenster", f, griff, alle, hwnd)

    def _bereich(self, bereich: list[int]) -> Optional[Windowsflaeche]:
        alle = _monitore()
        griff = monitor_zu(bereich, alle)
        if not griff:
            return None
        m = dict(alle)[griff].flaeche
        teil = m.schnitt(*bereich)
        assert teil is not None
        dx, dy = (teil.x - m.x) % 2, (teil.y - m.y) % 2  # auf dem Monitor gerade Lage, nach innen gerundet
        return self._flaeche("bereich", Flaeche(teil.x + dx, teil.y + dy, teil.breite - dx, teil.hoehe - dy), griff, alle)

    def schliesse(self) -> None:
        self._zuordnung, self._stand, self._zuletzt = {}, None, None

    def quelle(self, art: str, bereich: Optional[list[int]]) -> Optional[Windowsflaeche]:
        """Die aufzunehmende Fläche; None, wenn es sie gerade nicht gibt."""
        if art == "fenster":
            return self.aktives_fenster()
        if art == "bereich":
            return self._bereich(bereich) if bereich else None
        alle = _monitore()
        name = art.partition(":")[2]
        passend = [e for e in alle if (e[1].name == name if name else e[1].haupt)] or ([] if name else alle[:1])
        return self._flaeche("bildschirm", passend[0][1].flaeche, passend[0][0], alle) if passend else None
