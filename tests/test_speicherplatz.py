"""Freier Speicherplatz: wann gewarnt wird, dass es nur einmal geschieht, und was die Seite erfährt."""
import contextlib
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from clipping import speicherplatz
from clipping.ablauf import Ablauf
from clipping.einstellungen import Einstellungen
from clipping.speicherplatz import GB, Platz, Platzwache, warnung


class Warnung(unittest.TestCase):
    def test_genug(self) -> None:
        self.assertEqual(warnung(Platz(1, 5 * GB), Platz(2, 5 * GB)), (set(), ""))
        self.assertEqual(warnung(None, None), (set(), ""))

    def test_welcher_datentraeger(self) -> None:
        knapp, text = warnung(Platz(1, int(4.24 * GB)), Platz(1, int(4.24 * GB)))
        self.assertEqual(knapp, {1})
        self.assertIn("nur noch 4,2 GB frei. Unter 2 GB", text)
        self.assertNotIn("Puffer", text)
        knapp, text = warnung(Platz(1, GB), Platz(2, 90 * GB))
        self.assertEqual((knapp, "voll" in text, "Puffer" in text), ({1}, True, False))
        knapp, text = warnung(Platz(1, 90 * GB), Platz(2, GB))
        self.assertEqual((knapp, "Puffers sind nur noch 1,0 GB" in text), ({2}, True))
        self.assertEqual(warnung(None, Platz(2, GB))[0], {2})

    def test_laufende_aufnahme_braucht_am_ende_noch_einmal_platz(self) -> None:
        self.assertEqual(warnung(Platz(1, 12 * GB), Platz(2, 90 * GB), 6 * GB), (set(), ""))
        knapp, text = warnung(Platz(1, 12 * GB), Platz(2, 90 * GB), 8 * GB)
        self.assertEqual(knapp, {1})
        self.assertIn("12,0 GB frei, die laufende Aufnahme braucht davon schon 8,0 GB", text)


class Wache(unittest.TestCase):
    def setUp(self) -> None:
        self.frei = {"clips": Platz(1, 90 * GB), "puffer": Platz(2, 90 * GB)}
        p = mock.patch.object(speicherplatz, "lies", lambda ordner: self.frei[ordner.name])
        p.start()
        self.addCleanup(p.stop)

    def wache(self, gewarnt: bool = False) -> Platzwache:
        return Platzwache(lambda: Path("clips"), Path("puffer"), mock.Mock(), gewarnt)

    def test_nur_einmal_bis_wieder_genug_da_ist(self) -> None:
        w = self.wache()
        self.assertEqual(w.pruefe(), ({"frei": 90 * GB, "wenig": False, "puffer_frei": None, "gewarnt": False}, ""))
        gewarnt = []
        for frei in (4, 3, 6, 4, 9, 4, 4):  # 6 GB sind noch keine Entwarnung
            self.frei["clips"] = Platz(1, frei * GB)
            gewarnt.append(bool(w.pruefe()[1]))
        self.assertEqual(gewarnt, [True, False, False, False, False, True, False])
        self.frei["puffer"] = Platz(2, GB)  # ein anderer Datenträger ist etwas Neues
        stand, text = w.pruefe()
        self.assertIn("Puffers", text)
        self.assertEqual(stand, {"frei": 4 * GB, "wenig": True, "puffer_frei": GB, "gewarnt": True})

    def test_nach_dem_neustart_nicht_noch_einmal(self) -> None:
        self.frei["clips"] = Platz(1, GB)
        w = self.wache(gewarnt=True)
        stand, text = w.pruefe()
        self.assertEqual((stand["gewarnt"], text), (True, ""))
        self.frei["clips"] = Platz(1, 90 * GB)
        self.assertFalse(w.pruefe()[0]["gewarnt"])
        self.frei["clips"] = Platz(1, GB)
        self.assertTrue(w.pruefe()[1])

    def test_laufwerk_fehlt(self) -> None:
        self.frei["clips"] = None
        self.assertEqual(self.wache().pruefe(), ({"frei": None, "wenig": False, "puffer_frei": None, "gewarnt": False}, ""))

    def test_thread_meldet_sofort_und_auf_bitte(self) -> None:
        da = threading.Semaphore(0)
        w = Platzwache(lambda: Path("clips"), Path("puffer"), lambda stand, text: da.release())
        w.starte()
        self.assertTrue(da.acquire(timeout=5))
        w.schau()
        self.assertTrue(da.acquire(timeout=5))
        w.setze_aufnahme(True)
        self.assertTrue(da.acquire(timeout=5))
        w.setze_aufnahme(True)  # nichts Neues, kein weiterer Blick
        w.beende()
        w._thread.join(5)
        self.assertFalse(w._thread.is_alive())


class Datentraeger(unittest.TestCase):
    def test_lies_und_groesse(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t)
            da, fehlt = speicherplatz.lies(ordner), speicherplatz.lies(ordner / "noch" / "nicht da")
            self.assertEqual(da.laufwerk, fehlt.laufwerk)
            self.assertGreater(da.frei, 0)
            (ordner / "lauf-1").mkdir()
            (ordner / "lauf-1" / "a.ts").write_bytes(b"x" * 1000)
            (ordner / "lauf-1" / "b.ts").write_bytes(b"x" * 24)
            self.assertEqual(speicherplatz.groesse(ordner), 1024)
            self.assertEqual(speicherplatz.groesse(ordner / "fehlt"), 0)

    @unittest.skipIf(sys.platform == "win32", "nur unter Linux fragt `stat` hier noch einmal nach")
    def test_ein_stueck_verschwindet_beim_zaehlen(self) -> None:
        """Während einer Aufnahme zieht jede Sekunde eines um. Alles danach muss trotzdem zählen, sonst fehlt die Warnung vor dem vollen Datenträger."""
        with tempfile.TemporaryDirectory() as t:
            lauf = Path(t) / "lauf-1"
            lauf.mkdir()
            for n in range(20):
                (lauf / f"{n}.ts").write_bytes(bytes(100))
            echt = os.scandir

            def scandir(ordner):
                inhalt = echt(ordner)
                if Path(ordner) != lauf:
                    return inhalt
                with inhalt:
                    alle = list(inhalt)
                Path(alle[0].path).unlink()
                return contextlib.nullcontext(iter(alle))
            with mock.patch.object(speicherplatz.os, "scandir", scandir):
                self.assertEqual(speicherplatz.groesse(Path(t)), 1900)


class ImAblauf(unittest.TestCase):
    def test_meldet_und_merkt_es_sich(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            a = Ablauf.__new__(Ablauf)
            a.einstellungen, a.fenster, a.clipfenster = Einstellungen(Path(t) / "e.json"), mock.Mock(), mock.Mock()
            a.zeige_platz({"frei": GB, "wenig": True, "puffer_frei": None, "gewarnt": True}, "Wenig Speicherplatz")
            a.clipfenster.hinweis.assert_called_once_with("Wenig Speicherplatz")
            self.assertEqual([c.args[0]["typ"] for c in a.fenster.sende.call_args_list], ["stand", "toast"])
            self.assertEqual(a.fenster.sende.call_args_list[0].args[0]["platz"], {"frei": GB, "wenig": True, "puffer_frei": None})
            self.assertTrue(Einstellungen(Path(t) / "e.json")["platz_gewarnt"])
            a.zeige_platz({"frei": 90 * GB, "wenig": False, "puffer_frei": None, "gewarnt": False}, "")
            a.clipfenster.hinweis.assert_called_once()
            self.assertFalse(Einstellungen(Path(t) / "e.json")["platz_gewarnt"])


if __name__ == "__main__":
    unittest.main()
