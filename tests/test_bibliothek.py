"""Die Clip-Liste: seltsame Namen, kaputte Dateien, leerer Ordner, und kein Clip wird je verändert."""
import hashlib
import json
import os
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import urlparse
from urllib.request import url2pathname

from clipping.bibliothek import Bibliothek, _aus_ffmpeg, wann


def mach_video(pfad: Path, sekunden: int = 2, ton: bool = False) -> None:
    spur = ["-f", "lavfi", "-i", f"sine=f=440:d={sekunden}", "-c:a", "aac"] if ton else []
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", f"testsrc2=s=320x180:d={sekunden}:r=30", *spur,
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-f", "mp4", f"file:{pfad}"],
                   check=True, capture_output=True)


def abbild(ordner: Path) -> dict:
    return {p.name: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()) for p in ordner.iterdir() if p.is_file()}


class Liste(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name) / "clips"
        self.ordner.mkdir()
        self.bib = Bibliothek(Path(t.name) / "vorschau")

    def test_leer_und_fehlend(self) -> None:
        self.assertEqual(self.bib.liste(self.ordner), [])
        self.assertEqual(self.bib.liste(self.ordner / "gibt-es-nicht"), [])

    def test_seltsame_namen(self) -> None:
        name = "a #1 100% 'x' ü" + ("" if os.name == "nt" else ' "y" <b> ?')  # diese Zeichen verbietet Windows
        mach_video(self.ordner / f"{name}.mp4")
        mach_video(self.ordner / "-v.MP4")
        clips = {c["name"]: c for c in self.bib.liste(self.ordner)}
        self.assertEqual(set(clips), {name, "-v"})
        c = clips[name]
        self.assertEqual(url2pathname(urlparse(c["adresse"]).path), c["pfad"])
        self.assertNotIn("#", c["adresse"])
        self.assertAlmostEqual(c["dauer"], 2, delta=0.1)
        self.assertTrue(Path(url2pathname(urlparse(c["bild"]).path)).stat().st_size)

    @unittest.skipIf(os.name == "nt", "Windows-Dateinamen sind immer Unicode")
    def test_name_ohne_gueltiges_utf8(self) -> None:
        mach_video(self.ordner / os.fsdecode(b"kaputt\xff.mp4"))
        self.assertEqual(len(self.bib.liste(self.ordner)), 1)

    def test_eine_seltsame_datei_verdeckt_die_anderen_nicht(self) -> None:
        for name in ("gut", "von 1969"):
            mach_video(self.ordner / f"{name}.mp4")
        os.utime(self.ordner / "von 1969.mp4", (-7200, -7200))  # Windows kann damit nicht rechnen
        if os.name == "nt":  # ein Emoji, das ein anderes Programm beim Kürzen zerteilt hat; FFmpeg öffnet so eine Datei nicht
            (self.ordner / "halb \ud83d.mp4").write_bytes(b"x")
        self.assertEqual([c["name"] for c in self.bib.liste(self.ordner)], ["gut", "von 1969"])
        self.bib.raeume(self.ordner)

    def test_viele_unlesbare_halten_die_anderen_nicht_auf(self) -> None:
        """Bis die letzte gelesen war, galt die erste wieder als ungelesen: FFmpeg lief ohne Ende, und ältere Clips kamen nie dran."""
        for i in range(8):
            (self.ordner / f"kaputt {i}.mp4").write_bytes(b"x%d" % i)
        gut = self.ordner / "gut.mp4"
        gut.touch()
        os.utime(gut, (1000, 1000))
        gelesen = []

        def lies(pfad: Path) -> Any:
            gelesen.append(pfad)
            time.sleep(0.02)
            return (2.0, False, True, 30.0) if pfad == gut else None
        with mock.patch("clipping.bibliothek.NOCH_EINMAL", 0.05), mock.patch.object(self.bib, "_lies_angaben", lies):
            while (offen := self.bib.uebersicht(self.ordner)[1]) and len(gelesen) < 200:
                self.bib.lies(offen[0])
        self.assertLess(len(gelesen), 200)
        self.assertIn(gut, gelesen)

    def test_kaputte_und_fremde_dateien(self) -> None:
        (self.ordner / "kaputt.mp4").write_bytes(b"kein Video")
        (self.ordner / "leer.mkv").touch()
        (self.ordner / "notiz.txt").write_text("x")
        mach_video(self.ordner / ".versteckt.mp4")
        (self.ordner / "ordner.mp4").mkdir()
        self.assertEqual(self.bib.liste(self.ordner), [])

    def test_playlist_als_video_getarnt(self) -> None:
        """FFmpeg erkennt eine Playlist am Inhalt und öffnete die Dateien darin."""
        geheim = self.ordner.parent / "geheim.mkv"
        mach_video(geheim)
        (self.ordner / "liste.mp4").write_text("ffconcat version 1.0\nfile geheim.mkv\nduration 2\n", "utf-8")
        geheim.rename(self.ordner / "geheim.mkv")
        self.assertEqual([c["name"] for c in self.bib.liste(self.ordner)], ["geheim"])

    def test_neueste_zuerst_und_nichts_wird_geaendert(self) -> None:
        for name, zeit in (("alt", 1000), ("neu", 2000)):
            mach_video(self.ordner / f"{name}.mp4")
            os.utime(self.ordner / f"{name}.mp4", (zeit, zeit))
        (self.ordner / "kaputt.mp4").write_bytes(b"kein Video")
        vorher = abbild(self.ordner)
        self.assertEqual([c["name"] for c in self.bib.liste(self.ordner)], ["neu", "alt"])
        self.bib.liste(self.ordner)
        self.assertEqual(abbild(self.ordner), vorher)

    def test_uebersicht_startet_kein_ffmpeg(self) -> None:
        for name, zeit in (("alt", 1000), ("neu", 2000)):
            mach_video(self.ordner / f"{name}.mp4")
            os.utime(self.ordner / f"{name}.mp4", (zeit, zeit))
        (self.ordner / "kaputt.mp4").write_bytes(b"kein Video")
        with mock.patch("subprocess.run", side_effect=AssertionError):
            clips, offen = self.bib.uebersicht(self.ordner)
        self.assertEqual((clips, [p.stem for p in offen[1:]]), ([], ["neu", "alt"]))
        for pfad in offen:
            self.bib.lies(pfad)
        clips, offen = self.bib.uebersicht(self.ordner)
        self.assertEqual(([c["name"] for c in clips], offen), (["neu", "alt"], []))  # Unlesbares nicht gleich noch einmal
        self.assertIsNone(clips[0]["bild"])
        self.assertEqual(clips[0]["bytes"], (self.ordner / "neu.mp4").stat().st_size)
        self.assertEqual(self.bib.bild(self.ordner / "neu.mp4"), self.bib.uebersicht(self.ordner)[0][0]["bild"])
        self.assertIsNone(self.bib.bild(self.ordner / "kaputt.mp4"))
        with mock.patch("clipping.bibliothek.NOCH_EINMAL", 0):
            self.assertEqual([p.stem for p in self.bib.uebersicht(self.ordner)[1]], ["kaputt"])

    def test_startzeit_zaehlt_nicht_zur_laenge(self) -> None:
        mach_video(self.ordner.parent / "null.mp4")
        spaet = self.ordner / "spaet.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(self.ordner.parent / "null.mp4"), "-c", "copy", "-output_ts_offset", "10",
                        str(spaet)], check=True, capture_output=True)
        self.assertAlmostEqual(self.bib.liste(self.ordner)[0]["dauer"], 2, delta=0.1)
        self.assertAlmostEqual(_aus_ffmpeg(spaet)[0], 2, delta=0.1)  # Windows

    def test_dauer_ueberlebt_den_neustart(self) -> None:
        mach_video(self.ordner / "geheimer Name.mp4")
        self.bib.liste(self.ordner)
        datei = self.bib.vorschau.with_name("vorschau.json")
        self.assertNotIn("geheim", datei.read_text("utf-8"))
        clips, offen = Bibliothek(self.bib.vorschau).uebersicht(self.ordner)
        self.assertEqual((len(clips), offen), (1, []))
        for kaputt in ("", "[1]", '{"a": "b", "c": true, "d": -1}', "[" * 100_000):
            datei.write_text(kaputt, "utf-8")
            self.assertEqual(len(Bibliothek(self.bib.vorschau).uebersicht(self.ordner)[1]), 1)

    def test_ohne_ton(self) -> None:
        mach_video(self.ordner / "stumm.mp4")
        mach_video(self.ordner / "laut.mp4", ton=True)
        erwartet = {"stumm": False, "laut": True}
        self.assertEqual({c["name"]: c["ton"] for c in self.bib.liste(self.ordner)}, erwartet)
        self.assertEqual({c["name"]: c["ton"] for c in Bibliothek(self.bib.vorschau).uebersicht(self.ordner)[0]}, erwartet)
        for name, ton in erwartet.items():  # Windows fragt FFmpeg statt FFprobe
            self.assertIs(_aus_ffmpeg(self.ordner / f"{name}.mp4")[2], ton)

    def test_dauern_frueherer_fassungen(self) -> None:
        """Ohne die Angabe zum Ton bleiben sie gültig und zählen als „mit Ton“; nichts wird deswegen neu gelesen."""
        mach_video(self.ordner / "stumm.mp4")
        self.bib.liste(self.ordner)
        datei = self.bib.vorschau.with_name("vorschau.json")
        marke = next(iter(json.loads(datei.read_text("utf-8"))))
        for alt, einzeln in ((2.0, False), ([2.0, True], True)):
            datei.write_text(json.dumps({marke: alt}), "utf-8")
            bib = Bibliothek(self.bib.vorschau)
            with mock.patch.object(bib, "_lies_angaben", side_effect=AssertionError):
                clips = bib.liste(self.ordner)
            self.assertEqual([(c["dauer"], c["einzeln"], c["ton"]) for c in clips], [(2.0, einzeln, True)])

    def test_vorschauordner_unbrauchbar(self) -> None:
        mach_video(self.ordner / "a.mp4")
        datei = self.ordner / "keine-mappe"
        datei.touch()
        clips = Bibliothek(datei / "vorschau").liste(self.ordner)
        self.assertIsNone(clips[0]["bild"])


class Vorschaubild(unittest.TestCase):
    """Zuerst nur das Schlüsselbild vor der Mitte; findet FFmpeg so keines, der genaue Weg."""
    X264 = ["-c:v", "libx264", "-preset", "ultrafast"]
    EIN_BILD = ["-g", "600", "-sc_threshold", "0"]  # nur ganz am Anfang ein Schlüsselbild

    def pruefe(self, name: str, sekunden: float, *wie: str, laeufe: int = 1) -> None:
        with tempfile.TemporaryDirectory() as t:
            video, bib = Path(t) / name, Bibliothek(Path(t) / "vorschau")
            gebaut = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", f"testsrc2=s=320x180:r=30:d={sekunden}", *wie,
                                     f"file:{video}"], capture_output=True)
            if gebaut.returncode:
                self.skipTest(f"dieses FFmpeg baut {name} nicht")
            befehle, echt = [], subprocess.run
            with mock.patch("clipping.bibliothek.subprocess.run", side_effect=lambda b, **k: befehle.append(b) or echt(b, **k)):
                bib._mach_bild(video, sekunden, bib.vorschau / "bild.jpg")
            self.assertTrue((bib.vorschau / "bild.jpg").stat().st_size)
            self.assertEqual(os.listdir(bib.vorschau), ["bild.jpg"])  # nichts Halbes bleibt liegen
            self.assertEqual(["-skip_frame" in b for b in befehle], [True, False][:laeufe])

    def test_schluesselbilder_genuegen(self) -> None:
        for name, wie in (("a.mp4", [*self.X264, "-g", "30"]), ("a.avi", ["-c:v", "mpeg4", "-g", "30"]), ("a.webm", ["-c:v", "libvpx", "-g", "30"]),
                          ("a.gif", []), ("hevc.mp4", ["-c:v", "libx265", "-x265-params", "keyint=30:log-level=error"])):
            with self.subTest(name):
                self.pruefe(name, 4, *wie)

    def test_zwischendatei_laesst_sich_nicht_loeschen(self) -> None:
        """Unter Windows hält ein Virenscanner sie manchmal fest. Der Clip gehört trotzdem in die Liste."""
        echt = Path.unlink

        def unlink(pfad: Path, missing_ok: bool = False) -> None:
            if pfad.suffix == ".teil":
                raise PermissionError(13, "belegt")
            echt(pfad, missing_ok)
        with tempfile.TemporaryDirectory() as t:
            mach_video(Path(t) / "a.mp4")
            with mock.patch.object(Path, "unlink", unlink), mock.patch("clipping.aufnahme.time.sleep"), self.assertLogs("clipping.aufnahme"):
                clips = Bibliothek(Path(t) / "vorschau").liste(Path(t))
        self.assertEqual([c["name"] for c in clips], ["a"])

    def test_sehr_kurz(self) -> None:
        for sekunden in (0.1, 0.034):  # das zweite ist ein einziges Bild: Dort fand nicht einmal der genaue Weg eines
            with self.subTest(sekunden):
                self.pruefe("kurz.mp4", sekunden, *self.X264)

    def test_nur_am_anfang_ein_schluesselbild(self) -> None:
        for name, wie in (("a.mp4", [*self.X264, *self.EIN_BILD]), ("a.mkv", [*self.X264, *self.EIN_BILD]),
                          ("a.avi", ["-c:v", "mpeg4", "-g", "600", "-sc_threshold", "1000000000"]),
                          ("hevc.mkv", ["-c:v", "libx265", "-x265-params", "keyint=600:scenecut=0:log-level=error"])):
            with self.subTest(name):
                self.pruefe(name, 10, *wie, laeufe=2)

    def test_angehaengtes_cover_zaehlt_nicht(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            cover = Path(t) / "c.png"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=640x640", "-frames:v", "1", str(cover)], check=True)
            self.pruefe("a.mp4", 4, "-i", str(cover), "-map", "0", "-map", "1", *self.X264, "-g", "30", "-c:v:1", "png", "-disposition:v:1", "attached_pic")


class Wann(unittest.TestCase):
    def test_wann(self) -> None:
        self.assertEqual(wann(9e11), "Datum unbekannt")  # so weit reicht kein Kalender
        jetzt = datetime(2026, 12, 27, 15, 0)
        for t, text in ((datetime(2026, 12, 27, 14, 2), "Heute, 14:02"), (datetime(2026, 12, 26, 16, 5), "Gestern, 16:05"),
                        (datetime(2026, 12, 1, 8, 0), "1. Dezember, 08:00"), (datetime(2025, 3, 4, 8, 0), "4. März 2025, 08:00")):
            self.assertEqual(wann(t.timestamp(), jetzt), text)


if __name__ == "__main__":
    unittest.main()
