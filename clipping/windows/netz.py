"""Eine Anfrage übers Netz mit WinHTTP, nur für `update.py`.

Verschlüsselung, Prüfung der Zertifikate und Proxy kommen von Windows. Python bräuchte dafür sein `ssl` samt OpenSSL im Paket, und jede
Lücke darin verlangte eine neue Fassung von Clipsel.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes as w
from typing import Any, Mapping, Optional
from urllib.parse import urljoin, urlsplit

from .win32 import dll, funktion

_http = dll("winhttp")
_Open = funktion(_http, "WinHttpOpen", ctypes.c_void_p, w.LPCWSTR, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD)
_Connect = funktion(_http, "WinHttpConnect", ctypes.c_void_p, ctypes.c_void_p, w.LPCWSTR, w.WORD, w.DWORD)
_OpenRequest = funktion(_http, "WinHttpOpenRequest", ctypes.c_void_p, ctypes.c_void_p, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR,
                        ctypes.c_void_p, w.DWORD)
_SetTimeouts = funktion(_http, "WinHttpSetTimeouts", w.BOOL, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int)
_SetOption = funktion(_http, "WinHttpSetOption", w.BOOL, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD)
_SendRequest = funktion(_http, "WinHttpSendRequest", w.BOOL, ctypes.c_void_p, w.LPCWSTR, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_size_t)
_ReceiveResponse = funktion(_http, "WinHttpReceiveResponse", w.BOOL, ctypes.c_void_p, ctypes.c_void_p)
_QueryHeaders = funktion(_http, "WinHttpQueryHeaders", w.BOOL, ctypes.c_void_p, w.DWORD, w.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(w.DWORD),
                         ctypes.c_void_p)
_QueryDataAvailable = funktion(_http, "WinHttpQueryDataAvailable", w.BOOL, ctypes.c_void_p, ctypes.POINTER(w.DWORD))
_ReadData = funktion(_http, "WinHttpReadData", w.BOOL, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD))
_CloseHandle = funktion(_http, "WinHttpCloseHandle", w.BOOL, ctypes.c_void_p)

_PROXY_WIE_WINDOWS = 4  # WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY
_VERSCHLUESSELT = 0x00800000  # WINHTTP_FLAG_SECURE
_PROTOKOLLE, _TLS12, _TLS13 = 84, 0x800, 0x2000  # WINHTTP_OPTION_SECURE_PROTOCOLS
_ALLE_KOPFZEILEN = 7  # WINHTTP_OPTION_RECEIVE_RESPONSE_TIMEOUT
_AUS, _KEINE_COOKIES, _NICHT_WEITERLEITEN, _NICHT_ANMELDEN = 63, 1, 2, 4  # WINHTTP_OPTION_DISABLE_FEATURE
_STATUS, _ZIEL = 19 | 0x20000000, 33  # WINHTTP_QUERY_STATUS_CODE | _FLAG_NUMBER, WINHTTP_QUERY_LOCATION
_ZEIT_UM, _GETRENNT, _UNVERSTAENDLICH = 12002, 12030, 12152
_WEITER = 5  # so viele Weiterleitungen höchstens


def _wirf() -> None:
    code = ctypes.get_last_error()
    if code == _ZEIT_UM:
        raise TimeoutError
    if code in (_GETRENNT, _UNVERSTAENDLICH):
        raise ValueError(f"WinHTTP {code}")
    raise OSError(f"WinHTTP {code}")  # kein Netz, kein solcher Name, ein Zertifikat, dem Windows nicht traut


def _ja(ergebnis: Any) -> Any:
    return ergebnis or _wirf()


def _stelle(griff: int, was: int, wert: int) -> bool:
    return bool(_SetOption(griff, was, ctypes.byref(w.DWORD(wert)), ctypes.sizeof(w.DWORD)))


def hole(adresse: str, kopf: Mapping[str, str], frist: float, groesse: int) -> tuple[int, bytes]:
    """(Status, höchstens `groesse` Bytes und eines mehr). Weiter geht es nur auf https, sonst bleibt es beim Status der Weiterleitung.

    Mitgeschickt wird nur `kopf` und was das Protokoll verlangt. Wirft TimeoutError, ValueError bei Unverständlichem und sonst OSError.
    """
    ende = time.monotonic() + frist
    ms = max(1, int(frist * 1000))
    sitzung = _ja(_Open(kopf["User-Agent"], _PROXY_WIE_WINDOWS, None, None, 0))
    try:
        _ja(_stelle(sitzung, _PROTOKOLLE, _TLS12 | _TLS13) or _stelle(sitzung, _PROTOKOLLE, _TLS12))  # TLS 1.3 kennt Windows 10 nicht
        _ja(_SetTimeouts(sitzung, ms, ms, ms, ms) and _stelle(sitzung, _ALLE_KOPFZEILEN, ms))
        zeilen = "\r\n".join(f"{name}: {wert}" for name, wert in kopf.items() if name != "User-Agent")
        for _ in range(_WEITER + 1):
            status, inhalt, ziel = _frage(sitzung, adresse, zeilen, ende, groesse)
            if ziel is None:
                return status, inhalt
            adresse = urljoin(adresse, ziel)
            if not adresse.startswith("https:"):
                break
        return status, b""
    finally:
        _CloseHandle(sitzung)


def _frage(sitzung: int, adresse: str, zeilen: str, ende: float, groesse: int) -> tuple[int, bytes, Optional[str]]:
    """(Status, Inhalt, Ziel einer Weiterleitung)"""
    teile = urlsplit(adresse)
    sicher = teile.scheme == "https"
    verbindung = _ja(_Connect(sitzung, teile.hostname, teile.port or (443 if sicher else 80), 0))
    try:
        anfrage = _ja(_OpenRequest(verbindung, "GET", (teile.path or "/") + (f"?{teile.query}" if teile.query else ""), None, None, None,
                                   _VERSCHLUESSELT if sicher else 0))
        try:
            _ja(_stelle(anfrage, _AUS, _KEINE_COOKIES | _NICHT_WEITERLEITEN | _NICHT_ANMELDEN))
            _ja(_SendRequest(anfrage, zeilen, len(zeilen), None, 0, 0, 0))
            _ja(_ReceiveResponse(anfrage, None))
            status, platz = w.DWORD(), w.DWORD(4)
            _ja(_QueryHeaders(anfrage, _STATUS, None, ctypes.byref(status), ctypes.byref(platz), None))
            if status.value in (301, 302, 303, 307, 308):
                ziel = ctypes.create_unicode_buffer(4096)
                platz = w.DWORD(ctypes.sizeof(ziel))
                return status.value, b"", ziel.value if _QueryHeaders(anfrage, _ZIEL, None, ziel, ctypes.byref(platz), None) else None
            inhalt, stueck, da, gelesen = bytearray(), ctypes.create_string_buffer(65536), w.DWORD(), w.DWORD()
            while len(inhalt) <= groesse:
                if time.monotonic() > ende:
                    raise TimeoutError
                _ja(_QueryDataAvailable(anfrage, ctypes.byref(da)))  # sonst wartete das Lesen, bis `stueck` voll ist
                if not da.value:
                    break
                _ja(_ReadData(anfrage, stueck, min(len(stueck), da.value, groesse + 1 - len(inhalt)), ctypes.byref(gelesen)))
                inhalt += stueck.raw[:gelesen.value]
            return status.value, bytes(inhalt), None
        finally:
            _CloseHandle(anfrage)
    finally:
        _CloseHandle(verbindung)
