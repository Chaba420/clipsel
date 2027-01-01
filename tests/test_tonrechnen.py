"""Lautstärke, Begrenzung und Pegel mit künstlichen Paketen."""
import math
import unittest
from array import array

from clipping.tonrechnen import RATE, VOLL, Verstaerker, balken, spitze


def sinus(hoehe: int, rahmen: int = 480, ab: int = 0) -> bytes:
    return array("h", [int(hoehe * math.sin(2 * math.pi * 440 * (ab + i // 2) / RATE)) for i in range(rahmen * 2)]).tobytes()


class Lautstaerke(unittest.TestCase):
    def test_hundert_prozent_bleibt_unberuehrt(self) -> None:
        v, daten = Verstaerker(), sinus(32000)
        self.assertIs(v.wende_an(daten), daten)

    def test_leiser_lauter_stumm(self) -> None:
        for prozent, erwartet in ((50, 5000), (200, 20000), (0, 0)):
            with self.subTest(prozent=prozent):
                neu = Verstaerker(prozent).wende_an(sinus(10000))
                self.assertEqual(len(neu), len(sinus(10000)))
                self.assertAlmostEqual(spitze(neu), erwartet, delta=10)
        self.assertEqual(Verstaerker(200).wende_an(b""), b"")
        self.assertEqual(Verstaerker(200).wende_an(bytes(8)), bytes(8))

    def test_uebersteuern_wird_leiser_statt_abgeschnitten(self) -> None:
        v = Verstaerker(200)
        v.wende_an(sinus(30000))
        neu = array("h", v.wende_an(sinus(30000, ab=480)))
        self.assertLessEqual(spitze(neu.tobytes()), VOLL)
        self.assertLess(sum(abs(w) >= VOLL - 1 for w in neu), 8)  # abgeschnitten lägen hier fast drei Viertel an der Grenze
        laut = array("h", [-32768, 32767] * 480).tobytes()
        self.assertLessEqual(spitze(v.wende_an(laut)), VOLL + 1)
        danach = [spitze(v.wende_an(sinus(8000, ab=480 * i))) for i in range(12)]
        self.assertEqual(danach, sorted(danach))  # erholt sich allmählich
        self.assertAlmostEqual(danach[-1], 16000, delta=20)

    def test_aendern_im_laufenden_strom_knackt_nicht(self) -> None:
        v, gleich = Verstaerker(), array("h", [10000] * 960).tobytes()
        werte = array("h", v.wende_an(gleich))
        for prozent in (200, 0, 100):
            v.prozent = prozent
            for _ in range(25):
                werte.extend(array("h", v.wende_an(gleich)))
            self.assertEqual(werte[-1], 100 * prozent)
        links = werte[::2]
        self.assertLess(max(abs(b - a) for a, b in zip(links, links[1:])), 500)
        self.assertIs(v.wende_an(gleich), gleich)


class Pegel(unittest.TestCase):
    def test_balken(self) -> None:
        self.assertEqual([balken(s) for s in (0, 0.0001, 0.001, 0.1, 1, 2)], [0, 0, 0, 67, 100, 100])
        self.assertEqual(balken(0.05, 200), balken(0.1))
        self.assertEqual(balken(1, 0), 0)


if __name__ == "__main__":
    unittest.main()
