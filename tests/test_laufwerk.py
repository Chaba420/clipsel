"""Fehlende und hängende Laufwerke, dazu der Puffer über einen Neustart von FFmpeg hinweg."""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import ablauf, prozess, speicherplatz, sprache
from clipping import motor as motormodul
from clipping.einstellungen import VORGABEN, Einstellungen
from clipping.flaeche import Flaeche
from tests.test_aufnahme import mache_stuecke
from tests.test_motor import BILD, Basis, Probe

GROSS = ["-re", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30"]


class LaufwerkFehlt(Basis):
    """Der Clip-Ordner liegt auf `stick`. Abgezogen ist er eine Datei: Darin lässt sich kein Ordner anlegen."""

    def setUp(self) -> None:
        super().setUp()
        self.stick = self.t / "stick"
        self.assertTrue(self.m._e.setze("ordner", str(self.stick / "Clips")))
        p = mock.patch.object(motormodul, "NACHHOLEN", 0.3)
        p.start()
        self.addCleanup(p.stop)

    def stecke(self, an: bool) -> None:
        if an:
            self.stick.unlink()
            self.stick.mkdir()
        else:
            self.stick.write_bytes(b"")

    def clips(self) -> list[Path]:
        return sorted((self.stick / "Clips").glob("*"))

    def zweiter(self) -> tuple[Probe, list[tuple[str, dict]]]:
        """Das Programm, noch einmal gestartet."""
        neu: list[tuple[str, dict]] = []
        m = Probe(self.m._e, lambda n, d: neu.append((n, d)), self.t / "puffer", BILD)
        m._strom.nvenc = False
        m.ohne_quelle = True
        self.addCleanup(m.beende)
        m.starte()
        return m, neu

    def test_wird_von_selbst_nachgeholt(self) -> None:
        self.stecke(False)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.clip(1.0)
        self.warte(lambda: self.von("gescheitert"))
        self.m.aufnahme_umschalten()
        self.warte(lambda: self.zustand()["aufnahme_seit"])
        time.sleep(1.0)
        self.m.aufnahme_umschalten()
        clip, aufnahme = self.warte(lambda: self.von("gescheitert")[1:] and self.von("gescheitert"))
        for d in (clip, aufnahme):
            self.assertRegex(d["text"], r"nicht erreichbar.* wartet sicher im Puffer auf diesem Computer.* von selbst")
        time.sleep(1.5)
        self.assertEqual(len(self.von("gescheitert")), 2)  # nicht bei jedem Versuch wieder
        self.stecke(True)
        self.warte(lambda: len(self.von("gespeichert")) == 2)
        self.assertEqual(sorted(d["art"] for d in self.von("gespeichert")), ["aufnahme", "clip"])
        self.assertEqual(sorted(Path(d["pfad"]) for d in self.von("gespeichert")), self.clips())
        for d in self.von("gespeichert"):
            self.assertGreater(self.dauer(d["pfad"]), 0.8)
            self.assertTrue(d["nachgeholt"])
        self.warte(lambda: len(list((self.t / "puffer").iterdir())) == 1)
        self.assertEqual(self.warte(lambda: self.von("nachgeholt")), [{"anzahl": 2}])
        self.m.clip()
        self.assertFalse(self.warte(lambda: self.von("gespeichert")[2:])[0]["nachgeholt"])
        time.sleep(1.5)
        self.assertEqual(len(self.von("nachgeholt")), 1)

    def test_neustart_dazwischen(self) -> None:
        """Ein Hinweis für alles, und jeder Clip behält Namen und Zeit."""
        self.stecke(False)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.clip(None, lambda: "Mein Spiel")
        self.m.clip()
        self.warte(lambda: len(self.von("gescheitert")) == 2)
        self.m.beende()
        self.assertEqual(self.von("gespeichert"), [])
        _, neu = self.zweiter()
        self.assertIn("wartet sicher im Puffer", self.warte(lambda: [d for n, d in neu if n == "hinweis"])[0]["text"])
        time.sleep(1.5)
        self.stecke(True)
        self.warte(lambda: len([1 for n, _ in neu if n == "gespeichert"]) == 2)
        self.assertEqual([d["art"] for n, d in neu if n == "gespeichert"], ["clip", "clip"])
        self.assertEqual([n for n, _ in neu if n in ("hinweis", "gescheitert")], ["hinweis"])
        namen = [p.name for p in self.clips()]
        self.assertRegex(namen[0], r"^Clip [\d -]+\.mp4$")
        self.assertRegex(namen[1], r"^Mein Spiel [\d -]+\.mp4$")
        self.warte(lambda: not list((self.t / "puffer").iterdir()))

    def test_nie_still_auf_einem_anderen_laufwerk(self) -> None:
        """Der Ordner ließe sich anlegen, läge aber nicht dort, wo die Clips bisher waren."""
        ordner = self.m._e.ordner()
        self.assertTrue(self.m._e.setze("ordner_gesehen", [str(ordner), "das andere"]))
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.clip()
        self.m.foto()
        self.warte(lambda: len(self.von("gescheitert")) == 2)
        time.sleep(1.0)
        self.assertFalse(self.stick.exists())
        with mock.patch.object(speicherplatz, "kennung", return_value="das andere"):
            self.warte(lambda: self.von("gespeichert"))
        self.assertEqual(len(self.clips()), 1)

    def test_nicht_doppelt(self) -> None:
        """Die Verbindung riss, als der Clip schon seinen Namen hatte, die Antwort kam aber nicht mehr an."""
        echt = motormodul.aufnahme.zusammenfuegen

        def reisst(*werte: Any) -> Path:
            echt(*werte)
            raise OSError("Netzwerkname nicht mehr da")
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen") as fuege, self.assertLogs(motormodul._log, "WARNING"):
            fuege.side_effect = lambda *w: reisst(*w) if fuege.call_count == 1 else echt(*w)
            self.m.clip(None, lambda: "Mein Spiel")  # beim ersten Anlauf reißt sie, beim zweiten ohne Programmname nicht mehr
            self.warte(lambda: self.von("gespeichert"))
        self.assertEqual([p.name.split()[0] for p in self.clips()], ["Mein"])
        self.clips()[0].unlink()
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=reisst), \
                mock.patch.object(speicherplatz, "beschreibbar", return_value=False), mock.patch.object(motormodul, "NACHHOLEN", 60):
            self.m.clip()
            self.warte(lambda: self.von("gescheitert"))
            self.m.beende()
        _, neu = self.zweiter()
        gespeichert = self.warte(lambda: [d for n, d in neu if n == "gespeichert"])
        self.assertEqual([str(p) for p in self.clips()], [gespeichert[0]["pfad"]])

    def test_gleicher_teil_zweier_clips(self) -> None:
        """Kurz nach einem Wechsel der Auflösung haben beide denselben „Teil 1“. Nach einem Neustart gilt der zweite nicht als doppelt."""
        self.wartende(1)
        self.m.ohne_quelle = True
        self.m.starte()
        self.warte(lambda: self.von("gespeichert"))
        self.m.beende()
        self.wartende(1, ab=5)
        _, neu = self.zweiter()
        self.warte(lambda: [d for n, d in neu if n == "gespeichert"])
        self.assertEqual(len(self.clips()), 2)

    def test_absturz_beim_loeschen(self) -> None:
        """Der Clip aus zwei Abschnitten ist gespeichert, aber erst einer der beiden Ordner weg: Der andere ist kein neuer Clip."""
        self.wartende(2)
        ordner = [self.t / "puffer" / f"sichern-{n}" for n in range(2)]
        for n, o in enumerate(ordner):
            self.m._schreibe_marke(o, 0, 1e9, n, "x", art="clip", programm="")
        with mock.patch.object(motormodul, "_loesche"), mock.patch.object(Path, "unlink"):  # hier stirbt das Programm
            self.m._beginne()
            self.m._hole_nach(1e9)
            self.warte(lambda: self.von("gespeichert"))
            for thread in list(self.m._speicher):
                thread.join()
        shutil.rmtree(ordner[0])
        _, neu = self.zweiter()
        self.warte(lambda: not list((self.t / "puffer").iterdir()))
        self.assertEqual([d for n, d in neu if n == "gespeichert"], [])
        self.assertEqual(len(list((self.stick / "Clips").glob("*.mp4"))), 1)

    def test_kaputter_zettel(self) -> None:
        self.wartende(1)
        for n, text in enumerate(('["sichern-0"', '{"sichern-0": 1}', '["../clips", 3, "fremd"]')):
            (self.t / "puffer" / f"{motormodul.ZETTEL}{n}.json").write_text(text, "utf-8")
        (self.t / "clips").mkdir()
        self.m.ohne_quelle = True
        self.m.starte()
        self.warte(lambda: self.von("gespeichert"))
        self.assertTrue((self.t / "clips").is_dir())
        self.warte(lambda: not list((self.t / "puffer").iterdir()))

    def test_teile_zaehlen_nach_einem_neustart_weiter(self) -> None:
        """Teil 2 von 3 ist schon gespeichert, die anderen kommen erst mit dem nächsten Start und passten sogar zusammen."""
        self.wartende(2)
        for n in range(2):
            self.m._schreibe_marke(self.t / "puffer" / f"sichern-{n}", 0, 1e9, 2 * n, "x", art="clip", programm="", teil=2 * n + 1, teile=3)
        self.m.ohne_quelle = True
        self.m.starte()
        self.warte(lambda: len(self.von("gespeichert")) == 2)
        self.assertEqual([p.stem[-6:] for p in self.clips()], ["Teil 1", "Teil 3"])
        self.assertIn("Teil 1 von 3", self.von("gespeichert")[0]["text"])

    def test_es_warten_nicht_beliebig_viele(self) -> None:
        self.stecke(False)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        self.m.clip()
        self.warte(lambda: self.von("gescheitert"))
        with mock.patch.object(motormodul, "WARTEN_HOECHSTENS", 1), mock.patch.object(motormodul, "NACHHOLEN", 60):
            self.warte(lambda: self.m._offen)
            self.m.clip()
            self.assertIn("warten schon zu viele", self.warte(lambda: self.von("gescheitert")[1:])[0]["text"])
        self.assertEqual(len(list((self.t / "puffer").glob("sichern-*"))), 1)


    def test_auch_gescheiterte_und_haengende_zaehlen(self) -> None:
        """Sie liegen genauso im Puffer, auch wenn sie gerade nicht auf den Ordner warten."""
        ordner = self.t / "puffer" / "sichern-1"
        ordner.mkdir(parents=True)
        (ordner / "00000000.ts").write_bytes(b"x" * 100)
        self.assertFalse(self.m._zu_viel_wartet())
        with mock.patch.object(motormodul, "WARTEN_HOECHSTENS", 100):
            self.assertTrue(self.m._zu_viel_wartet())

    def test_verschwindet_mitten_im_schreiben(self) -> None:
        """Der zweite Anlauf ohne Programmname darf den Ordner nicht dort neu anlegen, wo sonst das Laufwerk läge."""
        self.verschwindet(anderer=False)

    def test_verschwindet_waehrend_ein_anderer_ordner_gewaehlt_wird(self) -> None:
        self.verschwindet(anderer=True)
        self.warte(lambda: self.von("gespeichert"))
        self.assertEqual(len(list((self.t / "neu").glob("Mein Spiel *.mp4"))), 1)

    def verschwindet(self, anderer: bool) -> None:
        ordner, weg = self.m._e.ordner(), []
        self.assertTrue(self.m._e.setze("ordner_gesehen", [str(ordner), "das andere"]))
        echt = motormodul.aufnahme.zusammenfuegen

        def reisst(*werte: Any) -> Path:
            if not weg:
                weg.append(True)
                if anderer:  # genau jetzt gewählt: Vom alten wissen die Einstellungen danach nichts mehr
                    self.m._e.setze("ordner", str(self.t / "neu"))
                raise RuntimeError("Input/output error")
            return echt(*werte)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=reisst), \
                mock.patch.object(speicherplatz, "kennung", side_effect=lambda _: "hier" if weg else "das andere"):
            self.m.clip(None, lambda: "Mein Spiel")
            self.assertIn("wartet sicher", self.warte(lambda: self.von("gescheitert"))[0]["text"])
        self.assertFalse(self.stick.exists())

    def test_nur_kurz_weg(self) -> None:
        """Der Fehler kam an, da war das Laufwerk schon wieder da: noch ein Versuch, ehe jemand etwas von einem Neustart liest."""
        echt = motormodul.aufnahme.zusammenfuegen
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen") as fuege:
            fuege.side_effect = lambda *w: echt(*w) if fuege.call_count > 1 else (_ for _ in ()).throw(RuntimeError("Input/output error"))
            self.m.clip()
            self.warte(lambda: self.von("gespeichert"))
        self.assertEqual(self.von("gescheitert"), [])
        self.assertEqual(len(self.clips()), 1)
        self.assertFalse(self.von("gespeichert")[0]["nachgeholt"])  # der Nutzer weiß von keinem Warten und will ihn jetzt einfügen

    def wartende(self, anzahl: int, ab: int = 0) -> None:
        for n in range(ab, ab + anzahl):
            ordner = self.t / "puffer" / f"sichern-{n}"
            mache_stuecke(ordner)
            self.m._schreibe_marke(ordner, 0, 1e9 + n, 0, "x", art="clip", programm="")

    def test_anderer_ordner_vor_dem_ersten_nachholen(self) -> None:
        """Was ein früherer Lauf nicht speichern konnte, folgt der neuen Wahl, auch wenn es noch gar nicht dran war."""
        self.wartende(2)
        self.m._beginne()
        neu = self.t / "neu"
        self.assertTrue(self.m._e.setze("ordner", str(neu)))
        self.warte(lambda: self.m._hole_nach(time.monotonic()) or len(self.von("gespeichert")) == 2)
        self.assertEqual(len(list(neu.glob("*.mp4"))), 2)
        self.assertFalse(self.stick.exists())

    def test_voll_beim_start_nur_ein_hinweis(self) -> None:
        self.wartende(3)
        self.m.ohne_quelle = True
        frei = [0]
        with mock.patch.object(speicherplatz, "lies", side_effect=lambda _: speicherplatz.Platz(1, frei[0])):
            self.m.starte()
            self.assertIn("zu wenig Platz", self.warte(lambda: self.von("hinweis"))[0]["text"])
            time.sleep(4.0)
            self.assertEqual(len(self.von("hinweis")), 1)
            self.assertEqual(self.von("gescheitert"), [])
            frei[0] = 10 ** 12
            self.warte(lambda: len(self.von("gespeichert")) == 3)
        self.assertEqual(self.warte(lambda: self.von("nachgeholt")), [{"anzahl": 3}])

    def test_laufwerk_beim_nachholen_wieder_weg(self) -> None:
        """Was bis dahin gespeichert ist, wird gemeldet, der Rest für sich, sobald er dran war."""
        self.wartende(3)
        self.m.ohne_quelle = True
        echt = motormodul.aufnahme.zusammenfuegen

        def fuege(*werte: Any) -> Path:
            pfad = echt(*werte)
            da[0] = len(self.clips()) < 2
            return pfad

        def verlange(*_: Any) -> None:
            if not da[0]:
                raise OSError("weg")
        da = [True]
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=fuege), mock.patch.object(motormodul, "NACHHOLEN", 2.5), \
                mock.patch.object(speicherplatz, "verlange", side_effect=verlange), mock.patch.object(speicherplatz, "beschreibbar", side_effect=lambda _: da[0]):
            self.m.starte()
            self.assertEqual(self.warte(lambda: self.von("nachgeholt")), [{"anzahl": 2}])
            self.assertIn("nicht erreichbar", self.warte(lambda: self.von("hinweis"))[0]["text"])
            da[0] = True
            self.assertEqual(self.warte(lambda: self.von("nachgeholt")[1:]), [{"anzahl": 1}])


def darf_schreiben(ordner: Path, an: bool) -> None:
    if sys.platform == "win32":  # `chmod` ändert dort nichts; S-1-1-0 ist „Jeder“ in jeder Sprache
        subprocess.run(["icacls", str(ordner), *(["/remove:d", "*S-1-1-0"] if an else ["/deny", "*S-1-1-0:(WD,AD)"])], check=True, capture_output=True)
    else:
        ordner.chmod(0o755 if an else 0o555)


@unittest.skipIf(sys.platform != "win32" and os.geteuid() == 0, "braucht Rechte, die das Schreiben verbieten")
class NurLesbarerClipOrdner(Basis):
    def test_sagt_dass_das_schreiben_verboten_ist(self) -> None:
        self.pruefe(self.t / "clips")

    def test_auch_wenn_es_ihn_noch_nicht_gibt(self) -> None:
        """Der erste Clip auf einem Computer, auf dem etwas den Ordner „Videos“ schützt."""
        self.assertTrue(self.m._e.setze("ordner", str(self.t / "Videos" / "clips")))
        self.pruefe(self.t / "Videos")

    def pruefe(self, gesperrt: Path) -> None:
        clips = self.m._e.ordner()
        gesperrt.mkdir()
        darf_schreiben(gesperrt, False)
        try:
            if gesperrt != clips:
                try:  # Windows übergeht das Verbot beim Anlegen von Ordnern, wenn das Konto Sicherungen zurückspielen darf, so auf GitHub
                    (gesperrt / "probe").mkdir()
                except PermissionError:
                    pass
                else:
                    (gesperrt / "probe").rmdir()
                    self.skipTest("dieses Konto darf trotz Verbot Ordner anlegen")
            with mock.patch.object(motormodul, "NACHHOLEN", 0.3):
                self.m.starte()
                self.warte(lambda: self.zustand()["gefuellt"] >= 1)
                self.m.clip(1.0)
                text = self.warte(lambda: self.von("gescheitert"))[0]["text"]
                self.assertIn("darf Clipsel nicht schreiben", text)
                self.assertNotIn("wieder da", text)  # der Ordner ist ja da
                darf_schreiben(gesperrt, True)
                self.warte(lambda: self.von("gespeichert"))  # wie versprochen von selbst
        finally:
            darf_schreiben(gesperrt, True)
        self.assertEqual(len(list(clips.glob("*.mp4"))), 1)


class Nachgeholt(unittest.TestCase):
    """Was der Nutzer sieht und hört, wenn Clips erst viel später gespeichert werden."""

    def setUp(self) -> None:
        a = self.a = ablauf.Ablauf.__new__(ablauf.Ablauf)
        a.endet, a.messung, a.einstellungen = False, None, {**VORGABEN, "signalton": True, "kopieren": True}
        a.motor, a.ablage, a.fenster, a.clipfenster, a.signalton, a.platz, a.arbeiter, a.bibliothek, a.lade_clips = (mock.Mock() for _ in range(9))
        a.arbeiter.submit = a.im_hauptthread = lambda f, *werte: f(*werte)
        a.bibliothek.eintrag = lambda pfad: {"pfad": str(pfad), "name": pfad.stem, "bytes": 1}
        a.ablage.lege.return_value = True

    def hole_nach(self, anzahl: int) -> list[str]:
        self.a.fenster.sende.reset_mock()
        for n in range(anzahl):
            self.a.ereignis("gespeichert", {"art": "clip", "pfad": f"/x/{n}.mp4", "gedrueckt": 1.0, "text": "", "nachgeholt": True})
        self.a.ereignis("nachgeholt", {"anzahl": anzahl})
        return [ruf.args[0]["text"] for ruf in self.a.fenster.sende.call_args_list]

    def test_eine_meldung_fuer_alle(self) -> None:
        a = self.a
        self.assertEqual(self.hole_nach(3), ["3 Clips nachträglich gespeichert"])
        a.clipfenster.hinweis.assert_called_once_with("3 Clips nachträglich gespeichert")
        a.clipfenster.zeige.assert_not_called()
        a.ablage.lege.assert_not_called()  # der Nutzer kann inzwischen etwas anderes kopiert haben
        a.signalton.spiele.assert_called_once_with("gespeichert")
        self.assertEqual(a.lade_clips.call_count, 3)
        self.assertEqual(self.hole_nach(1), ["1 Clip nachträglich gespeichert"])

    def test_ohne_kleines_fenster(self) -> None:
        self.a.einstellungen["fenster_zeigen"] = False
        self.assertEqual(self.hole_nach(2), ["2 Clips nachträglich gespeichert"])
        self.a.clipfenster.hinweis.assert_not_called()

    def test_ein_neuer_clip_wie_immer(self) -> None:
        self.a.ereignis("gespeichert", {"art": "clip", "pfad": "/x/neu.mp4", "gedrueckt": 1.0, "text": "", "nachgeholt": False})
        self.a.ablage.lege.assert_called_once()
        self.a.clipfenster.zeige.assert_called_once()

    def test_englisch(self) -> None:
        self.addCleanup(sprache.stelle, "de")
        sprache.stelle("en")
        self.assertEqual(self.hole_nach(3) + self.hole_nach(1), ["3 waiting clips saved", "1 waiting clip saved"])


class HaengendesLaufwerk(Basis):
    def test_nur_das_schreiben_haengt(self) -> None:
        """Eine sterbende Platte nennt ihren freien Platz noch, aber keine Datei wird mehr fertig."""
        weiter = threading.Event()
        self.addCleanup(weiter.set)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=lambda *_: weiter.wait(60) and None) as fuege, \
                mock.patch.object(speicherplatz, "_probiere", side_effect=lambda _: weiter.wait(60)), \
                mock.patch.object(motormodul, "SCHREIBT_NICHT", 1.0):
            self.m.clip()
            self.warte(lambda: fuege.called)
            ende = threading.Thread(target=self.m.beende, daemon=True)
            ende.start()
            ende.join(15)
            self.assertFalse(ende.is_alive())
        self.assertEqual(len(list((self.t / "puffer").glob("sichern-*/" + motormodul.MARKE))), 1)

    def test_beenden_wartet_nicht(self) -> None:
        """Der halbfertige Clip kommt mit dem nächsten Start."""
        weiter = threading.Event()
        self.addCleanup(weiter.set)

        def haengt(*_: Any) -> Path:
            weiter.wait(60)
            raise OSError("Netzwerkname nicht mehr da")

        def platz(_: Path) -> Any:
            if fuege.called:
                weiter.wait(60)
            return mock.Mock(free=10 ** 12)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul.aufnahme, "zusammenfuegen", side_effect=haengt) as fuege, \
                mock.patch.object(motormodul.speicherplatz.shutil, "disk_usage", side_effect=platz):
            self.m.clip()
            self.warte(lambda: fuege.called)
            beginn = time.monotonic()
            self.m.beende()
            self.assertLess(time.monotonic() - beginn, 12)
        self.assertEqual(len(list((self.t / "puffer").glob("sichern-*/" + motormodul.MARKE))), 1)
        neu: list[tuple[str, dict]] = []
        zweiter = Probe(self.m._e, lambda n, d: neu.append((n, d)), self.t / "puffer", BILD)
        zweiter.ohne_quelle = True
        with mock.patch.object(speicherplatz, "_fragen", {}):  # in einem neuen Prozess hängt noch keine
            zweiter.starte()
            try:
                gespeichert = self.warte(lambda: [d for n, d in neu if n == "gespeichert"])
            finally:
                zweiter.beende()
        self.assertGreater(self.dauer(gespeichert[0]["pfad"]), 0.8)
        self.assertEqual(len(list((self.t / "clips").iterdir())), 1)

    def test_schon_vor_dem_schreiben(self) -> None:
        """Der Clip wartet dann wie bei einem fehlenden Laufwerk, und es bleibt kein FFmpeg hängen."""
        weiter = threading.Event()
        self.addCleanup(weiter.set)
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul, "SCHWEIGT", 0.3), mock.patch.object(motormodul, "NACHHOLEN", 0.3), \
                mock.patch.object(speicherplatz, "lies", side_effect=lambda _: weiter.wait(60) and None):
            self.m.clip()
            self.assertIn("wartet sicher", self.warte(lambda: self.von("gescheitert"))[0]["text"])
            weiter.set()
            self.warte(lambda: self.von("gespeichert"))
        self.assertEqual(len(self.von("gescheitert")), 1)


class NeustartVonFfmpeg(Basis):
    def test_clip_kurz_nach_einem_neustart(self) -> None:
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 3)
        erster = self.m._prozess
        erster.kill()
        self.warte(lambda: self.m._prozess not in (None, erster) and self.zustand()["gefuellt"] >= 1)
        with mock.patch.object(motormodul, "CLIP_WARTEN", 1.0):
            self.m.clip()
            self.warte(lambda: len(list((self.t / "puffer").glob(f"lauf-*/{motormodul.VORMERK}*.json"))) == 2)
            shutil.copytree(self.t / "puffer", self.t / "stand", copy_function=shutil.copyfile)  # so, als stürzte das Programm jetzt ab
            clip = self.warte(lambda: self.von("gespeichert"))[0]
        self.assertGreater(self.dauer(clip["pfad"]), 3.5)
        self.assertEqual(list((self.t / "puffer").glob("lauf-*/*.json")), [])
        neu: list[tuple[str, dict]] = []
        zweiter = Probe(self.m._e, lambda n, d: neu.append((n, d)), self.t / "stand", BILD)
        zweiter.ohne_quelle = True
        zweiter.starte()
        self.addCleanup(zweiter.beende)
        self.assertGreater(self.dauer(self.warte(lambda: [d for n, d in neu if n == "gespeichert"])[0]["pfad"]), 2.5)
        self.warte(lambda: not list((self.t / "stand").iterdir()))
        self.assertEqual(len([d for n, d in neu if n == "gespeichert"]), 1)

    def test_andere_aufloesung(self) -> None:
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 3)
        self.m._strom._bild, self.m.flaeche = GROSS, Flaeche(0, 0, 640, 360)
        self.warte(lambda: self.zustand()["flaeche"] == [0, 0, 640, 360] and self.zustand()["gefuellt"] >= 2)
        self.m.clip()
        self.warte(lambda: len(self.von("gespeichert")) == 2)
        clips = sorted(self.von("gespeichert"), key=lambda d: d["pfad"])
        self.assertGreater(self.dauer(clips[0]["pfad"]), 2.5)
        self.assertGreater(self.dauer(clips[1]["pfad"]), 1.5)
        for nummer, d in enumerate(clips, 1):
            self.assertRegex(Path(d["pfad"]).name, rf"^Clip [\d -]+ Teil {nummer}\.mp4$")
            self.assertIn(f"Teil {nummer} von 2, weil", d["text"])

    def test_clip_solange_nichts_laeuft(self) -> None:
        """Zwischen dem Ende von FFmpeg und dem nächsten Bild: gerade dann drückt man oft."""
        self.m.starte()
        self.warte(lambda: self.zustand()["gefuellt"] >= 2)
        self.m.ohne_quelle = True
        self.m._prozess.kill()
        self.warte(lambda: self.zustand()["puffer"] == "wartet" or self.m._prozess is None)
        self.m.clip()
        self.assertGreater(self.dauer(self.warte(lambda: self.von("gespeichert"))[0]["pfad"]), 1.5)
        self.assertEqual(self.von("gescheitert"), [])


class Protokoll(Basis):
    def test_ffmpeg_log_bleibt_klein(self) -> None:
        """Ohne Loch am Anfang, und das Neueste steht noch da."""
        self.m._strom._bild = ["-loglevel", "debug", *BILD]
        with mock.patch.multiple(prozess, MELDUNGEN_BIS=20_000, MELDUNGEN_BLEIBEN=2_000):
            self.m.starte()
            self.warte(lambda: self.zustand()["gefuellt"] >= 5)
            log = self.m._ordner / "ffmpeg.log"
            self.assertLess(log.stat().st_size, 60_000)
            inhalt = log.read_bytes()
        self.assertGreater(len(inhalt), 1_000)
        self.assertNotIn(b"\0", inhalt)
        self.assertNotIn(b"ffmpeg version", inhalt)

    def test_kuerzen(self) -> None:
        """Der andere Prozess schreibt nach dem Kürzen lückenlos weiter."""
        log = self.t / "x.log"
        m = prozess.Meldungen(log)
        satz = "import sys\nfor z in sys.stdin:\n sys.stderr.write(z.strip() * 1000 + '\\n'); sys.stderr.flush(); print('ok', flush=True)"
        with subprocess.Popen([sys.executable, "-c", satz], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=m.strom, text=True) as p, \
                mock.patch.multiple(prozess, MELDUNGEN_BIS=5_000, MELDUNGEN_BLEIBEN=2_500):
            assert p.stdin and p.stdout
            for z in "abcdefg":
                p.stdin.write(z + "\n")
                p.stdin.flush()
                self.assertEqual(p.stdout.readline().strip(), "ok")
                m.kuerze()
            p.stdin.close()
        m.schliesse()
        self.assertEqual([z[0] for z in log.read_text().split()], ["d", "e", "f", "g"])
        self.assertEqual({len(z) for z in log.read_text().split()}, {1000})


class Laufwerk(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)

    def test_fehlt(self) -> None:
        ordner, hier = self.t / "Clips", speicherplatz.kennung(self.t)
        self.assertTrue(hier)
        self.assertFalse(speicherplatz.fehlt(ordner, ""))  # noch nie gesehen
        self.assertFalse(speicherplatz.fehlt(ordner, hier))  # nur gelöscht: darf wieder entstehen
        self.assertTrue(speicherplatz.fehlt(ordner, "anderes"))
        ordner.mkdir()
        self.assertTrue(speicherplatz.fehlt(ordner, "anderes"))  # leer: der Einhängepunkt
        (ordner / "Clip.mp4").touch()
        self.assertFalse(speicherplatz.fehlt(ordner, "anderes"))  # umgezogen

    @unittest.skipIf(sys.platform == "win32", "dort zählt die Seriennummer")
    def test_ein_laufwerk_kam_dazu(self) -> None:
        """Eben noch auf der Systemplatte, jetzt auf einem eigenen, leeren Laufwerk: Da fehlt nichts."""
        with mock.patch.object(speicherplatz, "kennung", return_value="/mnt/clips"):
            self.assertFalse(speicherplatz.fehlt(self.t, "/"))
            self.assertFalse(speicherplatz.fehlt(self.t, "/mnt"))
            self.assertTrue(speicherplatz.fehlt(self.t, "/mnt/clips/a"))
            self.assertTrue(speicherplatz.fehlt(self.t, "/mnt/clip"))

    def test_merkt_sich_das_laufwerk(self) -> None:
        e, ordner = Einstellungen(self.t / "e.json"), self.t / "Clips"
        self.assertTrue(e.setze("ordner", str(ordner)))
        a = ablauf.Ablauf.__new__(ablauf.Ablauf)
        a.einstellungen, a.fenster, a.clipfenster = e, mock.Mock(), mock.Mock()
        wache = speicherplatz.Platzwache(e.ordner, self.t, mock.Mock())
        ordner.mkdir()
        a.zeige_platz(*wache.pruefe())
        self.assertEqual(e.laufwerk(ordner), "")  # leer: könnte ein Einhängepunkt sein
        (ordner / "Clip.mp4").touch()
        a.zeige_platz(*wache.pruefe())
        self.assertEqual(Einstellungen(e.datei).laufwerk(ordner), speicherplatz.kennung(ordner))
        self.assertNotIn("gesehen", a.fenster.sende.call_args.args[0]["platz"])
        self.assertEqual(e.laufwerk(self.t), "")
        self.assertTrue(e.setze("ordner", str(ordner)))  # noch einmal gewählt: gilt so, wie er jetzt ist
        self.assertEqual(e.laufwerk(ordner), "")
        for falsch in ("x", ["x"], ["a", 1], ["a", "b", "c"]):
            self.assertFalse(e.setze("ordner_gesehen", falsch))

    def test_schweigt(self) -> None:
        weiter = threading.Event()
        with mock.patch.object(speicherplatz, "lies", side_effect=lambda _: weiter.wait(30)) as lies:
            self.assertFalse(speicherplatz.antwortet(self.t, 0.2))
            beginn = time.monotonic()
            for _ in range(20):
                self.assertFalse(speicherplatz.antwortet(self.t, 0.2))
            self.assertLess(time.monotonic() - beginn, 0.1)  # das Fenster wartet nur einmal
            lies.assert_called_once()
            weiter.set()
            self.assertTrue(speicherplatz.antwortet(self.t, 5))


class Fenster(unittest.TestCase):
    """Was der Nutzer anklickt, während das Laufwerk der Clips schweigt."""

    def setUp(self) -> None:
        a = self.a = ablauf.Ablauf.__new__(ablauf.Ablauf)
        a.gesendet = []
        a.fenster = mock.Mock(sende=a.gesendet.append)
        a.einstellungen = mock.Mock(ordner=lambda: Path("weg"))
        a.werkbank, a.umwandler, a.motor, a.endet = mock.Mock(), mock.Mock(), mock.Mock(), False

    def test_klicks(self) -> None:
        pfad = str(Path("weg") / "a.mp4")
        with mock.patch.object(speicherplatz, "antwortet", return_value=False):
            wartet_auf = {"umbenennen": ["umbenannt"], "ziehen": ["gezogen"]}  # sonst bliebe die Seite in ihrem Zustand hängen
            for typ in ablauf.AM_CLIPORDNER:
                self.a.gesendet.clear()
                self.a.nachricht(typ, {"pfad": pfad, "pfade": [pfad], "name": "b"})
                self.assertIn("antwortet gerade nicht", self.a.gesendet[0]["text"])
                self.assertEqual([n["typ"] for n in self.a.gesendet[1:]], wartet_auf.get(typ, []))
            self.assertEqual(self.a.werkbank.mock_calls, [])
            self.a.nachricht("clip", {})
            self.a.motor.clip.assert_called_once()

    def test_ordner_oeffnen_legt_nichts_auf_ein_anderes_laufwerk(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t) / "Clips"
            self.a.einstellungen, self.a.clipfenster = mock.Mock(ordner=lambda: ordner, laufwerk=lambda _: "anderes"), mock.Mock()
            self.a.oeffne_ordner()
            self.assertFalse(ordner.exists())
        self.assertIn("nicht erreichbar", self.a.gesendet[0]["text"])

    def test_gewaehlter_ordner_ist_gleich_bekannt(self) -> None:
        """Er ist noch leer: Wird der Stick vor dem ersten Clip abgezogen, darf der Ordner nicht woanders entstehen."""
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t) / "Stick"
            ordner.mkdir()
            e = self.a.einstellungen = Einstellungen(Path(t) / "e.json")
            self.a.frage_ordner, self.a.lade_clips, self.a.platz = lambda fertig: fertig(ordner), mock.Mock(), mock.Mock()
            self.a.waehle_ordner()
            self.assertEqual(e.ordner(), ordner)
            self.assertEqual(Einstellungen(e.datei).laufwerk(ordner), speicherplatz.kennung(ordner))

    def test_wechsel_sagt_wo_die_alten_clips_bleiben(self) -> None:
        """Die Übersicht wirkt danach leer. Gesagt wird das nur, wenn dort Clips liegen."""
        with tempfile.TemporaryDirectory() as t:
            alt, neu, leer = (Path(t) / n for n in ("Alte Clips", "neu", "leer"))
            for ordner in (alt, neu, leer):
                ordner.mkdir()
            (alt / "a.mp4").touch()
            (leer / "notiz.txt").touch()
            (leer / ".halb.mp4").touch()
            e = self.a.einstellungen = Einstellungen(Path(t) / "e.json")
            self.a.lade_clips, self.a.platz, self.a.sende_stand, self.a._am_clipfenster = mock.Mock(), mock.Mock(), mock.Mock(), False
            satz = "Deine bisherigen Clips bleiben im Ordner „Alte Clips“."
            for von, nach, soll in ((alt, neu, [satz]), (alt, alt, []), (leer, neu, []), (Path(t) / "weg", neu, [])):
                e.setze("ordner", str(von))
                self.a.gesendet.clear()
                self.a.frage_ordner = lambda fertig, nach=nach: fertig(nach)
                self.a.waehle_ordner()
                self.assertEqual([n["text"] for n in self.a.gesendet if n["typ"] == "toast"], soll, (von.name, nach.name))
            self.assertTrue((alt / "a.mp4").exists())  # verschoben wird nichts

    def test_ordner_ohne_schreibrecht_wird_nicht_genommen(self) -> None:
        """Unter Windows sagt `os.access` bei jedem Ordner ja, auch bei C:\\Windows. Es zählt nur, ob sich dort etwas anlegen lässt."""
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t) / "Müll & Söhne 100 %"
            ordner.mkdir()
            e = self.a.einstellungen = Einstellungen(Path(t) / "e.json")
            self.a.frage_ordner, self.a.lade_clips, self.a.platz, self.a.clipfenster = lambda fertig: fertig(ordner), mock.Mock(), mock.Mock(), mock.Mock()
            vorher = e["ordner"]
            with mock.patch.object(Path, "touch", side_effect=PermissionError(13, "Zugriff verweigert")):
                self.a.waehle_ordner()
            self.assertEqual(e["ordner"], vorher)
            self.assertIn("lässt sich nicht schreiben", self.a.gesendet[-1]["text"])
            with mock.patch.object(ablauf.shutil, "disk_usage", side_effect=OSError(21, "Das Gerät ist nicht bereit")):
                self.a.waehle_ordner()
            self.assertIn("lässt sich nicht schreiben", self.a.gesendet[-1]["text"])
            self.a.waehle_ordner()
            self.assertEqual(e.ordner(), ordner)
            self.assertEqual(list(ordner.iterdir()), [])  # die Probe bleibt nicht liegen

    def test_haengender_umwandler(self) -> None:
        weiter = threading.Event()
        self.addCleanup(weiter.set)
        self.a.umwandler.beende.side_effect = lambda: weiter.wait(30)
        beginn = time.monotonic()
        with mock.patch.object(ablauf, "UMWANDLER_ENDET", 0.2), self.assertLogs(ablauf._log, "WARNING"):
            self.a.beende_umwandler()
        self.assertLess(time.monotonic() - beginn, 5)

    def test_prozess_endet_trotz_haengendem_thread(self) -> None:
        text = ("import threading, time\nfrom clipping.prozess import verlasse\n"
                "threading.Thread(target=time.sleep, args=({},)).start()\nverlasse(3, 1.0)")
        for schlaf, hoechstens in ((60, 20), (0.1, 20)):
            beginn = time.monotonic()
            lauf = subprocess.run([sys.executable, "-c", text.format(schlaf)], cwd=Path(__file__).parents[1], stdin=subprocess.DEVNULL, timeout=50)
            self.assertEqual(lauf.returncode, 3)
            self.assertLess(time.monotonic() - beginn, hoechstens)


if __name__ == "__main__":
    unittest.main()
