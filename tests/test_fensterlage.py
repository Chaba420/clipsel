"""Das Hauptfenster öffnet, wo es zuletzt war, aber nie außerhalb der Bildschirme (reine Rechnung, läuft überall)."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from clipping.windows.fensterlage import Lage, lies, passe_ein, schirm_zu, schreibe, unsichtbar


def schirm(x, y, breite, hoehe, haupt=False, faktor=1.0):
    return SimpleNamespace(arbeit=(x, y, breite, hoehe), haupt=haupt, faktor=faktor)


HAUPT = schirm(0, 0, 1920, 1040, True)
LINKS = schirm(-2560, 0, 2560, 1400)
GROSS = schirm(1920, 0, 3840, 2100, faktor=2.0)


class Einpassen(unittest.TestCase):
    def test_bleibt_wo_es_war(self) -> None:
        for lage in (Lage(100, 80, 1200, 800, 96), Lage(-2000, 50, 1376, 899, 96, True)):
            self.assertEqual(passe_ein(lage, [HAUPT, LINKS]), lage)

    def test_bildschirm_fehlt(self) -> None:
        self.assertEqual(passe_ein(Lage(-2000, 50, 1376, 900, 96, True), [HAUPT]), Lage(272, 70, 1376, 900, 96, True))
        self.assertEqual(passe_ein(Lage(5000, 50, 1376, 900, 96), [LINKS, HAUPT])[:2], (272, 70))  # auf den Hauptbildschirm

    def test_ragt_hinaus_oder_ist_zu_gross(self) -> None:
        self.assertEqual(passe_ein(Lage(1500, -30, 1200, 800, 96), [HAUPT])[:4], (720, 0, 1200, 800))
        self.assertEqual(passe_ein(Lage(-8, -8, 2576, 1416, 96), [HAUPT])[:4], (0, 0, 1920, 1040))
        self.assertEqual(passe_ein(Lage(1900, 1030, 5, 5, 96), [HAUPT])[:4], (1280, 560, 640, 480))

    def test_andere_vergroesserung(self) -> None:
        self.assertEqual(passe_ein(Lage(2000, 100, 1000, 700, 96), [HAUPT, GROSS]), Lage(2000, 100, 2000, 1400, 192))
        self.assertEqual(passe_ein(Lage(100, 100, 2720, 1800, 192), [HAUPT]), Lage(100, 100, 1360, 900, 96))
        winzig = schirm(0, 0, 800, 560, True, 2.0)  # der Arbeitsbereich geht vor das Mindestmaß
        self.assertEqual(passe_ein(Lage(0, 0, 480, 360, 96), [winzig])[:4], (0, 0, 800, 560))

    def test_mindestmass(self) -> None:
        """640×480 fürs Auge, sichtbar gemessen; breiter als der halbe Arbeitsbereich wird es nie verlangt."""
        rand = (7, 0, 7, 7)
        self.assertEqual(passe_ein(Lage(100, 100, 16, 37, 96, rand=rand), [HAUPT])[2:4], (654, 487))
        klein = schirm(0, 0, 1024, 728, True)
        self.assertEqual(passe_ein(Lage(0, 0, 16, 37, 96), [klein])[2:4], (512, 480))
        self.assertEqual(passe_ein(Lage(-7, 0, 526, 735, 96, rand=rand), [klein])[:4], (-7, 0, 526, 735))  # halbiert bleibt halbiert

    def test_am_rand_angedockt(self) -> None:
        """Windows schiebt dabei den unsichtbaren Rahmen über den Rand; ohne ihn zu kennen, rückte das Fenster um 7 Punkte ein."""
        rand = (7, 0, 7, 7)
        for lage in (Lage(-7, 0, 974, 1047, 96, rand=rand), Lage(953, 0, 974, 1047, 96, rand=rand), Lage(953, 520, 974, 527, 96, True, rand)):
            self.assertEqual(passe_ein(lage, [HAUPT, LINKS]), lage)
        self.assertEqual(passe_ein(Lage(-50, 0, 974, 1047, 96, rand=rand), [HAUPT])[:4], (-7, 0, 974, 1047))  # mehr nicht
        self.assertEqual(passe_ein(Lage(1913, 0, 974, 1047, 96, rand=rand), [HAUPT, GROSS]), Lage(1913, 0, 1948, 2094, 192, rand=(14, 0, 14, 14)))
        self.assertEqual(unsichtbar((-7, 0, 967, 1047), (0, 0, 960, 1040)), rand)
        self.assertEqual(unsichtbar((0, 0, 900, 600), (0, 0, 0, 0)), (0, 0, 0, 0))

    def test_schirm_mit_dem_groessten_teil(self) -> None:
        self.assertIs(schirm_zu(Lage(-300, 0, 1000, 500, 96), [LINKS, HAUPT]), HAUPT)
        self.assertIsNone(schirm_zu(Lage(0, 5000, 1000, 500, 96), [LINKS, HAUPT]))
        self.assertIsNone(schirm_zu(Lage(0, 0, 10, 10, 96), []))


class Datei(unittest.TestCase):
    def test_hin_und_zurueck(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            datei = Path(t) / "neu" / "fenster.json"
            self.assertIsNone(lies(datei))
            lage = Lage(-5, 7, 1200, 800, 144, True, (10, 0, 10, 10))
            schreibe(datei, lage)
            self.assertEqual(lies(datei), lage)
            self.assertEqual([p.name for p in datei.parent.iterdir()], ["fenster.json"])
            schreibe(datei / "geht nicht.json", lage)  # der Ordner ist eine Datei: kein Fehler

    def test_defekt(self) -> None:
        gut = '{"x": 1, "y": 2, "breite": 800, "hoehe": 600, "dpi": 96, "maximiert": false}'
        with tempfile.TemporaryDirectory() as t:
            datei = Path(t) / "fenster.json"
            for text in ("", "[]", "7", "null", "{}", "[" * 100_000, gut[:-5], gut.replace("800", "0"), gut.replace("800", '"800"'), gut.replace("800", "NaN"),
                         gut.replace("800", "true"), gut.replace("1,", "1e9,", 1), gut.replace("96", "0"), gut.replace("false", "1"),
                         gut.replace('"x"', '"z"'), gut.replace("1,", "1" * 5000 + ",", 1)):
                datei.write_text(text, "utf-8")
                self.assertIsNone(lies(datei), text[:80])
            for rand in ("7", "[7, 0, 7]", "[7, 0, 7, -1]", "[7, 0, 7, 7.0]", "[7, 0, 7, 9999]", "[[], 0, 7, 7]", "null"):
                datei.write_text(gut[:-1] + f', "rand": {rand}}}', "utf-8")
                self.assertIsNone(lies(datei), rand)
            datei.write_bytes(b"\xff\xfe\x00")
            self.assertIsNone(lies(datei))
            datei.write_text(gut, "utf-8")
            self.assertEqual(lies(datei), Lage(1, 2, 800, 600, 96))


if __name__ == "__main__":
    unittest.main()
