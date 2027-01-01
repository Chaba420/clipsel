"""Clips umbenennen und in den Papierkorb legen (läuft unter Linux und Windows), nur mit eigenen Dateien in einem Wegwerf-Ordner."""
import errno
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable
from unittest import mock

from clipping import speicherplatz, verwalten
from clipping import ablauf
from clipping.ablauf import Ablauf
from clipping.kleinkopie import Kleinkopie
from clipping.bibliothek import Bibliothek
from clipping.gemeinsam import MEISTE, pruefe_nachricht
from clipping.verwalten import Abgelehnt, Hindernis, benenne_um, bilanz, pruefe_name
from clipping.werkbank import Werkbank
from tests.test_bibliothek import abbild, mach_video

WINDOWS = sys.platform == "win32"
WINE = False
if WINDOWS:
    import ctypes

    WINE = hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")


class Namen(unittest.TestCase):
    def test_erlaubt(self) -> None:
        for name in ("Clip", "Übung äöß 🎮", "a.b", "100% #1 'x'", "COM", "COM10", "Konsole", "nul1", "-v", "(1)"):
            pruefe_name(name)

    def test_abgelehnt(self) -> None:
        for name, wort in (("", "leer"), ("   ", "leer"), ("a/b", "Zeichen"), ("..\\b", "Zeichen"), ("a:b", "Zeichen"), ("wer?", "Zeichen"),
                           ('"a"', "Zeichen"), ("a\nb", "unsichtbare"), ("a\0b", "unsichtbare"), ("\ud800", "unsichtbare"),
                           (".versteckt", "Punkt"), ("..", "Punkt"), ("a.", "Punkt"), ("a ", "Leerzeichen"), (" a", "Leerzeichen"),
                           ("CON", "reserviert"), ("nul", "reserviert"), ("Aux.neu", "reserviert"), ("com1", "reserviert"),
                           ("LPT¹.x", "reserviert"), ("CON .x", "reserviert")):
            with self.subTest(name), self.assertRaisesRegex(Hindernis, wort):
                pruefe_name(name)


class Kuerzen(unittest.TestCase):
    def test_kuerze(self) -> None:
        ordner = Path("/c")
        self.assertEqual(verwalten.kuerze(ordner, "Kurz", " (bearbeitet)"), "Kurz (bearbeitet)")
        for zeichen in ("a", "ä", "😀"):
            name = verwalten.kuerze(ordner, zeichen * 250, " (bearbeitet)")
            self.assertTrue(name.startswith(zeichen * 20) and name.endswith(" (bearbeitet)"))
            self.assertFalse(verwalten._zu_lang(ordner / f".{name} (2).webm.teil"))

    @unittest.skipIf(WINDOWS, "dort gilt überall dieselbe Grenze")
    def test_ordner_mit_kuerzeren_namen(self) -> None:
        """eCryptfs, der verschlüsselte Heimordner, erlaubt 143 Bytes. Schnitte mit langem Namen scheiterten dort erst nach dem Rechnen."""
        with mock.patch.object(os, "pathconf", return_value=143):
            name = verwalten.kuerze(Path("/c"), "ä" * 100, " (bearbeitet)")
            self.assertLessEqual(len(os.fsencode(f".{name} (999).webm.teil")), 143)
            self.assertGreater(len(name), 50)
        for antwort in (OSError(errno.EINVAL, "kenne ich nicht"), [-1], [1530], [FileNotFoundError(), 255]):  # FAT nennt unter Linux 1530
            with mock.patch.object(os, "pathconf", side_effect=antwort):
                self.assertEqual(verwalten._laengster(Path("/c")), 255)

    @unittest.skipIf(WINDOWS, "dort gilt überall dieselbe Grenze")
    def test_laengster_name_geht_wirklich(self) -> None:
        """Im Programmordner, denn der liegt vielleicht in einem verschlüsselten Heimordner und die Zwischendateien nicht."""
        try:
            t = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        except OSError as fehler:
            self.skipTest(str(fehler))
        with t as name:
            ordner = Path(name)
            lang = ordner / f".{verwalten.kuerze(ordner, 'n' * 300, ' (bearbeitet)')} (999).webm.teil"
            lang.touch()
            self.assertEqual(len(lang.name), verwalten._laengster(ordner))


class Umbenennen(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name)
        self.clip = self.ordner / "alt.MP4"
        self.clip.write_bytes(b"clip")

    def namen(self) -> list[str]:
        return sorted(p.name for p in self.ordner.iterdir())

    def test_endung_bleibt(self) -> None:
        neu = benenne_um(self.clip, "Übung 1.2 🎮")
        self.assertEqual(neu, self.ordner / "Übung 1.2 🎮.MP4")
        self.assertEqual(neu.read_bytes(), b"clip")
        self.assertEqual(benenne_um(neu, "neu.mp4").name, "neu.MP4")  # mitgetippte Endung
        self.assertEqual(self.namen(), ["neu.MP4"])

    @unittest.skipIf(WINE, "Wine lässt den alten Namen stehen, Windows nicht")
    def test_nur_gross_und_klein(self) -> None:
        self.assertEqual(benenne_um(self.clip, "ALT").name, "ALT.MP4")
        self.assertEqual(self.namen(), ["ALT.MP4"])
        self.assertEqual(benenne_um(self.ordner / "ALT.MP4", "ALT").name, "ALT.MP4")

    def test_vergebener_name(self) -> None:
        (self.ordner / "da.MP4").write_bytes(b"anderer")
        with self.assertRaisesRegex(Hindernis, "Es gibt schon"):
            benenne_um(self.clip, "da")
        self.assertEqual((self.ordner / "da.MP4").read_bytes(), b"anderer")
        self.assertEqual(self.clip.read_bytes(), b"clip")

    def test_wettlauf(self) -> None:
        """Viele wollen denselben Namen: genau einer bekommt ihn, keine Datei geht verloren."""
        clips = [self.ordner / f"{i}.mp4" for i in range(12)]
        for c in clips:
            c.write_bytes(c.name.encode())
        start, ergebnis = threading.Barrier(len(clips)), []

        def lauf(c: Path) -> None:
            start.wait()
            try:
                benenne_um(c, "ziel")
                ergebnis.append(c.name)
            except Hindernis:
                pass
        threads = [threading.Thread(target=lauf, args=(c,)) for c in clips]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(ergebnis), 1)
        self.assertEqual((self.ordner / "ziel.mp4").read_bytes(), ergebnis[0].encode())
        self.assertEqual(len(self.namen()), len(clips) + 1)

    @unittest.skipIf(WINDOWS, "dort überschreibt das Umbenennen nie")
    def test_ohne_harte_links(self) -> None:
        (self.ordner / "da.MP4").write_bytes(b"anderer")
        with mock.patch.object(verwalten.os, "link", side_effect=OSError(errno.EPERM, "geht nicht")):
            with self.assertRaises(Hindernis):
                benenne_um(self.clip, "da")
            self.assertEqual((self.ordner / "da.MP4").read_bytes(), b"anderer")
            self.assertEqual(benenne_um(self.clip, "neu").read_bytes(), b"clip")
            with mock.patch.object(verwalten.os, "replace", side_effect=OSError(errno.EIO, "kaputt")), self.assertLogs("clipping.verwalten"), \
                    self.assertRaisesRegex(Hindernis, "nicht gelungen"):
                benenne_um(self.ordner / "neu.MP4", "drei")
        self.assertEqual(self.namen(), ["da.MP4", "neu.MP4"])

    def test_zu_lang_und_verschwunden(self) -> None:
        with self.assertRaisesRegex(Hindernis, "zu lang"):
            benenne_um(self.clip, "ü" * 252)
        if not WINDOWS:
            with mock.patch.object(os, "pathconf", return_value=143), self.assertRaisesRegex(Hindernis, "zu lang"):
                benenne_um(self.clip, "n" * 140)
        self.assertEqual(self.namen(), ["alt.MP4"])
        with self.assertLogs("clipping.verwalten"), self.assertRaisesRegex(Hindernis, "nicht mehr da"):
            benenne_um(self.ordner / "weg.mp4", "neu")

    @unittest.skipUnless(WINDOWS, "nur Windows sperrt offene Dateien")
    def test_offene_datei(self) -> None:
        with mock.patch.object(verwalten, "GEDULD", 0.3), open(self.clip, "rb"), self.assertRaisesRegex(Hindernis, "geöffnet"):
            benenne_um(self.clip, "neu")
        self.assertEqual(self.namen(), ["alt.MP4"])
        datei = open(self.clip, "rb")  # wird unterwegs geschlossen, wie das Video in der Seite
        uhr = threading.Timer(0.5, datei.close)
        uhr.start()
        self.addCleanup(uhr.join)
        self.assertEqual(benenne_um(self.clip, "neu").name, "neu.MP4")


class Probe(Ablauf):
    """Der Ablauf ohne Fenster, Motor und Tasten; der Papierkorb ist ein Ordner."""

    def __init__(self, ordner: Path, korb: Path) -> None:
        self.korb, self.gesendet, self.auftraege = korb, [], deque()
        self.fenster = mock.Mock(sende=self.gesendet.append)
        self.einstellungen = mock.MagicMock(ordner=lambda: ordner, laufwerk=lambda _: "")
        self.bibliothek = Bibliothek(ordner.parent / "vorschau")
        self.arbeiter, self.bildner = ThreadPoolExecutor(1), ThreadPoolExecutor(1)
        self.werkbank = Werkbank(mock.Mock(), lambda: ordner, self.gesendet.append, self.toast, mock.Mock())
        self.ablage = mock.Mock(stand=lambda: 1)
        self.klein = Kleinkopie(mock.Mock(), ordner.parent / "klein", self.einstellungen, self.ablage, self.gesendet.append, self.toast, mock.Mock())
        self.endet = False

    def im_hauptthread(self, f: Any, *werte: Any) -> None:
        self.auftraege.append((f, werte))

    def wirf_weg(self, pfad: Path) -> bool:
        if not self.korb.is_dir():
            raise Hindernis("Kein Papierkorb.")
        os.rename(pfad, self.korb / pfad.name)
        return True

    def schicke(self, typ: str, **daten: Any) -> list[dict]:
        """Wie eine Nachricht der Seite; gibt zurück, was sie bis zur neuen Clip-Liste zu hören bekommt. Ändert die Nachricht die Liste
        nicht, gehört sie an `nachricht`: Hier hieße es 20 Sekunden warten."""
        self.gesendet.clear()
        self.nachricht(typ, daten)
        ende = threading.Event()
        uhr = threading.Timer(20, ende.set)
        uhr.start()
        # Sie kommt erst mit den schnell bekannten Clips und dann vollständig; der zweite Teil gehört nicht zur nächsten Nachricht
        while not any("clips" in n and not n.get("clips_offen") for n in self.gesendet) and not ende.is_set():
            if self.auftraege:
                f, werte = self.auftraege.popleft()
                f(*werte)
            ende.wait(0.005)
        uhr.cancel()
        if ende.is_set():
            raise AssertionError(f"keine neue Clip-Liste nach „{typ}“: {self.gesendet}")
        return self.gesendet

    def toasts(self) -> list[str]:
        return [n["text"] for n in self.gesendet if n["typ"] == "toast"]


class VorDemBeenden(unittest.TestCase):
    """Beenden bräche ein laufendes Speichern still ab, deshalb fragt die Seite vorher."""

    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name) / "clips"
        self.ordner.mkdir()
        self.clips = [self.ordner / n for n in ("eins.mp4", "zwei.mp4")]
        for clip in self.clips:
            clip.write_bytes(b"clip")
        a = self.a = Probe(self.ordner, Path(t.name))
        self.addCleanup(a.arbeiter.shutdown)
        a.platz, a.tasten, a.motor, a.einstellungen_offen, a.pegelmesser = mock.Mock(), mock.Mock(), mock.Mock(), False, None
        a.umwandler, a.lade_clips = mock.Mock(), mock.Mock()
        beginnt = mock.patch("clipping.ablauf.threading.Thread")  # das Ende selbst läuft hier nicht
        self.ende = beginnt.start()
        self.addCleanup(beginnt.stop)

    def fragen(self) -> list:
        return [n["beenden"] for n in self.a.gesendet if "beenden" in n]

    def schneide(self) -> str:
        self.a.werkbank.schneide({"pfad": str(self.clips[0]), "anfang": 0, "ende": 1, "lautstaerke": 100, "format": "mp4",
                                  "ausschnitt": "original"})
        return self.a.werkbank._arbeiter.starte.call_args.args[0].id

    def test_ohne_auftrag_endet_es_sofort(self) -> None:
        self.a.nachricht("beenden", {})
        self.assertTrue(self.a.endet)
        self.assertEqual(self.fragen(), [])

    def test_jeder_auftrag_wird_genannt(self) -> None:
        def umwandeln() -> None:
            self.a.werkbank.hinzu([(c, {"art": "video", "dauer": 1.0}) for c in self.clips])
            self.a.werkbank.umwandeln("mkv", "mittel", 0, [d["id"] for d in self.a.werkbank._dateien])

        for starte, satz in ((self.schneide, "„eins“ wird gespeichert"), (umwandeln, "2 Dateien"),
                             (lambda: self.a.werkbank.fuege_zusammen(self.clips, 0), "2 Clips werden zusammengefügt"),
                             (lambda: (self.clips[0].write_bytes(bytes(21_000_000)), self.a.klein.kopiere(self.clips[0])), "kleine Fassung")):
            with self.subTest(satz=satz):
                self.setUp()
                self.a.einstellungen.__getitem__.side_effect = {"klein_groesse": 20, "wasserzeichen": False}.__getitem__
                starte()
                self.a.nachricht("beenden", {})
                self.assertFalse(self.a.endet)
                self.a.fenster.zeige.assert_called()  # war es zu, kommt es nach vorn
                self.assertIn(satz, " ".join(self.fragen()[-1]))

    def test_die_antworten(self) -> None:
        self.schneide()
        self.a.nachricht("beenden", {})
        self.a.nachricht("beenden_nicht", {})
        self.assertFalse(self.a.endet)
        self.assertIsNone(self.fragen()[-1])
        self.a.nachricht("beenden_doch", {})  # ohne Frage gilt sie nicht
        self.assertFalse(self.a.endet)
        self.a.nachricht("beenden", {})
        self.a.nachricht("beenden_doch", {})
        self.assertTrue(self.a.endet)
        self.assertIsNone(self.fragen()[-1])

    def test_ohne_seite_gilt_das_zweite_beenden(self) -> None:
        """Stürzt WebView2 immer wieder ab, sieht niemand die Frage."""
        self.schneide()
        self.a.fenster.seite_da.return_value = False
        self.a.nachricht("beenden", {})
        self.a.nachricht("beenden", {})  # vielleicht lädt sie nur noch
        self.assertFalse(self.a.endet)
        with mock.patch("clipping.ablauf.FRAGE_UNGESEHEN", 0):
            self.a.nachricht("beenden", {})
        self.assertTrue(self.a.endet)

    def test_fertig_schliesst_die_frage_und_clipsel_laeuft_weiter(self) -> None:
        for art, daten in (("fertig", {"pfad": self.ordner / "neu.mp4"}), ("gescheitert", {"text": "Nein."}), ("abgebrochen", {})):
            with self.subTest(art=art):
                nummer = self.schneide()
                self.a.nachricht("beenden", {})
                anzahl = len(self.fragen())
                self.a.umgewandelt("laeuft", {"id": nummer, "anteil": 0.5})
                self.assertEqual(len(self.fragen()), anzahl)  # der Fortschritt ändert an der Frage nichts
                self.a.umgewandelt(art, {"id": nummer, **daten})
                self.assertIsNone(self.fragen()[-1])
                self.assertFalse(self.a.endet)
                self.a.nachricht("beenden_doch", {})  # ein Klick, der zu spät kommt
                self.assertFalse(self.a.endet)

    def test_signale_und_abmelden_fragen_nie(self) -> None:
        self.schneide()
        self.a.beende()  # so rufen SIGTERM, SIGHUP und die Bitte des Installationsprogramms
        self.assertTrue(self.a.endet)
        self.assertEqual(self.fragen(), [])

    def test_die_seite_darf_antworten(self) -> None:
        for typ in ("beenden_doch", "beenden_nicht"):
            self.assertEqual(pruefe_nachricht(json.dumps({"typ": typ})), (typ, {}))


class ImAblauf(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner, self.korb = Path(t.name) / "clips", Path(t.name) / "korb"
        self.ordner.mkdir()
        self.korb.mkdir()
        self.clip = self.ordner / "alt.mp4"
        mach_video(self.clip)
        self.p = Probe(self.ordner, self.korb)
        self.addCleanup(self.p.arbeiter.shutdown)
        self.addCleanup(self.p.bildner.shutdown)
        self.alt = self.p.bibliothek.eintrag(self.clip)

    def test_umbenennen(self) -> None:
        w = self.p.werkbank
        w.hinzu([(self.clip, {"art": "video", "dauer": 2.0})])
        with mock.patch.object(self.p.bibliothek, "_lies_angaben") as dauer, mock.patch.object(self.p.bibliothek, "_mach_bild") as bild:
            n = self.p.schicke("umbenennen", pfad=str(self.clip), name="Neuer Name")
            dauer.assert_not_called()  # Dauer und Bild gehen mit
            bild.assert_not_called()
        clip = next(x for x in n if x["typ"] == "umbenannt")["clip"]
        self.assertEqual((clip["name"], clip["dauer"], clip["zeit"]), ("Neuer Name", self.alt["dauer"], self.alt["zeit"]))
        self.assertTrue(clip["bild"])
        self.assertEqual([c["name"] for c in n[-1]["clips"]], ["Neuer Name"])
        self.assertEqual(self.p.toasts(), ["Der Clip heißt jetzt „Neuer Name“"])
        dateien = next(x["dateien"] for x in n if "dateien" in x)
        self.assertEqual(dateien[0]["name"], "Neuer Name.mp4")
        self.assertEqual(len(list((self.ordner.parent / "vorschau").iterdir())), 1)

    def stern(self, pfad: Path, an: bool = True) -> None:
        self.p.gesendet.clear()
        self.p.nachricht("stern", {"pfad": str(pfad), "an": an})
        self.pumpe(lambda: self.p.gesendet)

    def test_stern(self) -> None:
        """Er geht beim Umbenennen und bei einem Neustart mit und verschwindet mit dem Clip; die Datei ändert sich nie."""
        vorher = abbild(self.ordner)["alt.mp4"]
        self.assertFalse(self.alt["stern"])
        self.stern(self.clip)
        self.assertEqual(self.p.gesendet, [{"typ": "stern", "pfad": str(self.clip), "an": True}])
        n = self.p.schicke("umbenennen", pfad=str(self.clip), name="neu")
        self.assertTrue(next(x for x in n if x["typ"] == "umbenannt")["clip"]["stern"])
        self.assertEqual(abbild(self.ordner), {"neu.mp4": vorher})
        vorschau = self.p.bibliothek.vorschau
        self.assertEqual([c["stern"] for c in Bibliothek(vorschau).liste(self.ordner)], [True])
        self.p.schicke("loeschen", pfad=str(self.ordner / "neu.mp4"))
        os.rename(self.korb / "neu.mp4", self.ordner / "neu.mp4")  # selbst wiederhergestellt kommt er ohne Stern zurück
        self.assertEqual([c["stern"] for c in Bibliothek(vorschau).liste(self.ordner)], [False])

    def test_stern_waehrend_des_umbenennens(self) -> None:
        """Das Umbenennen kann unter Windows Sekunden warten; die Karte trägt so lange noch den alten Namen."""
        frei = threading.Event()
        self.p.arbeiter.submit(frei.wait, 10)
        self.p.nachricht("umbenennen", {"pfad": str(self.clip), "name": "neu"})
        self.p.nachricht("stern", {"pfad": str(self.clip), "an": True})
        frei.set()
        neu = self.ordner / "neu.mp4"
        self.pumpe(lambda: {"typ": "stern", "pfad": str(neu), "an": True} in self.p.gesendet)
        self.assertEqual(self.p.toasts(), ["Der Clip heißt jetzt „neu“"])
        self.assertTrue(self.p.bibliothek.eintrag(neu)["stern"])

    def test_stern_im_neuen_clip_ordner(self) -> None:
        self.stern(self.clip)
        neu = self.ordner.with_name("umgezogen")
        self.ordner.rename(neu)
        os.utime(neu / "alt.mp4", (1000, 1000))  # manche Datenträger runden die Zeit
        self.assertEqual([c["stern"] for c in self.p.bibliothek.liste(neu)], [True])

    def test_stern_geht_nicht(self) -> None:
        with mock.patch.object(self.p.bibliothek.sterne, "_schreibe", return_value=False):
            n = self.p.schicke("stern", pfad=str(self.clip), an=True)
        self.assertEqual(self.p.toasts(), ["Der Stern ließ sich nicht speichern."])
        self.assertFalse(n[-1]["clips"][0]["stern"])  # die Seite zeigte ihn schon
        fremd = self.ordner.parent / "fremd.mp4"
        fremd.write_bytes(b"x")
        self.p.schicke("stern", pfad=str(fremd), an=True)
        self.assertEqual(self.p.toasts(), ["Dieser Clip ist nicht mehr im Clip-Ordner."])

    def test_umbenennen_geht_nicht(self) -> None:
        (self.ordner / "da.mp4").write_bytes(b"x")
        for name, wort in (("da", "schon"), ("a?", "Zeichen")):
            n = self.p.schicke("umbenennen", pfad=str(self.clip), name=name)
            self.assertIn({"typ": "umbenannt", "pfad": str(self.clip), "clip": None}, n)
            self.assertIn(wort, self.p.toasts()[0])
        self.assertTrue(self.clip.is_file())

    def test_papierkorb(self) -> None:
        self.p.werkbank.hinzu([(self.clip, {"art": "video", "dauer": 2.0})])
        n = self.p.schicke("loeschen", pfad=str(self.clip))
        self.assertEqual(self.p.toasts(), ["„alt“ liegt im Papierkorb"])
        self.assertEqual(n[-1]["clips"], [])
        self.assertIn({"typ": "stand", "dateien": []}, n)
        self.assertTrue((self.korb / "alt.mp4").is_file())
        self.assertEqual(list((self.ordner.parent / "vorschau").iterdir()), [])

    def test_ohne_papierkorb_bleibt_der_clip(self) -> None:
        self.korb.rmdir()
        n = self.p.schicke("loeschen", pfad=str(self.clip))
        self.assertEqual(self.p.toasts(), ["Kein Papierkorb."])
        self.assertEqual(len(n[-1]["clips"]), 1)
        self.assertTrue(self.clip.is_file())

    def test_nur_clips_aus_dem_ordner(self) -> None:
        fremd, notiz = self.ordner.parent / "fremd.mp4", self.ordner / "notiz.txt"
        (self.ordner / "unter.mp4").mkdir()
        for datei in (fremd, notiz):
            datei.write_bytes(b"x")
        for pfad in (fremd, self.ordner / ".." / "fremd.mp4", notiz, self.ordner / "unter.mp4", self.ordner):
            for typ, mehr in (("umbenennen", {"name": "neu"}), ("loeschen", {})):
                self.p.schicke(typ, pfad=str(pfad), **mehr)
                self.assertEqual(self.p.toasts(), ["Dieser Clip ist nicht mehr im Clip-Ordner."], pfad)
        self.assertTrue(fremd.is_file() and notiz.is_file())
        self.assertEqual(list(self.korb.iterdir()), [])

    def test_in_arbeit(self) -> None:
        w = self.p.werkbank
        w.hinzu([(self.clip, {"art": "video", "dauer": 2.0})])
        w.umwandeln("webm", "klein", 0, ["d1"])
        for typ, mehr in (("umbenennen", {"name": "neu"}), ("loeschen", {})):
            self.p.schicke(typ, pfad=str(self.clip), **mehr)
            self.assertIn("gerade umgewandelt", self.p.toasts()[0])
        self.assertTrue(self.clip.is_file())

    def test_klein_kopieren(self) -> None:
        """Nur Clips; was gerade verkleinert wird, bleibt, und mit dem Clip geht auch seine kleine Fassung."""
        fremd = self.ordner.parent / "fremd.mp4"
        fremd.write_bytes(b"x")
        self.p.nachricht("klein_kopieren", {"pfad": str(fremd)})
        self.assertEqual(self.p.toasts(), ["Dieser Clip ist nicht mehr im Clip-Ordner."])
        self.p.ablage.lege.assert_not_called()
        with open(self.clip, "ab") as f:
            f.truncate(21_000_000)
        self.p.einstellungen.__getitem__ = lambda _, name: 20
        self.p.nachricht("klein_kopieren", {"pfad": str(self.clip)})
        auftrag = self.p.klein._umwandler.starte.call_args.args[0]
        self.p.schicke("loeschen", pfad=str(self.clip))
        self.assertIn("gerade umgewandelt", self.p.toasts()[0])
        klein = auftrag.ordner / "alt.mp4"
        klein.parent.mkdir(parents=True)
        klein.write_bytes(b"x")
        self.p.umgewandelt("fertig", {"id": auftrag.id, "pfad": klein})
        self.p.ablage.lege.assert_called_once_with([klein])
        self.p.ablage.enthaelt.return_value = False  # inzwischen liegt dort etwas anderes
        self.p.schicke("loeschen", pfad=str(self.clip))
        self.assertEqual(self.p.toasts(), ["„alt“ liegt im Papierkorb"])
        self.assertFalse(klein.parent.exists())

    def test_ergebnisse_folgen(self) -> None:
        w, quelle = self.p.werkbank, self.ordner / "quelle.mp4"
        quelle.write_bytes(b"x")
        w.hinzu([(quelle, {"art": "video", "dauer": 2.0})])
        w.umwandeln("mp4", "mittel", 0, ["d1"])
        w.ereignis("fertig", {"id": w._dateien[0]["auftrag"], "pfad": self.clip})
        w.schneide({"pfad": str(quelle), "anfang": 0, "ende": 1, "lautstaerke": 100, "format": "mp4", "ausschnitt": "original"})
        w.ereignis("fertig", {"id": w._schnitt["auftrag"], "pfad": self.clip})
        self.p.schicke("umbenennen", pfad=str(self.clip), name="neu")
        neu = str(self.ordner / "neu.mp4")
        self.assertEqual((w._dateien[0]["ergebnis"], w._dateien[0]["text"], w._schnitt["ergebnis"]), (neu, "Fertig: neu.mp4", neu))
        self.p.schicke("loeschen", pfad=neu)
        self.assertEqual((w._dateien[0]["zustand"], w._dateien[0]["ergebnis"], w._schnitt), ("bereit", None, None))
        w.umwandeln("mp4", "mittel", 0, ["d1"])  # noch einmal möglich
        self.assertEqual(w._dateien[0]["zustand"], "wartet")

    def drei(self) -> list[Path]:
        for name in ("b", "c"):
            shutil.copyfile(self.clip, self.ordner / f"{name}.mp4")
        pfade = [self.clip, self.ordner / "b.mp4", self.ordner / "c.mp4"]
        for p in pfade:
            self.p.bibliothek.eintrag(p)
        return pfade

    def test_zusammenfuegen(self) -> None:
        pfade, w = self.drei(), self.p.werkbank
        self.p.nachricht("zusammenfuegen", {"pfade": [str(p) for p in (pfade[2], pfade[0], pfade[2])], "groesse": 10})
        auftrag = w._arbeiter.starte.call_args[0][0]
        self.assertEqual((auftrag.quellen, auftrag.groesse), ((pfade[2], pfade[0]), 10))
        self.p.schicke("loeschen", pfad=str(pfade[0]))  # wird noch gebraucht
        self.assertIn("zusammengefügt", self.p.toasts()[0])
        self.assertTrue(pfade[0].is_file())
        self.p.nachricht("zusammenfuegen_abbrechen", {})
        w._arbeiter.brich_ab.assert_called_once_with(auftrag.id)
        self.p.umgewandelt("abgebrochen", {"id": auftrag.id})
        self.p.schicke("loeschen", pfad=str(pfade[0]))
        self.assertFalse(pfade[0].is_file())

    def test_mehrere_in_den_papierkorb(self) -> None:
        pfade, fremd = self.drei(), self.ordner.parent / "fremd.mp4"
        fremd.write_bytes(b"x")
        n = self.p.schicke("loeschen_mehrere", pfade=[str(p) for p in (*pfade[:2], pfade[0], fremd)])
        self.assertEqual(self.p.toasts(), ["2 von 3 Clips liegen im Papierkorb. „fremd“ ist noch da: Dieser Clip ist nicht mehr im Clip-Ordner."])
        self.assertEqual([c["name"] for c in n[-1]["clips"]], ["c"])
        self.assertEqual(sorted(p.name for p in self.korb.iterdir()), ["alt.mp4", "b.mp4"])
        self.assertTrue(fremd.is_file())

    def test_ein_nein_gilt_fuer_alle(self) -> None:
        pfade, gefragt = self.drei(), []

        def wirf_weg(pfad: Path) -> bool:
            gefragt.append(pfad)
            if len(gefragt) == 2:
                raise Abgelehnt("Der Clip wurde nicht gelöscht.")
            os.unlink(pfad)
            return False
        with mock.patch.object(self.p, "wirf_weg", wirf_weg):
            self.p.schicke("loeschen_mehrere", pfade=[str(p) for p in pfade])
        self.assertEqual(gefragt, pfade[:2])
        self.assertEqual(self.p.toasts(), ["1 von 3 Clips ist endgültig gelöscht. 2 sind noch da, etwa „b“: Der Clip wurde nicht gelöscht."])

    def test_bilanz(self) -> None:
        self.assertEqual(bilanz(["a", "b"], 0, []), "2 Clips liegen im Papierkorb")
        self.assertEqual(bilanz(["a", "b"], 1, []), "2 Clips sind gelöscht, 1 davon endgültig")
        self.assertEqual(bilanz(["a"], 1, []), "„a“ ist endgültig gelöscht")
        self.assertEqual(bilanz([], 0, [("a", "Darum."), ("b", "Darum.")]), "Kein Clip wurde gelöscht. „a“: Darum.")

    def test_mehrere_kopieren(self) -> None:
        pfade = self.drei()
        self.p.ablage = mock.Mock(lege=mock.Mock(return_value=True))
        self.p.nachricht("kopieren_mehrere", {"pfade": [str(p) for p in pfade]})
        self.p.ablage.lege.assert_called_once_with(pfade)
        self.p.nachricht("kopieren_mehrere", {"pfade": [str(pfade[0]), "/etc/hostname", str(self.ordner)]})
        self.p.ablage.lege.assert_called_with(pfade[:1])
        self.p.nachricht("kopieren_mehrere", {"pfade": ["/etc/hostname"]})
        self.assertEqual(self.p.ablage.lege.call_count, 2)
        self.assertEqual(self.p.toasts(), ["3 Clips in die Zwischenablage kopiert",
                                           "1 von 3 Clips kopiert. Die anderen sind nicht mehr im Clip-Ordner.", "Kopieren ging nicht"])

    def test_in_ein_anderes_programm_ziehen(self) -> None:
        pfade, ende = self.drei(), {"typ": "gezogen"}
        gezogen: list[list[Path]] = []
        self.p.fenster.ziehe = gezogen.append
        self.p.nachricht("ziehen", {"pfade": [str(p) for p in (*pfade, pfade[0])]})
        self.assertEqual((gezogen, self.p.gesendet), ([pfade], []))
        fremd = self.ordner.parent / "fremd.mp4"
        fremd.write_bytes(b"x")
        keine = [str(fremd), "/etc/hostname", str(self.ordner), str(self.ordner / ".." / "fremd.mp4"), str(self.ordner / "weg.mp4"), "alt.mp4", ""]
        (self.ordner / "notiz.txt").write_bytes(b"x")
        self.p.nachricht("ziehen", {"pfade": [str(pfade[1]), str(self.ordner / "notiz.txt"), *keine]})
        self.assertEqual(gezogen[1:], [pfade[1:2]])
        self.assertEqual(self.p.toasts(), ["Du ziehst 1 von 9 Clips. Die anderen sind nicht mehr im Clip-Ordner."])
        self.p.gesendet.clear()
        self.p.nachricht("ziehen", {"pfade": keine})
        self.p.nachricht("ziehen", {"pfade": keine[4:5]})
        self.assertEqual(len(gezogen), 2)
        self.assertEqual(self.p.gesendet, [{"typ": "toast", "text": "Diese Clips sind nicht mehr im Clip-Ordner."}, ende,
                                           {"typ": "toast", "text": "Dieser Clip ist nicht mehr im Clip-Ordner."}, ende])
        self.p.gesendet.clear()
        with mock.patch("clipping.speicherplatz.antwortet", return_value=False):
            self.p.nachricht("ziehen", {"pfade": [str(pfade[0])]})
        self.assertEqual((len(gezogen), self.p.gesendet[-1]), (2, ende))

    def pumpe(self, bis: Callable[[], Any]) -> None:
        ende = time.monotonic() + 20
        while not bis():
            self.assertLess(time.monotonic(), ende, self.p.gesendet)
            while self.p.auftraege:
                f, werte = self.p.auftraege.popleft()
                f(*werte)
            time.sleep(0.005)

    def test_mehrere_umwandeln(self) -> None:
        pfade, kaputt = self.drei(), self.ordner / "kaputt.mp4"
        kaputt.write_bytes(b"x")
        with mock.patch("clipping.ablauf.HAEPPCHEN", 0.01):  # jede Datei ein eigener Schritt
            self.p.nachricht("umwandeln_mehrere", {"pfade": [str(kaputt), *map(str, pfade), "/etc/hostname"]})
            self.pumpe(self.p.toasts)
        self.assertEqual([d["pfad"] for d in self.p.werkbank._dateien], pfade)
        self.assertEqual(self.p.toasts(), ["„kaputt.mp4“ ist keine lesbare Video- oder Tondatei."])

    def test_neue_dateien_kommen_nach(self) -> None:
        """Zuerst die bekannten Clips, dann die übrigen; ein neuer Clip wartet nicht, bis alle gelesen sind."""
        for name in "bcd":
            shutil.copyfile(self.clip, self.ordner / f"{name}.mp4")
        reihe = []
        lies = self.p.bibliothek.lies
        with mock.patch.object(self.p.bibliothek, "lies", lambda p: (reihe.append(p.stem), lies(p))):
            los = threading.Event()
            self.p.arbeiter.submit(los.wait)
            self.p.lade_clips()
            self.p.arbeiter.submit(lambda: self.p.arbeiter.submit(reihe.append, "neuer Clip"))
            los.set()
            self.pumpe(lambda: any(n.get("clips_offen") == 0 for n in self.p.gesendet) and "neuer Clip" in reihe)
        listen = [(len(n["clips"]), n["clips_offen"]) for n in self.p.gesendet if "clips" in n]
        self.assertEqual((listen[0], listen[-1]), ((1, 3), (4, 0)))
        self.assertLess(reihe.index("neuer Clip"), 3)

    def test_umgewandeltes_erscheint_in_der_liste(self) -> None:
        w, neu = self.p.werkbank, self.ordner / "neu.mp4"
        w.hinzu([(self.clip, {"art": "video", "dauer": 2.0})])
        w.umwandeln("mp4", "mittel", 0, ["d1"])
        shutil.copyfile(self.clip, neu)
        self.p.umgewandelt("fertig", {"id": w._dateien[0]["auftrag"], "pfad": neu})
        self.pumpe(lambda: any(n.get("clips_offen") == 0 for n in self.p.gesendet))
        self.assertEqual({c["name"] for c in self.p.gesendet[-1]["clips"]}, {"alt", "neu"})

    def test_vorschaubilder_auf_wunsch(self) -> None:
        shutil.copyfile(self.clip, self.ordner / "b.mp4")
        self.p.bibliothek.lies(self.ordner / "b.mp4")
        self.p.nachricht("vorschau", {"pfade": [str(self.ordner / "b.mp4"), "/etc/hostname"]})
        self.pumpe(lambda: self.p.gesendet)
        (n,) = self.p.gesendet
        self.assertEqual((n["typ"], n["pfad"]), ("vorschau", str(self.ordner / "b.mp4")))
        self.assertTrue(n["bild"].endswith(".jpg"))

    def test_listen_werden_geprueft(self) -> None:
        for typ in ("loeschen_mehrere", "kopieren_mehrere", "umwandeln_mehrere", "vorschau", "ziehen"):
            self.assertEqual(pruefe_nachricht(json.dumps({"typ": typ, "pfade": ["/a", "/b"]})), (typ, {"pfade": ["/a", "/b"]}))
            self.assertIsNotNone(pruefe_nachricht(json.dumps({"typ": typ, "pfade": ["/a"] * MEISTE})))
            for kaputt in (None, "/a", [], ["/a", 1], [["/a"]], {"0": "/a"}, ["/a"] * (MEISTE + 1)):
                self.assertIsNone(pruefe_nachricht(json.dumps({"typ": typ, "pfade": kaputt})))

    def test_nachrichten(self) -> None:
        self.assertEqual(pruefe_nachricht('{"typ":"loeschen","pfad":"/a"}'), ("loeschen", {"pfad": "/a"}))
        self.assertEqual(pruefe_nachricht('{"typ":"umbenennen","pfad":"/a","name":"b"}'), ("umbenennen", {"pfad": "/a", "name": "b"}))
        self.assertEqual(pruefe_nachricht('{"typ":"stern","pfad":"/a","an":true}'), ("stern", {"pfad": "/a", "an": True}))
        for kaputt in ('{"typ":"stern","pfad":"/a"}', '{"typ":"stern","pfad":"/a","an":1}', '{"typ":"loeschen"}', '{"typ":"loeschen","pfad":["/a"]}', '{"typ":"umbenennen","pfad":"/a"}',
                       '{"typ":"umbenennen","pfad":"/a","name":null}'):
            self.assertIsNone(pruefe_nachricht(kaputt), kaputt)


# Eigener Prozess, weil sich GLib den Heimatordner beim Start merkt
_LINUX = """
import os, sys
from pathlib import Path
from clipping.papierkorb import wirf_weg
from clipping.verwalten import Hindernis
clips = Path(os.environ["HOME"]) / "clips"
clips.mkdir()
for name in ("Clip äöü 🎮.mp4", os.fsdecode(b"kaputt\\xff.mp4")):
    (clips / name).write_bytes(name.encode("utf-8", "surrogateescape"))
    assert wirf_weg(clips / name) is True
    assert not (clips / name).exists()
    assert (Path(os.environ["XDG_DATA_HOME"]) / "Trash" / "files" / name).read_bytes()
try:
    wirf_weg(clips / "fehlt.mp4")
except Hindernis as grund:
    assert "nicht mehr da" in str(grund), grund
else:
    raise AssertionError
lang = clips / ("n" * 240 + ".mp4")  # als Datei erlaubt, im Papierkorb käme noch „.trashinfo“ dazu
lang.write_bytes(b"x")
try:
    wirf_weg(lang)
except Hindernis as grund:
    assert "zu lang für den Papierkorb" in str(grund), grund
    assert lang.read_bytes() == b"x"
else:  # neuere GLib kürzt den Namen selbst
    assert not lang.exists()
    assert [p for p in (Path(os.environ["XDG_DATA_HOME"]) / "Trash" / "files").iterdir() if p.name.startswith("nnn") and p.read_bytes() == b"x"]
fest = Path(os.environ["XDG_DATA_HOME"])
fest.rename(fest.with_name("alt"))
fest.write_text("kein Ordner")  # der Papierkorb lässt sich nicht anlegen
(clips / "bleibt.mp4").write_bytes(b"x")
try:
    wirf_weg(clips / "bleibt.mp4")
except Hindernis as grund:
    print(grund)
else:
    raise AssertionError
assert (clips / "bleibt.mp4").read_bytes() == b"x"
"""


WEG = "Diesen Clip gibt es nicht mehr."
LAUFWERK = "Dein Clip-Ordner ist gerade nicht erreichbar."
MIT_PFAD: dict[str, dict[str, Any]] = {
    "schneiden": {"anfang": 0, "ende": 1, "lautstaerke": 100, "format": "mp4", "ausschnitt": "original", "groesse": 0},
    "standbild": {"zeit": 0, "ausschnitt": "original"}, "kopieren": {}, "klein_kopieren": {}, "umbenennen": {"name": "neu"},
    "zum_umwandeln": {}, "loeschen": {}, "stern": {"an": True}}


class VonAussenGeloescht(unittest.TestCase):
    """Wer eine Datei im Dateimanager löscht, hört bei jedem Klick darauf denselben Satz, und die Liste wird neu gelesen."""

    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name) / "clips"
        self.ordner.mkdir()
        (Path(t.name) / "korb").mkdir()
        self.clip = self.ordner / "alt.mp4"
        mach_video(self.clip)
        self.p = Probe(self.ordner, Path(t.name) / "korb")
        self.addCleanup(self.p.arbeiter.shutdown)
        self.addCleanup(self.p.bildner.shutdown)
        self.p.bibliothek.eintrag(self.clip)

    def pumpe(self) -> None:
        """Bis Arbeiter, Papierkorb und Hauptthread nichts mehr zu tun haben."""
        ruhig = 0
        ende = time.monotonic() + 20
        while ruhig < 3 and time.monotonic() < ende:
            self.p.arbeiter.submit(lambda: None).result(20)
            for thread in threading.enumerate():
                if thread.name == "papierkorb":
                    thread.join(20)
            ruhig = 0 if self.p.auftraege else ruhig + 1
            while self.p.auftraege:
                f, werte = self.p.auftraege.popleft()
                f(*werte)

    def pruefe(self, satz: str = WEG) -> None:
        self.pumpe()
        self.assertEqual(self.p.toasts(), [satz])
        listen = [n["clips"] for n in self.p.gesendet if "clips" in n]
        self.assertTrue(listen, "die Liste wurde nicht neu gelesen")
        self.assertEqual(listen[-1], [])

    def schicke(self, typ: str) -> None:
        self.p.gesendet.clear()
        self.p.nachricht(typ, {"pfad": str(self.clip), **MIT_PFAD[typ]})

    def test_jede_nachricht_mit_pfad(self) -> None:
        self.clip.unlink()
        for typ in MIT_PFAD:
            with self.subTest(typ):
                self.schicke(typ)
                self.pruefe()
                if typ == "umbenennen":  # darauf wartet die Seite
                    self.assertIn({"typ": "umbenannt", "pfad": str(self.clip), "clip": None}, self.p.gesendet)
        self.p.ablage.lege.assert_not_called()
        self.p.werkbank._arbeiter.starte.assert_not_called()

    def test_aus_dem_kleinen_fenster(self) -> None:
        """Es zeigt einen neuen Clip noch, wenn der längst gelöscht ist. Der Editor bliebe bei „Clip wird geladen …“ stehen."""
        for aktion, typ in (("ansehen", "oeffne"), ("bearbeiten", "bearbeite")):
            self.p.gesendet.clear()
            self.p.clip_aktion(aktion, {"pfad": str(self.clip)})
            self.assertEqual(self.p.gesendet, [{"typ": typ, "pfad": str(self.clip)}])
        self.clip.unlink()
        for aktion in ("ansehen", "bearbeiten"):
            self.p.gesendet.clear()
            self.p.clip_aktion(aktion, {"pfad": str(self.clip)})
            self.pruefe()
            self.assertFalse([n for n in self.p.gesendet if n["typ"] in ("oeffne", "bearbeite")])

    def test_nur_das_laufwerk_fehlt(self) -> None:
        self.clip.unlink()
        with mock.patch.object(speicherplatz, "fehlt", return_value=True):
            for typ in MIT_PFAD:
                with self.subTest(typ):
                    self.schicke(typ)
                    self.pumpe()
                    self.assertEqual(self.p.toasts(), [LAUFWERK])
                    self.assertEqual([n for n in self.p.gesendet if "clips" in n], [])  # eine leere Liste nähme der Seite jeden Schnitt
                    # die Seite zeigt den Stern schon
                    self.assertEqual([n for n in self.p.gesendet if n["typ"] == "stern"],
                                     [{"typ": "stern", "pfad": str(self.clip), "an": False}] if typ == "stern" else [])
            self.p.gesendet.clear()
            self.p.nachricht("loeschen_mehrere", {"pfade": [str(self.clip), str(self.ordner / "b.mp4")]})
            self.pumpe()
            self.assertIn(LAUFWERK, self.p.toasts()[0])
            self.assertEqual([n for n in self.p.gesendet if "clips" in n], [])

    def verschwindet_vorher(self, objekt: Any, name: str) -> Any:
        """Die Datei ist beim Klick noch da und erst weg, wenn `objekt.name` drankommt."""
        echt = getattr(objekt, name)

        def erst_weg(*werte: Any, **mehr: Any) -> Any:
            self.clip.unlink(missing_ok=True)
            return echt(*werte, **mehr)

        return mock.patch.object(objekt, name, erst_weg)

    def test_erst_nach_dem_klick_weg(self) -> None:
        for typ, objekt, name in (("umbenennen", self.p, "hindernis"), ("umbenennen", verwalten, "benenne_um"), ("loeschen", self.p, "hindernis"),
                                  ("loeschen", self.p, "wirf_weg"), ("klein_kopieren", self.p.klein, "kopiere"),
                                  ("klein_kopieren", self.p, "kopiere_klein"), ("zum_umwandeln", ablauf, "lies_alle"),
                                  ("stern", self.p.bibliothek, "setze_stern"), ("kopieren", self.p, "kopiere")):
            with self.subTest(f"{typ}, {name}"):
                mach_video(self.clip)
                if typ == "kopieren":
                    self.p.ablage.lege.return_value = False
                with self.verschwindet_vorher(objekt, name):
                    self.schicke(typ)
                    self.pruefe()

    def test_waehrend_der_umwandler_arbeitet(self) -> None:
        """Schneiden, Standbild, Umwandeln und „Klein kopieren“ enden dann mit diesem Satz statt mit dem von FFmpeg."""
        self.p.werkbank.schneide({"pfad": str(self.clip), **MIT_PFAD["schneiden"]})
        auftrag = self.p.werkbank._arbeiter.starte.call_args.args[0]
        self.clip.unlink()
        self.p.gesendet.clear()
        self.p.klein.ereignis = mock.Mock()
        self.p.umgewandelt("gescheitert", {"id": auftrag.id, "text": "irgendetwas", "quellen": (auftrag.quelle,)})
        self.pruefe()
        self.assertEqual(self.p.klein.ereignis.call_args.args[1]["text"], WEG)

    def test_beim_zeigen_des_fensters(self) -> None:
        self.clip.unlink()
        self.p.gesendet.clear()
        self.p.nachricht("gezeigt", {})
        self.pumpe()
        self.assertEqual([n["clips"] for n in self.p.gesendet if "clips" in n], [[]])
        self.assertEqual(self.p.toasts(), [])
        self.p.gesendet.clear()
        with mock.patch.object(speicherplatz, "fehlt", return_value=True):  # sonst wäre die Übersicht leer und jeder Schnitt vergessen
            self.p.nachricht("gezeigt", {})
            self.pumpe()
        self.assertEqual(self.p.gesendet, [])
        self.assertIsNone(pruefe_nachricht('{"typ": "gezeigt"}'))  # das sagt nur das Fenster, nie die Seite


@unittest.skipIf(WINDOWS, "siehe test_windows_papierkorb")
class PapierkorbLinux(unittest.TestCase):
    def test_papierkorb(self) -> None:
        try:
            import gi  # noqa: F401
        except ImportError:
            self.skipTest("ohne PyGObject")
        with tempfile.TemporaryDirectory() as t:
            lauf = subprocess.run([sys.executable, "-c", _LINUX], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
                                  env={**os.environ, "HOME": t, "XDG_DATA_HOME": f"{t}/daten", "PYTHONUTF8": "1"}, timeout=60)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertIn("bleibt", lauf.stdout)


if __name__ == "__main__":
    unittest.main()
