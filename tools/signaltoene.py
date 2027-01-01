"""Erzeugt die beiden Signaltöne in clipping/toene/. Alles ist gerechnet, nichts stammt aus fremden Klängen.

Aufruf: python3 tools/signaltoene.py [ZIELORDNER]
"""
import io
import math
import struct
import sys
import wave
from pathlib import Path

RATE = 48000
LAUT = 0.16  # Spitze, 1.0 wäre Vollaussteuerung (etwa -16 dBFS)
# je Ton eine Folge aus (Beginn in s, Tonhöhe in Hz, Dauer in s)
TOENE = {"gespeichert": [(0.0, 784.0, 0.12), (0.08, 1174.7, 0.20)],  # steigt: g, d
         "fehler": [(0.0, 392.0, 0.16), (0.14, 293.7, 0.24)]}  # fällt: g, d


def wav(noten: list[tuple[float, float, float]]) -> bytes:
    werte = [0.0] * round(RATE * max(beginn + dauer for beginn, _, dauer in noten))
    for beginn, hoehe, dauer in noten:
        ab = round(beginn * RATE)
        for i in range(min(round(dauer * RATE), len(werte) - ab)):
            t = i / RATE
            huelle = min(1.0, t / 0.006) * math.cos(math.pi / 2 * t / dauer) ** 2  # weich an und aus, sonst knackt es
            werte[ab + i] += huelle * (math.sin(2 * math.pi * hoehe * t) + 0.18 * math.sin(4 * math.pi * hoehe * t))
    spitze = max(map(abs, werte))
    ziel = io.BytesIO()
    with wave.open(ziel, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", round(x / spitze * LAUT * 32767)) for x in werte))
    return ziel.getvalue()


if __name__ == "__main__":
    ordner = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "clipping" / "toene"
    ordner.mkdir(parents=True, exist_ok=True)
    for name, noten in TOENE.items():
        (ordner / f"{name}.wav").write_bytes(wav(noten))
