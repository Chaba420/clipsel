"""Die Taste „Zweiter Clip“ im Ablauf: anmelden, drücken, umstellen, ohne Fenster und ohne Motor."""
from __future__ import annotations

import unittest
from typing import Any
from unittest import mock

from clipping import ablauf
from clipping.einstellungen import VORGABEN


class Zweittaste(unittest.TestCase):
    def setUp(self) -> None:
        self.a: Any = ablauf.Ablauf.__new__(ablauf.Ablauf)
        a = self.a
        a.endet = False
        a.motor, a.tasten, a.fenster, a.platz = (mock.Mock() for _ in range(4))
        a.einstellungen = mock.MagicMock(werte=dict(VORGABEN), hinweis=None)
        a.einstellungen.__getitem__.side_effect = lambda n: a.einstellungen.werte[n]
        a.einstellungen.setze.side_effect = lambda n, w: a.einstellungen.werte.update({n: w}) is None
        a.im_hauptthread = lambda f, *werte: f(*werte)

    def test_jede_taste_mit_ihrer_laenge(self) -> None:
        self.a.einstellungen.werte.update(laenge=15, laenge2=300)
        self.a.taste_gedrueckt("taste_clip2", 1.5)
        self.a.motor.clip.assert_called_once_with(1.5, ablauf.ohne_programm, 300)
        self.a.taste_gedrueckt("taste_clip", 2.5)
        self.a.motor.clip.assert_called_with(2.5, ablauf.ohne_programm)  # der Motor nimmt `laenge`

    def test_belegen_und_freigeben(self) -> None:
        self.a.belege_tasten()
        self.assertNotIn("taste_clip2", self.a.tasten.belege.call_args.args[0])
        self.a.setze("taste_clip2", "Alt+F10")
        self.assertEqual(self.a.tasten.belege.call_args.args[0]["taste_clip2"], "Alt+F10")
        self.a.motor.neu_einstellen.assert_called_once_with()  # der Puffer wird länger
        self.a.setze("laenge2", 60)
        self.assertEqual(self.a.motor.neu_einstellen.call_count, 2)
        self.a.setze("taste_clip2", "")
        self.assertNotIn("taste_clip2", self.a.tasten.belege.call_args.args[0])
        self.assertEqual(self.a.motor.neu_einstellen.call_count, 3)

    def test_neu_geladene_seite_gibt_die_tasten_frei(self) -> None:
        """Stürzt die Seite ab, während sie auf eine neue Taste wartet, sagt sie nie mehr, dass sie fertig ist."""
        self.a.werkbank, self.a.klein, self.a.schirm, self.a.pegelmesser = mock.Mock(), mock.Mock(), mock.Mock(**{"monitore.return_value": []}), None
        self.a.konflikte, self.a.lade_clips = {}, mock.Mock()
        self.a.nachricht("tasten_pause", {"an": True})
        self.a.nachricht("bereit", {})
        self.a.tasten.pausiere.assert_called_with(False)

    def test_wieder_freie_taste(self) -> None:
        """Belegt sie beim Start ein anderes Programm und gibt sie später frei, geht sie, sobald der Nutzer nach Clipsel sieht."""
        self.a.pegelmesser = None
        self.a.tasten.belege.return_value = {"taste_clip": "Belegt.", "taste_aufnahme": None}
        self.a.belege_tasten()
        self.a.tasten.belege.return_value = {"taste_clip": None, "taste_aufnahme": None}
        with mock.patch.object(ablauf, "mikrofone", return_value=[]):
            self.a.nachricht("einstellungen_offen", {"an": True})
            self.assertEqual(self.a.tasten.belege.call_count, 2)
            self.a.fenster.sende.assert_any_call({"typ": "stand", "tasten": {"taste_clip": None, "taste_aufnahme": None}})
            self.a.nachricht("einstellungen_offen", {"an": True})
        self.assertEqual(self.a.tasten.belege.call_count, 2)  # ohne Konflikt bleibt alles, wie es ist

    def test_doppelt_belegt_behaelt_die_bisherige_ihre_taste(self) -> None:
        """Etwa von Hand in die Datei geschrieben: Tasten melden den Konflikt bei der, die später kommt."""
        self.a.einstellungen.werte.update(taste_clip2="Alt+F9", taste_bild="Druck")
        self.a.belege_tasten()
        self.assertEqual(list(self.a.tasten.belege.call_args.args[0]), ["taste_clip", "taste_aufnahme", "taste_bild", "taste_clip2"])


if __name__ == "__main__":
    unittest.main()
