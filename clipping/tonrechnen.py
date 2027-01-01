"""Rechenteile des Tons ohne Betriebssystem: Lautstärke mit sauberer Grenze und die Länge des Pegelbalkens."""
from __future__ import annotations

import math
from array import array

RATE, RAHMEN = 48000, 4  # Abtastwerte je Sekunde, Bytes je Abtastwert (Stereo, 16 Bit)
VOLL = 32767
_SENKEN = 48  # 1 ms: so schnell geht es leiser, wenn es sonst übersteuert
_HEBEN = 10.0  # Faktor je Sekunde: von 100 auf 200 Prozent in 0,1 s


def spitze(daten: bytes) -> int:
    """Der lauteste Wert, 0 bis 32768."""
    werte = array("h", daten)
    return max(max(werte), -min(werte)) if werte else 0


class Verstaerker:
    """Ändert die Lautstärke eines Stroms aus 16-Bit-Paketen; `prozent` darf ein anderer Thread jederzeit setzen.

    Was übersteuern würde, wird für diesen Augenblick leiser statt abgeschnitten. Jede Änderung läuft als kurze Rampe, damit nichts knackt.
    """

    def __init__(self, prozent: int = 100) -> None:
        self.prozent = prozent
        self._faktor = prozent / 100

    def wende_an(self, daten: bytes) -> bytes:
        ziel, alt = self.prozent / 100, self._faktor
        if ziel == alt == 1.0:
            return daten
        hoch = spitze(daten)
        if not hoch:  # in der Stille hört niemand einen Sprung
            self._faktor = ziel
            return daten
        ziel = min(ziel, VOLL / hoch)
        werte = array("h", daten)
        rahmen = len(werte) // 2
        if ziel < alt:
            rampe = min(_SENKEN, rahmen)
        else:
            ziel = min(ziel, alt + _HEBEN * rahmen / RATE)
            rampe = rahmen if ziel > alt else 0
        schritt = (ziel - alt) / rampe if rampe else 0.0
        neu = array("h", [max(-VOLL, min(VOLL, int(v * (alt + schritt * (i // 2 + 1))))) for i, v in enumerate(werte[:rampe * 2])])
        neu.extend([int(v * ziel) for v in werte[rampe * 2:]])  # hier kann nichts mehr übersteuern
        self._faktor = ziel
        return neu.tobytes()


def balken(anteil: float, prozent: int = 100) -> int:
    """Länge des Pegelbalkens, 0 bis 100, für eine Spitze von 0 bis 1: in Dezibel ab -60, sonst sähe man leise Stimmen nicht."""
    laut = min(1.0, anteil * prozent / 100)
    return round(max(0.0, 1 + math.log10(laut) / 3) * 100) if laut > 0 else 0
