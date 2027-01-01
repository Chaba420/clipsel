"""Das Symbol neben der Uhr: Klick öffnet das Fenster, Rechtsklick zeigt ein Menü, der Kurzhinweis nennt den Zustand."""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes as w
from pathlib import Path
from typing import Any, Callable, NamedTuple, Optional

from .. import NAME
from ..sprache import t
from .schleife import WM_CLOSE, WM_DESTROY, Fenster, Schleife, bildschirme_anders
from .win32 import GUID, dll, funktion

_log = logging.getLogger(__name__)

_WM_NULL, _WM_CONTEXTMENU, _WM_USER = 0x0000, 0x007B, 0x0400
WM_SYMBOL = 0x8001  # WM_APP + 1: so meldet Windows, was am Symbol geschieht
KLICK, TASTENKLICK = _WM_USER, _WM_USER + 1  # NIN_SELECT, NIN_KEYSELECT
_ANLEGEN, _AENDERN, _ENTFERNEN, _FASSUNG = 0, 1, 2, 4  # NIM_…
_MIT_NACHRICHT, _MIT_BILD, _MIT_TEXT, _MIT_HINWEIS, _MIT_KURZHINWEIS = 0x01, 0x02, 0x04, 0x10, 0x80  # NIF_…
_EIGENES_BILD = 4  # NIIF_USER
_TRENNLINIE, _GRAU = 0x800, 0x1  # MF_…
_NUR_ANTWORT, _RECHTSBUENDIG = 0x0100 | 0x0080 | 0x0002, 0x0008  # TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON
_ERSTE_PAUSE, _LAENGSTE_PAUSE = 2.0, 60.0


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT), ("uCallbackMessage", w.UINT),
                ("hIcon", w.HICON), ("szTip", w.WCHAR * 128), ("dwState", w.DWORD), ("dwStateMask", w.DWORD),
                ("szInfo", w.WCHAR * 256), ("uVersion", w.UINT), ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", w.HICON)]


_user32 = dll("user32")
_Shell_NotifyIconW = funktion(dll("shell32"), "Shell_NotifyIconW", w.BOOL, w.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
_RegisterWindowMessageW = funktion(_user32, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)
_ChangeWindowMessageFilterEx = funktion(_user32, "ChangeWindowMessageFilterEx", w.BOOL, w.HWND, w.UINT, w.DWORD, ctypes.c_void_p)
_FindWindowW = funktion(_user32, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
_PostMessageW = funktion(_user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_SetForegroundWindow = funktion(_user32, "SetForegroundWindow", w.BOOL, w.HWND)
_GetDpiForWindow = funktion(_user32, "GetDpiForWindow", w.UINT, w.HWND)
_GetSystemMetrics = funktion(_user32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
_GetSystemMetricsForDpi = funktion(_user32, "GetSystemMetricsForDpi", ctypes.c_int, ctypes.c_int, w.UINT)
_LoadImageW = funktion(_user32, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT)
_DestroyIcon = funktion(_user32, "DestroyIcon", w.BOOL, w.HICON)
_CreatePopupMenu = funktion(_user32, "CreatePopupMenu", w.HMENU)
_AppendMenuW = funktion(_user32, "AppendMenuW", w.BOOL, w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR)
_SetMenuDefaultItem = funktion(_user32, "SetMenuDefaultItem", w.BOOL, w.HMENU, w.UINT, w.UINT)
_TrackPopupMenuEx = funktion(_user32, "TrackPopupMenuEx", ctypes.c_int, w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, w.HWND,
                             ctypes.c_void_p)
_EndMenu = funktion(_user32, "EndMenu", w.BOOL)
_DestroyMenu = funktion(_user32, "DestroyMenu", w.BOOL, w.HMENU)


class Eintrag(NamedTuple):
    text: str
    typ: str  # Nachricht an den Ablauf, wie von der Seite; „oeffnen“ zeigt das Fenster
    daten: dict[str, Any] = {}
    aktiv: bool = True


def eintraege(zustand: dict[str, Any], laenge: int, anzeige: bool = True) -> list[Optional[Eintrag]]:
    """Das Menü zum Zustand, mit denselben Worten und Regeln wie die Knöpfe der Seite, dazu „Bild speichern“; None ist eine Trennlinie."""
    letzte = t("Letzte {n} s speichern", n=laenge) if laenge < 60 else t("Letzte {n} min speichern", n=laenge // 60)
    puffer = zustand.get("puffer")
    bereit, pausiert = puffer != "startet", puffer == "pausiert"
    return [
        Eintrag(t("Clipsel öffnen"), "oeffnen"),
        Eintrag(letzte, "clip", aktiv=bereit),
        Eintrag(t("Bild speichern"), "bild", aktiv=bereit),
        Eintrag(t("Aufnahme starten") if zustand.get("aufnahme_seit") is None else t("Aufnahme stoppen"), "aufnahme"),
        Eintrag(t("Puffer fortsetzen") if pausiert else t("Puffer pausieren"), "pause", {"an": not pausiert}, bereit),
        Eintrag(t("Puffer-Anzeige ausblenden") if anzeige else t("Puffer-Anzeige einblenden"), "setze", {"name": "anzeige", "wert": not anzeige}),
        Eintrag(t("Clip-Ordner öffnen"), "ordner_oeffnen"),
        None,
        Eintrag(t("Clipsel beenden"), "beenden"),
    ]


def kurzhinweis(zustand: dict[str, Any]) -> str:
    """Ohne laufende Zahlen, sonst änderte sich das Symbol jede Sekunde."""
    if zustand.get("stockt"):
        return t("Clipsel: Gerade kommt kein neues Bild an")
    if zustand.get("aufnahme_seit") is not None:
        return t("Clipsel: Aufnahme läuft")
    if zustand.get("speichert") is not None:
        return t("Clipsel: Aufnahme wird gespeichert")
    worte = {"laeuft": t("Bereit"), "pausiert": t("Puffer pausiert"), "wartet": t("Wartet"), "fehler": t("Fehler")}
    art = zustand.get("puffer")
    return "Clipsel: " + ((art in ("wartet", "fehler") and zustand.get("text")) or worte.get(str(art), t("Startet …")))


class Leiste(Fenster):
    """Ein unsichtbares Fenster, das dem Symbol gehört. Ohne Symbol läuft das Programm weiter und versucht es später wieder."""

    KLASSE = "ClipselLeiste"

    def __init__(self, schleife: Schleife, symbol: Path, laenge: Callable[[], int], bei_oeffnen: Callable[[], None],
                 bei_nachricht: Callable[[str, dict[str, Any]], None], anzeige: Callable[[], bool] = lambda: True) -> None:
        self._anzeige = anzeige  # ist die Marke am Bildschirmrand eingeschaltet?
        self._schleife = schleife
        self._symbol = symbol
        self._laenge = laenge
        self._bei_oeffnen = bei_oeffnen
        self._bei_nachricht = bei_nachricht
        self._zustand: dict[str, Any] = {"puffer": "startet"}
        self._text = kurzhinweis(self._zustand)
        self._bild, self._kante = 0, 0
        self._menue = 0
        self._uhr, self._pause = 0, _ERSTE_PAUSE
        self._schluss = False
        self.da = False
        self._leiste_neu = _RegisterWindowMessageW("TaskbarCreated")
        super().__init__(NAME)
        _ChangeWindowMessageFilterEx(self.hwnd, self._leiste_neu, 1, None)  # käme sonst nicht an, wenn Clipsel als Administrator läuft

    def zeige(self) -> None:
        """Legt das Symbol an. Beim Anmelden gibt es die Leiste manchmal noch nicht, dann später noch einmal."""
        self._schleife.stopp(self._uhr)
        self._uhr = 0
        if not self.hwnd:
            return
        self._lade_bild()
        d = self._daten(_MIT_NACHRICHT | _MIT_BILD | _MIT_TEXT | _MIT_KURZHINWEIS)
        # Windows meldet auch dann einen Fehler, wenn das Symbol schon da ist, etwa nach einer verspäteten Antwort
        self.da = self._rufe(_ANLEGEN, d) or self._rufe(_AENDERN, d)
        if self.da:
            d.uVersion = 4  # Klicks auch von der Tastatur, dazu der Ort für das Menü
            self._rufe(_FASSUNG, d)
            self._pause = _ERSTE_PAUSE
        else:
            self._spaeter()

    def setze(self, zustand: dict[str, Any]) -> None:
        self._zustand = dict(zustand)
        if not self._schluss:
            self._schreibe(kurzhinweis(zustand))

    def neue_sprache(self) -> None:
        """Das Menü entsteht bei jedem Öffnen neu, nur der Kurzhinweis steht schon da."""
        self.setze(self._zustand)

    def hinweis(self, text: str) -> bool:
        """Eine Benachrichtigung am Symbol; False, wenn sie niemand sehen konnte."""
        if not self.da:
            return False
        d = self._daten(_MIT_HINWEIS)
        d.szInfo, d.dwInfoFlags = text[:255], _EIGENES_BILD
        return self._rufe(_AENDERN, d)

    def beende(self) -> None:
        """Das Programm speichert noch und hört dann auf: Das Symbol sagt es und nimmt nichts mehr an."""
        self._schluss = True
        self._schreibe(t("Clipsel wird beendet …"))
        if self._menue:
            _EndMenu()

    def schliesse(self) -> None:
        self._schluss = True
        if self._menue:
            _EndMenu()
        self.zerstoere()

    def nachricht(self, msg: int, wparam: int, lparam: int) -> Optional[int]:
        if msg == WM_SYMBOL:
            ereignis = lparam & 0xFFFF
            if self._schluss:
                return 0
            if ereignis in (KLICK, TASTENKLICK):
                self._bei_oeffnen()
            elif ereignis == _WM_CONTEXTMENU:
                self._zeige_menue(ctypes.c_short(wparam & 0xFFFF).value, ctypes.c_short(wparam >> 16 & 0xFFFF).value)
            return 0
        if msg == self._leiste_neu:  # der Explorer ist neu gestartet und kennt das Symbol nicht mehr
            self._pause = _ERSTE_PAUSE
            self.zeige()
            return 0
        if self.da and bildschirme_anders(msg, wparam):
            self._schleife.nach(1, self._passe_an)  # die Leiste selbst stellt sich auch erst um
        elif msg == WM_CLOSE:
            return 0
        elif msg == WM_DESTROY:
            self._entferne()
        return None

    def _daten(self, felder: int) -> NOTIFYICONDATAW:
        return NOTIFYICONDATAW(cbSize=ctypes.sizeof(NOTIFYICONDATAW), hWnd=self.hwnd, uID=1, uFlags=felder,
                               uCallbackMessage=WM_SYMBOL, hIcon=self._bild, szTip=self._text[:127])

    def _rufe(self, was: int, d: NOTIFYICONDATAW) -> bool:
        return bool(_Shell_NotifyIconW(was, ctypes.byref(d)))

    def _spaeter(self) -> None:
        _log.info("Symbol neben der Uhr nicht möglich, neuer Versuch in %d s", self._pause)
        self._uhr = self._schleife.nach(self._pause, self.zeige)
        self._pause = min(self._pause * 2, _LAENGSTE_PAUSE)

    def _aendere(self, felder: int) -> None:
        if self.da and not self._rufe(_AENDERN, self._daten(felder)):
            self.da = False
            self._spaeter()

    def _schreibe(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self._aendere(_MIT_TEXT | _MIT_KURZHINWEIS)

    def _lade_bild(self) -> bool:
        """In der Größe, die die Leiste gerade zeigt; False, wenn sich nichts geändert hat."""
        dpi = _GetDpiForWindow(_FindWindowW("Shell_TrayWnd", None) or self.hwnd) or 96
        kante = _GetSystemMetricsForDpi(49, dpi) or 16  # SM_CXSMICON
        if self._bild and kante == self._kante:
            return False
        neu = _LoadImageW(None, str(self._symbol), 1, kante, kante, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if not neu:
            return False
        if self._bild:
            _DestroyIcon(self._bild)  # die Leiste hat ihre eigene Kopie
        self._bild, self._kante = neu, kante
        return True

    def _passe_an(self) -> None:
        if self.da and self._lade_bild():
            self._aendere(_MIT_BILD)

    def _entferne(self) -> None:
        self._schleife.stopp(self._uhr)
        self._rufe(_ENTFERNEN, self._daten(0))  # auch ohne `da`: eine verspätete Antwort kann das Symbol angelegt haben
        self.da = False
        if self._bild:
            _DestroyIcon(self._bild)
            self._bild = 0

    def _zeige_menue(self, x: int, y: int) -> None:
        if self._menue:
            return
        liste = eintraege(self._zustand, self._laenge(), self._anzeige())
        self._menue = _CreatePopupMenu()
        try:
            for nummer, e in enumerate(liste, 1):
                if e is None:
                    _AppendMenuW(self._menue, _TRENNLINIE, 0, None)
                else:
                    _AppendMenuW(self._menue, 0 if e.aktiv else _GRAU, nummer, e.text)
            _SetMenuDefaultItem(self._menue, 1, 0)  # fett, weil es auch der einfache Klick tut
            _SetForegroundWindow(self.hwnd)  # sonst bliebe das Menü stehen, wenn man daneben klickt
            seite = _RECHTSBUENDIG if _GetSystemMetrics(40) else 0  # SM_MENUDROPALIGNMENT
            nummer = _TrackPopupMenuEx(self._menue, _NUR_ANTWORT | seite, x, y, self.hwnd, None)
            if self.hwnd:
                _PostMessageW(self.hwnd, _WM_NULL, 0, 0)  # gehört dazu, sonst verschwindet das nächste Menü sofort wieder
        finally:
            _DestroyMenu(self._menue)
            self._menue = 0
        gewaehlt = liste[nummer - 1] if nummer else None
        # Solange das Menü offen stand, kann eine Taste die Aufnahme gestartet haben: „starten“ darf sie dann nicht stoppen.
        if gewaehlt is None or self._schluss or gewaehlt not in eintraege(self._zustand, self._laenge(), self._anzeige()):
            return
        if gewaehlt.typ == "oeffnen":
            self._bei_oeffnen()
        else:
            self._bei_nachricht(gewaehlt.typ, dict(gewaehlt.daten))
