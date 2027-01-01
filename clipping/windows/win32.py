"""Gemeinsame Win32-Bausteine: typisierte Aufrufe, Strukturen, COM-Hilfen.

Jedes Modul lädt seine DLLs mit `dll()` selbst: So gehören `argtypes` immer nur einem Modul.
"""
from __future__ import annotations

import ctypes
import functools
import uuid
from ctypes import wintypes as w
from typing import Any, Sequence

LRESULT = ctypes.c_ssize_t
HRESULT = ctypes.c_long  # bewusst nicht ctypes.HRESULT: Fehler prüft der Aufrufer, statt eine Ausnahme zu bekommen
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

S_OK = 0


def dll(name: str) -> ctypes.WinDLL:
    """Eine eigene, unabhängige Sicht auf eine System-DLL; `ctypes.get_last_error()` liefert danach den Fehlercode."""
    return ctypes.WinDLL(name, use_last_error=True)


def funktion(quelle: Any, name: str, ergebnis: Any, *argumente: Any) -> Any:
    """Eine Funktion mit festgelegten Typen; ohne sie schneidet ctypes 64-Bit-Zeiger ab."""
    f = getattr(quelle, name)
    f.restype, f.argtypes = ergebnis, list(argumente)
    return f


_leere = funktion(dll("kernel32"), "FlushFileBuffers", w.BOOL, w.HANDLE)


def sichere_griff(griff: int) -> None:
    """Wie `os.fsync`. Das nennt unter Windows jeden Fehler EBADF, und ein Schreibfehler sähe aus wie ein Laufwerk, das es nicht kennt."""
    import msvcrt

    if not _leere(msvcrt.get_osfhandle(griff)):
        raise ctypes.WinError(ctypes.get_last_error())


class _Sicherheit(ctypes.Structure):  # SECURITY_ATTRIBUTES
    _fields_ = [("laenge", w.DWORD), ("beschreibung", ctypes.c_void_p), ("vererbt", w.BOOL)]


_beschreibe = funktion(dll("advapi32"), "ConvertStringSecurityDescriptorToSecurityDescriptorW", w.BOOL, w.LPCWSTR, w.DWORD,
                       ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)


@functools.cache
def nur_eigenes_konto() -> _Sicherheit:
    """Für `byref` beim Anlegen: Zugriff hat nur, wem das Objekt gehört. Ohne Angabe dürfte bei einer Pipe jedes Konto mitlesen."""
    beschreibung = ctypes.c_void_p()  # wird nie freigegeben, es gibt nur diese eine
    if not _beschreibe("D:P(A;;GA;;;OW)", 1, ctypes.byref(beschreibung), None):
        raise ctypes.WinError(ctypes.get_last_error())
    return _Sicherheit(ctypes.sizeof(_Sicherheit), beschreibung, False)


class GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text: str = "") -> None:
        super().__init__()
        if text:
            self.bytes[:] = uuid.UUID(text).bytes_le


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", w.UINT), ("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HICON), ("hCursor", w.HANDLE),
                ("hbrBackground", w.HBRUSH), ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR), ("hIconSm", w.HICON)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD), ("szDevice", w.WCHAR * 32)]


_ole32 = dll("ole32")
_co_initialize = funktion(_ole32, "CoInitializeEx", HRESULT, ctypes.c_void_p, w.DWORD)
_co_uninitialize = funktion(_ole32, "CoUninitialize", None)
_co_create = funktion(_ole32, "CoCreateInstance", HRESULT, ctypes.POINTER(GUID), ctypes.c_void_p, w.DWORD,
                      ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
co_task_mem_free = funktion(_ole32, "CoTaskMemFree", None, ctypes.c_void_p)


def com_start(mehrere_threads: bool = False) -> None:
    """COM für den laufenden Thread; der Hauptthread braucht die Vorgabe (STA), reine Arbeits-Threads True (MTA)."""
    _co_initialize(None, 0 if mehrere_threads else 2)


def com_ende() -> None:
    _co_uninitialize()


class ComFehler(OSError):
    pass


def pruefe(hr: int, was: str) -> int:
    if hr < 0:
        raise ComFehler(f"{was}: 0x{hr & 0xFFFFFFFF:08X}")
    return hr


class Com:
    """Ein COM-Zeiger, dessen Methoden über ihre Nummer in der Tabelle gerufen werden (0 bis 2 sind IUnknown)."""

    def __init__(self, zeiger: Any) -> None:
        self.zeiger = zeiger if isinstance(zeiger, ctypes.c_void_p) else ctypes.c_void_p(zeiger)

    def __bool__(self) -> bool:
        return bool(self.zeiger)

    def rufe(self, nummer: int, typen: Sequence[Any], *werte: Any, ergebnis: Any = HRESULT) -> Any:
        tabelle = ctypes.cast(self.zeiger, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        return ctypes.WINFUNCTYPE(ergebnis, ctypes.c_void_p, *typen)(tabelle[nummer])(self.zeiger, *werte)

    def frage(self, iid: str) -> "Com":
        """QueryInterface; wirft ComFehler, wenn es die Schnittstelle nicht gibt."""
        neu = ctypes.c_void_p()
        hr = self.rufe(0, [ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(GUID(iid)), ctypes.byref(neu))
        pruefe(hr, f"QueryInterface {iid}")
        return Com(neu)

    def frei(self) -> None:
        if self.zeiger:
            self.rufe(2, [], ergebnis=ctypes.c_ulong)
            self.zeiger = ctypes.c_void_p()


def com_objekt(klasse: str, schnittstelle: str) -> Com:
    """CoCreateInstance (CLSCTX_ALL)."""
    neu = ctypes.c_void_p()
    hr = _co_create(ctypes.byref(GUID(klasse)), None, 23, ctypes.byref(GUID(schnittstelle)), ctypes.byref(neu))
    pruefe(hr, f"CoCreateInstance {klasse}")
    return Com(neu)
