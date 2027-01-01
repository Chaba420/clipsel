"""Die Signaltöne: selbst erzeugt, kurz, leise, erst nach dem Speichern und nur, wenn sie eingeschaltet sind."""
import array
import io
import os
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from clipping import ablauf, signalton
from tools import signaltoene


class Dateien(unittest.TestCase):
    def test_kurz_leise_und_selbst_erzeugt(self) -> None:
        self.assertEqual(sorted(p.name for p in signalton.ORDNER.iterdir()), ["fehler.wav", "gespeichert.wav"])
        for name, noten in signaltoene.TOENE.items():
            datei = signalton.ORDNER / f"{name}.wav"
            with wave.open(str(datei)) as w, wave.open(io.BytesIO(signaltoene.wav(noten))) as neu:
                werte, soll = array.array("h", w.readframes(w.getnframes())), array.array("h", neu.readframes(neu.getnframes()))
                self.assertLess(w.getnframes() / w.getframerate(), 0.5)
            self.assertLess(max(map(abs, werte)), 0.2 * 32768)
            self.assertLess(max(abs(werte[0]), abs(werte[-1])), 50)  # knackt nicht
            self.assertEqual(len(werte), len(soll))
            self.assertLessEqual(max(abs(a - b) for a, b in zip(werte, soll)), 1)  # andere Rechner runden anders


class Abspielen(unittest.TestCase):
    def test_haelt_nichts_auf_und_scheitert_still(self) -> None:
        los = threading.Event()

        def langsam(_datei: Path) -> None:
            los.wait(5)
            raise RuntimeError("kein Gerät")
        s = signalton.Signalton()
        with mock.patch.object(signalton, "_spiele", langsam), self.assertLogs(signalton._log, "WARNING") as log:
            beginn = time.monotonic()
            s.spiele("gespeichert")
            s.spiele("fehler")
            self.assertLess(time.monotonic() - beginn, 0.5)
            los.set()
            for t in [t for t in threading.enumerate() if t.name == "signalton"]:
                t.join(5)
        self.assertEqual(len(log.output), 1)  # nur einmal ins Protokoll

    @unittest.skipIf(sys.platform == "win32", "nur unter Linux")
    def test_linux(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            programm = Path(t) / "aplay"
            programm.write_text(f'#!/bin/sh\necho "$@" > {t}/gehoert\n')
            programm.chmod(0o755)
            with mock.patch.dict(os.environ, PATH=t):
                signalton._spiele(Path("/x/a b.wav"))
            self.assertEqual((Path(t) / "gehoert").read_text(), "-q /x/a b.wav\n")
            programm.unlink()
            with mock.patch.dict(os.environ, PATH=t), self.assertRaises(OSError):
                signalton._spiele(Path("/x.wav"))


class ImAblauf(unittest.TestCase):
    def test_nur_wenn_eingeschaltet(self) -> None:
        a = ablauf.Ablauf.__new__(ablauf.Ablauf)
        a.endet, a.einstellungen, a.signalton = False, {"signalton": False}, mock.Mock()
        a.arbeiter, a.fenster, a.clipfenster, a.platz = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        ereignisse = (("gespeichert", {"art": "clip", "pfad": "/x.mp4"}), ("gescheitert", {"art": "clip", "text": "x"}), ("hinweis", {"text": "y"}))
        for art, daten in ereignisse:
            a.ereignis(art, daten)
        a.signalton.spiele.assert_not_called()
        a.einstellungen["signalton"] = True
        for art, daten in ereignisse:
            a.ereignis(art, daten)
        self.assertEqual([c.args for c in a.signalton.spiele.call_args_list], [("gespeichert",), ("fehler",)])
        a.clipfenster.hinweis.assert_called_with("y")


if __name__ == "__main__":
    unittest.main()
