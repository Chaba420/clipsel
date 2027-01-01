"""Die Auswertung der Bildfolge im Selbsttest: Sie muss das Prüffeld sicher erkennen und sagen, woran ein Stocken liegt."""
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import windows_bildfolge as b  # noqa: E402


def malen(nummern) -> b.Malen:
    return b.Malen([(n + 0.5) / 60 for n in nummern])


class Tonabstand(unittest.TestCase):
    BLITZE = (1.5, 4.0, 6.5)

    def ton(self, versatz, laut=3000, nebenher=0):
        """Acht Sekunden mit Pieptönen `versatz` nach den Blitzen; `nebenher` spielt eine laute Melodie mit Rauschen."""
        zufall = random.Random(5)
        toene = [zufall.choice((440, 660, 880, 1318.5, 1760, 1864.7)) for _ in range(40)]
        werte = []
        for i in range(8 * 48000):
            t = i / 48000
            v = nebenher * (math.sin(2 * math.pi * toene[int(t * 5)] * t) + zufall.uniform(-0.5, 0.5)) if nebenher else 0.0
            if versatz is not None and any(0 <= t - b - versatz < 0.15 for b in self.BLITZE):
                v += laut * math.sin(2 * math.pi * 1812 * t)
            werte.append(int(v))
        return werte

    def test_findet_den_abstand(self) -> None:
        for versatz, nebenher in ((0.015, 0), (-0.131, 0), (0.05, 9000)):
            with self.subTest(versatz=versatz, nebenher=nebenher):
                gefunden = b.tonabstand(self.ton(versatz, nebenher=nebenher), self.BLITZE, 1812, 0.15)
                self.assertIsNotNone(gefunden)
                self.assertAlmostEqual(gefunden, versatz, delta=0.006)

    def test_raet_nicht(self) -> None:
        self.assertIsNone(b.tonabstand(self.ton(None, nebenher=9000), self.BLITZE, 1812, 0.15))  # nur die Melodie
        self.assertIsNone(b.tonabstand([0] * 8 * 48000, self.BLITZE, 1812, 0.15))
        self.assertIsNone(b.tonabstand(self.ton(0.0), self.BLITZE[:1], 1812, 0.15))  # ein Blitz allein beweist nichts


class Bildfolge(unittest.TestCase):
    def test_muster_hin_und_zurueck(self) -> None:
        for n in (0, 1, 77, 659, 4095):
            self.assertEqual(b.nummer([230 if an else 40 for an in b.zellen(n)]), n)
        muster = [230 if an else 40 for an in b.zellen(300)]
        for i in range(b.ZELLEN):  # eine falsche Zelle fällt immer auf
            falsch = [*muster]
            falsch[i] = 270 - falsch[i]
            self.assertIsNone(b.nummer(falsch))
        for flaeche in (0, 32, 128, 255):  # einfarbiger Hintergrund
            self.assertIsNone(b.nummer([flaeche] * b.ZELLEN))
        self.assertEqual(b.lies(bytes(muster) + bytes(b.ZELLEN) + b"\0"), [300, None])

    def test_ruhige_zeit_davor_zaehlt_nicht(self) -> None:
        f = b.werte_aus([None] * 147 + list(range(600)) + [None] * 20, malen(range(620)))
        self.assertEqual((f.bilder, f.unlesbar, f.doppelt, f.spruenge, f.laengster), (600, 0, 0, 0, 0))
        self.assertTrue(f.fluessig())
        # auch dann nicht, wenn der Hintergrund zufällig wie eine Nummer aussieht, die nie gemalt wurde
        self.assertEqual(b.werte_aus([3000] * 147 + list(range(600)), malen(range(620))).bilder, 600)
        self.assertEqual(b.werte_aus([None] * 5, malen(range(9))).bilder, 0)
        # am Ende steht das Prüffeld noch da, während FFmpeg schon abschließt
        f = b.werte_aus([*range(100), *[99] * 25], malen(range(100)))
        self.assertEqual((f.bilder, f.doppelt, f.laengster), (100, 0, 0))

    def test_aufnahme_stockt(self) -> None:
        folge = [*range(100), *[99] * 9, *range(109, 200)]
        f = b.werte_aus(folge, malen(range(200)))
        self.assertEqual((f.doppelt, f.vorlage, f.spruenge, f.ausgelassen, f.laengster), (9, 0, 1, 9, 9))
        self.assertFalse(f.fluessig())
        text = "\n".join(f.gruende(malen(range(200))))
        self.assertIn("1x99 0x9 10 1x90", text)
        self.assertIn("1 Bild 190-mal, 10 Bilder 1-mal", text)
        self.assertIn("bei 1,65 s 9 Bilder", text)
        self.assertIn("größter Abstand 17 ms, 0-mal über 25 ms", text)

    def test_malen_stockt(self) -> None:
        gemalt = [*range(100), *range(109, 200)]
        f = b.werte_aus([*range(100), *[99] * 9, *range(109, 200)], malen(gemalt))
        self.assertEqual((f.doppelt, f.vorlage, f.ausgelassen, f.laengster), (0, 9, 0, 0))
        text = "\n".join(f.gruende(malen(gemalt)))
        self.assertIn("9 Bilder (davon 9 schon beim Malen)", text)
        self.assertIn("größter Abstand 167 ms, 1-mal über 25 ms", text)

    def test_schwebung_und_verdecktes(self) -> None:
        folge = [n // 2 * 2 for n in range(100)]
        f = b.werte_aus(folge, malen(range(100)))
        self.assertEqual((f.doppelt, f.laengster), (50, 1))
        self.assertFalse(f.fluessig())
        self.assertEqual(b.kurz(f.schritte), "(0 2)x49 0")
        f = b.werte_aus([*range(50), None, None, *range(52, 100)], malen(range(100)), anlauf=10)
        self.assertEqual((f.bilder, f.unlesbar, f.spruenge), (88, 2, 0))
        self.assertEqual(b.werte_aus([5, 6, 5, 7], malen(range(9))).rueckwaerts, 1)

    def test_verlorene_bilder_ohne_wiederholung(self) -> None:
        f = b.werte_aus([*range(100), *range(106, 300)], malen(range(300)))  # 100 ms fehlen am Stück
        self.assertEqual((f.doppelt, f.laengster, f.ausgelassen, f.luecke), (0, 0, 6, 6))
        self.assertFalse(f.fluessig())
        self.assertIn("bis zu 6 Bilder am Stück fehlen", f.text())
        self.assertFalse(b.werte_aus(range(0, 300, 2), malen(range(300))).fluessig())  # nur jedes zweite
        self.assertTrue(b.werte_aus([n for n in range(300) if n % 60], malen(range(300))).fluessig())  # eines je Sekunde fällt nicht auf
        # Was nie gemalt wurde, kann die Aufnahme nicht verloren haben
        gemalt = [*range(100), *range(106, 300)]
        self.assertTrue(b.werte_aus([*range(100), *[99] * 6, *range(106, 300)], malen(gemalt)).fluessig())

    def test_ein_doppelbild_je_sekunde(self) -> None:
        folge = [n - (n % 60 == 30) for n in range(600)]
        f = b.werte_aus(folge, malen(range(600)))
        self.assertEqual((f.doppelt, f.spruenge, f.laengster), (10, 10, 1))
        self.assertTrue(f.fluessig())

    def test_was_sich_nicht_beurteilen_laesst(self) -> None:
        glatt = malen(range(300))
        self.assertEqual(b.werte_aus(range(300), glatt).hindernis(glatt), "")
        verdeckt = b.werte_aus([None if n % 5 < 2 else n for n in range(300)], glatt)
        self.assertIn("verdeckt", verdeckt.hindernis(glatt))
        stockend = [n for n in range(300) if n % 60 >= 12]  # jede Sekunde 200 ms Pause beim Malen
        folge = [max((g for g in stockend if g <= n), default=None) for n in range(300)]
        f = b.werte_aus(folge, malen(stockend))
        self.assertEqual((f.doppelt, f.fluessig()), (0, True))  # an der Aufnahme lag es nicht
        self.assertIn("malte", f.hindernis(malen(stockend)))

    def test_kurz_bleibt_kurz(self) -> None:
        text = b.kurz([n % 7 for n in range(5000)])
        self.assertLess(len(text), 300)
        self.assertIn("weitere Gruppen", text)
        self.assertEqual(b.kurz([]), "")


if __name__ == "__main__":
    unittest.main()
