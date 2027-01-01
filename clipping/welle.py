"""Die Tonwelle eines Clips für die Zeitleiste im Editor: Spitzenwerte über seine ganze Länge. Der Clip wird nur gelesen."""
from __future__ import annotations

import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Iterable, Optional

from .prozess import NEBENHER, NUR_MEDIEN, beende_hart, mit_uns

RATE = 8000  # Abtastwerte je Sekunde, genug für die Lautstärke
WERTE = 2000  # so viele Spitzenwerte hat ein Clip, nur ein winziger hat weniger
GEDULD = 120.0  # Sekunden für einen Clip, danach bleibt die Zeitleiste ohne Ton
# Was `ametadata` je Block schreibt. Die Zeit in Abtastwerten, denn die in Sekunden rundet FFmpeg bis Fassung 6 auf sechs Stellen
_ZEIT, _PEGEL = re.compile(rb"frame:\d+ +pts:(-?\d+)"), re.compile(rb"Peak_level=(-?(?:[\d.]+|inf))")


def _gesamt(dauer: float) -> int:
    return max(1, round(dauer * RATE))


def _filter(dauer: float) -> str:
    """Nennt zu jedem Block Ton Zeit und Spitze, `spitzen` liest sie. Eine Lücke bleibt dabei eine Lücke: `aresample=async` füllte sie mit
    Stille und hielte die im Arbeitsspeicher, 1,6 GB je Stunde, auch wenn die Datei nur ein paar Kilobyte groß ist."""
    gesamt = _gesamt(dauer)
    return (f"atrim=end={gesamt / RATE:.6f},aresample={RATE},aformat=sample_fmts=s16:channel_layouts=mono,asetnsamples=n={max(1, gesamt // WERTE)}:p=0,"
            "astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level,ametadata=print:key=lavfi.astats.Overall.Peak_level:file=-")


def spitzen(zeilen: Iterable[bytes], dauer: float) -> list[int]:
    """Spitzenwerte von 0 bis 100, gleichmäßig über `dauer` Sekunden verteilt; leer, wenn kein Ton kommt. Wo keiner ist, stehen Nullen."""
    gesamt = _gesamt(dauer)
    werte, stelle, gelesen = [0] * min(WERTE, gesamt), 0, False
    for zeile in zeilen:
        if zeit := _ZEIT.match(zeile):
            stelle = min(len(werte) - 1, max(0, int(zeit[1]) * len(werte) // gesamt))
        elif pegel := _PEGEL.search(zeile):
            werte[stelle], gelesen = max(werte[stelle], min(100, round(100 * 10 ** (float(pegel[1]) / 20)))), True
    return werte if gelesen else []


class Tonwelle:
    """Rechnet immer nur für einen Clip: Kommt ein anderer, ist der vorige Auftrag vorbei."""

    def __init__(self) -> None:
        self._sperre = threading.Lock()
        self._nummer = 0
        self._prozess: Optional["subprocess.Popen[bytes]"] = None

    def brich_ab(self, warte: bool = True) -> int:
        """Danach ist die Datei frei, ohne `warte` erst gleich: Hängt ihr Laufwerk, hielte das Warten den Hauptthread auf. Ergibt die Nummer
        für den nächsten Auftrag."""
        with self._sperre:
            self._nummer += 1
            prozess, self._prozess = self._prozess, None
            nummer = self._nummer
        if prozess:
            beende_hart(prozess) if warte else prozess.kill()
        return nummer

    def rechne(self, nummer: int, pfad: Path, dauer: float) -> Optional[list[int]]:
        """Dauert, also nie im Hauptthread. None: abgebrochen; leer: kein Ton oder nicht zu lesen."""
        befehl = ["ffmpeg", "-v", "error", "-nostdin", "-threads", "1", *NUR_MEDIEN, "-i", f"file:{pfad}", "-map", "0:a:0", "-vn", "-sn", "-dn",
                  "-af", _filter(dauer), "-f", "null", "-"]
        with self._sperre:
            if nummer != self._nummer:
                return None
            try:
                prozess = subprocess.Popen(befehl if sys.platform == "win32" else mit_uns(befehl), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                           stderr=subprocess.DEVNULL, **NEBENHER)
            except OSError:
                return []
            self._prozess = prozess
        uhr = threading.Timer(GEDULD, prozess.kill)
        uhr.daemon = True
        uhr.start()
        try:
            assert prozess.stdout is not None
            with prozess.stdout as strom:
                werte = spitzen(strom, dauer)
            gut = prozess.wait() == 0
        finally:
            uhr.cancel()
        with self._sperre:
            if nummer != self._nummer:
                return None
            self._prozess = None
        return werte if gut else []
