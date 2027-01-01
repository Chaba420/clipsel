"""Bildfolge im Selbsttest: das Muster, an dem jedes gemalte Bild zu erkennen ist, und die Auswertung einer Aufnahme davon.

Ohne Windows prüfbar. Gezählt wird in Bildern zu 1/60 s: Nummer n heißt, dass das Bild n/60 s nach dem Erscheinen des Prüffelds gemalt wurde.
"""
from __future__ import annotations

import cmath
import math
import statistics
from collections import Counter
from dataclasses import dataclass, field
from itertools import accumulate, groupby
from typing import Optional, Sequence

ZELLEN = 16  # zwölf für die Nummer, vier als Prüfsumme: Ein zufälliger Hintergrund geht so kaum als Prüffeld durch
RATE = 60
DUNKEL, HELL = 100, 156  # dazwischen ist eine Zelle nicht lesbar
STILLSTAND = 3  # ab so vielen Wiederholungen hintereinander sieht man es
MEISTE_GRUPPEN, MEISTE_STILLSTAENDE = 60, 8


def zellen(nummer: int) -> list[bool]:
    """Das Muster von links nach rechts, True heißt hell."""
    n = nummer & 0xFFF
    wert = n << 4 | ((n >> 8) ^ (n >> 4 & 15) ^ (n & 15) ^ 10)
    return [bool(wert >> i & 1) for i in reversed(range(ZELLEN))]


def nummer(helligkeit: Sequence[int]) -> Optional[int]:
    """Die Nummer zu den gemessenen Zellen; None, wenn dort nicht das Prüffeld zu sehen ist."""
    if len(helligkeit) != ZELLEN or any(DUNKEL <= v <= HELL for v in helligkeit):
        return None
    muster = [v > HELL for v in helligkeit]
    n = int("".join("01"[h] for h in muster[:12]), 2)
    return n if zellen(n) == muster else None


def lies(roh: bytes) -> list[Optional[int]]:
    """Je Bild der Aufnahme `ZELLEN` Bytes."""
    return [nummer(roh[i:i + ZELLEN]) for i in range(0, len(roh) - ZELLEN + 1, ZELLEN)]


def zahl(wert: float, stellen: int = 1) -> str:
    return f"{wert:.{stellen}f}".replace(".", ",")


def kurz(schritte: Sequence[int]) -> str:
    """„1x212 0x3 4 (0 2)x17“: gleiche Schritte und sich wiederholende Paare zusammengefasst."""
    gruppen, i = [], 0
    while i < len(schritte):
        einzeln = next((n for n, s in enumerate(schritte[i:]) if s != schritte[i]), len(schritte) - i)
        paare = 0
        while einzeln == 1 and i + 2 * paare + 2 <= len(schritte) and list(schritte[i + 2 * paare:i + 2 * paare + 2]) == list(schritte[i:i + 2]):
            paare += 1
        if paare > 1:
            gruppen.append(f"({schritte[i]} {schritte[i + 1]})x{paare}")
            i += 2 * paare
        else:
            gruppen.append(f"{schritte[i]}x{einzeln}" if einzeln > 1 else f"{schritte[i]}")
            i += einzeln
    mehr = len(gruppen) - MEISTE_GRUPPEN
    return " ".join(gruppen[:MEISTE_GRUPPEN]) + (f" … und {mehr} weitere Gruppen" if mehr > 0 else "")


@dataclass
class Malen:
    """Wann das Prüffeld wirklich gemalt hat."""
    zeiten: list[float]  # Sekunden seit dem Erscheinen

    def nummern(self) -> list[int]:
        return [int(z * RATE) for z in self.zeiten]

    def je_sekunde(self) -> float:
        dauer = self.zeiten[-1] - self.zeiten[0] if len(self.zeiten) > 1 else 0.0
        return (len(self.zeiten) - 1) / dauer if dauer else 0.0

    def text(self) -> str:
        abstaende = [b - a for a, b in zip(self.zeiten, self.zeiten[1:])]
        return (f"{len(self.zeiten)} Bilder, {zahl(self.je_sekunde())} je Sekunde, größter Abstand {max(abstaende, default=0) * 1000:.0f} ms, "
                f"{sum(a > 1.5 / RATE for a in abstaende)}-mal über {1500 / RATE:.0f} ms")


@dataclass
class Folge:
    bilder: int = 0  # lesbare Bilder, solange das Prüffeld zu sehen war
    unlesbar: int = 0  # dazwischen, etwa von einem anderen Fenster verdeckt
    doppelt: int = 0  # wiederholt, obwohl schon Neues gemalt war: liegt an der Aufnahme
    vorlage: int = 0  # wiederholt, weil nichts Neues gemalt war
    spruenge: int = 0
    ausgelassen: int = 0  # gemalt, aber nie aufgenommen
    luecke: int = 0  # so viele davon hintereinander
    rueckwaerts: int = 0
    laengster: int = 0  # so viele Wiederholungen hintereinander, die an der Aufnahme liegen
    schritte: list[int] = field(default_factory=list)
    halte: Counter[int] = field(default_factory=Counter)  # so viele Bilder lang stand eins -> wie oft
    stillstaende: list[tuple[float, int, int]] = field(default_factory=list)  # (Sekunde, Wiederholungen, davon Vorlage)

    def anteil(self) -> float:
        return self.doppelt / self.bilder if self.bilder else 0.0

    def text(self) -> str:
        return (f"{self.bilder} Bilder, {self.doppelt} doppelt ({zahl(self.anteil() * 100)} %), {self.spruenge} Sprünge, "
                f"längster Stillstand {self.laengster} Bilder"
                + (f", bis zu {self.luecke} Bilder am Stück fehlen" if self.luecke >= STILLSTAND > self.laengster else "") + (f", {self.unlesbar} nicht lesbar" if self.unlesbar else "")
                + (f", {self.rueckwaerts}-mal rückwärts" if self.rueckwaerts else ""))

    def fluessig(self) -> bool:
        """Einzelne Doppelte mit Sprung danach sind normal: Bildschirm und Aufnahme haben nicht genau denselben Takt."""
        ruckelt = self.laengster >= STILLSTAND or self.luecke >= STILLSTAND  # Verlorene Bilder ohne Wiederholung sieht man ebenso
        return not ruckelt and max(self.doppelt, self.ausgelassen) < self.bilder * 0.1 and not self.rueckwaerts

    def hindernis(self, malen: Malen) -> str:
        """Warum diese Folge nichts über die Aufnahme sagt; leer, wenn sie zu beurteilen ist."""
        if malen.je_sekunde() < 55 or self.vorlage > self.bilder * 0.1:  # dann ruckelt schon die Vorlage
            return "der Rechner malte das Prüffeld nicht gleichmäßig"
        return "das Prüffeld war zu oft verdeckt oder unlesbar" if self.unlesbar > self.bilder * 0.1 else ""

    def gruende(self, malen: Malen) -> list[str]:
        """Für den Bericht, wenn etwas auffällt."""
        zeilen = [f"Schritte (0 = dasselbe Bild noch einmal, 1 = das nächste): {kurz(self.schritte)}",
                  "Haltezeiten: " + ", ".join(f"{n} Bild{'er' if n > 1 else ''} {oft}-mal" for n, oft in sorted(self.halte.items())),
                  f"Malen: {malen.text()}",
                  f"Wiederholt, weil nichts Neues gemalt war: {self.vorlage}; gemalt, aber nicht aufgenommen: {self.ausgelassen}"]
        if self.stillstaende:
            schlimmste = sorted(sorted(self.stillstaende, key=lambda s: -s[1])[:MEISTE_STILLSTAENDE])
            zeilen.append(f"Stillstände ab {STILLSTAND} Bildern: {len(self.stillstaende)}, die längsten: " + ", ".join(
                f"bei {zahl(wann, 2)} s {n} Bilder" + (f" (davon {v} schon beim Malen)" if v else "") for wann, n, v in schlimmste))
        return zeilen


def sichtbar(nummern: Sequence[Optional[int]]) -> tuple[int, int]:
    """(erstes, letztes + 1) der Bilder, in denen das Prüffeld zu sehen war."""
    da = [i for i, n in enumerate(nummern) if n is not None]
    return (da[0], da[-1] + 1) if da else (0, 0)


def werte_aus(nummern: Sequence[Optional[int]], malen: Malen, anlauf: int = 0) -> Folge:
    """Nur die Zeit, in der das Prüffeld zu sehen war und gemalt wurde, ohne die ersten `anlauf` Bilder davon."""
    gemalt = sorted(set(malen.nummern()))
    bekannt = set(gemalt)
    nummern = [n if n in bekannt else None for n in nummern]  # was nie gemalt wurde, ist Zufall
    von, bis = sichtbar(nummern)
    if gemalt and gemalt[-1] in nummern:
        bis = nummern.index(gemalt[-1]) + 1  # danach wurde nicht mehr gemalt, das Prüffeld stand nur noch da
    ab = min(von + anlauf, bis)
    nummern = nummern[ab:bis]
    naechste = dict(zip(gemalt, gemalt[1:]))
    f = Folge(bilder=sum(n is not None for n in nummern), unlesbar=sum(n is None for n in nummern))
    f.schritte = [b - a for a, b in zip(nummern, nummern[1:]) if a is not None and b is not None]
    f.spruenge, f.rueckwaerts = sum(s > 1 for s in f.schritte), sum(s < 0 for s in f.schritte)
    luecken = [sum(a < g < b for g in gemalt) for a, b in zip(nummern, nummern[1:]) if a is not None and b is not None and b - a > 1]
    f.ausgelassen, f.luecke = sum(luecken), max(luecken, default=0)
    stelle = ab - von  # seit dem ersten Bild mit Prüffeld
    for n, gruppe in groupby(nummern):
        lang = len(list(gruppe))
        if n is not None:
            f.halte[lang] += 1
            # So lange war es wirklich das neueste Bild; was darüber hinausgeht, hat die Aufnahme verschlafen
            vorlage = min(lang - 1, naechste.get(n, n + 1) - n - 1)
            f.vorlage += vorlage
            f.doppelt += lang - 1 - vorlage
            f.laengster = max(f.laengster, lang - 1 - vorlage)
            if lang - 1 >= STILLSTAND:
                f.stillstaende.append((stelle / RATE, lang - 1, vorlage))
        stelle += lang
    return f


def tonabstand(werte: Sequence[int], blitze: Sequence[float], frequenz: float, dauer: float, rate: int = 48000, weit: float = 0.5) -> Optional[float]:
    """So viele Sekunden nach den Blitzen kommt der Piepton; None, wenn er nicht sicher zu finden ist.

    Gesucht wird nur seine Tonhöhe, und zwar mit demselben Abstand zu mehreren Blitzen: Nebenher kann Musik laufen oder jemand reden.
    """
    block, rand, pause = rate // 1000, 0.3, 50  # gerechnet wird in Millisekunden
    lang, spanne = round(dauer * 1000), round(weit * 1000)
    verlaeufe = []
    for blitz in blitze:
        ab = round((blitz - weit - rand) * 1000)
        bis = ab + 2 * spanne + round(2 * rand * 1000) + lang
        if ab < 0 or bis * block > len(werte):
            continue
        dreh = -2j * math.pi * frequenz / rate
        summen = [0j, *accumulate(sum(werte[i] * cmath.exp(dreh * i) for i in range(ms * block, (ms + 1) * block)) for ms in range(ab, bis))]

        def staerke(von: int, ende: int) -> float:
            return abs(summen[ende] - summen[von]) / ((ende - von) * block)
        anfang = round(rand * 1000)
        verlaeufe.append([staerke(t, t + lang) - (staerke(t - pause, t) + staerke(t + lang, t + lang + pause)) / 2
                          for t in range(anfang, anfang + 2 * spanne + 1)])
    if len(verlaeufe) < 2:
        return None
    gemeinsam = [statistics.median_low(v) for v in zip(*verlaeufe)]
    bester = max(range(len(gemeinsam)), key=gemeinsam.__getitem__)
    sonst = [v for i, v in enumerate(gemeinsam) if abs(i - bester) > lang]
    return (bester - spanne) / 1000 if gemeinsam[bester] > max(20.0, 2 * max(sonst, default=0.0)) else None
