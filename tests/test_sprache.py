"""Übersetzung: Mechanik, Erkennen der Systemsprache, Vollständigkeit der Tabelle und der Wechsel im laufenden Programm."""
from __future__ import annotations

import ast
import json
import os
import re
import string
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator
from unittest import mock

from clipping import abschnitte, einstellungen, gemeinsam, sprache, tastennamen, umwandler, verwalten, werkbank
from clipping.ablauf import Ablauf
from clipping.bibliothek import wann
from clipping.englisch import TEXTE
from clipping.programmname import mit_programm
from clipping.sprache import Satz, t

QUELLEN = Path(sprache.__file__).resolve().parent
# Deutsches, das niemand zu lesen bekommt, der nicht ins Protokoll schaut, oder das kein Satz ist
KEIN_SATZ = {"Clipsel-Schleife", "Das Bild steht still, eine Probe ist gerade nicht möglich", "über den Arbeitsspeicher", "…",
             "FFmpeg (%d) lässt sich nicht beenden", "kein Programm zum Abspielen gefunden (paplay, pw-play oder aplay)",
             "keine Antwort", "Clipsel", "Description", "Static", "Hidden", "von"}
_DEUTSCH = re.compile(r"[äöüßÄÖÜ„“…]|\b(der|die|das|den|dem|ein|eine|kein|keine|ist|sind|nicht|und|oder|mit|von|zum|zur|im|für|noch|lang)\b")
_WORT = re.compile(r"^[A-ZÄÖÜ][a-zäöüß]{3,}( [a-zäöüß]+)?$")  # als Beschriftung an einen Aufruf übergeben


def dateien() -> Iterator[tuple[Path, ast.Module]]:
    for datei in sorted(QUELLEN.rglob("*.py")):
        if datei.name != "englisch.py":
            yield datei, ast.parse(datei.read_text("utf-8"))


def name_von(ruf: ast.Call) -> str:
    f = ruf.func
    return f.id if isinstance(f, ast.Name) else f"{name_von_teil(f.value)}.{f.attr}" if isinstance(f, ast.Attribute) else ""


def name_von_teil(teil: ast.expr) -> str:
    return teil.id if isinstance(teil, ast.Name) else teil.attr if isinstance(teil, ast.Attribute) else ""


def saetze() -> Iterator[tuple[str, str, set[str]]]:
    """(Ort, Satz, übergebene Werte) für jeden Aufruf von `t` und `Satz` mit einem festen Text."""
    for datei, baum in dateien():
        for k in ast.walk(baum):
            if isinstance(k, ast.Call) and name_von(k) in ("t", "Satz") and k.args and isinstance(k.args[0], ast.Constant):
                yield f"{datei.name}:{k.lineno}", k.args[0].value, {w.arg or "**" for w in k.keywords}


def platzhalter(text: str) -> list[str]:
    return sorted(feld for _, feld, _, _ in string.Formatter().parse(text) if feld is not None)


class Englisch(unittest.TestCase):
    """Für Prüfungen in der anderen Sprache; danach gilt wieder Deutsch, wie überall in den Tests."""

    def setUp(self) -> None:
        sprache.stelle("en")
        self.addCleanup(sprache.stelle, "de")


class Tabelle(unittest.TestCase):
    def test_jeder_satz_ist_uebersetzt(self) -> None:
        self.assertGreater(len(list(saetze())), 150)
        self.assertEqual([f"{ort}: {satz}" for ort, satz, _ in saetze() if satz not in TEXTE], [])

    def test_platzhalter(self) -> None:
        for ort, satz, werte in saetze():
            self.assertEqual(set(platzhalter(satz)), werte, f"{ort}: {satz}")
        for deutsch, englisch in TEXTE.items():
            self.assertEqual(set(platzhalter(deutsch)), set(platzhalter(englisch)), deutsch)
            self.assertNotRegex(englisch, "[„äöüß]", deutsch)

    def test_nichts_ueberfluessig(self) -> None:
        self.assertEqual(sorted(set(TEXTE) - {satz for _, satz, _ in saetze()}), [])

    def test_t_bekommt_keine_zusammengesetzten_texte(self) -> None:
        """Ein f-String oder eine Summe steht nie in der Tabelle."""
        for datei, baum in dateien():
            for k in ast.walk(baum):
                if isinstance(k, ast.Call) and name_von(k) in ("t", "Satz") and k.args:
                    self.assertNotIsInstance(k.args[0], (ast.JoinedStr, ast.BinOp), f"{datei.name}:{k.lineno}")

    def test_kein_vergessener_satz(self) -> None:
        """Findet deutsche Texte, die weder durch `t` gehen noch ein `Satz` sind, ohne Kommentare und Protokoll."""
        vergessen = []
        for datei, baum in dateien():
            erlaubt: set[int] = set()
            for k in ast.walk(baum):
                if isinstance(k, (ast.Module, ast.ClassDef, ast.FunctionDef)) and k.body and isinstance(k.body[0], ast.Expr):
                    erlaubt.add(id(k.body[0].value))
                if isinstance(k, ast.Call) and (name_von(k) in ("t", "Satz", "pruefe", "ComFehler") or name_von(k).split(".")[0] in ("_log", "log")):
                    erlaubt |= {id(teil) for wert in [*k.args, *(w.value for w in k.keywords)] for teil in ast.walk(wert)}
            uebergeben = {id(wert) for k in ast.walk(baum) if isinstance(k, ast.Call) for wert in [*k.args, *(w.value for w in k.keywords)]}
            for k in ast.walk(baum):
                if (isinstance(k, ast.Constant) and isinstance(k.value, str) and id(k) not in erlaubt and k.value.strip() not in KEIN_SATZ
                        and (_DEUTSCH.search(k.value) or id(k) in uebergeben and _WORT.match(k.value))):
                    vergessen.append(f"{datei.name}:{k.lineno}: {k.value!r}")
        self.assertEqual(vergessen, [])


class Mechanik(Englisch):
    def test_wahl(self) -> None:
        self.assertEqual(t("Clip gespeichert"), "Clip saved")
        self.assertTrue(sprache.stelle("de"))
        self.assertEqual(t("Clip gespeichert"), "Clip gespeichert")
        self.assertFalse(sprache.stelle("de"))

    def test_ohne_uebersetzung_bleibt_es_deutsch(self) -> None:
        self.assertEqual(t("Steht nirgends: {name}", name="x"), "Steht nirgends: x")

    def test_klammern_in_einem_namen_bleiben_stehen(self) -> None:
        for wahl in ("en", "de"):
            sprache.stelle(wahl)
            self.assertIn("{n} {0} {", t("„{name}“ gespeichert", name="{n} {0} {"))

    def test_satz_wird_erst_beim_zeigen_uebersetzt(self) -> None:
        satz = Satz("Für {mb} MB ist das zu lang: Höchstens {minuten} Minuten passen hinein. Schneide kürzer oder wähle „Egal“.", mb=50, minuten=7)
        self.assertTrue(satz.startswith("Für 50 MB ist das zu lang"))  # so steht er im Protokoll
        self.assertEqual(t(satz), "This is too long for 50 MB: at most 7 minutes fit. Make it shorter or choose “Any”.")
        self.assertEqual(json.loads(json.dumps(satz)), str(satz))
        self.assertEqual(t("„{name}“ ist noch da: {grund}", name="a", grund=Satz("Der Name ist zu lang.")),
                         "“a” is still there: The name is too long.")

    def test_zahl(self) -> None:
        self.assertEqual(sprache.zahl(1.25, 2), "1.25")
        sprache.stelle("de")
        self.assertEqual(sprache.zahl(1.25, 2), "1,25")


class System(unittest.TestCase):
    def setUp(self) -> None:
        self.addCleanup(sprache.stelle, "de")

    def test_umgebung(self) -> None:
        for werte, deutsch in (({}, False), ({"LANG": "de_DE.UTF-8"}, True), ({"LANG": "de"}, True), ({"LANG": "de_AT@euro"}, True),
                               ({"LANG": "en_US.UTF-8"}, False), ({"LANG": "den_CA"}, False), ({"LANG": "C.UTF-8", "LANGUAGE": "de"}, False),
                               ({"LANG": "de_DE.UTF-8", "LC_ALL": "fr_FR.UTF-8"}, False), ({"LANG": "en_US", "LC_MESSAGES": "de_CH"}, True),
                               ({"LANG": "de_DE.UTF-8", "LANGUAGE": "en:de"}, False), ({"LANG": "en_US.UTF-8", "LANGUAGE": ":de_DE:en"}, True)):
            with self.subTest(werte), mock.patch.dict(os.environ, werte, clear=True):
                self.assertEqual(sprache._umgebung_deutsch(), deutsch)

    def test_auto_folgt_dem_system(self) -> None:
        with mock.patch.dict(os.environ), mock.patch.object(sprache, "_umgebung_deutsch" if sys.platform != "win32" else "_windows_deutsch") as deutsch:
            os.environ.pop("CLIPSEL_SPRACHE", None)
            for ist, erwartet in ((True, "de"), (False, "en")):
                deutsch.return_value = ist
                for wahl in ("auto", "fr"):
                    sprache.stelle(wahl)
                    self.assertEqual(sprache.aktuell(), erwartet)
            os.environ["CLIPSEL_SPRACHE"] = "de"
            self.assertEqual(sprache.system(), "de")

    @unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
    def test_windows(self) -> None:
        from clipping.windows import win32
        for kennung, deutsch in ((0x0407, True), (0x0C07, True), (0x0409, False), (0x040C, False)):
            with mock.patch.object(win32, "funktion", lambda *_: lambda: kennung):
                self.assertEqual(sprache._windows_deutsch(), deutsch)
        self.assertIsInstance(sprache._windows_deutsch(), bool)  # und einmal echt


class Einstellung(unittest.TestCase):
    def setUp(self) -> None:
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.datei = Path(ordner.name) / "einstellungen.json"

    def test_vorgabe_und_pruefung(self) -> None:
        self.assertEqual(einstellungen.VORGABEN["sprache"], "auto")
        for wert in ("auto", "de", "en"):
            self.assertTrue(einstellungen.gueltig("sprache", wert))
        for wert in ("fr", "", None, 1, True, ["de"], {}):
            self.assertFalse(einstellungen.gueltig("sprache", wert))
        e = einstellungen.Einstellungen(self.datei)
        self.assertTrue(e.setze("sprache", "en"))
        self.assertFalse(e.setze("sprache", "fr"))
        self.assertEqual(json.loads(self.datei.read_text("utf-8"))["sprache"], "en")
        self.assertEqual(einstellungen.lies_sprache(self.datei), "en")

    def test_vorab_lesen_laesst_die_datei_liegen(self) -> None:
        self.assertEqual(einstellungen.lies_sprache(self.datei), "auto")
        for inhalt in (b"{", b"[]", b"1", b"\xff", b"{}", b'{"sprache": "fr"}', b'{"sprache": ["en"]}'):
            self.datei.write_bytes(inhalt)
            self.assertEqual(einstellungen.lies_sprache(self.datei), "auto", inhalt)
            self.assertEqual(self.datei.read_bytes(), inhalt)


class Texte(Englisch):
    def test_datum(self) -> None:
        jetzt = datetime(2026, 3, 9, 18, 0)
        for wann_, text in ((datetime(2026, 3, 9, 7, 5), "Today, 07:05"), (datetime(2026, 3, 8, 23, 59), "Yesterday, 23:59"),
                            (datetime(2026, 3, 1, 12, 0), "March 1, 12:00"), (datetime(2025, 12, 31, 12, 0), "December 31, 2025, 12:00")):
            self.assertEqual(wann(wann_.timestamp(), jetzt), text)

    def test_bilanz(self) -> None:
        korb = "Recycle Bin" if sys.platform == "win32" else "trash"
        self.assertEqual(verwalten.bilanz(["a"], 0, []), f"“a” is in the {korb}")
        self.assertEqual(verwalten.bilanz(["a", "b"], 2, []), "2 clips are permanently deleted")
        self.assertEqual(verwalten.bilanz(["a"], 0, [("b", "Why.")]), f"1 of 2 clips is in the {korb}. “b” is still there: Why.")

    def test_dateinamen(self) -> None:
        self.assertEqual(abschnitte.aufnahmename("Z", 0, False), "Recording Z")
        self.assertEqual(abschnitte.aufnahmename("Z", 2, True), "Recording Z part 2 (recovered)")
        self.assertEqual(mit_programm("Spiel", t("Clip {zeit}", zeit="Z")), "Spiel Z")
        self.assertEqual(mit_programm("Spiel", abschnitte.aufnahmename("Z", 0, False)), "Spiel Recording Z")
        for deutsch, englisch in TEXTE.items():  # sonst ginge die Datei unter Windows nicht
            if deutsch.startswith((" (", "Clip {zeit}", "Aufnahme {zeit}")):
                verwalten.pruefe_name("x" + englisch.format(zeit="1", teil="2"))

    def test_tasten(self) -> None:
        self.assertEqual(tastennamen.anzeige("Strg+Umschalt+Bild auf"), "Ctrl+Shift+Page Up")
        self.assertEqual(tastennamen.anzeige("Alt+F9", " + "), "Alt + F9")

    def test_marke(self) -> None:
        self.assertEqual(gemeinsam.beschriftung({"puffer": "laeuft", "gefuellt": 30}, 0), ("gruen", "Buffer 30 s"))
        self.assertEqual(gemeinsam.beschriftung({"aufnahme_seit": 0.0}, 65), ("rot", "Recording 1:05"))
        self.assertEqual(gemeinsam.clip_notiz({"dauer": 30}, True), "Already on the clipboard")

    def test_umwandeln(self) -> None:
        self.assertNotIn("Egal", t(umwandler._zu_lang(umwandler.GROESSE[-1])))
        self.assertIn("larger limit", t(umwandler._zu_schwierig(10)))


class Adressen(unittest.TestCase):
    SEITE = "file:///opt/clipsel/index.html"

    def setUp(self) -> None:
        self.addCleanup(sprache.stelle, "de")

    def test_anhang(self) -> None:
        self.assertEqual(gemeinsam.mit_sprache(self.SEITE), self.SEITE + "#de")
        sprache.stelle("en")
        self.assertEqual(gemeinsam.mit_sprache(self.SEITE), self.SEITE + "#en")
        self.assertIn(json.dumps(self.SEITE + "#en"), gemeinsam.in_neuer_sprache(self.SEITE))

    def test_nur_die_eigene_seite(self) -> None:
        for anhang in ("", "#de", "#en"):
            self.assertTrue(gemeinsam.ist_seite(self.SEITE + anhang, self.SEITE))
        for adresse in (self.SEITE + "#fr", self.SEITE + "#en#x", self.SEITE + "?x#en", "https://example.org/#en", "file:///opt/#en", "#en", ""):
            self.assertFalse(gemeinsam.ist_seite(adresse, self.SEITE), adresse)


class Wechsel(unittest.TestCase):
    """Die Einstellung im laufenden Programm, ohne Fenster."""

    def setUp(self) -> None:
        self.addCleanup(sprache.stelle, "de")
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.gesendet: list[dict] = []
        self.a: Any = Ablauf.__new__(Ablauf)
        a = self.a
        a.einstellungen = einstellungen.Einstellungen(Path(ordner.name) / "einstellungen.json")
        a.fenster, a.clipfenster, a.anzeige, a.werkbank, a.tasten, a.klein, a.belege_tasten = (mock.Mock() for _ in range(7))
        a.fenster.sende = self.gesendet.append
        a.sende_stand = a.zeige_einstellungen = a.lade_clips = mock.Mock()

    def neu(self) -> list[int]:
        return [teil.call_count for teil in (self.a.fenster.neue_sprache, self.a.clipfenster.neue_sprache, self.a.anzeige.neue_sprache, self.a.belege_tasten)]

    def test_wirkt_sofort_und_nur_bei_einem_wechsel(self) -> None:
        self.a.setze("sprache", "en")
        self.assertEqual((sprache.aktuell(), self.neu()), ("en", [1] * 4))
        with mock.patch.dict(os.environ, CLIPSEL_SPRACHE="en"):
            self.a.setze("sprache", "auto")
        self.a.setze("sprache", "fr")
        self.assertEqual((sprache.aktuell(), self.neu(), self.a.einstellungen["sprache"]), ("en", [1] * 4, "auto"))
        self.a.setze("sprache", "de")
        self.assertEqual((sprache.aktuell(), self.neu()), ("de", [2] * 4))

    def test_die_neu_geladene_seite_bekommt_alles_wieder(self) -> None:
        self.a._zustand, self.a._platzstand = {"puffer": "laeuft"}, {"frei": 1}
        self.a.nachricht("bereit", {})
        self.assertIn({"typ": "stand", "zustand": {"puffer": "laeuft"}}, self.gesendet)
        self.assertIn({"typ": "stand", "platz": {"frei": 1}}, self.gesendet)
        self.a.werkbank.sende_dateien.assert_called_once()
        self.a.klein.sende.assert_called_once()

    def test_liste_wird_neu_uebersetzt(self) -> None:
        w = werkbank.Werkbank(SimpleNamespace(), Path, self.gesendet.append, lambda _: None, lambda *_: None)
        w.hinzu([(Path("a.mp4"), {"art": "video", "dauer": 2.0})])
        w._dateien[0].update(zustand="fehler", text=umwandler._VOLL)
        for wahl, text in (("de", "Der Datenträger ist voll."), ("en", "The drive is full.")):
            sprache.stelle(wahl)
            w.sende_dateien()
            self.assertEqual(self.gesendet[-1]["dateien"][0]["text"], text)
