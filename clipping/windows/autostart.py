"""Mit Windows starten: der Eintrag in der Registrierung, den auch das Installationsprogramm setzt. Dazu der Neustart, nachdem ein
anderes Installationsprogramm Clipsel geschlossen hat.

Gefragt wird immer Windows selbst, nie die Einstellungsdatei. Der Task-Manager schaltet einen Autostart ab, ohne ihn zu
löschen: Er merkt sich das in einem zweiten Schlüssel, dessen erstes Byte dann ungerade ist.
"""
from __future__ import annotations

import logging
import os
import re
import winreg
from ctypes import wintypes as w
from pathlib import Path
from typing import Any, Optional

from .win32 import HRESULT, dll, funktion

_log = logging.getLogger(__name__)
_kernel32 = dll("kernel32")
_RegisterApplicationRestart = funktion(_kernel32, "RegisterApplicationRestart", HRESULT, w.LPCWSTR, w.DWORD)
_UnregisterApplicationRestart = funktion(_kernel32, "UnregisterApplicationRestart", HRESULT)
_NUR_NACH_INSTALLATION = 1 | 2 | 8  # RESTART_NO_CRASH, RESTART_NO_HANG, RESTART_NO_REBOOT; dafür ist der Autostart da
_WIE = "-m clipping --leise"
NAME = "Clipsel"
START = r"Software\Microsoft\Windows\CurrentVersion\Run"
FREIGABE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
_FREI = b"\x02" + bytes(11)  # so schreibt es auch der Task-Manager
PYTHON = Path(__file__).resolve().parents[3] / "python" / "pythonw.exe"  # nur im fertigen Paket vorhanden


def befehl() -> Optional[str]:
    """None beim Lauf aus dem Quelltext und in Proben: Die dürfen den echten Eintrag nicht anfassen."""
    if os.environ.get("CLIPSEL_ORDNER") or not PYTHON.is_file():
        return None
    return f'"{PYTHON}" {_WIE}'


def melde_neustart_an() -> None:
    """Muss ein Installationsprogramm Dateien ersetzen, die Clipsel benutzt, schließt es Clipsel über den Restart Manager. Danach startet
    Windows es wieder, aber nur, wenn es das vorher weiß. Lief es da keine Minute, bleibt es aus."""
    if befehl() is not None:
        hr = _RegisterApplicationRestart(_WIE, _NUR_NACH_INSTALLATION)
        if hr != 0:
            _log.warning("Nicht zum Wiederstart angemeldet: 0x%08X", hr & 0xFFFFFFFF)


def melde_neustart_ab() -> None:
    """Wer Clipsel beendet, will es nicht zurück. Auch das eigene Installationsprogramm beendet es so und startet es danach selbst."""
    _UnregisterApplicationRestart()


def _lies(schluessel: str) -> Any:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, schluessel) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return None


def _schreibe(schluessel: str, art: int, wert: Any) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, schluessel, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, NAME, 0, art, wert)


def _abgeschaltet() -> bool:
    wert = _lies(FREIGABE)
    return isinstance(wert, bytes) and bool(wert) and bool(wert[0] & 1)


def stand() -> Optional[bool]:
    """Startet Clipsel mit Windows? None: lässt sich hier nicht einstellen."""
    if befehl() is None:
        return None
    zeile = _lies(START)
    if not isinstance(zeile, str) or not zeile or _abgeschaltet():
        return False
    programm = re.match(r'"([^"]+)"', zeile)
    return programm is None or os.path.isfile(programm[1])  # sonst gehört er einer gelöschten Fassung, und Windows startet nichts


def stelle(an: bool) -> bool:
    """False, wenn danach nicht gilt, was gewünscht war."""
    zeile = befehl()
    if zeile is None:
        return False
    try:
        if an:
            _schreibe(START, winreg.REG_SZ, zeile)
            if _abgeschaltet():
                _schreibe(FREIGABE, winreg.REG_BINARY, _FREI)
        elif _lies(START) is not None:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, START, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, NAME)
    except OSError:
        _log.exception("Autostart ließ sich nicht ändern")
    return stand() is an
