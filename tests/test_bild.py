"""„Bild speichern“ im Ablauf: Taste, Menü, Rückmeldung und Zwischenablage, ohne Fenster und ohne Motor."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import ablauf
from clipping.bibliothek import Bibliothek, zaehlt
from clipping.einstellungen import VORGABEN


class Bild(unittest.TestCase):
    def setUp(self) -> None:
        self.a: Any = ablauf.Ablauf.__new__(ablauf.Ablauf)
        a = self.a
        a.endet, a.einstellungen = False, dict(VORGABEN)
        a.motor, a.tasten, a.ablage, a.fenster, a.clipfenster, a.signalton, a.platz, a.arbeiter = (mock.Mock() for _ in range(8))
        a.arbeiter.submit = a.im_hauptthread = lambda f, *werte: f(*werte)
        a.lade_clips = mock.Mock()

    def test_ohne_taste_wird_nichts_angemeldet(self) -> None:
        self.a.belege_tasten()
        self.a.tasten.belege.assert_called_once_with({"taste_clip": "Alt+F9", "taste_aufnahme": "Alt+Umschalt+F9"})
        self.a.einstellungen["taste_bild"] = "Druck"
        self.a.belege_tasten()
        self.assertEqual(self.a.tasten.belege.call_args.args[0]["taste_bild"], "Druck")

    def test_taste_und_menue(self) -> None:
        self.a.taste_gedrueckt("taste_bild", 1.0)
        self.a.motor.foto.assert_called_once_with(ablauf.ohne_programm)
        self.a.nachricht("bild", {})
        self.assertGreaterEqual(self.a.motor.foto.call_args.kwargs["warten"], 0.5)  # das Menü selbst soll nicht darauf sein
        self.a.motor.clip.assert_not_called()

    def melde(self) -> list[str]:
        self.a.fenster.sende.reset_mock()
        self.a.ereignis("gespeichert", {"art": "bild", "pfad": "/x/Bild 1.png", "gedrueckt": None, "nachgeholt": False})
        return [ruf.args[0]["text"] for ruf in self.a.fenster.sende.call_args_list]

    def test_rueckmeldung(self) -> None:
        a = self.a
        a.ablage.lies_bild.return_value = b"punkte"
        a.ablage.lege.return_value = True
        self.assertEqual(self.melde(), ["Bild gespeichert und kopiert"])
        a.ablage.lege.assert_called_once_with([Path("/x/Bild 1.png")], b"punkte")
        a.clipfenster.hinweis.assert_called_once_with("Bild gespeichert und kopiert")
        a.clipfenster.zeige.assert_not_called()
        a.lade_clips.assert_not_called()
        a.signalton.spiele.assert_not_called()

        a.ablage.lege.return_value = False
        self.assertEqual(self.melde(), ["Bild gespeichert"])
        a.ablage.reset_mock()
        a.clipfenster.reset_mock()
        a.einstellungen.update(kopieren=False, fenster_zeigen=False, signalton=True)
        self.assertEqual(self.melde(), ["Bild gespeichert"])
        a.ablage.lies_bild.assert_not_called()
        a.ablage.lege.assert_not_called()
        a.clipfenster.hinweis.assert_not_called()
        a.signalton.spiele.assert_called_once_with("gespeichert")

    def test_uebersicht_zeigt_nur_clips(self) -> None:
        self.assertFalse(zaehlt(Path("Bild 2026-01-01 10-00-00.png")))
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "Bild 1.png").write_bytes(b"x")
            self.assertEqual(Bibliothek(Path(t) / "v").uebersicht(Path(t)), ([], []))


if __name__ == "__main__":
    unittest.main()
