"""Clips mit der Maus in ein anderes Programm ziehen: `DoDragDrop` mit einem eigenen Datenobjekt (CF_HDROP), nur zum Kopieren."""
from __future__ import annotations

import ctypes
import logging
import struct
import threading
import time
from ctypes import wintypes as w
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from .webview import ComObjekt
from .win32 import HRESULT, S_OK, dll, funktion
from .zwischenablage import CF_HDROP, DROPEFFECT_COPY, dropfiles, speicher

_log = logging.getLogger(__name__)
_user32, _ole32, _shell32 = dll("user32"), dll("ole32"), dll("shell32")
_GetAsyncKeyState = funktion(_user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
_GetSystemMetrics = funktion(_user32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
_RegisterClipboardFormatW = funktion(_user32, "RegisterClipboardFormatW", w.UINT, w.LPCWSTR)
_OleInitialize = funktion(_ole32, "OleInitialize", HRESULT, ctypes.c_void_p)
_GetCapture = funktion(_user32, "GetCapture", w.HWND)
_PostMessageW = funktion(_user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
_SetTimer = funktion(_user32, "SetTimer", ctypes.c_size_t, w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p)
_KillTimer = funktion(_user32, "KillTimer", w.BOOL, w.HWND, ctypes.c_size_t)
_TIMERPROC = ctypes.WINFUNCTYPE(None, w.HWND, w.UINT, ctypes.c_size_t, w.DWORD)
_DoDragDrop = funktion(_ole32, "DoDragDrop", HRESULT, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD))


class FORMATETC(ctypes.Structure):
    _fields_ = [("cfFormat", w.WORD), ("ptd", ctypes.c_void_p), ("dwAspect", w.DWORD), ("lindex", w.LONG), ("tymed", w.DWORD)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("flags", w.DWORD), ("hwndActive", w.HWND), ("hwndFocus", w.HWND), ("hwndCapture", w.HWND),
                ("hwndMenuOwner", w.HWND), ("hwndMoveSize", w.HWND), ("hwndCaret", w.HWND), ("rcCaret", w.RECT)]


class STGMEDIUM(ctypes.Structure):
    _fields_ = [("tymed", w.DWORD), ("griff", ctypes.c_void_p), ("pUnkForRelease", ctypes.c_void_p)]


_GetGUIThreadInfo = funktion(_user32, "GetGUIThreadInfo", w.BOOL, w.DWORD, ctypes.POINTER(GUITHREADINFO))
_SHCreateStdEnumFmtEtc = funktion(_shell32, "SHCreateStdEnumFmtEtc", HRESULT, w.UINT, ctypes.POINTER(FORMATETC), ctypes.POINTER(ctypes.c_void_p))


def _hr(wert: int) -> int:
    return ctypes.c_long(wert).value


IID_DATEN = "0000010e-0000-0000-c000-000000000046"  # IDataObject
IID_NEBENHER = "3d8b0590-f691-11d2-8ea9-006097df5bd4"  # IDataObjectAsyncCapability
IID_QUELLE = "00000121-0000-0000-c000-000000000046"  # IDropSource
E_NOTIMPL, E_OUTOFMEMORY = _hr(0x80004001), _hr(0x8007000E)
DV_E_FORMATETC, DV_E_TYMED, DV_E_DVASPECT = _hr(0x80040064), _hr(0x80040069), _hr(0x8004006B)
OLE_E_ADVISENOTSUPPORTED = _hr(0x80040003)
DROP, CANCEL, USEDEFAULTCURSORS = 0x00040100, 0x00040101, 0x00040102  # DRAGDROP_S_…
_TYMED_HGLOBAL, _DVASPECT_CONTENT, _DATADIR_GET = 1, 1, 1
_MK_LBUTTON, _VK_LBUTTON, _VK_RBUTTON, _VK_ESCAPE, _SM_SWAPBUTTON = 1, 1, 2, 0x1B, 23
_WM_KEYDOWN, _WM_MOUSEMOVE, _BLICK_MS = 0x0100, 0x0200, 30  # ein kurzer Druck auf Esc dauert kaum 50 ms
_NACHZUEGLER = 0.3  # so lange darf OLE die Maustaste noch für gedrückt halten, obwohl sie losgelassen ist
_thread = threading.local()


def datenobjekt(pfade: Sequence[Path]) -> ComObjekt:
    """Was der Empfänger bekommt: die Pfade, sonst nichts. Er kann es noch halten, wenn der Zug längst vorbei ist."""
    inhalt = {CF_HDROP: dropfiles(pfade), _RegisterClipboardFormatW("Preferred DropEffect"): struct.pack("<I", DROPEFFECT_COPY)}
    stand = {"nebenher": True, "laeuft": False}

    def pruefe(form: FORMATETC) -> int:
        if form.cfFormat not in inhalt:
            return DV_E_FORMATETC
        if form.dwAspect != _DVASPECT_CONTENT:
            return DV_E_DVASPECT
        return S_OK if form.tymed & _TYMED_HGLOBAL else DV_E_TYMED

    def gib(form: Any, ziel: Any) -> int:
        ziel[0] = STGMEDIUM()
        hr = pruefe(form[0])
        if hr == S_OK:
            griff = speicher(inhalt[form[0].cfFormat])  # gehört dem Empfänger, er gibt ihn frei
            if griff is None:
                return E_OUTOFMEMORY
            ziel[0] = STGMEDIUM(_TYMED_HGLOBAL, griff, None)
        return hr

    def gleiches(_form: Any, ziel: Any) -> int:
        ziel[0].ptd = None
        return E_NOTIMPL

    def zaehle_auf(richtung: int, ziel: Any) -> int:
        ziel[0] = None
        if richtung != _DATADIR_GET:
            return E_NOTIMPL
        formate = (FORMATETC * len(inhalt))(*[FORMATETC(f, None, _DVASPECT_CONTENT, -1, _TYMED_HGLOBAL) for f in inhalt])
        return _SHCreateStdEnumFmtEtc(len(formate), formate, ziel)

    def merke(name: str, wert: bool) -> None:
        stand[name] = wert

    def lies(name: str) -> Callable[[Any], None]:
        def gib_stand(ziel: Any) -> None:
            ziel[0] = stand[name]
        return gib_stand

    form, medium, aus, zahl = ctypes.POINTER(FORMATETC), ctypes.POINTER(STGMEDIUM), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.BOOL)
    zeiger = ctypes.c_void_p
    return ComObjekt(
        (IID_DATEN, [((form, medium), gib), ((form, medium), lambda *_: E_NOTIMPL), ((form,), lambda f: pruefe(f[0])),
                     ((form, form), gleiches), ((form, medium, w.BOOL), lambda *_: E_NOTIMPL), ((w.DWORD, aus), zaehle_auf),
                     ((form, w.DWORD, zeiger, ctypes.POINTER(w.DWORD)), lambda *_: OLE_E_ADVISENOTSUPPORTED),
                     ((w.DWORD,), lambda _: OLE_E_ADVISENOTSUPPORTED), ((aus,), lambda _: OLE_E_ADVISENOTSUPPORTED)]),
        # Damit kopiert der Explorer in einem eigenen Thread. Sonst wartete unser Hauptthread, bis die ganze Datei drüben ist.
        (IID_NEBENHER, [((w.BOOL,), lambda an: merke("nebenher", bool(an))), ((zahl,), lies("nebenher")),
                        ((zeiger,), lambda _: merke("laeuft", True)), ((zahl,), lies("laeuft")),
                        ((HRESULT, zeiger, w.DWORD), lambda *_: merke("laeuft", False))]))


def _gedrueckt() -> bool:
    """Hält der Nutzer die linke Maustaste wirklich noch? Bei vertauschten Tasten ist es die rechte."""
    return _GetAsyncKeyState(_VK_RBUTTON if _GetSystemMetrics(_SM_SWAPBUTTON) else _VK_LBUTTON) < 0


def _esc() -> bool:
    """Ist Esc unten, oder war es das seit der letzten Frage (Bit 0)? Jede Frage löscht die Antwort: Wer Ja bekommt, muss abbrechen."""
    return bool(_GetAsyncKeyState(_VK_ESCAPE) & 0x8001)


def zugquelle(abgebrochen: Callable[[], bool] = lambda: False, entschieden: Callable[[], None] = lambda: None,
              zu_spaet: Callable[[], bool] = lambda: False) -> ComObjekt:
    """Sagt OLE, wann der Zug zu Ende ist: Loslassen legt ab, Esc bricht ab. Danach fragt OLE nicht mehr, `entschieden` läuft genau dann.

    `zu_spaet`: Die Taste ist schon länger oben, OLE war so lange aufgehalten, etwa von einem Dialog."""
    los: Optional[float] = None  # seit wann die Taste oben ist, obwohl OLE sie noch für gedrückt hält

    def weiter(esc: int, tasten: int) -> int:
        nonlocal los
        # Den Fokus hat WebView2, ein eigener Prozess: Dessen Esc kommt vielleicht nicht bei OLE an.
        if esc or _esc() or abgebrochen():
            return CANCEL
        if _gedrueckt():  # auch wenn OLE es noch nicht weiß: Den Druck hat WebView2 bekommen, nicht unser Thread
            los = None
        elif not tasten & _MK_LBUTTON:
            return CANCEL if zu_spaet() else DROP
        elif los is None:
            los = time.monotonic()
        elif time.monotonic() - los > _NACHZUEGLER:
            return CANCEL  # lieber gar nicht als irgendwo ablegen, wohin die Maus inzwischen gewandert ist
        return S_OK

    def antworte(esc: int, tasten: int) -> int:
        antwort = weiter(esc, tasten)
        if antwort != S_OK:
            entschieden()
        return antwort

    return ComObjekt((IID_QUELLE, [((w.BOOL, w.DWORD), antworte), ((w.DWORD,), lambda _: USEDEFAULTCURSORS)]))


class _Wache:
    """Weckt OLE, wenn der Zug zu Ende ist und es davon nichts erfährt.

    Windows fragt die Zugquelle nur, wenn sich eine Taste ändert und das bei unserem Thread ankommt. Loslassen oder Esc können aber
    beim Prozess von WebView2 landen. Dann hinge der Clip an der Maus. Ein Esc an den eigenen Thread löst die Frage aus.
    Außerdem verteilt OLE keine einzige Nachricht, bevor sich die Maus zum ersten Mal rührt. Hält der Nutzer sie still, stünde das
    ganze Programm. Ein zweiter Thread schickt ihm deshalb eine Bewegung, ohne den Zeiger anzufassen.
    """

    _dran: Optional["_Wache"] = None

    def __init__(self, abgebrochen: Callable[[], bool]) -> None:
        self._abgebrochen, self._los, self._uhr = abgebrochen, 0, 0
        self._laeuft = threading.Event()  # OLE verteilt Nachrichten, oder der Zug ist vorbei

    def _wecke(self, thread: int) -> None:
        while not self._laeuft.wait(0.03):
            info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
            if _GetGUIThreadInfo(thread, ctypes.byref(info)) and info.hwndCapture:  # das unsichtbare Fenster von OLE
                _PostMessageW(info.hwndCapture, _WM_MOUSEMOVE, _MK_LBUTTON, 0)

    def zu_spaet(self) -> bool:
        return self._los > _NACHZUEGLER * 1000

    def _sieh_nach(self) -> None:
        self._laeuft.set()
        self._los = 0 if _gedrueckt() else self._los + _BLICK_MS
        if self.zu_spaet() or _esc() or self._abgebrochen():
            _PostMessageW(_GetCapture(), _WM_KEYDOWN, _VK_ESCAPE, 1)

    def halte_an(self) -> None:
        """Sobald das Ende feststeht: Der Empfänger kann nach dem Loslassen noch lange brauchen, und jedes weitere Esc träfe jemand anderen."""
        self._laeuft.set()
        _Wache._dran = None
        uhr, self._uhr = self._uhr, 0
        if uhr:
            _KillTimer(None, uhr)

    def __enter__(self) -> None:
        # zuerst der Thread: Startet er nicht, darf keine Uhr zurückbleiben
        threading.Thread(target=self._wecke, args=(threading.get_native_id(),), name="ziehen", daemon=True).start()
        _Wache._dran = self
        self._uhr = _SetTimer(None, 0, _BLICK_MS, _BLICK)

    def __exit__(self, *_: object) -> None:
        self.halte_an()


@_TIMERPROC
def _BLICK(*_: int) -> None:
    """Lebt immer: Ein WM_TIMER kann noch in der Schlange stehen, wenn die Uhr schon weg ist."""
    if _Wache._dran:
        _Wache._dran._sieh_nach()


def ziehe(pfade: Sequence[Path], abgebrochen: Callable[[], bool] = lambda: False) -> None:
    """Übernimmt den Zug von der Seite.

    Kehrt erst nach dem Loslassen zurück. Bis dahin verteilt OLE die Nachrichten des Threads: Uhren, Fenster und `im_hauptthread` laufen weiter.
    Nie in einem Rückruf von WebView2 rufen.
    """
    if not getattr(_thread, "ole", False):  # CoInitializeEx allein reicht für DoDragDrop nicht
        _thread.ole = _OleInitialize(None) >= 0
    _esc()  # ein Esc von vorhin zählt nicht
    if not _gedrueckt():  # schon losgelassen: Für die Seite war es dann ein Klick
        return
    wache = _Wache(abgebrochen)
    daten, quelle, wirkung = datenobjekt(pfade), zugquelle(abgebrochen, wache.halte_an, wache.zu_spaet), w.DWORD()
    try:
        with wache:
            hr = _DoDragDrop(daten.zeiger, quelle.zeiger, DROPEFFECT_COPY, ctypes.byref(wirkung))
    finally:
        quelle.frei()
        daten.frei()
    if hr < 0:
        _log.warning("Ziehen ging nicht: 0x%08X", hr & 0xFFFFFFFF)
