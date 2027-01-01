"""Mikrofone unter Linux: Liste der PulseAudio-Quellen und der Pegel für die Seite „Einstellungen“."""
from __future__ import annotations

import os
import re
import subprocess
import threading
from typing import Callable, Optional

from .prozess import mit_uns
from .tonrechnen import VOLL, spitze

_HAPPEN = 1600  # Bytes = 0,1 s bei 8 kHz, ein Kanal
BERUHIGT = 0.3  # Sekunden vom Abziehen oder Anstecken, bis der Tonserver ein neues Standardgerät gewählt hat
_GERAETE = re.compile("Event '(new|remove)' on source #|Event 'change' on server #")  # das zweite: ein anderes Standardgerät


def mikrofone() -> Optional[list[dict[str, str]]]:
    """[{id, name}] aller Quellen, die kein Mitschnitt einer Ausgabe sind; None, wenn sie sich nicht lesen lassen."""
    text = _pactl("list", "sources")
    return None if text is None else lies_quellen(text)


def _pactl(*befehl: str) -> Optional[str]:
    try:
        p = subprocess.run(["pactl", *befehl], capture_output=True, timeout=3, stdin=subprocess.DEVNULL,
                           env={**os.environ, "LC_ALL": "C"})  # sonst sind die Felder übersetzt
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


def _standard() -> str:
    """Der Name des Standardgeräts, "" wenn er sich nicht lesen lässt."""
    return next((z.partition(": ")[2] for z in (_pactl("info") or "").splitlines() if z.startswith("Default Source: ")), "")


def lies_quellen(text: str) -> list[dict[str, str]]:
    liste: list[dict[str, str]] = []
    felder: dict[str, str] = {}
    for zeile in text.splitlines():
        name, _, wert = zeile.strip().partition(": ")
        if name == "Name":
            felder = {"Name": wert}
        elif name == "Description":
            felder[name] = wert
        elif name == "Monitor of Sink" and wert == "n/a" and "Name" in felder:
            liste.append({"id": felder["Name"], "name": felder.get("Description") or felder["Name"]})
    return liste


def mikrofonquelle(geraet: str) -> Optional[str]:
    """Das gewählte Mikrofon, wenn es da ist, sonst "" für das Standardgerät: Mit einer fehlenden Quelle startet FFmpeg gar nicht.

    None, wenn das Standardgerät der Mitschnitt einer Ausgabe ist: So ist es in PipeWire, wenn gar kein Mikrofon da ist."""
    standard, liste = _standard(), mikrofone()
    if liste is None:
        return ""
    da = {m["id"] for m in liste}
    return geraet if geraet in da else "" if not standard or standard in da else None


def erreichbar(quelle: str) -> bool:
    """Bekommt FFmpeg von dieser Quelle Ton?"""
    try:
        return subprocess.run(["ffmpeg", "-v", "quiet", "-nostdin", "-f", "pulse", "-i", quelle, "-t", "0.01", "-f", "null", "-"],
                              stdin=subprocess.DEVNULL, timeout=5).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class Mikrofonwache:
    """Hält in `da` fest, ob es ein Mikrofon gibt. `pactl subscribe` schläft, bis der Tonserver etwas meldet.

    Ist das letzte abgezogen, hängt PipeWire den laufenden Strom an den Mitschnitt der Ausgabe, und FFmpeg erfährt davon nichts."""

    def __init__(self, geraet: str, da: bool) -> None:
        self._geraet, self.da = geraet, da
        self._ende = threading.Event()
        self._prozess: Optional["subprocess.Popen[bytes]"] = None
        self._sperre = threading.Lock()
        threading.Thread(target=self._lauf, name="mikrofonwache", daemon=True).start()

    def beende(self) -> None:
        with self._sperre:
            self._ende.set()
            if self._prozess is not None:
                self._prozess.terminate()

    def _lauf(self) -> None:
        with self._sperre:
            if self._ende.is_set():
                return
            try:
                self._prozess = p = subprocess.Popen(mit_uns(["pactl", "subscribe"]), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                     stderr=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
            except OSError:
                return
        with p:
            assert p.stdout is not None
            erste = True  # was vor ihr geschah, hat niemand gesehen
            for zeile in p.stdout:
                if (erste or _GERAETE.match(zeile.decode("utf-8", "replace"))) and not self._ende.wait(BERUHIGT):
                    self.da = mikrofonquelle(self._geraet) is not None
                erste = False


class Pegelmesser:
    """Hört beim Mikrofon mit und meldet aus einem eigenen Thread zehnmal je Sekunde die Spitze von 0 bis 1."""

    def __init__(self, geraet: str, melde: Callable[[float], None]) -> None:
        self._geraet, self._melde = geraet, melde
        self._ende = threading.Event()
        self._prozess: Optional["subprocess.Popen[bytes]"] = None
        self._sperre = threading.Lock()
        threading.Thread(target=self._lauf, name="pegel", daemon=True).start()

    def beende(self) -> None:
        with self._sperre:
            self._ende.set()
            if self._prozess is not None:
                self._prozess.terminate()

    def _lauf(self) -> None:
        quelle = mikrofonquelle(self._geraet)
        if quelle is None:
            return self._melde(0.0)
        befehl = ["ffmpeg", "-v", "quiet", "-nostdin", "-probesize", "32", "-f", "pulse", "-fragment_size", "3840", "-i",
                  quelle or "@DEFAULT_SOURCE@", "-ac", "1", "-ar", "8000", "-f", "s16le", "-flush_packets", "1", "-"]
        with self._sperre:
            if self._ende.is_set():
                return
            try:
                self._prozess = p = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except OSError:
                return
        with p:
            assert p.stdout is not None
            while len(daten := p.stdout.read(_HAPPEN)) == _HAPPEN and not self._ende.is_set():
                self._melde(spitze(daten) / VOLL)
        self._melde(0.0)  # abgezogen: der Balken soll nicht stehen bleiben
