"""„Clipsel deinstallieren“ unter Windows: öffnet das Deinstallationsprogramm der installierten Fassung. Gelöscht wird hier nichts.

`Deinstallieren.exe` (tools/clipsel.nsi) fragt selbst noch einmal und bittet das laufende Clipsel, sich zu beenden. Bis dahin läuft alles
weiter. Clips, Einstellungen und der Puffer bleiben immer.
"""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import threading
import winreg
from ctypes import wintypes as w
from pathlib import Path
from typing import Any

from .. import deinstallieren
from ..sprache import t
from . import autostart
from .win32 import dll, funktion

SCHLUESSEL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Clipsel"
WURZEL = Path(__file__).resolve().parents[3]  # im Paket der Ordner mit `programm` und `python`
PROGRAMM = "Deinstallieren.exe"  # gibt es nur nach dem Installieren, nie in der ZIP-Datei
_AllowSetForegroundWindow = funktion(dll("user32"), "AllowSetForegroundWindow", w.BOOL, w.DWORD)
_JEDER = 0xFFFFFFFF  # ASFW_ANY
_log = logging.getLogger(__name__)


def _eingetragen() -> Any:
    """Wohin das Installationsprogramm Clipsel gelegt hat, so wie es in der Registrierung steht."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SCHLUESSEL) as k:
            return winreg.QueryValueEx(k, "InstallLocation")[0]
    except OSError:
        return None


def moeglich() -> bool:
    """Nur, wenn dieses Programm die installierte Fassung ist: Eine ZIP-Fassung, der Quelltext oder eine Probe daneben träfe sonst sie."""
    ort = _eingetragen()
    if autostart.befehl() is None or not isinstance(ort, str) or not ort:
        return False
    try:
        return os.path.samefile(ort, WURZEL) and (WURZEL / PROGRAMM).is_file()
    except (OSError, ValueError):
        return False


def oeffne() -> bool:
    """Wartet auf Windows, das die Datei vielleicht erst prüft, also nie im Hauptthread."""
    if not moeglich():
        return False
    try:
        subprocess.Popen([str(WURZEL / PROGRAMM)], cwd=tempfile.gettempdir())  # aus dem Programmordner gestartet, hielte es ihn fest
    except OSError:
        _log.exception("Das Deinstallationsprogramm ließ sich nicht öffnen")
        return False
    return True


class Deinstallation(deinstallieren.Deinstallation):
    DAZU = {"setup": True}

    def _moeglich(self) -> bool:
        return moeglich()

    def _los(self, einstellungen: bool) -> None:
        """Ab hier fragt das andere Fenster. Bricht der Nutzer dort ab, erfährt Clipsel es nicht, deshalb ist der Knopf gleich wieder da."""
        self._setze({"zustand": "bereit"})
        self._a.toast(t("Das Deinstallationsprogramm öffnet sich."))
        _AllowSetForegroundWindow(_JEDER)  # sonst läge sein Fenster womöglich hinter diesem
        threading.Thread(target=lambda: self._a.im_hauptthread(self._geoeffnet, oeffne()), name="deinstallieren", daemon=True).start()

    def _geoeffnet(self, ging: bool) -> None:
        if not ging and not self._a.endet:
            self._setze({"zustand": "fehler", "text": t("Das Deinstallationsprogramm ließ sich nicht öffnen. Es ist nichts geändert. Du kannst "
                                                        "Clipsel auch in den Windows-Einstellungen unter „Apps“ entfernen.")})
