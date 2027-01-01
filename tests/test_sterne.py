"""Sterne: überleben den Neustart und kaputte Dateien, und nichts davon wird je überschrieben."""
import errno
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from clipping import pfade, sterne
from clipping.sterne import NICHT_LESBAR, Sterne, marke

A, B, C = (marke(n, 1) for n in "abc")


class Ablage(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name) / "clipsel"
        self.datei = self.ordner / "sterne.json"

    def namen(self) -> list[str]:
        return sorted(p.name for p in self.ordner.iterdir())

    def schreibe(self, text: str) -> None:
        self.ordner.mkdir(exist_ok=True)
        self.datei.write_text(text, "utf-8")

    def test_neustart(self) -> None:
        s = Sterne(self.datei)
        self.assertFalse(self.ordner.exists())  # ohne Stern keine Datei
        self.assertTrue(s.setze(A, True) and s.setze(B, True) and s.setze(A, False) and s.setze(C, False))
        s = Sterne(self.datei)
        self.assertEqual([s.hat(m) for m in (A, B, C)], [False, True, False])
        self.assertIsNone(s.hinweis)
        self.assertEqual(self.namen(), ["sterne.json"])

    def test_marke(self) -> None:
        self.assertEqual(len({A, marke("a", 2), marke("A", 1), marke("ä 🎮", 1), marke("\udcff", 1), marke("\ud800", 1)}), 6)

    def test_viele(self) -> None:
        viele = sorted(marke("x", i) for i in range(30_000))
        self.schreibe(json.dumps(viele))
        s = Sterne(self.datei)
        self.assertTrue(s.setze(A, True))
        self.assertEqual(json.loads(self.datei.read_text("utf-8")), sorted([*viele, A]))

    def test_umbenannt_und_vergessen(self) -> None:
        s = Sterne(self.datei)
        s.setze(A, True)
        s.umbenannt(A, B)
        self.assertEqual([Sterne(self.datei).hat(m) for m in (A, B)], [False, True])
        s.umbenannt(C, B)  # der Clip ohne Stern bekommt keinen, der von einem verschwundenen übrig ist
        self.assertFalse(s.hat(B))
        s.setze(A, True)
        s.vergiss(A)
        self.assertFalse(s.hat(A))
        s.speichere()
        self.assertFalse(Sterne(self.datei).hat(A))

    def test_kaputte_datei_wird_beiseitegelegt(self) -> None:
        kaputte = ("", "\0\0\0", '{"a": 1}', "[" * 100_000, "7")
        for kaputt in kaputte:
            self.schreibe(kaputt)
            with self.assertLogs("clipping.sterne"):
                s = Sterne(self.datei)
            self.assertEqual(s.hinweis, NICHT_LESBAR)
            self.assertFalse(self.datei.exists())
        self.assertTrue(s.setze(A, True))
        self.assertTrue(Sterne(self.datei).hat(A))
        beiseite = [self.ordner / n for n in ("sterne.defekt.json", *(f"sterne.defekt{i}.json" for i in range(2, 6)))]
        self.assertEqual([p.read_text("utf-8") for p in beiseite], list(kaputte))

    def test_was_lesbar_ist_bleibt(self) -> None:
        text = json.dumps([A, 7, None, "zu kurz", [B], B])
        self.schreibe(text)
        with self.assertLogs("clipping.sterne"):
            Sterne(self.datei)
        s = Sterne(self.datei)
        self.assertEqual([s.hat(m) for m in (A, B)], [True, True])
        self.assertIsNone(s.hinweis)
        self.assertEqual((self.ordner / "sterne.defekt.json").read_text("utf-8"), text)

    def test_gerade_nicht_lesbar(self) -> None:
        """Hält jemand die Datei fest, ist sie nicht kaputt: nichts ersetzen, später noch einmal lesen."""
        Sterne(self.datei).setze(A, True)
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("gesperrt")), self.assertLogs("clipping.sterne"):
            s = Sterne(self.datei)
            self.assertFalse(s.setze(B, True))
            s.vergiss(A)
            s.umbenannt(A, C)
        self.assertEqual((s.hinweis, self.namen()), (None, ["sterne.json"]))
        s.speichere()
        self.assertTrue(s.hat(A))
        self.assertTrue(s.setze(B, True))
        self.assertEqual([Sterne(self.datei).hat(m) for m in (A, B)], [True, True])

    def test_umbenannt_sobald_es_wieder_geht(self) -> None:
        """Beim Start war die Datei gesperrt und seitdem hat sie niemand gelesen: Der Stern geht trotzdem mit."""
        s = Sterne(self.datei)
        s.setze(A, True)
        s.setze(B, True)
        for tu, da in ((lambda s: s.umbenannt(A, C), [False, True, True]), (lambda s: (s.vergiss(B), s.speichere()), [False, False, True])):
            with mock.patch.object(Path, "read_text", side_effect=PermissionError("gesperrt")), self.assertLogs("clipping.sterne"):
                s = Sterne(self.datei)
            tu(s)
            self.assertEqual([Sterne(self.datei).hat(m) for m in (A, B, C)], da)

    def test_beiseitelegen_geht_nicht(self) -> None:
        self.schreibe("kaputt")
        with mock.patch.object(sterne.os, "rename", side_effect=PermissionError("gesperrt")), self.assertLogs("clipping.sterne"):
            s = Sterne(self.datei)
            self.assertFalse(s.setze(A, True))
        self.assertEqual(self.datei.read_text("utf-8"), "kaputt")

    def test_schreiben_geht_nicht(self) -> None:
        s = Sterne(self.datei)
        s.setze(A, True)
        with mock.patch.object(sterne.os, "replace", side_effect=OSError("voll")), self.assertLogs("clipping.sterne"):
            self.assertFalse(s.setze(B, True) or s.setze(A, False))
            s.umbenannt(A, C)
        self.assertEqual([s.hat(m) for m in (A, B, C)], [False, False, True])
        self.assertTrue(Sterne(self.datei).hat(A))
        s.speichere()  # holt das Umbenennen nach
        self.assertEqual([Sterne(self.datei).hat(m) for m in (A, C)], [False, True])

    def test_laufwerk_ohne_fsync(self) -> None:
        """Manche Netzlaufwerke und FUSE lehnen es ab. Dort muss das bloße Schreiben genügen."""
        griff = "clipping.windows.win32.sichere_griff" if os.name == "nt" else "os.fsync"
        with mock.patch("os.fsync", side_effect=OSError(errno.EINVAL, "kenne ich nicht")), \
                mock.patch(griff, side_effect=OSError(errno.EINVAL, "kenne ich nicht", None, 1)):
            self.assertTrue(Sterne(self.datei).setze(A, True))
        self.assertTrue(Sterne(self.datei).hat(A))

    def test_ort(self) -> None:
        self.assertEqual(pfade.sterne().parent, pfade.einstellungsdatei().parent)


if __name__ == "__main__":
    unittest.main()
