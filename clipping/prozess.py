"""Wie Hilfsprogramme (FFmpeg) gestartet und notfalls abgebrochen werden, wohin ihre Meldungen gehen, und das Ende des eigenen Prozesses."""
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

# Unter Windows bekäme jedes FFmpeg sonst ein eigenes schwarzes Fenster, mitten im Spiel.
OHNE_FENSTER: dict[str, int] = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
# Dasselbe für Arbeit, die nicht drängt: Das Spiel geht vor.
NEBENHER: dict[str, int] = {"creationflags": 0x08000000 | 0x00004000} if sys.platform == "win32" else {}
# Für Dateien des Nutzers. Nur echte Medien-Container: Playlisten und Skripte (hls, concat, …) könnten andere Dateien oder Adressen nachladen
NUR_MEDIEN = ["-protocol_whitelist", "file,pipe", "-format_whitelist",
              "mov,matroska,avi,gif,mp3,ogg,flac,wav,mpegts,mpeg,flv,asf,aac,aiff"]


def ohne_beginn(dauer: float, beginn: float, format: str) -> float:
    """Länge einer Datei aus dem, was FFmpeg als Dauer und Startzeit nennt. Matroska und WebM nennen als Dauer das Ende: Beginnt die Datei
    nicht bei null, ist das zu lang oder zu kurz. Liegt das Ende nicht hinter dem Beginn, meint die Dauer schon die Länge.

    Unter einer Sekunde nach null zählt die Startzeit nicht: Beginnt eine Spur später als die andere, nennt FFmpeg manchmal deren Beginn, und
    die Datei gälte als zu kurz."""
    return dauer - beginn if format.startswith("matroska") and (beginn < 0 or 1 <= beginn < dauer) else dauer


MELDUNGEN_BIS, MELDUNGEN_BLEIBEN = 1_000_000, 100_000  # Bytes: ab wann gekürzt wird, und auf wie viel
_log = logging.getLogger(__name__)
_unbeendbar: "list[subprocess.Popen[bytes]]" = []


def mit_uns(befehl: list[str]) -> list[str]:
    """Linux: Der Prozess endet mit dem Thread, der ihn startet, auch wenn das Programm abstürzt.

    `KILL`, nicht `TERM`: Beim Absturz stirbt ein Thread nach dem anderen, und jeder schickt das Signal noch einmal. Nach dem vierten
    `TERM` bricht FFmpeg mitten im Signal ab und bleibt dabei im Treiber von NVIDIA hängen. Was es schrieb, steht schon in den Dateien."""
    return ["setpriv", "--pdeathsig", "KILL", *befehl] if shutil.which("setpriv") else befehl


def beende_hart(prozess: "subprocess.Popen[bytes]") -> None:
    """Steckt ein Prozess im Treiber fest, beendet ihn auch das System erst später. Darauf wartet hier niemand ewig."""
    prozess.kill()
    try:
        prozess.wait(5)
    except subprocess.TimeoutExpired:
        _log.error("FFmpeg (%d) lässt sich nicht beenden", prozess.pid)
        _unbeendbar.append(prozess)


def probiere(befehl: list[str], geduld: float, optionen: "dict[str, int]" = OHNE_FENSTER,
             binde: "Optional[Callable[[subprocess.Popen[bytes]], None]]" = None) -> "subprocess.CompletedProcess[bytes]":
    """Für Proben, die ein kaputter Grafiktreiber festhalten kann; `stderr` sind die Meldungen. Dauert es länger als `geduld` Sekunden, kommt
    `TimeoutExpired`. `subprocess.run` wartet danach ohne Grenze auf das Ende des Prozesses: Hängt er im Treiber, stünde hier auch Clipsel
    für immer, nähme nichts mehr auf und ließe sich nicht beenden. `binde` bekommt den Prozess gleich nach dem Start."""
    with tempfile.TemporaryFile() as meldungen:  # keine Pipe: Auch ihr Ende käme erst mit dem des Prozesses
        prozess = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=meldungen, **optionen)
        try:
            if binde:
                binde(prozess)
            code = prozess.wait(geduld)
        except subprocess.TimeoutExpired:
            beende_hart(prozess)
            raise
        meldungen.seek(0)
        return subprocess.CompletedProcess(befehl, code, None, meldungen.read())


class Meldungen:
    """Die Datei, in die ein lange laufendes FFmpeg schreibt. Sie wächst nicht über `MELDUNGEN_BIS` hinaus, wenn jemand sie regelmäßig kürzt."""

    def __init__(self, datei: Path) -> None:
        self._datei = datei
        self.strom = open(datei, "wb", buffering=0)
        self._gelesen = 0

    def kuerze(self) -> None:
        """Lässt nur das Neueste stehen.

        FFmpeg schreibt dort weiter, wo der gemeinsame Zeiger steht. Deshalb geht alles, was ihn bewegt, über denselben Griff:
        Sonst bliebe vor der nächsten Meldung ein Loch von der alten Größe."""
        try:
            if os.fstat(self.strom.fileno()).st_size <= MELDUNGEN_BIS:
                return
            with open(self._datei, "rb") as f:
                f.seek(-MELDUNGEN_BLEIBEN, os.SEEK_END)
                rest = f.read().partition(b"\n")[2]
            self.strom.seek(0)
            self.strom.truncate()
            self.strom.write(rest)
        except OSError:
            _log.warning("Die Meldungen von FFmpeg ließen sich nicht kürzen", exc_info=True)

    def lies_neue(self) -> str:
        """Was seit dem letzten Mal dazukam."""
        try:
            groesse = os.fstat(self.strom.fileno()).st_size
            if groesse == self._gelesen:
                return ""
            with open(self._datei, "rb") as f:
                f.seek(self._gelesen if groesse > self._gelesen else 0)  # kleiner: inzwischen gekürzt
                neu = f.read()
                self._gelesen = f.tell()
            return neu.decode("utf-8", "replace")
        except OSError:
            return ""

    def schliesse(self) -> None:
        self.strom.close()


def verlasse(code: int, geduld: float = 5.0) -> None:
    """Beendet das Programm. Python wartet dabei auf jeden Thread: Hängt einer an einem Laufwerk ohne Antwort, bliebe es unsichtbar am
    Leben und stünde unter Windows dem nächsten Start im Weg. Nach `geduld` Sekunden endet es deshalb trotzdem."""
    bis = time.monotonic() + geduld
    offen = [t for t in threading.enumerate() if t is not threading.current_thread() and not t.daemon]
    for t in offen:
        t.join(max(0.0, bis - time.monotonic()))
    haengt = [t.name for t in offen if t.is_alive()]
    if haengt:
        _log.warning("Beendet, obwohl noch etwas hängt: %s", ", ".join(haengt))
        logging.shutdown()
        os._exit(code)
    sys.exit(code)
