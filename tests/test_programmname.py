"""Der Programmname im Clip-Namen: säubern, nebenher suchen und nur fragen, wenn es eingeschaltet ist."""
import threading
import unittest
from unittest import mock

from clipping import ablauf, programmname
from clipping.einstellungen import VORGABEN
from clipping.programmname import frage_nebenher, mit_programm, ohne_programm, saeubere
from clipping.verwalten import pruefe_name


class Saeubern(unittest.TestCase):
    def test_brauchbar(self) -> None:
        for roh, name in (("Roblox", "Roblox"), ("  Mein   Spiel\t2 ", "Mein Spiel 2"), ("Spiel™: Teil/2 (R)", "Spiel Teil 2"),
                          ("Übung®", "Übung"), ("spiel.EXE", "spiel"), ("Spiel-Win64-Shipping.exe", "Spiel"), ("..a..", "a"),
                          ("\u202egpj.a", "gpj.a"), ("a\0b", "a b"), ("ゲーム", "ゲーム"), ("Shipping", "Shipping")):
            self.assertEqual(saeubere(roh), name, roh)

    def test_unbrauchbar(self) -> None:
        for roh in ("", "  ", "™", "???", "...", "CON", "nul.exe", "-", "\ud800"):
            self.assertEqual(saeubere(roh), "", roh)

    def test_laenge(self) -> None:
        for roh in ("x" * 500, "a " * 100, "🎮a" * 100):
            name = saeubere(roh)
            self.assertLessEqual(len(name), programmname.LAENGSTER)
            pruefe_name(name)

    def test_im_stamm(self) -> None:
        self.assertEqual(mit_programm("Roblox", "Clip 2026-12-29 14-30-12"), "Roblox 2026-12-29 14-30-12")
        self.assertEqual(mit_programm("Roblox", "Aufnahme 2026-12-29 14-30-12"), "Roblox Aufnahme 2026-12-29 14-30-12")
        self.assertEqual(mit_programm("", "Clip 2026"), "Clip 2026")


class Nebenher(unittest.TestCase):
    def test_wartet_nie(self) -> None:
        tor, fertig = threading.Event(), threading.Event()

        def lies() -> str:
            tor.wait(10)
            return "Spiel™"
        with mock.patch.object(programmname, "saeubere", lambda roh: (saeubere(roh), fertig.set())[0]):
            name = frage_nebenher(lambda: lies)
            self.assertEqual(name(), "")
            tor.set()
            fertig.wait(10)
            for t in threading.enumerate():
                if t.name == "programmname":
                    t.join(10)
        self.assertEqual(name(), "Spiel")

    def test_fehler_bleiben_folgenlos(self) -> None:
        def kaputt() -> str:
            raise OSError("weg")
        with self.assertLogs(programmname._log, "WARNING"):
            self.assertEqual(frage_nebenher(kaputt)(), "")  # type: ignore[arg-type]
        with self.assertLogs(programmname._log, "WARNING"):
            name = frage_nebenher(lambda: kaputt)
            for t in threading.enumerate():
                if t.name == "programmname":
                    t.join(10)
        self.assertEqual(name(), "")


class Schalter(unittest.TestCase):
    def test_nur_eingeschaltet(self) -> None:
        self.assertIs(VORGABEN["name_programm"], False)
        a = mock.Mock(einstellungen={"name_programm": False, "quelle": "bereich", "bereich": [1, 2, 300, 200]})
        with mock.patch.object(ablauf, "merke_vorn", return_value=lambda: "Spiel") as merke:
            ablauf.Ablauf.taste_gedrueckt(a, "taste_clip", 1.0)
            merke.assert_not_called()
            a.im_hauptthread.assert_called_with(a.taste, "taste_clip", 1.0, ohne_programm)
            a.einstellungen["name_programm"] = True
            ablauf.Ablauf.taste_gedrueckt(a, "taste_clip", 1.0)
            merke.assert_called_once_with("bereich", [1, 2, 300, 200])  # der Name richtet sich danach, was im Clip zu sehen ist


if __name__ == "__main__":
    unittest.main()
