"""Die Tonwelle für die Zeitleiste: Spitzenwerte an der richtigen Stelle, abbrechen, und der Weg der Nachricht `welle`. Dazu die Bildrate je Clip."""
import json
import math
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Optional
from unittest import mock

from clipping import welle
from clipping.ablauf import Ablauf
from clipping.bibliothek import Bibliothek, _aus_ffmpeg, _bildrate
from clipping.gemeinsam import pruefe_nachricht
from clipping.welle import RATE, WERTE, Tonwelle, spitzen


def mach(pfad: Path, *ein: str, rate: str = "30", sekunden: float = 4) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", f"testsrc2=s=320x180:r={rate}:d={sekunden}", *ein, "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(pfad)], check=True, capture_output=True)
    return pfad


def laut_ab(werte: list[int], schwelle: int = 20) -> float:
    """Wo es zuerst laut ist, als Anteil am ganzen Clip."""
    return next(i for i, w in enumerate(werte) if w > schwelle) / len(werte)


class Spitzen(unittest.TestCase):
    @staticmethod
    def zeilen(*bloecke: tuple[int, float]) -> list[bytes]:
        """So schreibt es FFmpeg: je Block seine Stelle in Abtastwerten und die Spitze in Dezibel."""
        return [z for n, (stelle, pegel) in enumerate(bloecke)
                for z in (b"frame:%-4d pts:%-7d pts_time:%.6g\n" % (n, stelle, stelle / RATE), b"lavfi.astats.Overall.Peak_level=%f\n" % pegel)]

    def test_lage_und_hoehe(self) -> None:
        still = -math.inf
        werte = spitzen(self.zeilen((0, still), (RATE, -6.0206), (2 * RATE, still), (4 * RATE - 16, 0.000265)), 4)
        self.assertEqual((len(werte), {i: w for i, w in enumerate(werte) if w}), (WERTE, {WERTE // 4: 50, WERTE - 1: 100}))
        self.assertEqual(spitzen(self.zeilen((-50, -20), (3, -40), (99 * RATE, -6.0206)), 1)[::WERTE - 1], [10, 50])  # außerhalb zählt am Rand

    def test_laenge(self) -> None:
        self.assertEqual(spitzen([], 4), [])
        for dauer in (0, 0.01, 7.3, 1234.567):
            self.assertEqual(len(spitzen(self.zeilen((0, -20)), dauer)), min(WERTE, max(1, round(dauer * RATE))))


class ImClip(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name)
        self.w = Tonwelle()
        self.addCleanup(self.w.brich_ab)

    def rechne(self, pfad: Path, dauer: float = 4) -> Optional[list[int]]:
        return self.w.rechne(self.w.brich_ab(), pfad, dauer)

    def test_liegt_unter_dem_bild(self) -> None:
        ton = ["-f", "lavfi", "-i", "aevalsrc='if(lt(t,1),0,0.8*sin(440*2*PI*t))':d=4"]
        werte = self.rechne(mach(self.ordner / "a #1 ä.mp4", *ton))
        self.assertEqual(len(werte), WERTE)
        self.assertAlmostEqual(laut_ab(werte), 0.25, delta=0.01)
        self.assertEqual(set(werte[:490]), {0})
        self.assertGreater(min(werte[510:]), 60)  # keine Lücken zwischen den Werten, auch nicht in so kurzen Clips
        self.assertAlmostEqual(werte[1000], 80, delta=3)
        # beginnt die Tonspur erst später, rückt die Welle mit
        self.assertAlmostEqual(laut_ab(self.rechne(mach(self.ordner / "spaet.mkv", "-itsoffset", "2", *ton[:3], "sine=d=2"), 4), 3), 0.5, delta=0.02)

    @unittest.skipIf(sys.platform == "win32", "misst mit resource")
    def test_loch_im_ton_kostet_keinen_speicher(self) -> None:
        """Ein paar Kilobyte, in denen der Ton eine Stunde aussetzt. Mit Stille gefüllt brauchte FFmpeg dafür 1,6 GB."""
        clip = mach(self.ordner / "loch.mkv", "-f", "lavfi", "-i", "sine=d=4,volume=4", "-af", "asetpts=PTS+gte(T\\,2)*3600/TB")
        misst = ("import json, resource, sys; from pathlib import Path; from clipping.welle import Tonwelle; w = Tonwelle(); "
                 "print(json.dumps([w.rechne(w.brich_ab(), Path(sys.argv[1]), 3604), resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss]))")
        aus = subprocess.run([sys.executable, "-c", misst, str(clip)], check=True, capture_output=True, cwd=Path(__file__).parent.parent).stdout
        werte, kilobyte = json.loads(aus)
        self.assertEqual((werte[0] > 5, set(werte[2:-3]), werte[-1] > 5), (True, {0}, True))
        self.assertLess(kilobyte, 400_000)

    def test_ohne_ton_kaputt_und_zu_langsam(self) -> None:
        self.assertEqual(self.rechne(mach(self.ordner / "stumm.mp4")), [])
        kaputt = self.ordner / "kaputt.mp4"
        kaputt.write_bytes(b"kein Video")
        self.assertEqual(self.rechne(kaputt), [])
        self.assertEqual(self.rechne(self.ordner / "weg.mp4"), [])

    @unittest.skipIf(sys.platform == "win32", "braucht sleep")
    def test_abbrechen_und_zeitgrenze(self) -> None:
        echt = subprocess.Popen
        with mock.patch.object(subprocess, "Popen", lambda befehl, **werte: echt(["sleep", "30"], **werte)):
            beginn = time.monotonic()
            with mock.patch.object(welle, "GEDULD", 0.2):
                self.assertEqual(self.rechne(Path("x")), [])
            antwort: list[Any] = []
            nummer = self.w.brich_ab()
            faden = threading.Thread(target=lambda: antwort.append(self.w.rechne(nummer, Path("x"), 4)))
            faden.start()
            while self.w._prozess is None:
                time.sleep(0.01)
            prozess = self.w._prozess
            self.w.brich_ab()  # ein anderer Clip kommt, oder dieser wird umbenannt
            self.assertIsNotNone(prozess.returncode)  # die Datei ist frei
            faden.join(5)
            self.assertEqual(antwort, [None])
            self.assertIsNone(self.w.rechne(nummer, Path("x"), 4))  # überholt, bevor es anfing
            self.assertLess(time.monotonic() - beginn, 10)


class ImAblauf(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.ordner = Path(t.name) / "clips"
        self.ordner.mkdir()
        a = self.a = Ablauf.__new__(Ablauf)
        a.endet, a.tonwelle, a.bibliothek = False, Tonwelle(), Bibliothek(Path(t.name) / "vorschau")
        a.werkbank = mock.Mock(ist_clip=lambda p: p.parent == self.ordner and p.is_file())
        a.im_hauptthread = lambda f, *werte: f(*werte)
        a.fenster, a.lade_clips = mock.Mock(), mock.Mock()

    def frage(self, pfad: Path) -> list[dict]:
        self.a.fenster.reset_mock()
        typ, daten = pruefe_nachricht(json.dumps({"typ": "welle", "pfad": str(pfad)}))
        self.a.nachricht(typ, daten)
        for faden in threading.enumerate():
            if faden.name == "tonwelle":
                faden.join(20)
        return [r.args[0] for r in self.a.fenster.sende.call_args_list]

    def test_haengender_vorgaenger_haelt_das_fenster_nicht_auf(self) -> None:
        """FFmpeg an einem Laufwerk ohne Antwort endet auch nach `kill` nicht gleich. Der nächste Clip im Editor wartet nicht darauf."""
        prozess = self.a.tonwelle._prozess = mock.Mock()
        prozess.wait.side_effect = lambda *_: time.sleep(1)
        beginn = time.monotonic()
        self.a.mache_welle(self.ordner / "weg.mp4")
        self.assertLess(time.monotonic() - beginn, 0.5)
        prozess.kill.assert_called_once()

    def test_antwort(self) -> None:
        clip = mach(self.ordner / "a.mp4", "-f", "lavfi", "-i", "sine=d=4")
        antwort, = self.frage(clip)
        self.assertEqual((antwort["typ"], antwort["pfad"], len(antwort["werte"])), ("welle", str(clip), WERTE))
        stumm = mach(self.ordner / "stumm.mp4")
        self.assertEqual(self.frage(stumm), [{"typ": "welle", "pfad": str(stumm), "werte": []}])
        fremd = mach(self.ordner.parent / "fremd.mp4")
        notiz = self.ordner / "notiz.txt"
        notiz.touch()
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError):
            for pfad in (fremd, notiz, self.ordner / "weg.mp4"):
                self.assertEqual(self.frage(pfad), [])
        self.assertIsNone(pruefe_nachricht('{"typ": "welle", "pfad": 1}'))
        self.assertIsNone(pruefe_nachricht('{"typ": "welle"}'))

    def test_fehlende_bildrate_wird_nachgelesen(self) -> None:
        clip = mach(self.ordner / "a.mp4")
        datei = self.a.bibliothek._datei
        self.a.bibliothek.liste(self.ordner)
        self.a.lade_clips.reset_mock()
        self.frage(clip)
        self.a.lade_clips.assert_not_called()
        alt = {m: w for m, w in json.loads(datei.read_text("utf-8")).items() if m != "fps"}
        datei.write_text(json.dumps(alt), "utf-8")
        self.a.bibliothek = Bibliothek(self.a.bibliothek.vorschau)
        self.assertIsNone(self.a.bibliothek.liste(self.ordner)[0]["fps"])
        self.frage(clip)
        self.a.lade_clips.assert_called_once()
        self.assertEqual(self.a.bibliothek.liste(self.ordner)[0]["fps"], 30)


class Bildrate(unittest.TestCase):
    def test_bildrate_und_zwischenspeicher(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t) / "clips"
            ordner.mkdir()
            erwartet = {"ntsc": 59.94006, "film": 23.97602, "glatt": 60, "krumm": 12.5}
            for name, rate in (("ntsc", "60000/1001"), ("film", "24000/1001"), ("glatt", "60"), ("krumm", "12.5")):
                mach(ordner / f"{name}.mp4", rate=rate, sekunden=2)
            bib = Bibliothek(Path(t) / "vorschau")
            for b in (bib, Bibliothek(bib.vorschau)):  # der zweite liest nur den Zwischenspeicher
                self.assertEqual({c["name"]: c["fps"] for c in b.liste(ordner)}, erwartet)
            self.assertEqual({n: _aus_ffmpeg(ordner / f"{n}.mp4")[3] for n in erwartet}, erwartet)  # Windows
            datei = bib.vorschau.with_name("vorschau.json")
            werte = json.loads(datei.read_text("utf-8"))
            for kaputt in (None, 5, [], {"x": 1}, {m: "a" for m in werte}, {m: True for m in werte}, {m: -1 for m in werte}):
                datei.write_text(json.dumps({**werte, "fps": kaputt}), "utf-8")
                self.assertEqual({c["fps"] for c in Bibliothek(bib.vorschau).uebersicht(ordner)[0]}, {None}, kaputt)
        for text, rate in (("0/0", 0), ("", 0), ("N/A", 0), ("25/1", 25), ("90000/1", 0), ("1/0", 0)):
            self.assertEqual(_bildrate(text), rate, text)


if __name__ == "__main__":
    unittest.main()
