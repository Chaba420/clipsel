"""Startet und beendet den dauernd laufenden FFmpeg-Prozess unter Linux."""
from __future__ import annotations

import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from . import aufnahme, ton
from .flaeche import Flaeche
from .gemeinsam import MIKROFON_FEHLT
from .prozess import Meldungen, beende_hart, mit_uns
from .sprache import Satz, t

NACHSEHEN, NACHSEHEN_HOECHSTENS = 5.0, 300.0  # Sekunden bis zum ersten Blick, ob ein fehlender Ton wieder da ist, danach je doppelt so lang
_FEHLT = {("ton",): Satz("Der Ton des Computers ist gerade nicht erreichbar. Clipsel nimmt so lange ohne ihn auf und versucht es von selbst wieder."),
          ("mikrofon",): MIKROFON_FEHLT,
          ("mikrofon", "ton"): Satz("Gerade ist kein Ton erreichbar. Clipsel nimmt so lange ohne Ton auf und versucht es von selbst wieder.")}


class Strom:
    def __init__(self, bild: Optional[Sequence[str]] = None) -> None:
        self.nvenc: Optional[bool] = None
        self._bild = bild
        self._meldungen: Optional[Meldungen] = None
        self._isync: Optional[bool] = None
        self._warteschlange = True
        self._quellen: dict[str, str] = {}  # Einstellung -> Tonquelle im laufenden FFmpeg
        self._fehlt: dict[str, str] = {}  # dasselbe für Ton, mit dem FFmpeg gar nicht startet
        self._gewollt: tuple[Any, ...] = ()  # die Toneinstellungen, für die `_fehlt` gilt
        self._nachsehen_um, self._abstand = 0.0, NACHSEHEN
        self._sucher: Optional[threading.Thread] = None
        self._fund: list[str] = []  # schreibt der Thread des Suchers
        self._geraet = ""
        self._wache: Optional[ton.Mikrofonwache] = None
        self._mikrofon_da = False  # was sie beim letzten Blick sagte
        self._ausfall = ""

    def starte(self, e: Mapping[str, Any], flaeche: Flaeche, ordner: Path) -> "subprocess.Popen[bytes]":
        if self.nvenc is None:
            self.nvenc = aufnahme.nvenc_da()
        if self._isync is None:
            self._isync, self._warteschlange = aufnahme.isync_da(), aufnahme.warteschlange_da()
        if self.tonart(e) != self._gewollt:  # andere Toneinstellungen: noch einmal ganz von vorn
            self._gewollt, self._fehlt, self._abstand = self.tonart(e), {}, NACHSEHEN
        gewuenscht, self._geraet = e["mikrofon"], e["mikrofon_geraet"]
        e = self.hoerbar(e)
        if e["mikrofon"]:
            quelle = ton.mikrofonquelle(self._geraet)
            if quelle is None:
                self._ausfall = self._lasse_weg({"mikrofon": self._geraet or "@DEFAULT_SOURCE@"})
                e = self.hoerbar(e)
            else:
                e = {**e, "mikrofon_geraet": quelle}
        self._quellen = dict(zip([n for n in ("ton", "mikrofon") if e[n]], [quelle for quelle, _ in aufnahme.toneingaenge(e)]))
        befehl = aufnahme.puffer_befehl(e, flaeche, ordner, self.nvenc, self._bild, self._isync, self._warteschlange)
        self._meldungen = Meldungen(ordner / "ffmpeg.log")
        try:
            prozess = subprocess.Popen(mit_uns(befehl), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=self._meldungen.strom)
        except OSError:
            self._meldungen.schliesse()
            self._meldungen = None  # sonst scheiterte jede weitere Runde des Motors an der geschlossenen Datei
            raise
        if gewuenscht:
            self._mikrofon_da = e["mikrofon"]
            self._wache = ton.Mikrofonwache(self._geraet, self._mikrofon_da)
        return prozess

    def neuer_ausfall(self) -> str:
        """Der Satz für den Nutzer, wenn `starte` eben ohne Mikrofon auskommen musste, jeder nur einmal."""
        satz, self._ausfall = self._ausfall, ""
        return satz

    def kuerze_meldungen(self) -> None:
        if self._meldungen is not None:
            self._meldungen.kuerze()

    def halte_gleichlauf(self) -> None:
        """Hier stempelt FFmpeg Bild und Ton mit derselben Uhr."""

    def stoppe(self, prozess: "subprocess.Popen[bytes]", geduld: float = 5.0) -> None:
        """Auch für einen Prozess, der schon von selbst geendet hat. `geduld`: so lange darf er sauber abschließen."""
        if prozess.poll() is None:
            prozess.send_signal(signal.SIGINT)
            try:
                prozess.wait(geduld)
            except subprocess.TimeoutExpired:
                beende_hart(prozess)
        if self._meldungen is not None:
            self._meldungen.schliesse()
            self._meldungen = None
        if self._wache is not None:
            self._wache.beende()
            self._wache = None

    def tonart(self, e: Mapping[str, Any]) -> tuple[Any, ...]:
        """Was am Ton nur mit einem neuen FFmpeg anders wird."""
        return tuple(aufnahme.toneingaenge(e))

    def hoerbar(self, e: Mapping[str, Any]) -> Mapping[str, Any]:
        """Die Einstellungen ohne den Ton, den es gerade nicht gibt."""
        return {**e, **{n: False for n in self._fehlt}}

    def ton_weg(self) -> bool:
        """Brach eben eine Tonquelle ab, etwa weil der Tonserver endete? FFmpeg stockt dann 10 s und macht danach ohne Ton weiter.
        Oder ist das Mikrofon abgezogen? Dann nähme es an dessen Stelle den Ton des Computers auf."""
        if "mikrofon" in self._quellen and self._wache is not None and not self._wache.da:
            return True
        neu = self._meldungen.lies_neue() if self._meldungen is not None and self._quellen else ""
        return any(name in neu for name in ("/pulse @", *self._quellen.values()))  # so nennt FFmpeg ab 6 den Eingang, davor die Quelle

    def stelle_ton(self, e: Mapping[str, Any]) -> None:
        """Hier mischt FFmpeg allein: Jede Änderung steckt in `tonart`."""

    def gesperrt(self) -> bool:
        """Unter X11 gibt auch ein gesperrter Bildschirm ein Bild, das sich aufnehmen lässt."""
        return False

    def umgeschaltet(self, meldung: str) -> bool:
        """Nur Windows nimmt einem Programm den Bildschirm weg."""
        return False

    def sorte(self) -> str:
        """Nur Stücke derselben Sorte passen in eine Datei."""
        return "h264_nvenc" if self.nvenc else "libx264"

    def bild_ruht(self, flaeche: Optional[Flaeche], begonnen: bool = True) -> bool:
        """x11grab liefert auch bei stehendem Bild; hier ist eine Pause nie normal."""
        return False

    def nach_computeruhr(self, begonnen: bool) -> bool:
        """Kommen die Zeiten im Strom von der Uhr, die sich umstellen lässt? x11grab und pulse nehmen beide `av_gettime`."""
        return True

    def gescheitert(self, lief: float, code: Optional[int], meldung: str) -> str:
        """FFmpeg endete von selbst oder hing. Lag es am Ton, geht es ohne ihn weiter; zurück kommt der Satz dazu für den Nutzer."""
        genannt = {n for n, quelle in self._quellen.items() if quelle in meldung or "'pulse'" in meldung}  # das zweite: FFmpeg ohne PulseAudio
        if not genannt:
            return ""
        # FFmpeg nennt nur die erste. Ohne Tonserver fehlt auch die andere, und dann reicht ein Satz
        weg = {n: quelle for n, quelle in self._quellen.items() if n in genannt or not ton.erreichbar(quelle)}
        return self._lasse_weg(weg)

    def _lasse_weg(self, weg: Mapping[str, str]) -> str:
        self._fehlt.update(weg)
        self._nachsehen_um = time.monotonic() + self._abstand
        return t(_FEHLT[tuple(sorted(weg))])

    def nimm_besseren(self) -> bool:
        """Beim Encoder bleibt es hier. Es geht um fehlenden Ton: True, wenn er wieder da ist und ein neuer Start ihn aufnähme."""
        fund, self._fund = self._fund, []
        da = [n for n in fund if self._fehlt.pop(n, None)]
        if da:
            return True
        jetzt = time.monotonic()
        if self._wache is not None and self._wache.da != self._mikrofon_da:
            self._mikrofon_da = self._wache.da
            if self._mikrofon_da:
                self._nachsehen_um = 0.0  # eben angesteckt
        if self._fehlt and jetzt >= self._nachsehen_um and not (self._sucher and self._sucher.is_alive()):
            self._abstand = min(self._abstand * 2, NACHSEHEN_HOECHSTENS)
            self._nachsehen_um = jetzt + self._abstand
            self._sucher = threading.Thread(target=self._sieh_nach, args=(dict(self._fehlt),), name="tonsuche", daemon=True)
            self._sucher.start()
        return False

    def _sieh_nach(self, fehlt: Mapping[str, str]) -> None:
        fund = []
        for n, quelle in fehlt.items():
            if n == "mikrofon":
                gefunden = ton.mikrofonquelle(self._geraet)
                if gefunden is None:
                    continue  # auch der Mitschnitt einer Ausgabe liefert Ton
                quelle = gefunden or "@DEFAULT_SOURCE@"
            if ton.erreichbar(quelle):
                fund.append(n)
        self._fund = fund

    def von_vorn(self) -> None:
        """Neue Einstellungen: Vielleicht hat der Nutzer gerade den Ton in Ordnung gebracht."""
        self._nachsehen_um = 0.0
