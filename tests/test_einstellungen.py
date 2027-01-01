"""Randfälle der Einstellungen und Tastennamen, alles in eigenen temporären Ordnern."""
import errno
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import ablauf
from clipping.einstellungen import NICHT_GESPEICHERT, VORGABEN, Einstellungen, gueltig, pufferlaenge
from clipping.tastennamen import zerlege


class Laden(unittest.TestCase):
    def setUp(self) -> None:
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.datei = self.ordner / "einstellungen.json"

    def test_fehlende_datei(self) -> None:
        e = Einstellungen(self.datei)
        self.assertEqual(e.werte, {**VORGABEN, "willkommen_gezeigt": False})  # der allererste Start
        self.assertIsNone(e.hinweis)

    def test_mitschneiden(self) -> None:
        self.datei.write_text('{"laenge": 60}', "utf-8")  # von früher: Es bleibt, wie es war
        self.assertEqual(Einstellungen(self.datei)["mitschneiden"], "immer")
        self.datei.write_text('{"mitschneiden": "vollbild"}', "utf-8")
        self.assertEqual(Einstellungen(self.datei)["mitschneiden"], "vollbild")
        for wert in ("nie", "", None, True, 1, ["vollbild"]):
            self.datei.write_text(json.dumps({"mitschneiden": wert}), "utf-8")
            self.assertEqual(Einstellungen(self.datei)["mitschneiden"], "immer", wert)

    def test_vorgegebene_tasten(self) -> None:
        self.assertEqual(VORGABEN["taste_clip"], "Alt+F9")
        self.assertEqual(VORGABEN["taste_aufnahme"], "Alt+Umschalt+F9")
        self.assertEqual(zerlege(VORGABEN["taste_aufnahme"]), (("Alt", "Umschalt"), "F9"))

    def test_kaputte_datei_wird_weggelegt(self) -> None:
        for inhalt in (b"{kaputt", b"\xff\xfe\x00", b"", b"[1, 2]", b"null", b"[" * 100_000):
            with self.subTest(inhalt=inhalt[:10]):
                self.datei.write_bytes(inhalt)
                e = Einstellungen(self.datei)
                self.assertEqual(e.werte, VORGABEN)
                self.assertIsNotNone(e.hinweis)
                self.assertFalse(self.datei.exists())
                self.assertEqual(self.datei.with_suffix(".defekt.json").read_bytes(), inhalt)

    def test_bom(self) -> None:
        self.datei.write_text('{"laenge": 60}', "utf-8-sig")
        self.assertEqual(Einstellungen(self.datei)["laenge"], 60)

    def test_datei_gerade_gesperrt(self) -> None:
        """Beim Anmelden hält sie unter Windows manchmal noch ein anderes Programm: Deshalb gehen keine Einstellungen verloren."""
        self.datei.write_text('{"laenge": 60}', "utf-8")
        echt, gesperrt = Path.read_text, [True, True]

        def lies(pfad: Path, *werte: Any) -> str:
            if gesperrt:
                gesperrt.pop()
                fehler = PermissionError(13, "wird von einem anderen Prozess verwendet")
                fehler.winerror = 32
                raise fehler
            return echt(pfad, *werte)
        with mock.patch.object(Path, "read_text", lies):
            e = Einstellungen(self.datei)
        self.assertEqual((e["laenge"], e.hinweis), (60, None))
        self.assertTrue(self.datei.is_file())

    @unittest.skipUnless(os.name == "nt", "Linux sperrt Dateien nicht")
    def test_wirklich_gesperrt(self) -> None:
        """Python nennt beim Öffnen einer belegten Datei keinen `winerror`, anders als beim Umbenennen oder Löschen."""
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.CreateFileW.restype = ctypes.c_void_p
        self.datei.write_text('{"laenge": 60}', "utf-8")
        griff = ctypes.c_void_p(kernel32.CreateFileW(str(self.datei), 0x80000000, 0, None, 3, 0, None))  # GENERIC_READ, niemand sonst, OPEN_EXISTING
        self.assertNotEqual(griff.value, ctypes.c_void_p(-1).value)
        uhr = threading.Timer(0.5, kernel32.CloseHandle, (griff,))
        uhr.start()
        self.addCleanup(uhr.join)
        e = Einstellungen(self.datei)
        self.assertEqual((e["laenge"], e.hinweis), (60, None))

    def test_ordner_statt_datei_bleibt_liegen(self) -> None:
        self.datei.mkdir()
        e = Einstellungen(self.datei)
        self.assertIsNotNone(e.hinweis)
        self.assertTrue(self.datei.is_dir())

    def test_fremde_felder_und_falsche_typen(self) -> None:
        self.datei.write_text(json.dumps({
            "fremd": 1, "laenge": "60", "fps": 60.0, "ton": 0, "mikrofon": "ja", "quelle": 7, "bereich": [0, 0, True, 90],
            "aufloesung": 1080, "taste_clip": None, "ordner": "relativ", "qualitaet": "ultra", "signalton": "ja", "kopieren": False,
            "ton_laut": 95, "mikrofon_laut": 210, "mikrofon_geraet": None}), "utf-8")
        e = Einstellungen(self.datei)
        self.assertEqual(e.werte, {**VORGABEN, "kopieren": False})

    def test_bereich_ohne_flaeche(self) -> None:
        self.datei.write_text('{"quelle": "bereich"}', "utf-8")
        self.assertEqual(Einstellungen(self.datei)["quelle"], "bildschirm")


class Pruefen(unittest.TestCase):
    def test_werte(self) -> None:
        self.assertTrue(gueltig("quelle", "bildschirm:HDMI-0"))
        self.assertTrue(gueltig("bereich", [-5, 0, 160, 90]))
        self.assertTrue(gueltig("ton_laut", 0) and gueltig("mikrofon_laut", 200) and gueltig("mikrofon_geraet", "{0.0.1}.{a}"))
        for name, wert in (("quelle", "bildschirm:"), ("quelle", "bildschirm:\ud800"), ("bereich", [0, 0, 159, 90]),
                           ("bereich", [0, 0, 160]), ("ordner", "/a\0b"), ("ordner", "/a\ud800"), ("ordner", ""),
                           ("laenge", True), ("qualitaet", "beste"), ("qualitaet", None), ("ton_laut", -10), ("ton_laut", 100.0), ("mikrofon_laut", True),
                           ("mikrofon_geraet", "a\0"), ("unbekannt", True), (["laenge"], 30), (None, True)):
            with self.subTest(name=name, wert=wert):
                self.assertFalse(gueltig(name, wert))

    def test_tasten(self) -> None:
        self.assertEqual(zerlege("Umschalt+Strg+R"), (("Strg", "Umschalt"), "r"))
        self.assertEqual(zerlege("Umschalt+F9"), (("Umschalt",), "F9"))
        self.assertEqual(zerlege("Druck"), ((), "Print"))
        self.assertEqual(zerlege("Super+Bild auf"), (("Super",), "Prior"))
        self.assertEqual(zerlege("Alt+F"), (("Alt",), "f"))
        for text in ("", "+", "Alt+", "F0", "F25", "F", "Einfg", "Alt+Alt+F9", "AltGr+F9", "Alt+Ä", "Alt+²", "alt+F9"):
            with self.subTest(text=text):
                self.assertIsNone(zerlege(text))


    def test_tasten_die_jeder_braucht(self) -> None:
        """Neu gewählt werden sie abgelehnt, eine schon gespeicherte gilt weiter."""
        with tempfile.TemporaryDirectory() as t:
            datei = Path(t) / "einstellungen.json"
            datei.write_text('{"taste_clip": "Strg+C"}', "utf-8")
            a = ablauf.Ablauf.__new__(ablauf.Ablauf)
            a.einstellungen, a.fenster, a._am_clipfenster = Einstellungen(datei), mock.Mock(), False
            a.belege_tasten, a.sende_stand = mock.Mock(), mock.Mock()
            self.assertEqual(a.einstellungen["taste_clip"], "Strg+C")
            a.setze("taste_clip", "Strg+C")
            a.fenster.sende.assert_not_called()
            for taste in [f"Strg+{b}" for b in "ACVXZYSWFTNPQ"] + ["Alt+F4"]:
                for name in ("taste_aufnahme", "taste_bild"):
                    a.fenster.sende.reset_mock()
                    vorher = a.einstellungen[name]
                    a.setze(name, taste)
                    self.assertEqual(a.einstellungen[name], vorher, taste)
                    self.assertIn(taste.replace("+", " + "), a.fenster.sende.call_args.args[0]["text"])
            for taste in ("F5", "F4", "Strg+Alt+C", "Strg+Umschalt+S", "Alt+C", "Strg+F4", "Alt+Umschalt+F4", "Super+V", "Strg+R"):
                a.setze("taste_aufnahme", taste)
                self.assertEqual(a.einstellungen["taste_aufnahme"], taste)

    def test_nur_zwei_tasten_duerfen_fehlen(self) -> None:
        for name in ("taste_bild", "taste_clip2"):
            self.assertEqual(VORGABEN[name], "")
            self.assertTrue(gueltig(name, "") and gueltig(name, "Druck"))
        for name, wert in (("taste_bild", None), ("taste_bild", "A"), ("taste_bild", " "), ("taste_clip2", None), ("taste_clip2", "A"),
                           ("laenge2", 0), ("laenge2", 45), ("laenge2", "60"), ("laenge2", True), ("taste_clip", ""), ("taste_aufnahme", "")):
            self.assertFalse(gueltig(name, wert), name)

    def test_pufferlaenge(self) -> None:
        for laenge, laenge2, taste, soll in ((30, 120, "", 30), (30, 120, "Alt+F10", 120), (120, 30, "Alt+F10", 120), (300, 15, "", 300)):
            with self.subTest(laenge=laenge, laenge2=laenge2, taste=taste):
                self.assertEqual(pufferlaenge({**VORGABEN, "laenge": laenge, "laenge2": laenge2, "taste_clip2": taste}), soll)


class Speichern(unittest.TestCase):
    def setUp(self) -> None:
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)

    def test_neues_objekt_und_kopie(self) -> None:
        e = Einstellungen(self.ordner / "neu" / "e.json")
        vorher, flaeche = e.werte, [0, 0, 320, 180]
        self.assertTrue(e.setze("bereich", flaeche))
        flaeche[2] = 1
        self.assertIsNot(e.werte, vorher)
        self.assertIsNone(vorher["bereich"])
        self.assertEqual(e["bereich"], [0, 0, 320, 180])
        self.assertEqual([p.name for p in (self.ordner / "neu").iterdir()], ["e.json"])

    def test_erst_auf_der_platte_dann_ersetzt(self) -> None:
        """Sonst kann nach einem Stromausfall eine leere Datei dastehen."""
        e = Einstellungen(self.ordner / "e.json")
        ablauf, replace = [], os.replace
        with mock.patch(self.SICHERT, side_effect=lambda nr: ablauf.append("gesichert")), \
                mock.patch.object(os, "replace", side_effect=lambda a, b: (ablauf.append("replace"), replace(a, b))):
            self.assertTrue(e.setze("laenge", 60))
        self.assertEqual(ablauf, ["gesichert", "replace"])
        self.assertTrue(e.setze("laenge", 120))  # und ohne Attrappe
        self.assertEqual(Einstellungen(e.datei)["laenge"], 120)

    SICHERT = "clipping.windows.win32.sichere_griff" if os.name == "nt" else "os.fsync"

    def test_laufwerk_ohne_fsync(self) -> None:
        """Manche Netzlaufwerke und FUSE lehnen es ab. Dort muss das bloße Schreiben genügen, sonst wäre nach dem Beenden alles vergessen."""
        e = Einstellungen(self.ordner / "e.json")
        unbekannt = OSError(errno.EBADF, "kenne ich nicht") if os.name == "nt" else OSError(errno.EINVAL, "kenne ich nicht")  # so nennt es Python
        with mock.patch("os.fsync", side_effect=unbekannt), mock.patch(self.SICHERT, side_effect=OSError(errno.EINVAL, "kenne ich nicht", None, 1)):
            self.assertTrue(e.setze("laenge", 60))
        self.assertIsNone(e.hinweis)
        self.assertEqual(Einstellungen(e.datei)["laenge"], 60)
        with mock.patch(self.SICHERT, side_effect=OSError(errno.EIO, "kaputt", None, 1117)):  # ein Schreibfehler lässt die alte Datei stehen
            self.assertTrue(e.setze("laenge", 120))
        self.assertEqual(e.hinweis, NICHT_GESPEICHERT)
        self.assertEqual(Einstellungen(e.datei)["laenge"], 60)

    def test_nicht_speicherbar_wirft_nicht(self) -> None:
        sperre = self.ordner / "datei"
        sperre.write_text("x", "utf-8")
        e = Einstellungen(self.ordner / "e.json")
        e.datei = sperre / "e.json"  # der Elternordner ist eine Datei
        self.assertTrue(e.setze("laenge", 60))
        self.assertEqual(e["laenge"], 60)
        self.assertEqual(e.hinweis, NICHT_GESPEICHERT)
        e.datei = self.ordner / "e.json"
        self.assertTrue(e.setze("laenge", 120))
        self.assertIsNone(e.hinweis)

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "root darf überall schreiben, Windows kennt andere Rechte")
    def test_schreibgeschuetzter_ordner(self) -> None:
        zu = self.ordner / "zu"
        zu.mkdir()
        zu.chmod(0o500)
        self.addCleanup(zu.chmod, 0o700)
        e = Einstellungen(zu / "e.json")
        self.assertTrue(e.setze("ton", False))
        self.assertEqual(e.hinweis, NICHT_GESPEICHERT)
        self.assertEqual(list(zu.iterdir()), [])

    def test_neue_vorgaben_aendern_nichts(self) -> None:
        datei = self.ordner / "alt.json"
        datei.write_text('{"laenge": 60}', "utf-8")  # aus einer früheren Fassung
        e = Einstellungen(datei)
        self.assertEqual((e["qualitaet"], e["signalton"], e["willkommen_gezeigt"], e["taste_bild"], e["taste_clip2"]), ("mittel", False, True, "", ""))
        self.assertEqual(pufferlaenge(e.werte), 60)

    def test_dateien_aller_frueheren_fassungen(self) -> None:
        """Jede Fassung schrieb alle ihre Felder. Was darin steht, gilt weiter, was es noch nicht gab, bekommt die Vorgabe."""
        fassungen = {
            "0.1.0": {"laenge": 60, "quelle": "bildschirm:DP-1", "bereich": [-10, 20, 640, 360], "aufloesung": "720", "fps": 120, "taste_clip": "Strg+Alt+R",
                      "taste_aufnahme": "Super+Bild auf", "ton": False, "mikrofon": True, "fenster_zeigen": False, "kopieren": False, "anzeige": False,
                      "ordner": str(self.ordner / "Clips ä b")},
            "0.2.0": {"hinweis_gezeigt": True, "ton_laut": 50, "mikrofon_laut": 150, "mikrofon_geraet": "{0.0.1}.{ä}", "name_programm": True,
                      "qualitaet": "hoch", "signalton": True},
            "0.4.0": {"sprache": "en", "platz_gewarnt": True, "willkommen_gezeigt": False},
            "0.5.0": {"taste_bild": "Druck"}, "0.6.0": {"laenge2": 300, "taste_clip2": "Alt+F10"},
            "0.7.0": {"ordner_gesehen": [str(self.ordner / "Clips ä b"), "1a2b"]},
            "0.8.0": {"klein_groesse": 50, "mitschneiden": "vollbild"}, "0.11.0": {"wasserzeichen": True}, "0.14.0": {"rauschfilter": True}}
        datei, bisher = self.ordner / "alt.json", {}
        for fassung, neu in fassungen.items():
            bisher |= neu
            datei.write_text(json.dumps(bisher, ensure_ascii=False, indent=2), "utf-8")
            e = Einstellungen(datei)
            self.assertEqual((e.werte, e.hinweis), ({**VORGABEN, **bisher}, None), fassung)
        self.assertEqual(set(bisher), set(VORGABEN))  # ein neues Feld gehört auch hierher

    def test_alte_datei_mit_mikrofon_spur(self) -> None:
        """Den Schalter gibt es nicht mehr. Wer ihn in der Datei hat, verliert nichts und bekommt keine Meldung."""
        datei = self.ordner / "mit_spur.json"
        rest = {"laenge": 60, "mikrofon": True, "mikrofon_laut": 150, "taste_clip": "Strg+Alt+R"}
        for wert in (True, False):
            datei.write_text(json.dumps({**rest, "mikrofon_spur": wert}), "utf-8")
            e = Einstellungen(datei)
            self.assertEqual((e.werte, e.hinweis), ({**VORGABEN, **rest}, None), wert)
            self.assertTrue(e.setze("laenge", 15))
            self.assertEqual(Einstellungen(datei).werte, {**VORGABEN, **rest, "laenge": 15})

    def test_felder_einer_neueren_fassung_bleiben(self) -> None:
        """Wer kurz zu dieser Fassung zurückkehrt, behält, was er in der neueren eingestellt hat."""
        datei = self.ordner / "neuer.json"
        datei.write_text('{"laenge": 60, "gibt_es_noch_nicht": {"a": [1, "ä"]}}', "utf-8")
        e = Einstellungen(datei)
        self.assertNotIn("gibt_es_noch_nicht", e.werte)
        self.assertTrue(e.setze("laenge", 15))
        self.assertEqual(json.loads(datei.read_text("utf-8")), {**VORGABEN, "laenge": 15, "gibt_es_noch_nicht": {"a": [1, "ä"]}})
        datei.write_text('{"laenge": 60, "kaputt": "\\ud800"}', "utf-8")  # so etwas ließe sich nicht wieder schreiben
        e = Einstellungen(datei)
        self.assertTrue(e.setze("ton", False))
        self.assertEqual((e.hinweis, Einstellungen(datei)["laenge"], Einstellungen(datei)["ton"]), (None, 60, False))


if __name__ == "__main__":
    unittest.main()
