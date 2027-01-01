"""Legt Dateien als CF_HDROP in die Zwischenablage, sodass Explorer und Chats die Datei selbst einfügen, ein Bild dazu als CF_DIB.
Dazu reiner Text für „Info zu Clipsel“."""
from __future__ import annotations

import ctypes
import os
import struct
import subprocess
import time
from ctypes import wintypes as w
from pathlib import Path
from typing import Callable, Optional, Sequence

from ..prozess import NEBENHER
from .win32 import dll, funktion

_user32, _kernel32, _shell32 = dll("user32"), dll("kernel32"), dll("shell32")

_OpenClipboard = funktion(_user32, "OpenClipboard", w.BOOL, w.HWND)
_EmptyClipboard = funktion(_user32, "EmptyClipboard", w.BOOL)
_SetClipboardData = funktion(_user32, "SetClipboardData", w.HANDLE, w.UINT, w.HANDLE)
_GetClipboardData = funktion(_user32, "GetClipboardData", w.HANDLE, w.UINT)
_GetClipboardOwner = funktion(_user32, "GetClipboardOwner", w.HWND)
_IsClipboardFormatAvailable = funktion(_user32, "IsClipboardFormatAvailable", w.BOOL, w.UINT)
_DragQueryFileW = funktion(_shell32, "DragQueryFileW", w.UINT, w.HANDLE, w.UINT, w.LPWSTR, w.UINT)
_CloseClipboard = funktion(_user32, "CloseClipboard", w.BOOL)
_GetClipboardSequenceNumber = funktion(_user32, "GetClipboardSequenceNumber", w.DWORD)
_RegisterClipboardFormatW = funktion(_user32, "RegisterClipboardFormatW", w.UINT, w.LPCWSTR)
_CreateWindowExW = funktion(_user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
_DestroyWindow = funktion(_user32, "DestroyWindow", w.BOOL, w.HWND)
_GlobalAlloc = funktion(_kernel32, "GlobalAlloc", w.HGLOBAL, w.UINT, ctypes.c_size_t)
_GlobalLock = funktion(_kernel32, "GlobalLock", ctypes.c_void_p, w.HGLOBAL)
_GlobalUnlock = funktion(_kernel32, "GlobalUnlock", w.BOOL, w.HGLOBAL)
_GlobalFree = funktion(_kernel32, "GlobalFree", w.HGLOBAL, w.HGLOBAL)

CF_DIB, CF_UNICODETEXT, CF_HDROP = 8, 13, 15
_BMP_KOPF = 14  # BITMAPFILEHEADER; dahinter ist eine BMP-Datei genau das, was CF_DIB verlangt
GMEM_MOVEABLE = 0x0002
HWND_MESSAGE = -3
DROPEFFECT_COPY = 1
VERSUCHE, ABSTAND = 10, 0.02


def dropfiles(pfade: Sequence[Path]) -> bytes:
    """DROPFILES (Kopfgröße, Punkt, fNC, fWide) und dahinter die vollen Pfade in UTF-16, doppelt abgeschlossen."""
    namen = "".join(os.path.abspath(p) + "\0" for p in pfade) + "\0"
    return struct.pack("<IiiII", 20, 0, 0, 0, 1) + namen.encode("utf-16-le", "surrogatepass")


def speicher(daten: bytes) -> Optional[int]:
    """Beweglicher Speicher (HGLOBAL) mit diesen Bytes, wie ihn Zwischenablage und Ziehen verlangen."""
    griff = _GlobalAlloc(GMEM_MOVEABLE, len(daten))
    if not griff:
        return None
    ziel = _GlobalLock(griff)
    if not ziel:
        _GlobalFree(griff)
        return None
    ctypes.memmove(ziel, daten, len(daten))
    _GlobalUnlock(griff)
    return griff


def _setze(format: int, griff: int) -> bool:
    if _SetClipboardData(format, griff):
        return True  # der Speicher gehört jetzt Windows
    _GlobalFree(griff)
    return False


def _oeffne(hwnd: Optional[int]) -> bool:
    """Andere Programme halten sie oft einen Augenblick offen."""
    for versuch in range(VERSUCHE):
        if _OpenClipboard(hwnd):
            return True
        if versuch < VERSUCHE - 1:
            time.sleep(ABSTAND)
    return False


class Zwischenablage:
    def __init__(self, hwnd: Optional[int] = None) -> None:
        self._hwnd = hwnd

    @staticmethod
    def lies_bild(pfad: Path) -> Optional[bytes]:
        """Was neben der Datei als Bild hineinkommt; darf in jedem Thread laufen und dauert einen Moment."""
        befehl = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-i", f"file:{pfad}", "-frames:v", "1",
                  "-pix_fmt", "bgr24", "-c:v", "bmp", "-f", "image2pipe", "pipe:1"]
        try:
            lauf = subprocess.run(befehl, capture_output=True, timeout=30, stdin=subprocess.DEVNULL, **NEBENHER)
        except (OSError, subprocess.SubprocessError):
            return None
        return lauf.stdout[_BMP_KOPF:] if lauf.returncode == 0 and lauf.stdout.startswith(b"BM") else None

    def stand(self) -> int:
        """Ist diese Zahl eine andere als vorhin, liegt inzwischen etwas anderes in der Zwischenablage. Läuft in jedem Thread."""
        return _GetClipboardSequenceNumber()

    def enthaelt(self, pfad: Path) -> bool:
        """Liegt gerade diese Datei darin, vielleicht noch vom vorigen Programmlauf? Im Zweifel ja. Läuft in jedem Thread."""
        # Fremdes nicht lesen: Wer es erst auf Nachfrage liefert und gerade hängt, hielte hier alles an
        if _GetClipboardOwner() not in (None, self._hwnd) or not _IsClipboardFormatAvailable(CF_HDROP):
            return False
        if not _oeffne(None):
            return True
        try:
            griff, gesucht = _GetClipboardData(CF_HDROP), os.path.normcase(os.path.abspath(pfad))
            for nummer in range(_DragQueryFileW(griff, 0xFFFFFFFF, None, 0) if griff else 0):
                name = ctypes.create_unicode_buffer(_DragQueryFileW(griff, nummer, None, 0) + 1)
                _DragQueryFileW(griff, nummer, name, len(name))
                if os.path.normcase(name.value) == gesucht:
                    return True
            return False
        finally:
            _CloseClipboard()

    def lege(self, pfade: Sequence[Path], bild: Optional[bytes] = None) -> bool:
        """`bild` aus `lies_bild`: für Bildbearbeitung und Chats, die mit einer Datei nichts anfangen."""
        if not pfade or not all(os.path.isfile(p) for p in pfade):
            return False
        return self._mit_fenster(lambda hwnd: self._lege(hwnd, pfade, bild))

    def lege_text(self, text: str) -> bool:
        return self._mit_fenster(lambda hwnd: self._lege_text(hwnd, text))

    def _mit_fenster(self, tu: Callable[[int], bool]) -> bool:
        # ohne Besitzerfenster schlägt SetClipboardData nach EmptyClipboard fehl
        hwnd = self._hwnd or _CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None)
        try:
            return tu(hwnd)
        finally:
            if hwnd and hwnd != self._hwnd:
                _DestroyWindow(hwnd)  # die Daten bleiben in der Zwischenablage

    def _lege_text(self, hwnd: int, text: str) -> bool:
        # Windows erwartet Zeilenenden mit \r\n, sonst steht im Editor alles in einer Zeile
        griff = speicher((text.replace("\n", "\r\n") + "\0").encode("utf-16-le"))
        if griff is None:
            return False
        if not _oeffne(hwnd):
            _GlobalFree(griff)
            return False
        try:
            if not _EmptyClipboard():
                _GlobalFree(griff)
                return False
            return _setze(CF_UNICODETEXT, griff)
        finally:
            _CloseClipboard()

    def _lege(self, hwnd: int, pfade: Sequence[Path], bild: Optional[bytes]) -> bool:
        dateien = speicher(dropfiles(pfade))  # vor dem Leeren, damit ein Fehler den alten Inhalt stehen lässt
        if dateien is None:
            return False
        if not _oeffne(hwnd):
            _GlobalFree(dateien)
            return False
        try:
            if not _EmptyClipboard():
                _GlobalFree(dateien)
                return False
            if not _setze(CF_HDROP, dateien):
                return False
            wirkung = speicher(struct.pack("<I", DROPEFFECT_COPY))
            if wirkung is not None:  # ohne die Angabe kopieren die Empfänger ohnehin
                _setze(_RegisterClipboardFormatW("Preferred DropEffect"), wirkung)
            punkte = speicher(bild) if bild else None
            if punkte is not None:  # die Datei allein hilft auch schon
                _setze(CF_DIB, punkte)
            return True
        finally:
            _CloseClipboard()
