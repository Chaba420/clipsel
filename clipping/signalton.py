"""Zwei kurze, leise Töne: „gespeichert“ und „fehler“. Sie halten nie etwas auf; klappt es nicht, bleibt es still."""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import threading
from pathlib import Path

ORDNER = Path(__file__).resolve().parent / "toene"  # erzeugt von tools/signaltoene.py
_log = logging.getLogger(__name__)


def _spiele(datei: Path) -> None:
    if sys.platform == "win32":
        import winsound
        # kehrt sofort zurück; ein neuer Ton löst den alten ab
        winsound.PlaySound(str(datei), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return
    for befehl in (["paplay"], ["pw-play"], ["aplay", "-q"]):
        if shutil.which(befehl[0]):
            subprocess.run(befehl + [str(datei)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=5, check=True)
            return
    raise OSError("kein Programm zum Abspielen gefunden (paplay, pw-play oder aplay)")


class Signalton:
    def __init__(self) -> None:
        self._gemeldet = False

    def spiele(self, name: str) -> None:
        """In einem eigenen Thread: Schon das Öffnen des Tongeräts kann dauern."""
        def arbeit() -> None:
            try:
                _spiele(ORDNER / f"{name}.wav")
            except (OSError, RuntimeError, subprocess.SubprocessError) as fehler:
                if not self._gemeldet:
                    self._gemeldet = True
                    _log.warning("Signalton nicht möglich: %s", fehler)
        threading.Thread(target=arbeit, name="signalton", daemon=True).start()
