"""Was erst nach Stunden oder beim harten Beenden auffällt. Nur künstliche Bilder und Töne: kein Tongerät, kein Bildschirm, kein Fenster."""
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.test_windows_ton import Welt


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class DauerTest(unittest.TestCase):
    def _nimm_auf(self, quelle, dauer: float) -> bytes:
        with tempfile.TemporaryDirectory() as t:
            ziel = Path(t) / "ton.raw"
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "s16le", "-ar", "48000", "-ch_layout", "stereo", "-probesize", "32", "-i", quelle.name,
                            "-t", str(dauer), "-f", "s16le", "-y", str(ziel)], check=True, timeout=200, stdin=subprocess.DEVNULL)
            quelle.beende()
            return ziel.read_bytes()

    def test_ton_passt_nach_minuten_ohne_bild(self) -> None:
        """Bei stehendem Bild nimmt FFmpeg keinen Ton an. Danach lag er für den Rest des Laufs um alles über einer Minute zu früh, und FFmpeg
        hielt dafür das Bild an."""
        from clipping.windows import ton

        for welt in (Welt("eins"), Welt()):  # mit Paketen und ganz ohne
            with self.subTest(welt.da), mock.patch.object(ton._log, "warning"):
                beginn = time.monotonic()
                daten = self._nimm_auf(ton.Tonquelle(ton.COMPUTER, ton.uhr() - 130, oeffne=welt.oeffne), 131)
                self.assertLess(time.monotonic() - beginn, 15)
                self.assertEqual(len(daten), 131 * 48000 * 4)
                if welt.da:
                    links = memoryview(daten).cast("h")[::2].tolist()
                    self.assertAlmostEqual(next(i for i, wert in enumerate(links) if wert) / 48000, 130, delta=0.3)

    def test_auch_eine_probe_endet_mit_dem_programm(self) -> None:
        """Wird Clipsel währenddessen hart beendet, liefe eine Probe ohne Antwort sonst für immer weiter."""
        code = textwrap.dedent("""
            import subprocess, sys, threading, time
            from clipping.windows import strom
            echt = subprocess.Popen
            class Popen(echt):
                def __init__(self, *a, **k):
                    super().__init__(*a, **k)
                    threading.Timer(1.0, lambda: print(self.pid, flush=True)).start()
            strom.subprocess.Popen = Popen
            strom._probiere(strom.FFMPEG + ["-nostdin", "-f", "lavfi", "-i", "color,realtime", "-f", "null", "-"])
        """)
        with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as programm:
            probe = int(programm.stdout.readline())
            griff = self._oeffne(probe)
            self.addCleanup(self._schliesse, griff)
            self.assertFalse(self._endet(griff, 0))
            programm.kill()
        self.assertTrue(self._endet(griff, 5000))

    def _oeffne(self, nummer: int) -> int:
        """SYNCHRONIZE und PROCESS_TERMINATE; der Griff meint auch dann noch diesen Prozess, wenn Windows die Nummer neu vergibt."""
        import _winapi

        return _winapi.OpenProcess(0x00100001, False, nummer)

    def _endet(self, griff: int, millisekunden: int) -> bool:
        import _winapi

        return _winapi.WaitForSingleObject(griff, millisekunden) == 0

    def _schliesse(self, griff: int) -> None:
        import _winapi

        if not self._endet(griff, 0):
            _winapi.TerminateProcess(griff, 1)
        _winapi.CloseHandle(griff)


if __name__ == "__main__":
    unittest.main()
