"""Was Windows über den Bildschirm verrät, wenn die Aufnahme stockt: Ist er gesperrt, und bewegt sich überhaupt etwas?

Dazu der kleine Anstoß, den `ddagrab` bei stehendem Bild zum Anfangen braucht.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes as w
from typing import Optional

from .bildschirm import Windowsflaeche
from .win32 import HRESULT, dll, funktion

_user32, _gdi32, _kernel32, _shell32 = dll("user32"), dll("gdi32"), dll("kernel32"), dll("shell32")
_OpenInputDesktop = funktion(_user32, "OpenInputDesktop", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_CloseDesktop = funktion(_user32, "CloseDesktop", w.BOOL, w.HANDLE)
_GetThreadDesktop = funktion(_user32, "GetThreadDesktop", w.HANDLE, w.DWORD)
_GetCurrentThreadId = funktion(_kernel32, "GetCurrentThreadId", w.DWORD)
_GetUserObjectInformationW = funktion(_user32, "GetUserObjectInformationW", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD,
                                      ctypes.POINTER(w.DWORD))
_GetForegroundWindow = funktion(_user32, "GetForegroundWindow", w.HWND)
_GetWindowRect = funktion(_user32, "GetWindowRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_GetDC = funktion(_user32, "GetDC", w.HDC, w.HWND)
_ReleaseDC = funktion(_user32, "ReleaseDC", ctypes.c_int, w.HWND, w.HDC)
_CreateCompatibleDC = funktion(_gdi32, "CreateCompatibleDC", w.HDC, w.HDC)
_CreateCompatibleBitmap = funktion(_gdi32, "CreateCompatibleBitmap", w.HBITMAP, w.HDC, ctypes.c_int, ctypes.c_int)
_SelectObject = funktion(_gdi32, "SelectObject", w.HGDIOBJ, w.HDC, w.HGDIOBJ)
_DeleteObject = funktion(_gdi32, "DeleteObject", w.BOOL, w.HGDIOBJ)
_DeleteDC = funktion(_gdi32, "DeleteDC", w.BOOL, w.HDC)
_StretchBlt = funktion(_gdi32, "StretchBlt", w.BOOL, w.HDC, *[ctypes.c_int] * 4, w.HDC, *[ctypes.c_int] * 4, w.DWORD)
_GetBitmapBits = funktion(_gdi32, "GetBitmapBits", w.LONG, w.HBITMAP, w.LONG, ctypes.c_void_p)

_CreateWindowExW = funktion(_user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4,
                            w.HWND, w.HMENU, w.HINSTANCE, ctypes.c_void_p)
_DestroyWindow = funktion(_user32, "DestroyWindow", w.BOOL, w.HWND)
_SetLayeredWindowAttributes = funktion(_user32, "SetLayeredWindowAttributes", w.BOOL, w.HWND, w.COLORREF, ctypes.c_ubyte, w.DWORD)
_ShowWindow = funktion(_user32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
_SHQueryUserNotificationState = funktion(_shell32, "SHQueryUserNotificationState", HRESULT, ctypes.POINTER(ctypes.c_int))

_KEIN_ZUGRIFF = 5
_SRCCOPY = 0x00CC0020
_D3D_VOLLBILD = 3  # QUNS_RUNNING_D3D_FULL_SCREEN
_BREITE, _HOEHE = 96, 54


def _name(desktop: int) -> str:
    text = ctypes.create_unicode_buffer(256)
    return text.value if _GetUserObjectInformationW(desktop, 2, text, ctypes.sizeof(text), None) else ""  # 2: UOI_NAME


def gesperrt() -> bool:
    """Zeigt Windows gerade den geschützten Bildschirm (Sperre, Anmeldung, UAC-Abfrage)? Den darf kein Programm aufnehmen."""
    offen = _OpenInputDesktop(0, False, 0x0001)
    if not offen:
        return ctypes.get_last_error() == _KEIN_ZUGRIFF
    try:
        vorn, eigen = _name(offen), _name(_GetThreadDesktop(_GetCurrentThreadId()))
        return bool(vorn and eigen) and vorn != eigen  # ohne Namen lieber weitermachen: „gesperrt“ hielte die Aufnahme für immer an
    finally:
        _CloseDesktop(offen)


def _spiel_hat_den_bildschirm() -> bool:
    """Läuft ein Spiel im exklusiven Vollbild? GDI sieht dann nur Schwarz, das Bild stünde also scheinbar still."""
    stand = ctypes.c_int()
    return _SHQueryUserNotificationState(ctypes.byref(stand)) == 0 and stand.value == _D3D_VOLLBILD


def abdruck(f: Windowsflaeche) -> Optional[bytes]:
    """Wenige Bildpunkte der Fläche, nur um zwei Augenblicke zu vergleichen; None, wenn sie gerade nicht zu sehen ist."""
    if _spiel_hat_den_bildschirm():
        return None
    x, y, breite, hoehe = f.x, f.y, f.breite, f.hoehe
    if f.art == "fenster":  # verdeckt oder hinten zeigt der Bildschirm etwas anderes als das Fenster
        r = w.RECT()
        if _GetForegroundWindow() != f.hwnd or not _GetWindowRect(f.hwnd, ctypes.byref(r)):
            return None
        x, y, breite, hoehe = r.left, r.top, r.right - r.left, r.bottom - r.top
    schirm = _GetDC(None)
    if not schirm:
        return None
    dc, bild = _CreateCompatibleDC(schirm), _CreateCompatibleBitmap(schirm, _BREITE, _HOEHE)
    try:
        alt = _SelectObject(dc, bild)
        ok = _StretchBlt(dc, 0, 0, _BREITE, _HOEHE, schirm, x, y, breite, hoehe, _SRCCOPY)
        _SelectObject(dc, alt)
        puffer = ctypes.create_string_buffer(_BREITE * _HOEHE * 4)
        return puffer.raw if ok and _GetBitmapBits(bild, len(puffer), puffer) else None
    finally:
        _DeleteObject(bild)
        _DeleteDC(dc)
        _ReleaseDC(None, schirm)


def stosse_an(f: Windowsflaeche) -> None:
    """Lässt Windows den Bildschirm einmal neu zusammensetzen: vier Bildpunkte, für einen Augenblick und so gut wie durchsichtig.

    Nur rufen, wenn sich dort nichts bewegt; ein laufendes Spiel braucht das nicht und soll davon nichts merken.
    """
    # Ebene, immer vorn, ohne Taskleiste, ohne Mausklicks und ohne Fokus
    fenster = _CreateWindowExW(0x80000 | 0x8 | 0x80 | 0x20 | 0x08000000, "Static", None, 0x80000000, f.x, f.y, 2, 2, None, None, None, None)
    if not fenster:
        return
    try:
        _SetLayeredWindowAttributes(fenster, 0, 1, 2)  # Deckkraft 1 von 255
        _ShowWindow(fenster, 4)  # SW_SHOWNOACTIVATE
        time.sleep(0.05)  # mindestens ein Bild lang
    finally:
        _DestroyWindow(fenster)
