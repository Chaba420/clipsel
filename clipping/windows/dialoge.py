"""Die Dialoge von Windows: Meldung, Ordner und Dateien wählen, Ordner im Explorer öffnen."""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes as w
from pathlib import Path
from typing import Optional, Union

from .. import NAME
from ..sprache import Satz, t
from .win32 import GUID, HRESULT, Com, co_task_mem_free, com_objekt, com_start, dll, funktion, pruefe

_user32, _shell32 = dll("user32"), dll("shell32")
_MessageBoxW = funktion(_user32, "MessageBoxW", ctypes.c_int, w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT)
_ShellExecuteW = funktion(_shell32, "ShellExecuteW", w.HINSTANCE, w.HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_int)
_SHCreateItemFromParsingName = funktion(_shell32, "SHCreateItemFromParsingName", HRESULT, w.LPCWSTR, ctypes.c_void_p,
                                        ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
_SHGetKnownFolderPath = funktion(_shell32, "SHGetKnownFolderPath", HRESULT, ctypes.POINTER(GUID), w.DWORD, w.HANDLE,
                                 ctypes.POINTER(ctypes.c_void_p))

_CLSID_OEFFNEN = "DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7"
_IID_OEFFNEN = "d57c7288-d4ad-4768-be02-9d969532d960"
_IID_EINTRAG = "43826d1e-e718-42ee-bc55-a1e261c37bfe"
_NUR_ORDNER = 0x20 | 0x40 | 0x08  # FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_NOCHANGEDIR
_DATEIPFAD = 0x80058000  # SIGDN_FILESYSPATH
_ABGEBROCHEN = 0x800704C7
_VIELE_DATEIEN = 0x200 | 0x40 | 0x08 | 0x1000  # FOS_ALLOWMULTISELECT | FORCEFILESYSTEM | NOCHANGEDIR | FILEMUSTEXIST
_ARTEN = ((Satz("Video und Ton"), "*.mp4;*.mkv;*.webm;*.mov;*.avi;*.gif;*.m4v;*.ts;*.flv;*.wmv;*.mpg;*.mpeg;"
           "*.mp3;*.m4a;*.opus;*.ogg;*.flac;*.wav;*.aac;*.wma"), (Satz("Alle Dateien"), "*.*"))


class _Dateiart(ctypes.Structure):  # COMDLG_FILTERSPEC
    _fields_ = [("name", w.LPCWSTR), ("muster", w.LPCWSTR)]


def meldung(text: str, titel: str = NAME) -> None:
    _MessageBoxW(None, text, titel, 0x30 | 0x10000)  # MB_ICONWARNING | MB_SETFOREGROUND


def waehle_ordner(hwnd: Optional[int], titel: str, start: Union[str, Path, None]) -> Optional[Path]:
    """Der Ordnerdialog von Windows, ab `start`; None bei Abbruch."""
    com_start()
    dialog = com_objekt(_CLSID_OEFFNEN, _IID_OEFFNEN)
    try:
        art = w.DWORD()
        pruefe(dialog.rufe(10, [ctypes.POINTER(w.DWORD)], ctypes.byref(art)), "GetOptions")
        pruefe(dialog.rufe(9, [w.DWORD], art.value | _NUR_ORDNER), "SetOptions")
        dialog.rufe(17, [w.LPCWSTR], titel)
        if start is not None:
            eintrag = ctypes.c_void_p()
            if _SHCreateItemFromParsingName(str(start), None, ctypes.byref(GUID(_IID_EINTRAG)), ctypes.byref(eintrag)) >= 0:
                ordner = Com(eintrag)
                dialog.rufe(12, [ctypes.c_void_p], ordner.zeiger)  # SetFolder
                ordner.frei()
        hr = dialog.rufe(3, [w.HWND], hwnd)  # Show
        if hr & 0xFFFFFFFF == _ABGEBROCHEN:
            return None
        pruefe(hr, "Ordnerdialog")
        neu = ctypes.c_void_p()
        pruefe(dialog.rufe(20, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(neu)), "GetResult")
        return _pfad(Com(neu))
    finally:
        dialog.frei()


def _pfad(eintrag: Com) -> Path:
    """Der Pfad eines IShellItem; gibt den Eintrag frei."""
    try:
        text = ctypes.c_void_p()
        pruefe(eintrag.rufe(5, [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)], _DATEIPFAD, ctypes.byref(text)),
               "GetDisplayName")
        try:
            return Path(ctypes.wstring_at(text))
        finally:
            co_task_mem_free(text)
    finally:
        eintrag.frei()


def waehle_dateien(hwnd: Optional[int], titel: str) -> list[Path]:
    """Der Öffnen-Dialog von Windows mit Mehrfachauswahl; leer bei Abbruch."""
    com_start()
    dialog = com_objekt(_CLSID_OEFFNEN, _IID_OEFFNEN)
    try:
        art = w.DWORD()
        pruefe(dialog.rufe(10, [ctypes.POINTER(w.DWORD)], ctypes.byref(art)), "GetOptions")
        pruefe(dialog.rufe(9, [w.DWORD], art.value | _VIELE_DATEIEN), "SetOptions")
        arten = (_Dateiart * len(_ARTEN))(*[_Dateiart(t(name), muster) for name, muster in _ARTEN])
        pruefe(dialog.rufe(4, [w.UINT, ctypes.POINTER(_Dateiart)], len(arten), arten), "SetFileTypes")
        dialog.rufe(17, [w.LPCWSTR], titel)
        hr = dialog.rufe(3, [w.HWND], hwnd)  # Show
        if hr & 0xFFFFFFFF == _ABGEBROCHEN:
            return []
        pruefe(hr, "Dateidialog")
        neu = ctypes.c_void_p()
        pruefe(dialog.rufe(27, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(neu)), "GetResults")
        liste = Com(neu)
        try:
            anzahl = w.DWORD()
            pruefe(liste.rufe(7, [ctypes.POINTER(w.DWORD)], ctypes.byref(anzahl)), "GetCount")
            pfade = []
            for i in range(anzahl.value):
                eintrag = ctypes.c_void_p()
                pruefe(liste.rufe(8, [w.DWORD, ctypes.POINTER(ctypes.c_void_p)], i, ctypes.byref(eintrag)), "GetItemAt")
                pfade.append(_pfad(Com(eintrag)))
            return pfade
        finally:
            liste.frei()
    finally:
        dialog.frei()


def oeffne_ordner(pfad: Union[str, Path]) -> bool:
    """Zeigt den Ordner im Explorer. Nur Ordner: eine Datei würde hier gestartet."""
    ordner = Path(pfad)
    if not ordner.is_dir():
        return False
    com_start()
    # Ohne Angabe erbte ein dafür gestarteter Dateimanager den Arbeitsordner von Clipsel, und der Programmordner ließe sich nicht entfernen
    ergebnis = _ShellExecuteW(None, "explore", str(ordner.resolve()), None, os.environ.get("SystemRoot", "C:\\"), 1)
    return (ergebnis or 0) > 32


def videoordner() -> Optional[Path]:
    text = ctypes.c_void_p()
    hr = _SHGetKnownFolderPath(ctypes.byref(GUID("18989b1d-99b5-455b-841c-ab7c74e4ddfc")), 0, None, ctypes.byref(text))
    try:
        return Path(ctypes.wstring_at(text)) if hr >= 0 and text.value else None
    finally:
        co_task_mem_free(text)
