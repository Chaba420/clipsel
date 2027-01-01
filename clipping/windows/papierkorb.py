"""Legt einen Clip in den Papierkorb von Windows. Ohne Rückfrage von Windows wird nie endgültig gelöscht."""
from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes as w
from pathlib import Path
from typing import Optional

from ..sprache import t
from ..verwalten import WEG, Abgelehnt, Hindernis, geduldig
from .win32 import com_ende, com_start, dll, funktion

_log = logging.getLogger(__name__)


class SHFILEOPSTRUCTW(ctypes.Structure):
    if ctypes.sizeof(ctypes.c_void_p) == 4:
        _pack_ = 1  # nur die 32-Bit-Fassung ist ohne Lücken
    _fields_ = [("hwnd", w.HWND), ("wFunc", w.UINT), ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p), ("fFlags", w.WORD),
                ("fAnyOperationsAborted", w.BOOL), ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", w.LPCWSTR)]


class _Dateistand(ctypes.Structure):  # FILE_STANDARD_INFO
    _fields_ = [("belegt", ctypes.c_int64), ("groesse", ctypes.c_int64), ("namen", w.DWORD), ("geloescht", ctypes.c_ubyte),
                ("ordner", ctypes.c_ubyte)]


_kernel32 = dll("kernel32")
_SHFileOperationW = funktion(dll("shell32"), "SHFileOperationW", ctypes.c_int, ctypes.POINTER(SHFILEOPSTRUCTW))
_CreateFileW = funktion(_kernel32, "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
_CloseHandle = funktion(_kernel32, "CloseHandle", w.BOOL, w.HANDLE)
_GetFileInformationByHandleEx = funktion(_kernel32, "GetFileInformationByHandleEx", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                         w.DWORD)

_FO_DELETE = 3
# FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_WANTNUKEWARNING: Ohne Papierkorb, etwa auf einem Netzlaufwerk, fragt
# Windows vor dem endgültigen Löschen. FOF_NOERRORUI fehlt mit Absicht, es könnte diese Frage unterdrücken.
_ART = 0x0004 | 0x0010 | 0x0040 | 0x4000
_LOESCHRECHT, _NUR_ANGABEN = 0x00010000, 0x0080  # DELETE, FILE_READ_ATTRIBUTES
_ALLE_TEILEN = 0x1 | 0x2 | 0x4
_LINK_SELBST = 0x00200000  # FILE_FLAG_OPEN_REPARSE_POINT
_LAENGSTER_PFAD = 259  # mehr nimmt SHFileOperation nicht


def _oeffne(pfad: str, zugriff: int) -> int:
    griff = _CreateFileW(pfad, zugriff, _ALLE_TEILEN, None, 3, _LINK_SELBST, None)  # OPEN_EXISTING
    if griff is None or griff == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return griff


def _endgueltig(griff: int) -> bool:
    """Ist die Datei hinter dem Griff wirklich gelöscht? Im Papierkorb gibt es sie weiter, nur unter anderem Namen."""
    stand = _Dateistand()
    if not _GetFileInformationByHandleEx(griff, 1, ctypes.byref(stand), ctypes.sizeof(stand)):  # FileStandardInfo
        return False
    return bool(stand.geloescht) or stand.namen == 0


def wirf_weg(pfad: Path, hwnd: Optional[int] = None) -> bool:
    """True: liegt im Papierkorb. False: nach einer Rückfrage von Windows endgültig gelöscht.

    Wirft Hindernis, dann ist der Clip unverändert da. Nicht im Hauptthread rufen, eine Rückfrage kann lange offen sein.
    """
    voll = os.path.abspath(pfad)
    if len(voll.encode("utf-16-le", "surrogatepass")) // 2 > _LAENGSTER_PFAD:
        raise Hindernis(t("Der Weg zu diesem Clip ist für den Papierkorb zu lang."))
    try:
        # vorher fragen, ob das Löschen erlaubt ist: sonst zeigt Windows bei einer offenen Datei einen eigenen Dialog
        _CloseHandle(geduldig(lambda: _oeffne(voll, _LOESCHRECHT)))
        griff = _oeffne(voll, _NUR_ANGABEN)
    except FileNotFoundError:
        raise Hindernis(t(WEG)) from None
    except OSError as fehler:
        _log.warning("Papierkorb: %s", fehler)
        raise Hindernis(t("Der Clip darf hier nicht gelöscht werden.")) from None
    com_start()
    try:
        try:
            namen = ctypes.create_unicode_buffer(voll + "\0")  # eine Liste, deshalb doppelt abgeschlossen
            auftrag = SHFILEOPSTRUCTW(hwnd=hwnd, wFunc=_FO_DELETE, pFrom=ctypes.addressof(namen), fFlags=_ART)
            code = _SHFileOperationW(ctypes.byref(auftrag))
            # Wohin ging die Datei? Verschoben ist ihr Name sofort frei, gelöscht je nach Dateisystem erst ohne unseren Griff
            endgueltig = _endgueltig(griff) or os.path.lexists(voll)
        finally:
            _CloseHandle(griff)
    finally:
        com_ende()
    if os.path.lexists(voll):
        if auftrag.fAnyOperationsAborted:
            raise Abgelehnt(t("Der Clip wurde nicht gelöscht."))
        _log.warning("SHFileOperation: 0x%X", code)
        raise Hindernis(t("Der Clip ließ sich nicht in den Papierkorb legen. Er bleibt, wo er ist."))
    return not endgueltig
