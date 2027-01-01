"""Tests der Teile von Zwischenablage, Clip-Fenster, Marke und Bereichswahl, die ohne Fenster laufen."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import anzeige, bereich, clipfenster, zwischenablage

ZWEI = [(0, 0, 2560, 1440), (2560, 0, 1920, 1080)]


class FalscheAuswahl:
    def __init__(self) -> None:
        self.gesetzt: list[tuple[Any, int, bytes]] = []

    def get_target(self) -> str:
        return "ziel"

    def set(self, typ: Any, breite: int, daten: bytes) -> None:
        self.gesetzt.append((typ, breite, daten))


class Ablage(unittest.TestCase):
    def test_formate(self) -> None:
        inhalte = zwischenablage.inhalte([Path("/tmp/Clip ü #1.mp4"), Path("/tmp/b.mp4")])
        a, b = "file:///tmp/Clip%20%C3%BC%20%231.mp4", "file:///tmp/b.mp4"
        self.assertEqual(inhalte["text/uri-list"], f"{a}\r\n{b}\r\n".encode())
        self.assertEqual(inhalte["x-special/gnome-copied-files"], f"copy\n{a}\n{b}".encode())
        self.assertEqual(inhalte["UTF8_STRING"], "/tmp/Clip ü #1.mp4\n/tmp/b.mp4".encode())

    def test_liefert_das_verlangte_format(self) -> None:
        ablage = zwischenablage.Zwischenablage.__new__(zwischenablage.Zwischenablage)
        ablage._daten = zwischenablage.inhalte([Path("/tmp/b.mp4")])
        ablage._ziele = list(ablage._daten)
        auswahl = FalscheAuswahl()
        ablage._liefere(None, auswahl, ablage._ziele.index("text/uri-list"), 0)
        ablage._liefere(None, auswahl, 99, 0)
        self.assertEqual(auswahl.gesetzt, [("ziel", 8, b"file:///tmp/b.mp4\r\n")])

    def test_bild_neben_der_datei(self) -> None:
        ablage = zwischenablage.Zwischenablage.__new__(zwischenablage.Zwischenablage)
        ablage._besitzer, ablage._auswahl = object(), "x"
        with tempfile.TemporaryDirectory() as ordner, mock.patch.object(zwischenablage, "Gtk"):
            pfad = Path(ordner) / "Bild.png"
            pfad.write_bytes(b"\x89PNG")
            self.assertTrue(ablage.lege([pfad], ablage.lies_bild(pfad)))
            self.assertEqual(ablage._daten["image/png"], b"\x89PNG")
            self.assertIn("text/uri-list", ablage._ziele)
            self.assertTrue(ablage.lege([pfad]))
            self.assertNotIn("image/png", ablage._ziele)
            self.assertIsNone(ablage.lies_bild(pfad.with_name("weg.png")))

    @unittest.skipUnless(os.environ.get("DISPLAY"), "braucht einen X-Bildschirm")
    def test_stand(self) -> None:
        """Er ändert sich mit jedem Wechsel, auch durch andere Programme, und wegen eines eigenen kein zweites Mal."""
        from gi.repository import GLib

        def pumpe(sekunden: float, bis=lambda: False) -> None:
            ende = time.monotonic() + sekunden
            while time.monotonic() < ende and not bis():
                GLib.MainContext.default().iteration(False)
                time.sleep(0.005)
        name = "CLIPSEL_PROBE"  # die echte Zwischenablage bleibt unberührt
        ablage = zwischenablage.Zwischenablage(name)
        pumpe(0.2)
        with tempfile.NamedTemporaryFile(suffix=".mp4") as datei:
            vorher = ablage.stand()
            self.assertTrue(ablage.lege([Path(datei.name)]))
            eigen = ablage.stand()
            self.assertNotEqual(eigen, vorher)
            pumpe(0.5)
            self.assertEqual(ablage.stand(), eigen)
            fremd = ("import sys, time; from pathlib import Path; from clipping.zwischenablage import Zwischenablage; from gi.repository import GLib;"
                     "a = Zwischenablage(sys.argv[1]); ok = a.lege([Path(sys.argv[2])]); ende = time.monotonic() + 0.5\n"
                     "while time.monotonic() < ende: GLib.MainContext.default().iteration(False)\nsys.exit(not ok)")
            subprocess.run([sys.executable, "-c", fremd, name, datei.name], check=True, timeout=30)
            self.assertTrue(ablage.enthaelt(Path(datei.name)))
            pumpe(10, lambda: ablage.stand() != eigen)  # unter Last kommt die Meldung später
            self.assertNotEqual(ablage.stand(), eigen)
            self.assertFalse(ablage.enthaelt(Path(datei.name)))
            # Die Meldung über den Wechsel von eben kommt erst, wenn hier schon wieder etwas Eigenes liegt
            subprocess.run([sys.executable, "-c", fremd, name, datei.name], check=True, timeout=30)
            self.assertTrue(ablage.lege([Path(datei.name)]))
            eigen = ablage.stand()
            pumpe(0.5)
            self.assertEqual((ablage.stand(), ablage.enthaelt(Path(datei.name))), (eigen, True))

    def test_nichts_oder_fehlende_datei(self) -> None:
        ablage = zwischenablage.Zwischenablage.__new__(zwischenablage.Zwischenablage)
        self.assertFalse(ablage.lege([]))
        with tempfile.TemporaryDirectory() as ordner:
            self.assertFalse(ablage.lege([Path(ordner) / "weg.mp4"]))


class Hauptfenster(unittest.TestCase):
    def test_wartendes_waechst_nicht_ohne_ende(self) -> None:
        from clipping.hauptfenster import Hauptfenster as Echt

        f = Echt.__new__(Echt)
        f._bereit, f._wartend, f._ruht = False, [], False
        f.sende({"typ": "toast", "text": "a"})
        for n in range(1000):
            f.sende({"typ": "stand", "clips": [n], "clips_offen": 0})
            f.sende({"typ": "stand", "zustand": n})
        f.sende({"typ": "toast", "text": "b"})
        self.assertEqual(f._wartend, [{"typ": "toast", "text": "a"}, {"typ": "stand", "clips": [999], "clips_offen": 0},
                                      {"typ": "stand", "zustand": 999}, {"typ": "toast", "text": "b"}])


class Fenster(unittest.TestCase):
    def test_dauer(self) -> None:
        self.assertEqual([clipfenster.dauer_text(s) for s in (0, 30.2, 754, 3725)], ["0:00", "0:30", "12:34", "1:02:05"])

    def test_ecke(self) -> None:
        self.assertEqual(clipfenster.ecke_unten_rechts((2560, 0, 1920, 1080), 372, 400), (4084, 656))

    def test_schliesst_nach_acht_sekunden_ohne_maus(self) -> None:
        ablauf = clipfenster.Ablauf()
        self.assertFalse(ablauf.takt(7.9, False))
        self.assertFalse(ablauf.takt(5, True))  # Maus darüber: von vorn
        self.assertFalse(ablauf.takt(7.9, False))
        self.assertTrue(ablauf.takt(0.2, False))


@unittest.skipUnless(os.environ.get("DISPLAY"), "braucht einen X-Bildschirm")
class KleinKopieren(unittest.TestCase):
    CLIP = {"pfad": "/x/a.mp4", "dauer": 83, "bild": None, "klein": True}

    def test_knopf_fortschritt_und_antwort(self) -> None:
        aktionen: list[str] = []
        f = clipfenster.Clipfenster(lambda was, clip: aktionen.append(was))
        self.addCleanup(f.schliesse)
        knopf, text = f._kleiner, f._kleiner.get_child().get_text
        f.zeige({**self.CLIP, "klein": False}, False)
        hoehe = f.fenster.get_size()[1]
        self.assertEqual((knopf.get_visible(), f._umwandeln.get_visible()), (False, True))
        f.zeige(self.CLIP, False)
        self.assertEqual((knopf.get_visible(), f._umwandeln.get_visible(), f.fenster.get_size()[1]), (True, False, hoehe))
        self.assertFalse(f.fenster.get_accept_focus() or knopf.get_can_focus())
        knopf.clicked()
        self.assertEqual((aktionen, f.gezeigt(), text()), (["klein_kopieren"], "/x/a.mp4", "Klein kopieren"))
        stand = {"pfad": "/x/a.mp4", "zustand": "laeuft", "anteil": 0.42}
        f.klein(stand)
        knopf.clicked()
        self.assertEqual((aktionen, text()), (["klein_kopieren"], "42 %"))
        f._ablauf.rest = 0.1
        f.klein(None)
        f.notiz("Kleine Fassung in die Zwischenablage kopiert")
        self.assertEqual((f._ablauf.rest, text(), f._notiz.get_text()), (8.0, "Klein kopieren", "Kleine Fassung in die Zwischenablage kopiert"))
        f._kopieren.clicked()  # jetzt liegt der große darin
        self.assertEqual(f._notiz.get_text(), "1:23 lang")
        f.klein(stand)
        f.zeige({**self.CLIP, "pfad": "/x/b.mp4"}, False)  # verkleinert wird noch der vorige
        self.assertEqual(text(), "Klein kopieren")
        f.schliesse()
        self.assertIsNone(f.gezeigt())
        f.notiz("nichts")
        self.assertFalse(f.fenster.get_visible())



class Marke(unittest.TestCase):
    def test_texte(self) -> None:
        f = anzeige.beschriftung
        self.assertEqual(f({"puffer": "laeuft", "gefuellt": 30.4}, 0), ("gruen", "Puffer 30 s"))
        self.assertEqual(f({"puffer": "pausiert", "aufnahme_seit": 100.0}, 112.5), ("rot", "Aufnahme 0:12"))
        self.assertEqual(f({"puffer": "pausiert"}, 0), ("grau", "Pausiert"))
        self.assertEqual(f({"puffer": "fehler"}, 0), ("gelb", "Fehler"))

    def test_nicht_aufgenommener_bildschirm(self) -> None:
        self.assertEqual(anzeige.platz(ZWEI, 0, [0, 0, 2560, 1440]), (1, False))
        self.assertEqual(anzeige.platz(ZWEI, 0, [2560, 0, 1920, 1080]), (0, False))
        self.assertEqual(anzeige.platz(ZWEI, 0, None), (1, False))

    def test_alles_aufgenommen_nur_punkt(self) -> None:
        self.assertEqual(anzeige.platz(ZWEI, 0, [2000, 0, 1000, 500]), (0, True))
        self.assertEqual(anzeige.platz(ZWEI[:1], 0, [0, 0, 2560, 1440]), (0, True))


class Bereich(unittest.TestCase):
    def test_rechteck_in_jede_richtung(self) -> None:
        self.assertEqual(bereich.rechteck(500, 400, 100, 100, 4480, 1440), [100, 100, 400, 300])
        self.assertEqual(bereich.rechteck(-20, 10, 5000, 2000, 4480, 1440), [0, 10, 4480, 1430])

    def test_mindestmass(self) -> None:
        self.assertTrue(bereich.gross_genug([0, 0, 160, 90]))
        self.assertFalse(bereich.gross_genug([0, 0, 159, 90]))
        self.assertFalse(bereich.gross_genug([0, 0, 160, 89]))

    def test_stocken_geht_vor(self) -> None:
        zustand = {"puffer": "laeuft", "gefuellt": 30, "aufnahme_seit": None, "stockt": True}
        self.assertEqual(anzeige.beschriftung(zustand, 100.0), ("gelb", "Puffer stockt"))
        self.assertEqual(anzeige.beschriftung({**zustand, "aufnahme_seit": 90.0}, 100.0), ("gelb", "Aufnahme stockt"))
        self.assertEqual(anzeige.beschriftung({**zustand, "stockt": False}, 100.0), ("gruen", "Puffer 30 s"))


if __name__ == "__main__":
    unittest.main()
