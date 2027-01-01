"""Grundlegende Prüfungen von Tastennamen, Einstellungen und Pfaden."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from clipping import aufnahme, pfade, speicherplatz
from clipping.einstellungen import VORGABEN, Einstellungen, gueltig
from clipping.tastennamen import zerlege


class Grundlagen(unittest.TestCase):
    def test_vorgaben_sind_gueltig(self) -> None:
        for name, wert in VORGABEN.items():
            self.assertTrue(gueltig(name, wert), name)
        self.assertFalse(VORGABEN["mikrofon"])

    def test_tasten(self) -> None:
        self.assertEqual(zerlege("Alt+F9"), (("Alt",), "F9"))
        self.assertIsNone(zerlege("A"))
        self.assertIsNone(zerlege("Umschalt+A"))

    def test_speichern_und_laden(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            datei = Path(t) / "e.json"
            e = Einstellungen(datei)
            self.assertTrue(e.setze("laenge", 60))
            self.assertFalse(e.setze("laenge", 61))
            self.assertEqual(Einstellungen(datei)["laenge"], 60)

    def test_uebernimmt_fruehere_einstellungen_einmal(self) -> None:
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {pfade._FEST[0]: t}):
            os.environ.pop("CLIPSEL_ORDNER", None)
            pfade.uebernimm_fruehere()  # nichts da: es entsteht auch nichts
            self.assertEqual(list(Path(t).iterdir()), [])
            alt, neu = Path(t) / "clippingtool" / "einstellungen.json", Path(t) / "clipsel" / "einstellungen.json"
            alt.parent.mkdir()
            alt.write_text("alt")
            with mock.patch.dict(os.environ, CLIPSEL_ORDNER=str(Path(t) / "probe")):
                pfade.uebernimm_fruehere()  # Proben fassen die echten Einstellungen nicht an
            self.assertEqual(list(Path(t).iterdir()), [alt.parent])
            pfade.uebernimm_fruehere()
            self.assertEqual(neu.read_text(), "alt")
            neu.write_text("neu")
            pfade.uebernimm_fruehere()
            self.assertEqual((alt.read_text(), neu.read_text()), ("alt", "neu"))

    @unittest.skipIf(os.name == "nt", "Windows kennt andere Rechte")
    def test_andere_konten_sehen_nichts(self) -> None:
        """Vorschaubilder und kleine Fassungen zeigen den Bildschirm, der Clip-Ordner bleibt, wie der Nutzer ihn hat."""
        with tempfile.TemporaryDirectory() as t:
            fest, lokal = Path(t) / "config", Path(t) / "cache"
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fest), "XDG_CACHE_HOME": str(lokal)}):
                os.environ.pop("CLIPSEL_ORDNER", None)
                (lokal / "clipsel").mkdir(parents=True)
                (lokal / "clipsel").chmod(0o755)  # aus einer früheren Fassung
                pfade.schuetze()
                self.assertEqual([p.stat().st_mode & 0o777 for p in (pfade.einstellungsdatei().parent, pfade.vorschau().parent, pfade.klein().parent)], [0o700] * 3)
                self.assertNotEqual(lokal.stat().st_mode & 0o777, 0o700)

    @unittest.skipIf(os.name == "nt", "Windows kennt andere Rechte")
    def test_neuer_clipordner_nur_fuer_das_eigene_konto(self) -> None:
        """Auch wenn erst ein Clip, ein Bild oder die Probe auf Platz ihn anlegt. Ein vorhandener behält seine Rechte."""
        def rechte(ordner: Path) -> int:
            return ordner.stat().st_mode & 0o777
        with tempfile.TemporaryDirectory() as t:
            neu, bild, da = Path(t) / "Videos" / "Clips", Path(t) / "Bilder", Path(t) / "da"
            self.assertTrue(speicherplatz.beschreibbar(neu))
            aufnahme.lege_png_ab(b"x", bild, "Bild")
            self.assertEqual((rechte(neu), rechte(bild)), (0o700, 0o700))
            da.mkdir()
            da.chmod(0o755)
            self.assertTrue(speicherplatz.beschreibbar(da))
            self.assertEqual(rechte(da), 0o755)


if __name__ == "__main__":
    unittest.main()
