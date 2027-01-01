"""Damit die Taskleiste Clipsel als eigenes Programm führt: eine Kennung für Prozess und Fenster, dazu der Befehl zum Anheften.

Ohne sie zählte das Fenster zu Python: falscher Name, falsches Symbol, und angeheftet startete es nur ein leeres Python.
Dieselbe Kennung trägt das Installationsprogramm in seine Verknüpfungen ein, sonst stünde Clipsel doppelt in der Leiste.
"""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes as w
from pathlib import Path

from .. import KENNUNG, NAME
from . import autostart
from .win32 import GUID, HRESULT, Com, ComFehler, dll, funktion, pruefe

_log = logging.getLogger(__name__)
_shell32 = dll("shell32")
_SetAppId = funktion(_shell32, "SetCurrentProcessExplicitAppUserModelID", HRESULT, w.LPCWSTR)
_SHGetPropertyStoreForWindow = funktion(_shell32, "SHGetPropertyStoreForWindow", HRESULT, w.HWND, ctypes.POINTER(GUID),
                                        ctypes.POINTER(ctypes.c_void_p))
_IPROPERTYSTORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
_APPUSERMODEL = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
_BEFEHL, _BILD, _NAME, _ID = 2, 3, 4, 5  # PKEY_AppUserModel_Relaunch… und …_ID
_LEER, _TEXT = 0, 31  # VT_EMPTY, VT_LPWSTR


class _Schluessel(ctypes.Structure):  # PROPERTYKEY
    _fields_ = [("gruppe", GUID), ("nummer", w.DWORD)]


class _Wert(ctypes.Structure):  # PROPVARIANT, 24 Bytes
    _fields_ = [("art", w.WORD), ("frei", w.WORD * 3), ("text", w.LPCWSTR), ("rest", ctypes.c_void_p)]


def melde_prozess_an() -> None:
    """Vor dem ersten Fenster."""
    _SetAppId(KENNUNG)


def _setze(hwnd: int, werte: list[tuple[int, str]]) -> None:
    """Ein leerer Text entfernt die Angabe."""
    zeiger = ctypes.c_void_p()
    try:
        pruefe(_SHGetPropertyStoreForWindow(hwnd, ctypes.byref(GUID(_IPROPERTYSTORE)), ctypes.byref(zeiger)), "SHGetPropertyStoreForWindow")
        speicher = Com(zeiger)
        try:
            for nummer, text in werte:
                wert = _Wert(art=_TEXT, text=text) if text else _Wert(art=_LEER)
                pruefe(speicher.rufe(6, [ctypes.POINTER(_Schluessel), ctypes.POINTER(_Wert)],
                                     ctypes.byref(_Schluessel(GUID(_APPUSERMODEL), nummer)), ctypes.byref(wert)), f"SetValue {nummer}")
        finally:
            speicher.frei()
    except ComFehler as fehler:
        _log.info("Angaben für die Taskleiste: %s", fehler)  # dann gilt nur die Kennung des Prozesses


def beschreibe(hwnd: int, symbol: Path) -> None:
    werte = []
    if autostart.PYTHON.is_file():  # nur das fertige Paket; der Lauf aus dem Quelltext lässt sich so nicht starten
        werte = [(_BEFEHL, f'"{autostart.PYTHON}" -m clipping'), (_NAME, NAME), (_BILD, f"{symbol},0")]
    _setze(hwnd, werte + [(_ID, KENNUNG)])  # die Kennung zuletzt: erst mit ihr übernimmt die Leiste alles


def vergiss(hwnd: int) -> None:
    """Muss vor dem Zerstören des Fensters geschehen, sonst gibt Windows die Angaben nicht frei."""
    _setze(hwnd, [(nummer, "") for nummer in (_BEFEHL, _NAME, _BILD, _ID)])
