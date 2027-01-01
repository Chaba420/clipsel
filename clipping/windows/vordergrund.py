"""Welches Programm ist gerade vorn, und füllt es den Bildschirm? Fragt nur Windows nach Fenster und Prozess und greift nie in ihn ein.

Verlangt wird allein PROCESS_QUERY_LIMITED_INFORMATION, das auch der Task-Manager benutzt. Der Fenstertitel bleibt ungelesen.
"""
from __future__ import annotations

import ctypes
import logging
import ntpath
import os
import time
from ctypes import wintypes as w
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable, Optional

from ..flaeche import Flaeche
from . import bildschirm, lage
from .win32 import MONITORINFOEXW, dll, funktion

_log = logging.getLogger(__name__)
_user32, _kernel32, _version = dll("user32"), dll("kernel32"), dll("version")
_WNDENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
_EnumWindows = funktion(_user32, "EnumWindows", w.BOOL, _WNDENUMPROC, w.LPARAM)
_GetForegroundWindow = funktion(_user32, "GetForegroundWindow", w.HWND)
_GetWindowThreadProcessId = funktion(_user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
_GetClassNameW = funktion(_user32, "GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
_GetWindowLongW = funktion(_user32, "GetWindowLongW", w.LONG, w.HWND, ctypes.c_int)
_GetClientRect = funktion(_user32, "GetClientRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_ClientToScreen = funktion(_user32, "ClientToScreen", w.BOOL, w.HWND, ctypes.POINTER(w.POINT))
_IsWindowVisible = funktion(_user32, "IsWindowVisible", w.BOOL, w.HWND)
_IsZoomed = funktion(_user32, "IsZoomed", w.BOOL, w.HWND)
_MonitorFromWindow = funktion(_user32, "MonitorFromWindow", w.HMONITOR, w.HWND, w.DWORD)
_GetAncestor = funktion(_user32, "GetAncestor", w.HWND, w.HWND, w.UINT)
_GetLayeredWindowAttributes = funktion(_user32, "GetLayeredWindowAttributes", w.BOOL, w.HWND, ctypes.POINTER(w.COLORREF), ctypes.POINTER(ctypes.c_ubyte),
                                       ctypes.POINTER(w.DWORD))
_GetWindowDisplayAffinity = funktion(_user32, "GetWindowDisplayAffinity", w.BOOL, w.HWND, ctypes.POINTER(w.DWORD))
_GetMonitorInfoW = funktion(_user32, "GetMonitorInfoW", w.BOOL, w.HMONITOR, ctypes.POINTER(MONITORINFOEXW))
_GetWindowRgnBox = funktion(_user32, "GetWindowRgnBox", ctypes.c_int, w.HWND, ctypes.POINTER(w.RECT))
_FindWindowExW = funktion(_user32, "FindWindowExW", w.HWND, w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR)
_OpenProcess = funktion(_kernel32, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_CloseHandle = funktion(_kernel32, "CloseHandle", w.BOOL, w.HANDLE)
_QueryFullProcessImageNameW = funktion(_kernel32, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR,
                                       ctypes.POINTER(w.DWORD))
_GetFileVersionInfoSizeW = funktion(_version, "GetFileVersionInfoSizeW", w.DWORD, w.LPCWSTR, ctypes.POINTER(w.DWORD))
_GetFileVersionInfoW = funktion(_version, "GetFileVersionInfoW", w.BOOL, w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p)
_VerQueryValueW = funktion(_version, "VerQueryValueW", w.BOOL, ctypes.c_void_p, w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                           ctypes.POINTER(w.UINT))

_NUR_AUSKUNFT = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
_RAHMEN = "applicationframehost.exe"  # zeichnet das Fenster von Store-Apps, die App selbst ist ein anderer Prozess
# Desktop, Explorer und Teile der Oberfläche; Java und Python nennen nur sich selbst, nicht das Spiel
_NIE = {"explorer.exe", "searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "lockapp.exe",
        "textinputhost.exe", _RAHMEN, "clipsel.exe", "java.exe", "javaw.exe", "python.exe", "pythonw.exe"}
# Füllen den Bildschirm, ohne ein Programm im Vollbild zu sein: Alt+Tab, Startmenü, Sperrbildschirm, Bildschirmausschnitt
_NIE_VOLLBILD = {"explorer.exe", "searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe", "lockapp.exe",
                 "shellhost.exe", "logonui.exe", "textinputhost.exe",
                 # Einblendungen und Bildschirmfotos: Sie liegen über allem, und zu sehen ist, was darunter ist
                 "screenclippinghost.exe", "screensketch.exe", "snippingtool.exe", "sharex.exe", "greenshot.exe", "lightshot.exe", "flameshot.exe",
                 "gamebar.exe", "nvidia overlay.exe", "nvidia share.exe", "amdow.exe", "amdrsserv.exe"}
# Ohne Fokus liegen sie nur über dem Spiel und gehören dazu: Overlays, die immer da sind, Benachrichtigungen und der Lautstärkeregler
_EINBLENDUNG = {"gamebar.exe", "nvidia overlay.exe", "nvidia share.exe", "amdow.exe", "amdrsserv.exe", "shellexperiencehost.exe", "shellhost.exe"}
# Eingabehilfen: Bildschirmtastatur, Lupe, Untertitel, Sprachsteuerung. Manche spielen nur mit ihnen, und sie liegen dauernd über dem Spiel
_HILFEN = {"osk.exe", "tabtip.exe", "magnify.exe", "livecaptions.exe", "voiceaccess.exe"}
_TITELLEISTE, _RAND, _OHNE_KNOPF = 0x00C00000, 0x00040000, 0x80  # WS_CAPTION, WS_THICKFRAME, WS_EX_TOOLWINDOW
_KLICKS_GEHEN_DURCH, _EBENE, _NIE_AKTIV = 0x20, 0x80000, 0x08000000  # WS_EX_TRANSPARENT, WS_EX_LAYERED, WS_EX_NOACTIVATE
_IMMER_VORN, _OHNE_BILDSPEICHER = 0x8, 0x200000  # WS_EX_TOPMOST, WS_EX_NOREDIRECTIONBITMAP: So zeichnen neuere Overlays durchsichtig, ohne eine Ebene zu sein
_KAUM_ZU_SEHEN = 3  # Deckkraft von 255; ganz durchsichtige Fenster bekämen keine Klicks, deshalb nehmen manche Programme 1
_NICHT_IM_BILD = 0x11  # WDA_EXCLUDEFROMCAPTURE
_STORE_APP = "ApplicationFrameWindow"
_DESKTOP, _TASKLEISTE = {"Progman", "WorkerW"}, {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
_STREIFEN = 4  # Bildpunkte; so viel darf von einem Fenster hereinragen, etwa von einer ausgeblendeten Taskleiste
_griffe: dict[str, int] = {}  # Name eines Bildschirms (leer: der Hauptbildschirm) -> HMONITOR beim letzten Blick
_im_weg = ""  # was zuletzt über einem Bildschirm lag, für das Protokoll


def merke_vorn(art: str = "fenster", bereich: Optional[list[int]] = None) -> Callable[[], str]:
    """Hält das Fenster sofort fest; Prozess und Datei liest erst der Rückgabewert, das kann etwas dauern.

    Zeigt der aufgenommene Bildschirm ein Programm im Vollbild, zählt es, auch wenn der Fokus gerade nebenan in einem Chat liegt."""
    vorn = _GetForegroundWindow()
    ziel = _ziel(art, bereich) if art != "fenster" else None
    hwnd = ziel and _vollbild_zu_sehen(ziel, vorn or 0) or vorn
    return lambda: programm(hwnd) if hwnd else ""


def vollbild_vorn(_schirm: object, art: str, bereich: Optional[list[int]], fenster: Optional[Flaeche] = None) -> bool:
    """Ist auf dem Bildschirm dieser Quelle zuoberst ein Programm im Vollbild oder randlosen Vollbild zu sehen?

    Der Fokus darf auf einem anderen Bildschirm liegen. Bei „Aktives Fenster“ zählt nur das vorn, und wird mit `fenster` schon eines
    aufgenommen, nur dieses: Ein anderes wäre im Clip nicht zu sehen."""
    vorn = _GetForegroundWindow()
    if art != "fenster":
        ziel = _ziel(art, bereich)
        return ziel is not None and _oben_ist_vollbild(ziel, vorn or 0)
    if not vorn:  # mitten in einem Wechsel gibt es kurz keines
        time.sleep(0.02)
        vorn = _GetForegroundWindow()
    if not vorn or fenster is not None and vorn != getattr(fenster, "hwnd", 0):
        return False
    ziel = _lies_monitor(_MonitorFromWindow(vorn, bildschirm.MONITOR_DEFAULTTONEAREST))
    return ziel is not None and _ist_vollbild(vorn, ziel, True)


@dataclass(frozen=True)
class _Ziel:
    """Der Bildschirm, von dem aufgenommen wird."""
    griff: int
    name: str
    haupt: bool
    flaeche: Flaeche
    taskleiste: bool  # sie nimmt dort Platz weg


def _lies_monitor(griff: Optional[int]) -> Optional[_Ziel]:
    info = MONITORINFOEXW(cbSize=ctypes.sizeof(MONITORINFOEXW))
    if not griff or not _GetMonitorInfoW(griff, ctypes.byref(info)):
        return None
    r, a = info.rcMonitor, info.rcWork
    return _Ziel(griff, info.szDevice.removeprefix("\\\\.\\"), bool(info.dwFlags & bildschirm.MONITORINFOF_PRIMARY),
                 bildschirm.als_flaeche(r), (a.left, a.top, a.right, a.bottom) != (r.left, r.top, r.right, r.bottom))


def _ziel(art: str, bereich: Optional[list[int]]) -> Optional[_Ziel]:
    if art == "bereich":
        return _lies_monitor(bildschirm.monitor_zu(bereich, bildschirm._monitore())) if bereich else None
    name = art.partition(":")[2]
    ziel = _lies_monitor(_griffe.get(name))  # der vom letzten Blick; alle aufzuzählen dauert länger als der ganze übrige Blick
    if ziel is None or not (ziel.name == name if name else ziel.haupt):  # umgesteckt
        _griffe[name] = next((griff for griff, m in bildschirm._monitore() if (m.name == name if name else m.haupt)), 0)
        ziel = _lies_monitor(_griffe[name])
    return ziel


def _oben_ist_vollbild(ziel: _Ziel, vorn: int) -> bool:
    """Geht die Fenster von oben nach unten durch. Das erste, das auf diesem Bildschirm etwas zeigt, entscheidet; harmlose zählen nicht."""
    voll, davor, nur_mit_fokus = 0, [], False

    def sieh_an(hwnd: int, _wert: int) -> int:
        nonlocal voll, nur_mit_fokus
        if not _IsWindowVisible(hwnd) or not _liegt_auf(hwnd, ziel) or _harmlos(hwnd, vorn):  # die meisten sind versteckt
            return 1
        if _ist_vollbild(hwnd, ziel, hwnd == vorn):
            voll = hwnd
            return 0
        if _klasse(hwnd) in _TASKLEISTE or hwnd != vorn and (_ist_schleier(hwnd, ziel) or _dateiname(hwnd, _prozess(hwnd)) in _HILFEN):
            nur_mit_fokus = True
            return 1
        davor.append(hwnd)
        return int(_GetAncestor(hwnd, 3) != hwnd)  # GA_ROOTOWNER: Gehört es zu einem anderen, ist es vielleicht ein Menü des Spiels
    _EnumWindows(_WNDENUMPROC(sieh_an), 0)  # nur Fenster von Programmen, Startmenü und Suche nennt erst der Fokus
    if voll:
        davor = [h for h in davor if _GetAncestor(h, 3) != voll]
        if vorn and vorn != voll and _liegt_auf(vorn, ziel) and _klasse(vorn) not in _DESKTOP:  # der Desktop reicht über alle Bildschirme
            davor.append(vorn)
    elif davor and davor[0] != vorn and vorn and _ist_vollbild(vorn, ziel, True):
        _merke_im_weg(davor[0])
    return bool(voll) and not davor and (vorn == voll or not nur_mit_fokus)  # mit dem Spiel vorn weicht die Taskleiste von selbst


def _vollbild_zu_sehen(ziel: _Ziel, vorn: int) -> int:
    """Das Programm im Vollbild auf diesem Bildschirm, auch wenn etwas Kleineres darüber liegt; 0, wenn dort keines zu sehen ist."""
    if vorn and _ist_vollbild(vorn, ziel, True):
        return vorn
    voll = 0

    def sieh_an(hwnd: int, _wert: int) -> int:
        nonlocal voll
        if not _IsWindowVisible(hwnd) or not _liegt_auf(hwnd, ziel) or _harmlos(hwnd, vorn):
            return 1
        if _ist_vollbild(hwnd, ziel, False):
            voll = hwnd
            return 0
        f = bildschirm._rahmen(hwnd)
        return int(not _IsZoomed(hwnd) and (f is None or not f.deckt(ziel.flaeche)))  # sonst ist nichts darunter zu sehen
    _EnumWindows(_WNDENUMPROC(sieh_an), 0)
    return voll


def _merke_im_weg(hwnd: int) -> None:
    """Hält etwas den Puffer an, obwohl das Spiel den Fokus hat, soll das Protokoll sagen, was."""
    global _im_weg
    neu = f"{_dateiname(hwnd, _prozess(hwnd))} ({_klasse(hwnd)})"
    if neu != _im_weg:
        _im_weg = neu
        _log.info("Der Puffer ruht, denn über dem Vollbild liegt ein Fenster von %s", neu)


def _liegt_auf(hwnd: int, ziel: _Ziel) -> bool:
    """Ist auf diesem Bildschirm etwas von dem Fenster zu sehen, soweit es nicht verdeckt ist?"""
    if not _ragt_hinein(_aussen(hwnd), ziel):
        return False
    if _IsZoomed(hwnd) and _MonitorFromWindow(hwnd, bildschirm.MONITOR_DEFAULTTONEAREST) != ziel.griff:
        return False  # Windows schneidet ein maximiertes am Rand seines Bildschirms ab
    f = bildschirm._rahmen(hwnd)
    if f is None or not _ragt_hinein(f, ziel) or not bildschirm._sichtbar(hwnd):
        return False
    art, gebiet = _gebiet(hwnd)
    return art == 0 or _ragt_hinein(gebiet, ziel)


def _ragt_hinein(f: Flaeche, ziel: _Ziel) -> bool:
    teil = ziel.flaeche.schnitt(f.x, f.y, f.breite, f.hoehe)
    return teil is not None and min(teil.breite, teil.hoehe) > _STREIFEN


def _gebiet(hwnd: int) -> tuple[int, Flaeche]:
    """(Art, Umriss) des Teils, den das Programm von seinem Fenster zeigt; 0: alles, 1: nichts, 2: ein Rechteck, 3: etwas mit Lücken."""
    r = w.RECT()
    art, f = _GetWindowRgnBox(hwnd, ctypes.byref(r)), _aussen(hwnd)
    return art, Flaeche(f.x + r.left, f.y + r.top, r.right - r.left, r.bottom - r.top)


def _harmlos(hwnd: int, vorn: int) -> bool:
    """Zeigt das Fenster sicher nichts, was nicht zum Spiel gehört? Mit Fokus nie, dann arbeitet gerade jemand darin."""
    if hwnd == vorn:
        return False
    stil, deckkraft, wirkt, schutz = _GetWindowLongW(hwnd, -20), ctypes.c_ubyte(255), w.DWORD(), w.DWORD()
    if stil & _EBENE:
        if stil & _KLICKS_GEHEN_DURCH:
            return True  # so liegen nur Einblendungen über einem Spiel
        if _GetLayeredWindowAttributes(hwnd, None, ctypes.byref(deckkraft), ctypes.byref(wirkt)) and wirkt.value & 2 and deckkraft.value <= _KAUM_ZU_SEHEN:
            return True  # LWA_ALPHA
    if _GetWindowDisplayAffinity(hwnd, ctypes.byref(schutz)) and schutz.value == _NICHT_IM_BILD:
        return True
    nummer = _prozess(hwnd)
    if nummer == os.getpid():
        return bool(stil & _NIE_AKTIV)  # Marke und Clip-Fenster; das Hauptfenster wäre im Clip zu sehen
    return _dateiname(hwnd, nummer) in _EINBLENDUNG


def _ist_schleier(hwnd: int, ziel: _Ziel) -> bool:
    """Deckt es den ganzen Bildschirm, während der Fokus im Spiel darunter liegt, ist es durchsichtig, sonst sähe der Spieler nichts mehr.
    Ohne das hielte jedes Overlay, das seine Klicks selbst sortiert, den Puffer dauerhaft an. Alt+Tab und Bildschirmfotos zählen nicht."""
    f = bildschirm._rahmen(hwnd)
    return (f is not None and f.deckt(ziel.flaeche) and _vielleicht_durchsichtig(hwnd) and _klasse(hwnd) not in bildschirm.FLAECHIG | bildschirm.UMSCHALTER
            and not _nie_vollbild(hwnd, _prozess(hwnd)))


def _ist_vollbild(hwnd: int, ziel: _Ziel, vorn: bool) -> bool:
    """Das Billigste zuerst, denn der Motor fragt fünfmal je Sekunde."""
    f, monitor = bildschirm._rahmen(hwnd), ziel.flaeche  # von DWM und damit in echten Bildpunkten, auch wenn Windows ein altes Spiel vergrößert
    # DWM lässt den unsichtbaren Greifrand weg, etwa 7 Punkte je Seite. Ein Spiel im exklusiven Vollbild, das seinen Rahmen behält, wirkte zu klein
    if f is None or not (f.deckt(monitor) or vorn and _aussen(hwnd).deckt(monitor) and lage._spiel_hat_den_bildschirm()) or not bildschirm._sichtbar(hwnd):
        return False
    klasse, zusatz = _klasse(hwnd), _GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
    if klasse in bildschirm.FLAECHIG or klasse in bildschirm.UMSCHALTER or _nie_vollbild(hwnd, _prozess(hwnd)):
        return False
    if zusatz & _OHNE_KNOPF:  # ein Spiel hat seinen Knopf in der Taskleiste, eine Einblendung nicht
        return False
    if not vorn and (zusatz & _NIE_AKTIV or _vielleicht_durchsichtig(hwnd)):
        return False  # hinter einer Einblendung, die niemand erkennt, läge sonst auf Dauer der Desktop
    art, gebiet = _gebiet(hwnd)
    if art and (art == 3 and not vorn or not gebiet.deckt(monitor)):
        return False  # daneben wäre der Desktop zu sehen
    innen = _FindWindowExW(hwnd, None, "Windows.UI.Core.CoreWindow", None) if klasse == _STORE_APP else None
    if innen and _nie_vollbild(innen, _prozess(innen)):
        return False
    stil, maximiert = _GetWindowLongW(hwnd, -16), bool(_IsZoomed(hwnd))  # GWL_STYLE
    if stil & _TITELLEISTE != _TITELLEISTE and not (maximiert and stil & _RAND and not ziel.taskleiste):
        return True  # auch der Browser legt im Vollbild Titelleiste und Rand ab
    # Ein gewöhnliches Fenster füllt den Bildschirm, wenn sich die Taskleiste ausblendet oder dort keine ist. Es gibt drei Ausnahmen
    if klasse == _STORE_APP:  # Store-Apps behalten ihre Titelleiste vielleicht; maximiert ließen sie die Taskleiste frei
        return not maximiert or ziel.taskleiste
    # ein Spiel, dessen Titelleiste außerhalb liegt, und ältere im exklusiven Vollbild
    return not maximiert and (_inhalt(hwnd).deckt(monitor) or vorn and lage._spiel_hat_den_bildschirm())


def _vielleicht_durchsichtig(hwnd: int) -> bool:
    """Bei Fenstern, die jeden Bildpunkt einzeln mischen, gibt Windows keine Auskunft."""
    zusatz, deckkraft, wirkt = _GetWindowLongW(hwnd, -20), ctypes.c_ubyte(), w.DWORD()
    if zusatz & _EBENE:
        return not _GetLayeredWindowAttributes(hwnd, None, ctypes.byref(deckkraft), ctypes.byref(wirkt)) or wirkt.value != 2 or deckkraft.value != 255
    # Auch manche Spiele kommen ohne Bildspeicher aus, sie liegen aber nicht immer vorn. Store-Apps haben von Windows selbst so ein Fenster
    return bool(zusatz & _OHNE_BILDSPEICHER and zusatz & _IMMER_VORN) and _klasse(hwnd) != _STORE_APP


def _klasse(hwnd: int) -> str:
    text = ctypes.create_unicode_buffer(256)
    _GetClassNameW(hwnd, text, 256)
    return text.value


def _aussen(hwnd: int) -> Flaeche:
    """Das Fenster samt unsichtbarem Greifrand."""
    r = w.RECT()
    bildschirm._GetWindowRect(hwnd, ctypes.byref(r))
    return bildschirm.als_flaeche(r)


def _inhalt(hwnd: int) -> Flaeche:
    """Wo das Fenster ohne Titelleiste und Rand liegt."""
    r, ecke = w.RECT(), w.POINT()
    _GetClientRect(hwnd, ctypes.byref(r))
    _ClientToScreen(hwnd, ctypes.byref(ecke))
    return Flaeche(ecke.x, ecke.y, r.right, r.bottom)


@lru_cache(64)
def _dateiname(_hwnd: int, nummer: int) -> str:
    """Je Fenster nur einmal nachgesehen."""
    return ntpath.basename(_datei(nummer)).lower()


def _nie_vollbild(hwnd: int, nummer: int) -> bool:
    datei = _dateiname(hwnd, nummer)
    return nummer == os.getpid() or datei in _NIE_VOLLBILD or datei.endswith(".scr") or datei.startswith("powertoys.")


def programm(hwnd: int) -> str:
    """Beschreibung des Programms, zu dem das Fenster gehört, sonst sein Dateiname; leer, wenn es nicht zählt."""
    nummer = _prozess(hwnd)
    pfad = _datei(nummer)
    if ntpath.basename(pfad).lower() == _RAHMEN:
        innen = _FindWindowExW(hwnd, None, "Windows.UI.Core.CoreWindow", None)
        pfad = _datei(_prozess(innen)) if innen else ""
    datei = ntpath.basename(pfad)
    if not datei or nummer == os.getpid() or datei.lower() in _NIE:
        return ""
    return _beschreibung(pfad).strip() or datei


def _prozess(hwnd: int) -> int:
    nummer = w.DWORD()
    _GetWindowThreadProcessId(hwnd, ctypes.byref(nummer))
    return nummer.value


def _datei(nummer: int) -> str:
    griff = _OpenProcess(_NUR_AUSKUNFT, False, nummer) if nummer else None
    if not griff:
        return ""  # verweigert: dann eben ohne Namen
    try:
        laenge = w.DWORD(32768)
        text = ctypes.create_unicode_buffer(laenge.value)
        return text.value if _QueryFullProcessImageNameW(griff, 0, text, ctypes.byref(laenge)) else ""
    finally:
        _CloseHandle(griff)


def _beschreibung(pfad: str) -> str:
    """„FileDescription“ aus den Versionsangaben der Datei; leer, wenn sie keine hat."""
    groesse = _GetFileVersionInfoSizeW(pfad, None)
    if not groesse:
        return ""
    daten = ctypes.create_string_buffer(groesse)
    if not _GetFileVersionInfoW(pfad, 0, groesse, daten):
        return ""
    zeiger, laenge = ctypes.c_void_p(), w.UINT()

    def hole(name: str) -> bool:
        return bool(_VerQueryValueW(daten, name, ctypes.byref(zeiger), ctypes.byref(laenge)) and zeiger.value and laenge.value)
    sprachen = []
    if hole("\\VarFileInfo\\Translation"):
        worte = (w.WORD * (laenge.value // 2)).from_address(zeiger.value or 0)
        sprachen = [f"{worte[i]:04x}{worte[i + 1]:04x}" for i in range(0, len(worte) - 1, 2)]
    for sprache in dict.fromkeys(sprachen + ["040904b0", "040904e4", "000004b0"]):  # manche Dateien geben die Sprache falsch an
        if hole(f"\\StringFileInfo\\{sprache}\\FileDescription"):
            text = ctypes.wstring_at(zeiger.value or 0, laenge.value).split("\0")[0].strip()
            if text:
                return text
    return ""
