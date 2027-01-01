"""Hält FFmpeg das Bild an, wenn der Ton zu spät kommt? Echtes FFmpeg, Bild ohne eigene Eingabe wie bei `ddagrab`, Ton über eine Pipe."""
import array
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from clipping import aufnahme

DAUER, BLITZ, RATE = 5.0, 2.5, 48000


class Rohr:
    """Eine Pipe zu FFmpeg, unter Windows benannt wie bei `Tonquelle`."""

    def __init__(self) -> None:
        self.zu = False
        if sys.platform == "win32":
            import _winapi
            self.name, self.lesen = rf"\\.\pipe\clipsel-test-{uuid.uuid4().hex}", None
            self._ende = _winapi.CreateNamedPipe(self.name, 2, _winapi.PIPE_WAIT, 1, 1 << 20, 0, 0, 0)  # 2: PIPE_ACCESS_OUTBOUND
        else:
            self.lesen, self._ende = os.pipe()
            self.name = f"pipe:{self.lesen}"

    def verbinde(self) -> None:
        if sys.platform == "win32":
            import _winapi
            try:
                _winapi.ConnectNamedPipe(self._ende)
            except OSError as grund:
                if grund.winerror != 535:  # ERROR_PIPE_CONNECTED: FFmpeg war schneller und ist schon verbunden
                    raise
        elif self.lesen is not None:
            os.close(self.lesen)
            self.lesen = None

    def schreibe(self, daten: bytes) -> None:
        if sys.platform == "win32":
            import _winapi
            _winapi.WriteFile(self._ende, daten)
        else:
            os.write(self._ende, daten)

    def schliesse(self) -> None:
        if self.zu:
            return
        self.zu = True
        if sys.platform == "win32":
            import _winapi
            _winapi.CloseHandle(self._ende)
        else:
            os.close(self._ende)


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg fehlt")
class Tonvorsprung(unittest.TestCase):
    def nimm_auf(self, ordner: Path, *spaet: float) -> tuple[float, float, list[float]]:
        """(Anteil doppelter Bilder nach dem Anlauf, Zeit des Blitzes, Zeit des Tons in jeder Spur); `spaet` je Eingang, mit zweien
        entstehen wie bei Computerton und Mikrofon zusammen drei Spuren."""
        beginn, stand, rohre = time.time(), ordner / "stand", [Rohr() for _ in spaet]
        bild = (f"color=s=320x180:r=60,realtime,setpts='(time(0)-{beginn:.6f})/TB',"
                f"drawbox=c=white:t=fill:enable='gte(t,{BLITZ})'[bild]")
        befehl = ["ffmpeg", "-v", "error", "-stats_period", "0.2", "-progress", str(stand)]
        schlange = sys.platform != "win32" and aufnahme.warteschlange_da()
        for rohr in rohre:
            # Vor FFmpeg 7.0 zählt die Warteschlange noch, 9.1 lehnt sie bei Eingaben ab. Unter Windows lässt `strom.py` sie weg
            befehl += ["-thread_queue_size", "1024"] if schlange else []
            befehl += ["-f", "s16le", "-ar", str(RATE), "-ac", "2", "-probesize", "32", "-i", rohr.name]
        befehl += ["-filter_complex", bild, "-map", "[bild]"]
        befehl += aufnahme.tonteil(0, [100] * len(spaet), len(spaet) == 2, "alimiter=level=0:limit=1:latency=1" if len(spaet) == 2 else "")
        p = subprocess.Popen(befehl + aufnahme.kodieren("libx264", 60) + ["-tune", "zerolatency"] + aufnahme.stueckausgabe(ordner, True),
                             stdin=subprocess.DEVNULL, pass_fds=[r.lesen for r in rohre if r.lesen is not None])
        waechter = threading.Timer(DAUER + 10, p.kill)
        waechter.start()
        try:
            for rohr in rohre:
                rohr.verbinde()

            def spiele(rohr: Rohr, spaet: float) -> None:
                position = 0
                try:
                    while time.time() - beginn < DAUER:
                        soll = min(int((time.time() - beginn - spaet) * RATE), position + 2048)
                        if soll > position:
                            laut = (int(12000 * math.sin(i / 8)) if i >= BLITZ * RATE else 0 for i in range(position, soll))
                            rohr.schreibe(array.array("h", (w for v in laut for w in (v, v))).tobytes())
                            position = soll
                        time.sleep(0.01)
                finally:
                    rohr.schliesse()  # gleich: Auf den Ton einer offenen, stillen Pipe wartet FFmpeg, und der andere Thread hinge an seiner vollen
            # Je Pipe ein Thread wie bei `Tonquelle`. Einer für beide hinge an der vollen, während FFmpeg auf Ton aus der anderen wartet
            with ThreadPoolExecutor(len(rohre)) as spieler:
                spielt = [spieler.submit(spiele, rohr, s) for rohr, s in zip(rohre, spaet)]
            for eins in spielt:
                eins.result()
            time.sleep(0.2)
            p.terminate()
            p.wait(10)
        finally:
            for rohr in rohre:
                rohr.schliesse()
            waechter.cancel()
            p.kill()
            p.wait()
        text = stand.read_text()
        bilder, doppelt = ([int(z) for z in re.findall(rf"^{n}=\s*(\d+)", text, re.M)] for n in ("frame", "dup_frames"))
        ab = next(i for i, n in enumerate(bilder) if n > 60)
        ganz = ordner / "ganz.ts"
        ganz.write_bytes(b"".join(s.read_bytes() for s in aufnahme.stuecke(ordner)))

        def zeit(spur: str, filter_: str, muster: str) -> float:
            aus = subprocess.run(["ffmpeg", "-hide_banner", "-copyts", "-i", str(ganz), "-map", spur, *filter_.split(), "-f", "null", "-"],
                                 capture_output=True, text=True).stderr
            return float(re.findall(muster, aus)[0])
        return ((doppelt[-1] - doppelt[ab]) / (bilder[-1] - bilder[ab]),
                zeit("0:v", "-vf blackdetect=d=0.5", r"black_end:([\d.]+)"),
                [zeit(f"0:a:{n}", "-af silencedetect=n=-30dB:d=0.5", r"silence_end: ([\d.]+)") for n in range(1 if len(spaet) == 1 else 3)])

    def test_bild_laeuft_weiter_und_bleibt_gleichauf(self) -> None:
        # es spielt etwas; Stille gilt unter Windows erst nach 80 ms als solche. Mit zwei Eingängen entstehen drei Spuren
        faelle = ((0.02,), (0.12,), (0.24,), (0.02, 0.02), (0.02, 0.12), (0.02, 0.24), (0.24, 0.02))

        def lauf(spaet: tuple[float, ...]) -> tuple[float, float, list[float]]:
            with tempfile.TemporaryDirectory() as t:
                ergebnis = self.nimm_auf(Path(t), *spaet)
            doppelt, blitz, toene = ergebnis
            # War nur der Rechner kurz zu langsam? Ein echter Fehler, etwa ein fehlender Vorsprung, zeigt sich beim zweiten Mal genauso
            if doppelt >= 0.08 or any(abs(blitz - ton) >= 0.06 for ton in toene):
                with tempfile.TemporaryDirectory() as t:
                    return self.nimm_auf(Path(t), *spaet)
            return ergebnis
        # Jeder Fall dauert gut fünf echte Sekunden und rechnet dabei kaum. Unter Windows nacheinander: Dort ist es nicht erprobt
        with ThreadPoolExecutor(1 if sys.platform == "win32" else 4) as nebeneinander:
            laeufe = [nebeneinander.submit(lauf, spaet) for spaet in faelle]
        for spaet, ergebnis in zip(faelle, laeufe):
            with self.subTest(spaet=spaet):
                doppelt, blitz, toene = ergebnis.result()
                self.assertLess(doppelt, 0.08)
                self.assertEqual(len(toene), 1 if len(spaet) == 1 else 3)
                for ton in toene:
                    self.assertLess(abs(blitz - ton), 0.06, (blitz, toene))
                self.assertLess(max(toene) - min(toene), 0.002, toene)


if __name__ == "__main__":
    unittest.main()
