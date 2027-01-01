"""Der Umwandler mit kleinen künstlichen Dateien (läuft unter Linux und Windows)."""
import errno
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from array import array
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import aufnahme, hdr, reste, umwandler
from clipping.bibliothek import Bibliothek
from clipping.prozess import ohne_beginn
from clipping.umwandler import Auftrag, Umwandler
from clipping.werkbank import Werkbank

from tests.test_laufwerk import darf_schreiben

FFMPEG = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
CODECS = {"mp4": ("h264", "aac"), "mkv": ("h264", "aac"), "webm": ("vp9", "opus"), "mov": ("h264", "aac"),
          "avi": ("mpeg4", "mp3"), "gif": ("gif", None), "mp3": (None, "mp3"), "m4a": (None, "aac"),
          "opus": (None, "opus"), "ogg": (None, "vorbis"), "flac": (None, "flac"), "wav": (None, "pcm_s16le")}
_ordner: tempfile.TemporaryDirectory
Q: Path  # 2 s, 320x180, 30 fps, leiser Sinus
TONDATEI: Path
STUMM: Path


def ffmpeg(*argumente: Any) -> bytes:
    return subprocess.run(FFMPEG + [str(a) for a in argumente], check=True, capture_output=True).stdout


def bild(groesse: str, dauer: float, rate: int = 30) -> list[str]:
    return ["-f", "lavfi", "-i", f"testsrc2=s={groesse}:r={rate}:d={dauer}"]


def sinus(dauer: float) -> list[str]:
    return ["-f", "lavfi", "-i", f"sine=f=440:r=48000:d={dauer}"]


def setUpModule() -> None:
    global _ordner, Q, TONDATEI, STUMM
    _ordner = tempfile.TemporaryDirectory()
    ordner = Path(_ordner.name)
    Q, TONDATEI, STUMM = ordner / "quelle.mp4", ordner / "ton.wav", ordner / "stumm.mp4"
    ffmpeg(*bild("320x180", 2), *sinus(2), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
           "-c:a", "aac", Q)
    ffmpeg(*sinus(2), TONDATEI)
    ffmpeg(*bild("320x180", 1), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", STUMM)


def tearDownModule() -> None:
    _ordner.cleanup()


def bilder(pfad: Path) -> int:
    """Dekodiert alles (Fehler lassen den Lauf scheitern) und zählt die Bilder."""
    aus = subprocess.run(FFMPEG + ["-xerror", "-i", str(pfad), "-map", "0:v:0", "-fps_mode", "passthrough", "-f",
                                   "framecrc", "-"], check=True, capture_output=True)
    return sum(1 for z in aus.stdout.splitlines() if not z.startswith(b"#"))


def spitze(pfad: Path) -> float:
    werte = array("h", ffmpeg("-i", pfad, "-map", "0:a", "-ac", "1", "-f", "s16le", "-"))
    mitte = werte[len(werte) // 4: -len(werte) // 4]
    return max(abs(w) for w in mitte) / 32768


class Basis(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        self.ziel = self.t / "ziel"
        self.meldungen: list[tuple[str, dict]] = []
        self.u = Umwandler(lambda n, d: self.meldungen.append((n, d)))
        self.addCleanup(self.u.beende)
        self.nummer = 0
        self._merke_paketzeiten()

    def _merke_paketzeiten(self) -> None:
        """Vor jedem Auftrag liest der Umwandler die Paketzeiten der Quelle, jedes Mal mit einem eigenen FFmpeg. Dieselbe Frage zur selben
        Datei beantwortet hier innerhalb eines Tests die erste, echte Antwort."""
        echt, bekannt = umwandler._paketzeiten, {}
        self.echte_paketzeiten = echt

        def frage(quelle: Path, info: dict[str, Any], ab: float, dauer: float, spur: str) -> Any:
            try:
                s = quelle.stat()
            except OSError:
                return echt(quelle, info, ab, dauer, spur)
            art = quelle, s.st_mtime_ns, s.st_size, info[f"{spur}_index"], info["strom"], ab, dauer, spur
            if art not in bekannt:
                bekannt[art] = echt(quelle, info, ab, dauer, spur)
            return None if bekannt[art] is None else list(bekannt[art])
        merken = mock.patch.object(umwandler, "_paketzeiten", frage)
        merken.start()
        self.addCleanup(merken.stop)

    def reihe_ein(self, format: str, quelle: Path = None, **werte: Any) -> str:
        self.nummer += 1
        werte.setdefault("stamm", "aus")
        self.u.starte(Auftrag(id=str(self.nummer), quelle=quelle or Q, ordner=self.ziel, format=format, **werte))
        return str(self.nummer)

    def ende(self, id: str) -> tuple[str, dict]:
        bis = time.monotonic() + 120  # langsame Rechner brauchen für den dritten Anlauf bei einer Höchstgröße über 40 s
        while time.monotonic() < bis:
            for n, d in list(self.meldungen):
                if d["id"] == id and n != "laeuft":
                    return n, d
            time.sleep(0.01)
        self.fail("kein Ende")

    def wandle(self, format: str, quelle: Path = None, **werte: Any) -> Path:
        n, d = self.ende(self.reihe_ein(format, quelle, **werte))
        self.assertEqual(n, "fertig", d)
        return d["pfad"]

    def scheitert(self, format: str, quelle: Path = None, **werte: Any) -> str:
        n, d = self.ende(self.reihe_ein(format, quelle, **werte))
        self.assertEqual(n, "gescheitert", d)
        self.assertEqual(self.reste(), [])
        return d["text"]

    def reste(self) -> list[str]:
        return [p.name for p in self.ziel.glob(".*")] if self.ziel.exists() else []

    def mass(self, pfad: Path) -> tuple[int, int]:
        info = umwandler.lies(pfad)
        return info["breite"], info["hoehe"]


class Formate(Basis):
    def test_alle_formate(self) -> None:
        for format, (v, a) in CODECS.items():
            with self.subTest(format):
                pfad = self.wandle(format, qualitaet="mittel", anfang=0.5)
                info = umwandler._untersuche(pfad)
                self.assertEqual(pfad.name, f"aus.{format}")
                self.assertEqual(info["video_codec"], v)
                self.assertEqual(info["ton_codec"], {"wav": "pcm_s16le"}.get(format, a))
                self.assertAlmostEqual(info["dauer"], 1.5, delta=0.15)
                if v:
                    self.assertEqual((info["breite"], info["hoehe"]), (320, 180))
                    self.assertEqual(info["yuv420p"], format != "gif")
                    bilder(pfad)
                else:
                    ffmpeg("-xerror", "-i", pfad, "-f", "null", "-")
                if shutil.which("ffprobe"):
                    aus = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of",
                                          "csv=p=0", str(pfad)], capture_output=True, text=True, check=True)
                    self.assertEqual(aus.stdout.split(), [c for c in (v, a) if c])
        self.assertEqual(self.reste(), [])

    def test_qualitaet_klein_begrenzt_hoehe(self) -> None:
        gross = self.t / "gross.mp4"
        ffmpeg(*bild("640x960", 0.2), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", gross)
        self.assertEqual(self.mass(self.wandle("mp4", gross, qualitaet="klein")), (480, 720))
        self.assertEqual(self.mass(self.wandle("mp4", gross, qualitaet="beste")), (640, 960))

    def test_kopie_ohne_neukodierung(self) -> None:
        def pakete(pfad: Path) -> bytes:
            return ffmpeg("-i", pfad, "-map", "0:v", "-c", "copy", "-bsf:v", "h264_mp4toannexb", "-f", "h264", "-")
        self.assertEqual(pakete(self.wandle("mkv", ende=2.0)), pakete(Q))
        self.assertNotEqual(pakete(self.wandle("mkv", qualitaet="klein")), pakete(Q))


class LeereSpuren(unittest.TestCase):
    def test_encoder_geht_nicht_auf(self) -> None:
        """Lehnt die Grafikkarte das Bild ab, etwa weil es ihr zu klein ist, muss der Prozessor übernehmen: Leer ist der Abschnitt dann nicht."""
        zu_klein = """[h264_nvenc @ 0x1] InitializeEncoder failed: invalid param (8): Frame Dimension less than the minimum supported value.
[vost#0:0/h264_nvenc @ 0x2] Error while opening encoder - maybe incorrect parameters such as bit_rate, rate, width or height.
[vost#0:0/h264_nvenc @ 0x2] Could not open encoder before EOF
[aost#0:1/aac @ 0x3] Could not open encoder before EOF"""
        self.assertEqual(umwandler._leere_spuren(zu_klein), [])
        self.assertEqual(umwandler._leere_spuren("[vost#0:0/libx264 @ 0x2] Could not open encoder before EOF"), ["v"])
        self.assertEqual(umwandler._leere_spuren("[aost#0:1/aac @ 0x3] Could not open encoder before EOF"), ["a"])


class Schnitt(Basis):
    def test_auf_das_bild_genau(self) -> None:
        for format in ("mp4", "webm", "avi"):
            with self.subTest(format):
                self.assertAlmostEqual(bilder(self.wandle(format, anfang=0.5, ende=1.3)), 24, delta=1)

    def test_ausschnitte(self) -> None:
        for name, mass in (("original", (320, 180)), ("quadrat", (180, 180)), ("hochkant", (100, 180)),
                           ("klassisch", (240, 180))):
            with self.subTest(name):
                self.assertEqual(self.mass(self.wandle("mp4", ausschnitt=name, ende=0.2)), mass)
        self.assertEqual(self.mass(self.wandle("gif", ausschnitt="quadrat", ende=0.2)), (180, 180))

    def test_ausschnitt_liegt_mittig(self) -> None:
        streifen = self.t / "s.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=black:s=320x180:d=0.2,drawbox=x=70:w=180:h=180:color=white:t=fill",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", streifen)
        grau = ffmpeg("-i", self.wandle("mp4", streifen, ausschnitt="quadrat"), "-frames:v", "1", "-f", "rawvideo",
                      "-pix_fmt", "gray", "-")
        self.assertGreater(min(grau), 200)


class Lage(Basis):
    """Der verschobene Ausschnitt, verglichen mit dem von Hand zugeschnittenen Bild der Quelle."""
    STEHT = ["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=1,trim=end_frame=1,loop=59:1,setpts=N/30/TB"]  # 2 s dasselbe Bild

    def setUp(self) -> None:
        super().setUp()
        self.quellbilder: dict[tuple[Path, str], bytes] = {}  # für alle Formate dieselben

    def grau(self, pfad: Path, filter_: str) -> bytes:
        return ffmpeg("-i", pfad, "-map", "0:v", "-vf", filter_, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-")

    def vergleiche(self, ergebnis: Path, quelle: Path, ganz: str, breite: int, hoehe: int, x: int, y: int) -> None:
        self.assertEqual(self.mass(ergebnis) if ergebnis.suffix != ".png" else (breite, hoehe), (breite, hoehe))
        ist = self.grau(ergebnis, f"scale={breite}:{hoehe}")

        def abstand(dx: int, dy: int) -> float:
            art = quelle, f"{ganz}crop={breite}:{hoehe}:{x + dx}:{y + dy}"
            soll = self.quellbilder[art] = self.quellbilder.get(art) or self.grau(*art)
            self.assertEqual(len(ist), len(soll))
            return sum(abs(a - b) for a, b in zip(ist, soll)) / len(ist)
        hier = abstand(0, 0)
        self.assertLess(hier, 6)
        stelle, ende = (x, 320 - breite) if self.quer else (y, 320 - hoehe)
        for daneben in (-4, 4):  # so genau stimmt die Stelle
            if 0 <= stelle + daneben <= ende:
                self.assertGreater(abstand(daneben, 0) if self.quer else abstand(0, daneben), hier)

    def test_mitte_bleibt_wie_sie_war(self) -> None:
        info = {"breite": 321, "hoehe": 181, "sar": 1.0, "fps": 30.0}
        for ausschnitt, filter_ in (("original", "crop=320:180"), ("quadrat", "crop=180:180"), ("hochkant", "crop=100:180"), ("klassisch", "crop=240:180")):
            a = Auftrag("1", Q, self.ziel, "x", "mp4", ausschnitt=ausschnitt)
            self.assertEqual(umwandler._zuschnitt(a, info)[0], [filter_])
            self.assertEqual(umwandler._bildfilter(a, info), [filter_, "format=yuv420p"])
        a = Auftrag("1", Q, self.ziel, "x", "mp4", ausschnitt="original", lage=0.0)  # nichts zu verschieben
        self.assertEqual(umwandler._zuschnitt(a, info)[0], ["crop=320:180"])
        a = Auftrag("1", Q, self.ziel, "x", "mp4", ausschnitt="klassisch", lage=0.0)
        self.assertEqual(umwandler._zuschnitt(a, {**info, "breite": 241, "hoehe": 180})[0], ["crop=240:180"])
        for lage, x in ((0.0, 0), (0.25, 36), (1.0, 140)):
            a = Auftrag("1", Q, self.ziel, "x", "mp4", ausschnitt="quadrat", lage=lage)
            self.assertEqual(umwandler._zuschnitt(a, info)[0], [f"crop=180:180:x={x}"])
            self.assertEqual(umwandler._zuschnitt(a, {**info, "breite": 180, "hoehe": 321})[0], [f"crop=180:180:y={x}"])

    def test_bildpunkte(self) -> None:
        quer, anamorph, gedreht = self.t / "quer.mp4", self.t / "anamorph.mp4", self.t / "gedreht.mp4"
        kodiert = ["-c:v", "libx264", "-qp", "10", "-pix_fmt", "yuv420p"]
        ffmpeg(*self.STEHT, *sinus(2), *kodiert, "-c:a", "aac", quer)
        ffmpeg(*self.STEHT, *sinus(2), "-vf", "scale=160:180,setsar=2", *kodiert, "-c:a", "aac", anamorph)
        ffmpeg("-display_rotation", "90", "-i", quer, "-c", "copy", gedreht)
        stuecke = {"stuecke": ((0.2, 0.7), (1.2, 1.6)), "tempo": 2}
        for name, quelle, ganz, self.quer, faelle in (
                ("quer", quer, "", True, (("quadrat", 0.0, 180, 180, 0), ("hochkant", 1.0, 100, 180, 220), ("klassisch", 0.25, 240, 180, 20))),
                ("anamorph", anamorph, "scale=320:180,setsar=1,", True, (("quadrat", 0.8, 180, 180, 112),)),
                ("gedreht", gedreht, "", False, (("quadrat", 0.2, 180, 180, 28), ("klassisch", 1.0, 180, 134, 186)))):
            for ausschnitt, lage, breite, hoehe, stelle in faelle:
                ort = (stelle, 0) if self.quer else (0, stelle)
                for format, werte in (("mp4", {}), ("mp4", stuecke), ("webm", {"groesse": 10}), ("gif", {}), ("mp4", {"blende": True, "ende": 1.0}), ("png", {})):
                    with self.subTest(name, ausschnitt=ausschnitt, format=format, **werte):
                        if format == "png":
                            self.nummer += 1
                            self.u.halte_fest(Auftrag(str(self.nummer), quelle, self.ziel, "b", "png", anfang=0.5, ausschnitt=ausschnitt, lage=lage))
                            pfad = self.ende(str(self.nummer))[1]["pfad"]
                        else:
                            pfad = self.wandle(format, quelle, ausschnitt=ausschnitt, lage=lage, qualitaet="beste", **werte)
                        if "blende" in werte:
                            mitte = self.t / "mitte.png"
                            ffmpeg("-ss", "0.5", "-i", pfad, "-frames:v", "1", mitte)
                            pfad = mitte
                        self.vergleiche(pfad, quelle, ganz, breite, hoehe, *ort)

    def test_falsche_lage(self) -> None:
        for falsch in (-0.1, 1.1, float("nan")):
            self.assertEqual(self.scheitert("mp4", ausschnitt="quadrat", lage=falsch), "Das Umwandeln ist nicht gelungen.")


class Blende(Basis):
    """Weiß und ein gleichmäßiger Ton: Helligkeit und Pegel sind dann genau der Verlauf der Blende."""
    weiss: Path  # 4 s, 160x90, 30 fps
    TON = 4096  # Spitze von `sinus`

    @classmethod
    def setUpClass(cls) -> None:
        cls.weiss = Path(_ordner.name) / "weiss.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=white:s=160x90:r=30:d=4", *sinus(4), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", cls.weiss)

    def hell(self, pfad: Path) -> list[int]:
        """Je Hundertstelsekunde die Helligkeit; durchsichtig zählt als Fehler."""
        roh = ffmpeg("-i", pfad, "-map", "0:v", "-vf", "fps=100:round=down,scale=2:2", "-f", "rawvideo", "-pix_fmt", "rgba", "-")
        self.assertGreater(min(roh[3::4]), 250)
        return list(roh[::16])

    def pegel(self, pfad: Path) -> list[int]:
        """Je Hundertstelsekunde die Spitze."""
        werte = array("h", ffmpeg("-i", pfad, "-map", "0:a", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"))
        return [max(map(abs, werte[i:i + 480])) for i in range(0, len(werte), 480)]

    def pruefe_verlauf(self, werte: list[int], voll: float, dauer: float, weich: float, spiel: float) -> None:
        self.assertAlmostEqual(len(werte) / 100, dauer, delta=0.07)
        self.assertLess(werte[0], voll * 0.1)
        self.assertLess(min(werte[round(dauer * 100) - 3:]), voll * 0.1)
        for i, wert in enumerate(werte[:round(dauer * 100)]):
            zeit = i / 100
            soll = [max(0.0, min(1.0, (zeit + d) / weich, (dauer - zeit + d) / weich)) for d in (-spiel, spiel)]
            self.assertGreaterEqual(wert / voll, soll[0] - 0.06, zeit)
            self.assertLessEqual(wert / voll, soll[1] + 0.09, zeit)

    def test_verlauf_in_allen_formaten(self) -> None:
        zwei = ((0.5, 1.5), (2.7, 3.5))
        for format, dauer, werte in ([(f, 4.0, {}) for f in CODECS]
                                     + [("mp4", 3.6, {"stuecke": zwei, "tempo": 0.5}), ("webm", 0.9, {"stuecke": zwei, "tempo": 2}), ("gif", 1.8, {"stuecke": zwei}),
                                        ("mp3", 1.8, {"stuecke": zwei}), ("mp4", 0.5, {"anfang": 1.0, "ende": 1.5}), ("mp4", 2.0, {"tempo": 2, "groesse": 10}),
                                        ("mkv", 1.0, {"anfang": 3.0, "lautstaerke": 50}), ("mp4", 4.0, {"qualitaet": "klein"})]):
            with self.subTest(format, **werte):
                pfad = self.wandle(format, self.weiss, **{"qualitaet": "beste", "blende": True, **werte})
                weich = min(0.5, dauer / 3)
                if format in umwandler.VIDEO:
                    self.pruefe_verlauf(self.hell(pfad), 255, dauer, weich, 0.09)
                self.assertEqual(umwandler.lies(pfad)["ton"], format != "gif")
                if format != "gif":
                    self.pruefe_verlauf(self.pegel(pfad), self.TON * werte.get("lautstaerke", 100) / 100, dauer, weich, 0.07)

    def test_stehendes_bild(self) -> None:
        """Kommt in der Quelle sekundenlang kein neues Bild, blendet es trotzdem."""
        steht = self.t / "steht.mkv"
        ffmpeg("-i", self.weiss, "-vf", "select='eq(n,0)+eq(n,45)'", "-fps_mode", "vfr", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy", steht)
        self.assertEqual(bilder(steht), 2)
        self.pruefe_verlauf(self.hell(self.wandle("mp4", steht, blende=True)), 255, 4.0, 0.5, 0.09)

    def test_voller_farbbereich_wird_ganz_schwarz(self) -> None:
        voll = self.t / "voll.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=white:s=160x90:r=30:d=2", "-vf", "scale=out_range=pc,format=yuvj420p", "-c:v", "libx264", voll)
        self.assertEqual(umwandler._untersuche(voll)["farbe"][0], "pc")
        werte = self.hell(self.wandle("mp4", voll, blende=True))
        self.assertLess(max(werte[0], werte[-1]), 4)
        self.assertGreater(werte[100], 250)

    def test_ganz_schwarz_auch_bei_krummer_laenge(self) -> None:
        """Beginn und Länge der Blende liegen hier zwischen zwei Bildern; das letzte bleibt stehen und darf nicht grau sein."""
        for stuecke in (((0.6, 0.9), (0.95, 1.35), (1.6, 1.95)), ((0.5, 0.95), (1.2, 1.45)), ((0.3, 0.5), (1.0, 1.35))):
            with self.subTest(stuecke):
                self.assertLess(self.hell(self.wandle("mp4", self.weiss, blende=True, stuecke=stuecke, qualitaet="beste"))[-1], 5)

    def test_ohne_ton_und_ohne_bild(self) -> None:
        pfad = self.wandle("mp4", STUMM, blende=True)
        self.assertFalse(umwandler.lies(pfad)["ton"])
        self.assertLess(self.hell(pfad)[0], 5)
        self.pruefe_verlauf(self.pegel(self.wandle("wav", TONDATEI, blende=True)), self.TON, 2.0, 0.5, 0.02)
        self.assertFalse(umwandler.lies(self.wandle("mp4", self.weiss, blende=True, lautstaerke=0))["ton"])

    def test_wird_nie_nur_kopiert(self) -> None:
        kopien = []
        echt = umwandler._kopierbar
        with mock.patch.object(umwandler, "_kopierbar", side_effect=lambda *a: kopien.append(echt(*a)) or kopien[-1]):
            for werte in ({}, {"blende": True}, {"blende": True, "groesse": 10}):
                self.wandle("mp4", **werte)
        self.assertEqual(kopien, [True, False, False])


class Lautstaerke(Basis):
    def test_gemessen(self) -> None:
        original = spitze(TONDATEI)
        self.assertAlmostEqual(spitze(self.wandle("wav", TONDATEI, lautstaerke=50)) / original, 0.5, delta=0.02)
        self.assertAlmostEqual(spitze(self.wandle("flac", TONDATEI, lautstaerke=150)) / original, 1.5, delta=0.03)
        self.assertEqual(spitze(self.wandle("wav", TONDATEI, lautstaerke=0)), 0)
        self.assertIsNone(umwandler.lies(self.wandle("mp4", lautstaerke=0, ende=0.3))["ton_codec"])

    def test_kein_uebersteuern(self) -> None:
        laut = self.t / "laut.wav"
        ffmpeg(*sinus(1), "-af", "volume=7.5", laut)  # Spitze etwa 0,94
        self.assertLess(spitze(self.wandle("wav", laut, lautstaerke=150)), 0.97)


    def test_heruntermischen_uebersteuert_nicht(self) -> None:
        """Surround und zwei gleiche Spuren ergeben zusammen mehr als voll. FFmpeg rechnet mit Kommazahlen und ließe es dabei."""
        surround, stereo = self.t / "surround.mkv", self.t / "stereo.mkv"
        for datei, kanaele, laut in ((surround, 6, 0.9), (stereo, 2, 0.8)):
            ton = "|".join([f"{laut}*sin(2*PI*440*t)"] * kanaele)
            ffmpeg(*bild("320x180", 2), "-f", "lavfi", "-i", f"aevalsrc='{ton}':c={'5.1' if kanaele == 6 else 'stereo'}:s=48000:d=2", "-c:v", "libx264",
                   "-pix_fmt", "yuv420p", "-c:a", "flac", datei)

        def spitze_genau(pfad: Path) -> float:  # als Kommazahl, sonst schnitte schon das Lesen ab
            werte = array("f", ffmpeg("-i", pfad, "-map", "0:a", "-f", "f32le", "-"))
            return max(map(abs, werte[len(werte) // 4: -len(werte) // 4]))
        for format, werte in (("mp4", {}), ("webm", {}), ("ogg", {}), ("mp3", {"lautstaerke": 150}), ("opus", {"lautstaerke": 50}), ("mkv", {"tempo": 2})):
            with self.subTest(format, **werte):
                self.assertAlmostEqual(spitze_genau(self.wandle(format, surround, **werte)), 0.95, delta=0.05)
        self.assertAlmostEqual(spitze_genau(self.wandle("wav", surround)), 0.9, delta=0.02)  # behält alle Kanäle
        self.assertAlmostEqual(spitze_genau(self.wandle("opus", stereo)), 0.8, delta=0.05)
        echt = umwandler._plane
        with mock.patch.object(umwandler, "_plane", lambda *a: replace(echt(*a), ton=48_000)):  # eine Spur statt zwei
            for quelle, soll in ((surround, 0.95), (stereo, 0.8)):
                self.assertAlmostEqual(spitze_genau(self.wandle("webm", quelle, groesse=10, qualitaet="klein")), soll, delta=0.05)
            self.assertAlmostEqual(spitze_genau(self.wandle("webm", Q, groesse=10, qualitaet="klein")), 0.125, delta=0.02)  # schon mono


    def test_seltene_anordnungen(self) -> None:
        """FFmpeg mischt sie nicht selbst auf Stereo, und FLAC fasst höchstens acht Kanäle. Verloren geht trotzdem kein Kanal."""
        def pegel(pfad: Path) -> list[list[float]]:
            """Je Spur der Anteil jedes Tons; Kanal n der Quelle spielt (n+1)*400 Hz."""
            zahl = int(umwandler._untersuche(pfad)["kanaele"])
            werte = array("f", ffmpeg("-i", pfad, "-map", "0:a", "-ar", "48000", "-f", "f32le", "-"))
            spuren = [werte[k::zahl][12000:36000] for k in range(zahl)]
            return [[2 * abs(sum(w * complex(math.cos(x := 2 * math.pi * f * i / 48000), math.sin(x)) for i, w in enumerate(spur))) / len(spur)
                     for f in range(400, 400 * (min(kanaele, 4) + 1), 400)] for spur in spuren]
        for anordnung, kanaele, links, rechts in (("FL+FC", 2, (1, 0.71), (0, 0.71)), ("SL+SR", 2, (1, 0), (0, 1)), ("FL+LFE", 2, (1, 0), (1, 0)), ("FR+FC", 2, (0, 0.71), (1, 0.71)),
                                                  ("ambisonic 1", 4, (0.5, 0.5, 0, 0), (0.5, -0.5, 0, 0)), ("9c", 9, (1 / 3,) * 4, (1 / 3,) * 4), ("7.1.2", 10, None, None)):
            quelle = self.t / f"{anordnung}.mkv"
            ton = "|".join(f"0.1*sin(2*PI*{400 * (n + 1)}*t)" for n in range(kanaele))
            ffmpeg(*bild("64x64", 1), "-f", "lavfi", "-i", f"aevalsrc='{ton}':s=48000:d=1" + f":c={anordnung}" * (kanaele != 9), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                   *({2: ["-c:a", "flac"], 4: ["-c:a", "libopus", "-mapping_family", "2", "-b:a", "512k"]}.get(kanaele) or ["-c:a", "pcm_s16le"]), quelle)
            for format, werte in (("mp4", {}), ("mp3", {"lautstaerke": 150}), ("flac", {}), ("wav", {}), ("webm", {"tempo": 2}), ("mp4", {"quellen": (quelle, quelle)})):
                with self.subTest(anordnung, format=format, **werte):
                    pfad = self.wandle(format, quelle, **werte)
                    if format == "wav" or format == "flac" and kanaele <= 8:
                        self.assertEqual(umwandler._untersuche(pfad)["kanaele"], kanaele)
                    elif links is None or werte.get("tempo"):  # zehn Kanäle kennt neueres FFmpeg selbst und mischt sie anders
                        self.assertEqual(umwandler._untersuche(pfad)["kanaele"], 2)
                    else:
                        laut = werte.get("lautstaerke", 100) / 1000
                        for ist, soll in zip(pegel(pfad), (links, rechts)):
                            for i, s in zip(ist, soll):
                                self.assertAlmostEqual(i / laut, abs(s), delta=0.06)


class Quellen(Basis):
    def test_krumm_zehn_bit_mehrere_tonspuren_gedreht(self) -> None:
        quer = self.t / "krumm.mkv"
        ffmpeg(*bild("321x181", 0.5), *sinus(0.5), *sinus(0.5), "-map", "0", "-map", "1", "-map", "2", "-c:v",
               "libx264", "-pix_fmt", "yuv444p10le", "-c:a:0", "libopus", "-c:a:1", "aac", quer)
        aus = umwandler._untersuche(self.wandle("mp4", quer))
        self.assertEqual((aus["breite"], aus["hoehe"], aus["yuv420p"]), (320, 180, True))
        self.assertEqual(umwandler.lies(quer)["ton_codec"], "opus")
        gedreht = self.t / "handy.mp4"
        ffmpeg("-display_rotation", "90", "-i", Q, "-c", "copy", gedreht)
        self.assertEqual(self.mass(gedreht), (180, 320))
        ergebnis = self.wandle("mp4", gedreht)
        self.assertEqual(self.mass(ergebnis), (180, 320))
        self.assertEqual(umwandler._untersuche(ergebnis)["drehung"], 0)

    def test_ein_bis_drei_bilder(self) -> None:
        """Ist die Bildrate des Ergebnisses kleiner, rundet FFmpeg so kurze Clips sonst auf null Bilder ab."""
        for rate, anzahl in ((30, 1), (60, 1), (60, 2), (60, 3)):
            for ton in ([], sinus(anzahl / rate)):
                kurz = self.t / f"kurz{rate}_{anzahl}_{len(ton)}.mp4"
                ffmpeg(*bild("320x180", 1, rate), *ton, "-frames:v", anzahl, "-c:v", "libx264", "-pix_fmt", "yuv420p", kurz)
                for format, werte in (("gif", {}), ("gif", {"qualitaet": "beste"}), ("gif", {"tempo": 2}), ("gif", {"qualitaet": "klein", "tempo": 2, "blende": True}),
                                      ("avi", {"tempo": 2}), ("mp4", {"tempo": 2})):
                    with self.subTest(rate=rate, anzahl=anzahl, ton=bool(ton), format=format, **werte):
                        self.assertGreaterEqual(bilder(self.wandle(format, kurz, **werte)), 1)
        for laenge in (0.02, 0.04):  # dasselbe als Schnitt aus einem langen Clip
            self.assertGreaterEqual(bilder(self.wandle("gif", anfang=1.0, ende=1.0 + laenge)), 1)

    def test_kurzer_clip_mit_kleinerer_bildrate(self) -> None:
        info = {**umwandler._untersuche(Q), "fps": 60.0, "tbr": 60.0, "laenge": 1 / 60}
        a, plan = Auftrag(id="1", quelle=Q, ordner=self.ziel, stamm="a", format="mp4", groesse=10), umwandler._Plan(0, 320, 180, 15, 100_000, 0)
        kurz = self.t / "kurz.mp4"
        ffmpeg(*bild("320x180", 1, 60), "-frames:v", 1, "-vf", ",".join(umwandler._bildfilter(a, info, plan)), "-c:v", "libx264", kurz)
        self.assertEqual(bilder(kurz), 1)

    def test_bild_steht_bis_der_ton_endet(self) -> None:
        """Hört das Bild vor dem Ton auf, bleibt das letzte stehen, wie beim Ansehen und beim Zusammenfügen."""
        lang = self.t / "lang.mkv"
        ffmpeg(*bild("320x180", 1), *sinus(3), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", lang)

        def bildende(pfad: Path) -> float:
            zeilen = [z.split(",") for z in ffmpeg("-i", pfad, "-map", "0:v", "-fps_mode", "passthrough", "-f", "framecrc", "-").decode().splitlines()]
            takt = next(z[0] for z in zeilen if z[0].startswith("#tb")).split()[-1].split("/")
            return max(int(z[2]) for z in zeilen if not z[0].startswith("#")) * int(takt[0]) / int(takt[1])
        for format, werte in (("mp4", {"qualitaet": "klein"}), ("webm", {}), ("avi", {}), ("gif", {}), ("mov", {"groesse": 10, "qualitaet": "klein"}),
                              ("mp4", {"anfang": 0.5}), ("mkv", {"ausschnitt": "quadrat"})):
            with self.subTest(format, **werte):
                self.assertAlmostEqual(bildende(self.wandle(format, lang, **werte)), 3.0 - werte.get("anfang", 0), delta=0.12)
        # Kopiert wird weiter, ohne neu zu kodieren
        self.assertAlmostEqual(bildende(self.wandle("mov", lang)), 1.0, delta=0.12)
        # Nennt der Kopf nur eine zu lange Dauer, gibt es nichts festzuhalten
        info = {**umwandler._untersuche(Q), "dauer": 60.0}
        self.assertFalse(umwandler._bild_endet_frueh(Q, info))

    def test_abschnitt_hinter_dem_letzten_bild(self) -> None:
        """Beginnt der Schnitt erst, wenn das letzte Bild schon steht, ist es auch im Ergebnis zu sehen, etwa bei Musik mit Standbild."""
        for name, anzahl in (("einzeln", 1), ("eine Sekunde", 30)):
            quelle = self.t / f"{name}.mp4"
            ffmpeg("-f", "lavfi", "-i", f"color=gray:s=320x180:r=30:d={anzahl / 30}", *sinus(3), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                   "-c:a", "aac", quelle)
            for format, werte in (("mp4", {}), ("gif", {}), ("avi", {}), ("mkv", {"blende": True}), ("webm", {"tempo": 2}), ("mov", {"groesse": 10, "qualitaet": "klein"}),
                                  ("mp4", {"stuecke": ((1.5, 2.0), (2.5, 3.0))})):
                with self.subTest(name, format=format, **werte):
                    pfad = self.wandle(format, quelle, **({"anfang": 2.0} | werte if "stuecke" not in werte else werte))
                    roh = ffmpeg("-i", pfad, "-vf", "fps=30,scale=1:1,format=gray", "-f", "rawvideo", "-")
                    self.assertAlmostEqual(len(roh) / 30, 1 / werte.get("tempo", 1), delta=0.1)
                    self.assertAlmostEqual(roh[len(roh) // 2], 126, delta=6)

    def test_bild_beginnt_spaeter(self) -> None:
        """Vor dem ersten Bild gibt es schon Ton. Er darf beim Schneiden nicht fehlen, und das Bild nicht über das Ende hinaus stehen."""
        quelle = self.t / "spaet.mkv"
        ffmpeg("-itsoffset", "0.7", *bild("320x180", 2.3), *sinus(3), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
        for werte, dauer, erstes in (({"ende": 2.0}, 2.0, 0.7), ({"anfang": 0.3}, 2.7, 0.4), ({"anfang": 0.3, "ende": 2.0}, 1.7, 0.4),
                                     ({"stuecke": ((0.2, 0.6), (1.0, 2.0))}, 1.4, 0.4)):
            for format in ("mp4", "avi", "mkv", "mp3", "flac"):
                with self.subTest(format, **werte):
                    pfad = self.wandle(format, quelle, **werte)
                    ton = array("f", ffmpeg("-i", pfad, "-map", "0:a", "-af", "aresample=async=1:first_pts=0", "-ar", "48000", "-ac", "1", "-f", "f32le", "-"))
                    self.assertAlmostEqual(len(ton) / 48000, dauer, delta=0.1)
                    self.assertGreater(max(ton[4800:12000]), 0.05)  # nicht mit Stille gefüllt
                    if format in umwandler.VIDEO:
                        zeilen = [z.split(",") for z in ffmpeg("-i", pfad, "-map", "0:v", "-vf", "settb=1/1000", "-fps_mode", "passthrough", "-enc_time_base", "1/1000",
                                                               "-f", "framecrc", "-").decode().splitlines() if not z.startswith("#")]
                        self.assertAlmostEqual(int(zeilen[-1][2]) / 1000, dauer, delta=0.09)
                        if format != "avi":  # dort füllt FFmpeg den Anfang mit dem ersten Bild
                            self.assertAlmostEqual(int(zeilen[0][2]) / 1000, erstes, delta=0.09)

    def spurenden(self, pfad: Path) -> dict[str, float]:
        """Wann das letzte Paket von Bild und Ton endet."""
        enden = {}
        for spur in "va":
            zeilen = ffmpeg("-i", pfad, "-map", f"0:{spur}?", "-c", "copy", "-f", "framecrc", "-").decode().splitlines()
            takt = next((z.split()[-1].split("/") for z in zeilen if z.startswith("#tb")), None)
            if takt:
                enden[spur] = max(int(z.split(",")[2]) + int(z.split(",")[3]) for z in zeilen if not z.startswith("#")) * int(takt[0]) / int(takt[1])
        return enden

    def test_nichts_von_hinter_dem_ende(self) -> None:
        """„-t“ zählt je Spur ab ihrem ersten Bild oder Ton. Beginnt sie erst nach dem Schnitt, lief sie um so viel über das Ende hinaus."""
        quelle = self.t / "tonspaet.mp4"
        ffmpeg(*bild("160x90", 3, 10), "-itsoffset", "0.5", *sinus(2.5), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
        for format, werte in (("mp4", {}), ("mkv", {"groesse": 10, "qualitaet": "klein"}), ("webm", {}), ("avi", {})):
            with self.subTest(format, **werte):
                pfad = self.wandle(format, quelle, anfang=0.03, ende=1.0, **werte)
                self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 0.97, delta=0.14)
                if format != "avi":  # dort füllt FFmpeg den Anfang auf
                    self.assertEqual(bilder(pfad), 9)  # von 0,1 bis 0,9; das bei 1,0 läge schon hinter dem Ende
        # Beginnt der Ton erst hinter dem Ende, gehört er gar nicht dazu
        self.assertEqual(self.scheitert("mp3", quelle, anfang=0.0, ende=0.3), umwandler._OHNE_TON)

    def test_kurz_vor_einem_schluesselbild(self) -> None:
        """Bilder zwischen zwei Bildgruppen hängen von beiden ab. FFmpeg springt in MP4 trotzdem zur zweiten, und die ersten Bilder fehlen."""
        quelle = Path(_ordner.name) / "offen.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=black:s=160x90:r=24:d=2,format=yuv420p,geq=lum=16+N*4:cb=128:cr=128", "-c:v", "libx264", "-x264-params",
               "open-gop=1:keyint=12:min-keyint=12:scenecut=0:bframes=3:b-adapt=0", quelle)

        def grau(pfad: Path) -> list[int]:
            return list(ffmpeg("-i", pfad, "-vf", "scale=1:1,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"))
        soll = grau(quelle)
        for bild_ in (9, 10, 11, 12, 22):
            with self.subTest(bild_):
                pfad = self.wandle("mp4", quelle, anfang=bild_ / 24, ende=(bild_ + 6) / 24, qualitaet="beste")
                ist = grau(pfad)
                self.assertEqual(len(ist), 6)
                self.assertAlmostEqual(ist[0], soll[bild_], delta=1.5)
                bildschirm = umwandler._halte_fest(Auftrag("x", quelle, self.ziel, "aus", "png", anfang=(bild_ + 0.5) / 24))
                self.assertAlmostEqual(grau(bildschirm)[0], soll[bild_], delta=1.5)

    def test_standbild_an_der_schnittkante(self) -> None:
        """Kommt ein lange stehendes Bild kurz vor dem Ende, brachte es seine ganze Dauer mit: Aus einer Sekunde wurden sechs. Kurz vor dem
        Anfang fehlte es, bis das nächste kam."""
        quelle = self.t / "steht.mp4"
        ffmpeg(*bild("160x90", 8, 60), *sinus(8), "-vf", "select='lt(n,60)+gte(n,360)'", "-fps_mode", "vfr", "-c:v", "libx264", "-bf", "0", "-pix_fmt", "yuv420p",
               "-c:a", "aac", quelle)
        for format, werte in (("mp4", {}), ("mkv", {"groesse": 10, "qualitaet": "klein"}), ("gif", {}), ("webm", {})):
            with self.subTest(format, **werte):
                self.assertAlmostEqual(umwandler.lies(self.wandle(format, quelle, ende=1.0, **werte))["dauer"], 1.0, delta=0.07)
        zeilen = ffmpeg("-i", self.wandle("mp4", quelle, anfang=0.995, ende=7.0), "-map", "0:v", "-c", "copy", "-f", "framecrc", "-").decode().splitlines()
        self.assertEqual(min(int(z.split(",")[2]) for z in zeilen if not z.startswith("#")), 0)

    def test_letzte_bilder_bei_wechselnder_bildrate(self) -> None:
        """Mit B-Bildern rechnete FFmpeg die Länge zu kurz, wenn am Ende einzelne Bilder lange stehen, und sie fehlten beim Abspielen."""
        quelle, stellen = self.t / "einzeln.mp4", (0, 3, 20, 45, 50, 90, 130, 180, 200, 230)
        ffmpeg(*bild("160x90", 4, 60), "-vf", f"select='{'+'.join(f'eq(n,{n})' for n in stellen)}'", "-fps_mode", "vfr", "-c:v", "libx264", "-bf", "0",
               "-pix_fmt", "yuv420p", quelle)
        soll = self.spurenden(quelle)["v"]
        for format, werte in (("mp4", {"qualitaet": "klein"}), ("mov", {"ausschnitt": "quadrat", "qualitaet": "beste"}), ("mp4", {"groesse": 10, "qualitaet": "klein"})):
            with self.subTest(format, **werte):
                pfad = self.wandle(format, quelle, **werte)
                self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], soll, delta=0.03)
                self.assertEqual(bilder(pfad), len(stellen))
        gleich = umwandler._untersuche(Q)
        self.assertNotIn("-bf", umwandler._videoteil(Auftrag("1", Q, self.ziel, "x", "mp4"), gleich, ""))  # sonst bleiben B-Bilder, sie sparen Platz

    def test_luecke_mitten_im_clip(self) -> None:
        """Nach einer Unterbrechung (UAC-Abfrage, andere Auflösung) hat ein Clip von Clipsel selbst eine Naht. Ohne B-Bilder würde er deshalb
        ein Fünftel größer, obwohl am Ende alles gleichmäßig läuft."""
        quelle = self.t / "naht.mp4"
        ffmpeg(*bild("160x90", 6, 60), *sinus(6), "-vf", "select='lt(n,120)+gte(n,150)'", "-fps_mode", "vfr", "-c:v", "libx264", "-bf", "0", "-pix_fmt", "yuv420p",
               "-c:a", "aac", quelle)

        def zeiten(pfad: Path) -> list[float]:
            text = ffmpeg("-i", pfad, "-map", "0:v", "-fps_mode", "passthrough", "-enc_time_base", "1:1000", "-f", "framecrc", "-").decode()
            return [int(z.split(",")[2]) / 1000 for z in text.splitlines() if not z.startswith("#")]
        soll = zeiten(quelle)
        for format, werte in (("mp4", {}), ("mov", {"ende": 4.0}), ("mp4", {"groesse": 10})):
            with self.subTest(format, **werte):
                pfad = self.wandle(format, quelle, qualitaet="klein", **werte)
                b_bilder = ffmpeg("-i", pfad, "-map", "0:v", "-vf", "select='eq(pict_type,B)'", "-fps_mode", "passthrough", "-f", "framecrc", "-")
                self.assertIn(b"\n0, ", b_bilder)
                erwartet = [z for z in soll if z < werte.get("ende", 9) - 0.001]
                ist = zeiten(pfad)
                self.assertEqual(len(ist), len(erwartet))
                self.assertLess(max(abs(a - b) for a, b in zip(ist, erwartet)), 0.003)
                self.assertAlmostEqual(self.spurenden(pfad)["v"], erwartet[-1] + 1 / 60, delta=0.02)
        with self.subTest("Lücke am Ende"):  # dort zählt sie
            self.assertTrue(umwandler._lueckig(quelle, umwandler._untersuche(quelle), 2.6))

    def test_avi_ton_mit_jeder_abtastrate(self) -> None:
        """Passt ein MP3-Paket nicht in einen Block von AVI, zählt es doppelt: Der Ton lief halb so schnell und mit Lücken."""
        for rate in (16000, 22050, 32000, 44100):
            quelle = self.t / f"ton{rate}.mkv"
            ffmpeg(*bild("160x90", 1), "-f", "lavfi", "-i", f"sine=r={rate}:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "flac", quelle)
            with self.subTest(rate):
                self.assertAlmostEqual(self.spurenden(self.wandle("avi", quelle, qualitaet="beste"))["a"], 1.0, delta=0.09)

    def test_ohne_ton_im_abschnitt(self) -> None:
        """AVI bekam eine leere Spur, die kein Abspieler lesen kann, und FLAC galt mit null Sekunden als fertig."""
        quelle = self.t / "tonkurz.mp4"
        ffmpeg(*bild("160x90", 3), *sinus(1), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
        for werte in ({"anfang": 2.0}, {"anfang": 1.5, "ende": 2.5}):
            with self.subTest(**werte):
                pfad = self.wandle("avi", quelle, **werte)
                lauf = subprocess.run(["ffmpeg", "-v", "error", "-i", str(pfad), "-map", "0:a", "-f", "null", "-"], capture_output=True)
                self.assertEqual((lauf.returncode, lauf.stderr), (0, b""))
                self.assertGreaterEqual(self.spurenden(pfad)["a"], 0.09)
                self.assertEqual(self.scheitert("flac", quelle, **werte), umwandler._OHNE_TON)

    def test_farben_am_ende_eines_gif(self) -> None:
        """`palettegen` zählt nur, was wieder verschwindet: Das letzte Bild hatte die Farben des vorigen."""
        quelle = self.t / "farben.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=red:s=160x90:r=10:d=1", "-f", "lavfi", "-i", "color=blue:s=160x90:r=10:d=1", "-filter_complex", "[0][1]concat",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", quelle)
        for werte in ({}, {"tempo": 2}, {"stuecke": ((0.2, 0.6), (1.2, 1.8))}):
            with self.subTest(**werte):
                roh = ffmpeg("-i", self.wandle("gif", quelle, **werte), "-vf", "scale=1:1,format=rgb24", "-f", "rawvideo", "-")
                self.assertGreater(roh[0], 200)
                self.assertGreater(roh[-1], 200)

    def test_transportstrom_ohne_bildrate(self) -> None:
        """Wenige Bilder in großem Abstand: FFmpeg nennt keine Bildrate, und „-ss 0“ sprang am ersten Bild vorbei."""
        quelle = self.t / "wenige.ts"
        ffmpeg("-f", "lavfi", "-i", "color=black:s=64x64:r=120:d=1.3,geq=lum='40+80*T':cb=128:cr=128,select='eq(n,0)+eq(n,11)+eq(n,95)+eq(n,118)'", "-fps_mode", "passthrough",
               "-enc_time_base", "1/90000", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-bf", "2", "-g", "120", quelle)
        for zeit, soll in ((0.05, 40), (0.468, 40 + 80 * 11 / 120), (0.9, 40 + 80 * 95 / 120)):
            with self.subTest(zeit):
                self.nummer += 1
                self.u.halte_fest(Auftrag(str(self.nummer), quelle, self.ziel, "b", "png", anfang=zeit))
                art, daten = self.ende(str(self.nummer))
                self.assertEqual(art, "fertig", daten)
                self.assertAlmostEqual(ffmpeg("-i", daten["pfad"], "-vf", "scale=1:1,format=gray", "-f", "rawvideo", "-")[0], (soll - 16) * 255 / 219, delta=3)
        self.assertEqual(umwandler._bildrate({"fps": 0.0, "tbr": 0.0}), 60.0)
        kurz = self.t / "kurz.ts"
        ffmpeg("-f", "lavfi", "-i", "color=white:s=64x64:r=144:d=0.1,select='eq(n,0)+eq(n,9)'", *sinus(2), "-fps_mode", "passthrough", "-enc_time_base", "1/90000",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-bf", "0", "-c:a", "aac", kurz)
        for werte in ({"anfang": 1.0}, {"stuecke": ((0.5, 0.8), (1.0, 1.4))}):  # nur noch das stehende letzte Bild
            with self.subTest(**werte):
                self.assertGreater(bilder(self.wandle("mp4", kurz, **werte)), 20)

    def test_transportstrom_ganz_vor_dem_ersten_bild(self) -> None:
        quelle = self.t / "spaet.ts"
        ffmpeg("-itsoffset", "1.5", *bild("320x180", 1.5), *sinus(3), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
        self.assertEqual(self.scheitert("mp4", quelle, anfang=0.3, ende=1.0), umwandler._OHNE_BILD)
        self.assertAlmostEqual(umwandler.lies(self.wandle("mp4", quelle, anfang=0.5, ende=2.0))["dauer"], 1.5, delta=0.06)

    def test_ton_beginnt_spaeter(self) -> None:
        """AVI kennt für den Ton keinen späteren Beginn. Ohne Stille davor liefe er dem Bild voraus."""
        quelle = self.t / "tonspaet.mkv"
        ffmpeg(*bild("320x180", 2), "-itsoffset", "0.6", *sinus(1.4), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
        for format in ("mp4", "avi"):
            for werte, soll in (({}, 0.6), ({"anfang": 0.2}, 0.4), ({"lautstaerke": 50}, 0.6), ({"tempo": 2}, 0.3)):
                with self.subTest(format, **werte):
                    pfad = self.wandle(format, quelle, qualitaet="klein", **werte)
                    ton = array("f", ffmpeg("-i", pfad, "-map", "0:a", "-af", "aresample=async=1:first_pts=0", "-ar", "48000", "-ac", "1", "-f", "f32le", "-"))
                    self.assertAlmostEqual(next(i for i, v in enumerate(ton) if abs(v) > 0.03) / 48000, soll, delta=0.07)

    def test_transportstrom(self) -> None:
        """Dort springt FFmpeg nicht zum Schlüsselbild davor. Das letzte Bild ist trotzdem zu finden."""
        for name, bildzeit, soll in (("kurz", 1, True), ("gleich", 3, False)):
            quelle = self.t / f"{name}.ts"
            ffmpeg(*bild("320x180", bildzeit), *sinus(3), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
            info = umwandler._untersuche(quelle)
            self.assertAlmostEqual(umwandler._sichtbar_seit(quelle, info, info["dauer"]), bildzeit - 1 / 30, delta=0.025)  # gezählt wird ab dem Ton, der 21 ms früher beginnt
            self.assertEqual(umwandler._bild_endet_frueh(quelle, info), soll)

    def test_mitlesen_nur_mit_altem_ffmpeg(self) -> None:
        info = {"strom": True, "art": "video", "ton": True, "ton_index": 1, "video_index": 0}
        self.addCleanup(umwandler._vergisst_zeiten.cache_clear)
        for fassung, soll in (("4.4.2-0ubuntu0.22.04.1", True), ("6.1.1-3ubuntu5", True), ("n6.1", True), ("7.1.6-0+deb13u1", False), ("9.0.2-essentials_build-www.gyan.dev", False),
                              ("n9.1-70-g8012bd6348-20261231", False),
                              ("n10.0", False), ("N-118000-gabcdef", False), ("2026-12-28-git-d65878e7c9", False)):
            with self.subTest(fassung), mock.patch.object(umwandler.subprocess, "run", return_value=mock.Mock(stdout=f"ffmpeg version {fassung} Copyright".encode())):
                umwandler._vergisst_zeiten.cache_clear()
                self.assertEqual(bool(umwandler._mitlesen(info, True)), soll)

    def test_schnitt_aus_einem_transportstrom(self) -> None:
        """Nach dem Sprung mitten hinein fehlte das Bild bis zum nächsten Schlüsselbild, hinter dem letzten sogar ganz."""
        quelle = self.t / "lang.ts"
        ffmpeg("-f", "lavfi", "-i", "color=black:s=64x64:r=30:d=12,geq=lum='16+16*floor(T)':cb=128:cr=128", "-f", "lavfi", "-i",
               "aevalsrc='0.5*gte(t,6)*sin(2*PI*440*t)':s=48000:d=12", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "150", "-sc_threshold", "0", "-bf", "0", "-c:a", "aac", quelle)
        for format, werte, sekunden in (("mp4", {"anfang": 3.5, "ende": 7.0}, (3.6, 4.5, 6.9)), ("mkv", {"anfang": 11.2}, (11.3, 11.7)), ("avi", {"anfang": 3.5, "ende": 7.0}, (3.6, 6.9)),
                                        ("gif", {"anfang": 4.0, "ende": 7.0}, (4.2, 5.5)), ("webm", {"anfang": 3.5, "ende": 7.0, "tempo": 2}, (3.7, 6.7)),
                                        ("mp4", {"anfang": 5.5, "ende": 7.0, "blende": True}, (6.3,)), ("mp4", {"anfang": 3.5, "ende": 7.0, "groesse": 10, "qualitaet": "klein"}, (3.6, 6.9))):
            with self.subTest(format, **werte):
                pfad, tempo, anfang = self.wandle(format, quelle, **werte), werte.get("tempo", 1), werte["anfang"]
                roh = ffmpeg("-i", pfad, "-vf", "fps=30,scale=1:1,format=gray", "-f", "rawvideo", "-")
                self.assertAlmostEqual(len(roh) / 30, (werte.get("ende", 12) - anfang) / tempo, delta=0.12)
                for zeit in sekunden:
                    self.assertAlmostEqual(roh[int((zeit - anfang) / tempo * 30)], int(zeit) * 16 * 255 / 219, delta=5)
                if format != "gif" and anfang < 6:
                    ton = array("f", ffmpeg("-i", pfad, "-map", "0:a", "-ar", "48000", "-ac", "1", "-f", "f32le", "-"))
                    self.assertAlmostEqual(next(i for i, v in enumerate(ton) if abs(v) > 0.1) / 48000, (6 - anfang) / tempo, delta=0.05)
        quelle2 = self.t / "tonspaet.ts"
        ffmpeg("-i", quelle, "-itsoffset", "0.4", "-ss", "0.4", "-i", quelle, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", quelle2)
        for format in ("wav", "mp3"):  # beginnt das Bild vor dem Ton, lag FFmpeg 6 hier daneben
            with self.subTest(format):
                ton = array("f", ffmpeg("-i", self.wandle(format, quelle2, anfang=3.5, ende=7.0), "-ar", "48000", "-ac", "1", "-f", "f32le", "-"))
                self.assertAlmostEqual(len(ton) / 48000, 3.5, delta=0.06)
                self.assertAlmostEqual(next(i for i, v in enumerate(ton) if abs(v) > 0.1) / 48000, 2.5, delta=0.05)
        with self.subTest("ohne Ton"):
            roh = ffmpeg("-i", self.wandle("mp4", quelle, anfang=5.5, ende=7.0, lautstaerke=0), "-vf", "fps=30,scale=1:1,format=gray", "-f", "rawvideo", "-")
            self.assertAlmostEqual(next(i for i, v in enumerate(roh) if v > 105) / 30, 0.5, delta=0.1)
        with self.subTest("zwei Stücke"):
            roh = ffmpeg("-i", self.wandle("mp4", quelle, stuecke=((1.2, 2.0), (6.5, 8.0))), "-vf", "fps=30,scale=1:1,format=gray", "-f", "rawvideo", "-")
            self.assertAlmostEqual(len(roh) / 30, 2.3, delta=0.1)
            self.assertAlmostEqual(roh[30], 6 * 16 * 255 / 219, delta=5)
        with self.subTest("Standbild"):
            for zeit in (3.5, 11.5):
                self.u.halte_fest(Auftrag(id=f"b{zeit}", quelle=quelle, ordner=self.ziel, stamm="bild", format="png", anfang=zeit))
                n, d = self.ende(f"b{zeit}")
                self.assertEqual(n, "fertig", d)
                self.assertAlmostEqual(ffmpeg("-i", d["pfad"], "-vf", "scale=1:1,format=gray", "-f", "rawvideo", "-")[0], int(zeit) * 16 * 255 / 219, delta=5)

    def test_startzeit_zaehlt_nicht_zur_laenge(self) -> None:
        """Matroska und WebM nennen als Länge das Ende, auch wenn die Datei nicht bei null beginnt."""
        for name, ab, codecs in (("spaet.mkv", "10", ["-c", "copy"]), ("frueh.mkv", "-0.5", ["-c", "copy"]),
                                 ("spaet.webm", "10", ["-c:v", "libvpx", "-c:a", "libopus"])):
            with self.subTest(name):
                ffmpeg("-i", Q, *codecs, "-output_ts_offset", ab, "-avoid_negative_ts", "disabled", self.t / name)
                self.assertAlmostEqual(umwandler.lies(self.t / name)["dauer"], 2.0, delta=0.1)
        # so nennt FFmpeg ein MKV von NVENC, dessen Ton nach dem Bild beginnt: Das Bild läuft dort schon seit 0,1 s
        self.assertEqual(ohne_beginn(1.0, 0.427, "matroska,webm"), 1.0)

    def test_doppeltes_tempo_und_zusammenfuegen_mit_spaeter_startzeit(self) -> None:
        spaet = self.t / "spaet.mkv"
        ffmpeg("-i", Q, "-c", "copy", "-output_ts_offset", "10", spaet)
        self.assertAlmostEqual(bilder(self.wandle("mp4", spaet, tempo=2.0)), 60, delta=3)  # 1 s bei 60 Bildern
        self.assertAlmostEqual(bilder(self.wandle("mp4", Q, quellen=(Q, spaet), stamm="beide")), 120, delta=3)

    def test_variable_bildrate_und_titelbild(self) -> None:
        vfr = self.t / "vfr.mkv"
        ffmpeg(*bild("160x90", 1), "-vf", "select='lt(n,10)+not(mod(n,5))'", "-fps_mode", "vfr", "-c:v", "libx264",
               "-pix_fmt", "yuv420p", vfr)
        self.assertEqual(bilder(self.wandle("mp4", vfr, qualitaet="klein")), bilder(vfr))
        cover = self.t / "cover.png"
        ffmpeg(*bild("64x64", 1), "-frames:v", "1", cover)
        for endung in ("mp3", "flac"):
            lied = self.t / f"lied.{endung}"
            ffmpeg(*sinus(0.5), "-i", cover, "-map", "0", "-map", "1", "-c:v", "png", "-disposition:v",
                   "attached_pic", lied)
            self.assertEqual(umwandler.lies(lied)["art"], "ton")
            self.wandle("ogg", lied, stamm=endung)

    def test_dateinamen(self) -> None:
        for stamm in ("-strich", "a b #1 %d 100%", "Größe ä", "concat:x"):
            if sys.platform == "win32" and ":" in stamm:
                continue
            quelle = self.t / f"{stamm}.mp4"
            shutil.copyfile(Q, quelle)
            for format in ("gif", "mp3"):
                self.assertEqual(self.wandle(format, quelle, stamm=stamm, ende=0.2).name, f"{stamm}.{format}")

    def test_playlisten_laden_nichts(self) -> None:
        shutil.copyfile(Q, self.t / "a.mp4")
        for name, inhalt in (("x.m3u8", "#EXTM3U\n#EXTINF:2,\na.mp4\n#EXT-X-ENDLIST\n"),
                             ("x.mp4", "ffconcat version 1.0\nfile a.mp4\n")):
            (self.t / name).write_text(inhalt)
            self.assertIsNone(umwandler.lies(self.t / name))
            self.assertEqual(self.scheitert("mp4", self.t / name), "Diese Datei lässt sich nicht lesen.")


    def test_name_und_metadaten_erfinden_keine_spur(self) -> None:
        """FFmpeg schreibt beides in die Ausgabe, aus der die Angaben kommen."""
        spur = "  Stream #0:7: Video: h264, yuv420p, 9x9, 1 fps, 1 tbr"
        dateien = [self.t / "titel.mkv"]
        ffmpeg("-i", Q, "-c", "copy", "-metadata", f"title=a\u2028{spur}\x85{spur}", "-metadata:s:v", f"title=b\u2028{spur}", dateien[0])
        if sys.platform != "win32":
            dateien.append(self.t / f"x\n  Duration: 09:00:00.00, start\n{spur}\n.mp4")
            shutil.copyfile(Q, dateien[1])
        for datei in dateien:
            info = umwandler._untersuche(datei)
            self.assertEqual((info["breite"], info["hoehe"], info["video_index"]), (320, 180, 0), datei)
            self.assertAlmostEqual(info["dauer"], 2, delta=0.1)
            self.wandle("mp4", datei, stamm="gut", ende=0.5)

    def test_playlisten_oeffnen_keine_verbindung(self) -> None:
        with socket.create_server(("127.0.0.1", 0)) as lauscher:
            lauscher.settimeout(0.2)
            fremd = "http://127.0.0.1:%d/x" % lauscher.getsockname()[1]
            for inhalt in (f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\n{fremd}.ts\n#EXT-X-ENDLIST\n", f"ffconcat version 1.0\nfile '{fremd}.mp4'\n",
                           '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT2S"><Period>'
                           f'<AdaptationSet><Representation id="1" bandwidth="1" mimeType="video/mp4"><BaseURL>{fremd}.mp4</BaseURL></Representation>'
                           "</AdaptationSet></Period></MPD>",
                           "v=0\no=- 0 0 IN IP4 127.0.0.1\ns=x\nc=IN IP4 127.0.0.1\nt=0 0\nm=video 5004 RTP/AVP 96\na=rtpmap:96 H264/90000\n"):
                for endung in ("mp4", "m3u8", "mpd", "sdp"):
                    (self.t / f"x.{endung}").write_text(inhalt)
                    self.assertIsNone(umwandler.lies(self.t / f"x.{endung}"), inhalt[:20])
                    self.assertIsNone(Bibliothek._lies_angaben(self.t / f"x.{endung}"), inhalt[:20])
            with self.assertRaises(TimeoutError):
                lauscher.accept()


class Ablauf(Basis):
    def test_fragt_je_auftrag_nur_einmal(self) -> None:
        """Jede Frage nach Paketzeiten startet FFmpeg. Vor einem einfachen Schnitt waren es doppelt so viele wie nötig."""
        fragen: list[Any] = []

        def frage(quelle: Path, info: dict[str, Any], *art: Any) -> Any:
            fragen.append(art)
            return self.echte_paketzeiten(quelle, info, *art)
        with mock.patch.object(umwandler, "_paketzeiten", frage):
            for werte in ({"anfang": 0.4, "ende": 1.5}, {"anfang": 0.4, "ende": 1.5, "tempo": 2, "blende": True}):
                fragen.clear()
                self.wandle("mp4", **werte)
                self.assertGreater(len(fragen), 1)
                self.assertEqual(len(fragen), len(set(fragen)), fragen)

    def lang(self) -> Path:
        quelle = self.t / "lang.mp4"
        ffmpeg("-stream_loop", "59", "-i", Q, "-c", "copy", quelle)
        return quelle

    def warte_auf_fortschritt(self) -> None:
        bis = time.monotonic() + 30
        while not any(n == "laeuft" and d["anteil"] for n, d in list(self.meldungen)):  # mit 0 meldet sich schon das Vorbereiten
            self.assertLess(time.monotonic(), bis)
            time.sleep(0.01)

    def test_abbruch_und_beende(self) -> None:
        quelle = self.lang()
        a = self.reihe_ein("webm", quelle, qualitaet="beste")
        b, c = self.reihe_ein("mp4", quelle), self.reihe_ein("mkv", quelle)
        self.u.brich_ab(b)
        self.assertEqual(self.ende(b)[0], "abgebrochen")
        self.warte_auf_fortschritt()
        self.assertEqual(len(self.reste()), 1)
        start = time.monotonic()
        self.u.brich_ab(a)
        self.assertEqual(self.ende(a)[0], "abgebrochen")
        self.assertLess(time.monotonic() - start, 4)
        self.u.beende()
        self.assertEqual(self.ende(c)[0], "abgebrochen")
        self.assertEqual(list(self.ziel.iterdir()), [])
        self.assertEqual(sum(n != "laeuft" for n, _ in self.meldungen), 3)

    def test_vordraengeln(self) -> None:
        """„Klein kopieren“ wartet nicht auf die ganze Liste, unterbricht aber auch nichts."""
        a = self.reihe_ein("webm", self.lang(), qualitaet="beste")
        self.warte_auf_fortschritt()
        b = self.reihe_ein("wav", Q)
        self.u.starte(Auftrag("eilig", Q, self.ziel, "eilig", "wav"), vorn=True)
        self.u.brich_ab(a)
        for nummer in (a, b, "eilig"):
            self.ende(nummer)
        self.assertEqual([d["id"] for n, d in self.meldungen if n != "laeuft"], [a, "eilig", b])

    def test_ffmpeg_endet_mit_dem_programm(self) -> None:
        code = ("import sys,time\nfrom pathlib import Path\nfrom clipping.umwandler import *\n"
                "u=Umwandler(lambda n,d: d.get('anteil') == 0 or print(n,flush=True))\n"
                "u.starte(Auftrag('1',Path(sys.argv[1]),Path(sys.argv[2]),'x','webm','beste'))\ntime.sleep(60)\n")
        kind = subprocess.Popen([sys.executable, "-c", code, str(self.lang()), str(self.ziel)], stdout=subprocess.PIPE)
        self.addCleanup(kind.stdout.close)
        try:
            self.assertEqual(kind.stdout.readline().strip(), b"laeuft")
        finally:
            kind.kill()
            kind.wait()
        teil = next(self.ziel.glob(".*.teil"))
        # Auf einem langsamen Rechner schreibt FFmpeg erst noch zu Ende, was es angefangen hat. Der ganze Auftrag dauerte viel länger
        groesse, still, bis = -1, 0, time.monotonic() + 10
        while still < 4:
            self.assertLess(time.monotonic(), bis, "FFmpeg läuft ohne das Programm weiter")
            time.sleep(0.5)
            vorher, groesse = groesse, teil.stat().st_size
            still = still + 1 if groesse == vorher else 0
        teil.unlink()  # unter Windows nur möglich, wenn niemand sie mehr offen hat

    def test_gleiche_namen_werden_nie_ueberschrieben(self) -> None:
        self.ziel.mkdir()
        (self.ziel / "aus.wav").write_bytes(b"alt")
        zweiter = Umwandler(lambda n, d: self.meldungen.append((n, d)))
        self.addCleanup(zweiter.beende)
        zweiter.starte(Auftrag("z", TONDATEI, self.ziel, "aus", "wav"))
        eins = self.wandle("wav", TONDATEI)
        zwei = self.ende("z")[1]["pfad"]
        self.assertEqual({eins.name, zwei.name}, {"aus (2).wav", "aus (3).wav"})
        self.assertEqual((self.ziel / "aus.wav").read_bytes(), b"alt")

    def test_ohne_harte_links(self) -> None:
        with mock.patch.object(umwandler.os, "link", side_effect=OSError(errno.EPERM, "nein")):
            self.assertEqual(self.wandle("wav", TONDATEI).name, "aus.wav")
            self.assertEqual(self.wandle("wav", TONDATEI).name, "aus (2).wav")
        self.assertEqual(self.reste(), [])

    def test_melde_darf_scheitern(self) -> None:
        def kaputt(n: str, d: dict) -> None:
            self.meldungen.append((n, d))
            raise ValueError("kaputt")
        self.u._melde = kaputt
        with self.assertLogs(umwandler._log):
            self.wandle("wav", TONDATEI)
            self.wandle("wav", TONDATEI)

    def test_nvenc_scheitert_dann_x264(self) -> None:
        self.u._nvenc = True
        echt = umwandler._videoteil

        def ohne_karte(a: Auftrag, info: dict, karte: str) -> list[str]:
            return ["-c:v", "gibtsnicht"] if karte else echt(a, info, karte)
        with mock.patch.object(umwandler, "_videoteil", ohne_karte), self.assertLogs(umwandler._log):
            self.wandle("mp4", ende=0.3)


HOCH = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "10"]  # viel zu groß für jede Grenze
WENIG = ["-c:v", "libx264", "-preset", "ultrafast", "-b:v", "600k", "-maxrate", "700k", "-bufsize", "700k"]


class GrosseDateien(Basis):
    """Was erst bei Stunden und Gigabytes auffällt, mit kleinen Dateien und kleineren Grenzen."""
    def balken_im_ersten_lauf(self, format: str, **werte: Any) -> list[float]:
        staende, echt = [], self.u._ffmpeg

        def lauf(*args: Any) -> None:
            echt(*args)
            staende.append([d["anteil"] for n, d in self.meldungen if n == "laeuft" and d["anteil"]])
        self.meldungen.clear()
        with mock.patch.object(self.u, "_ffmpeg", lauf), mock.patch.object(umwandler, "_TAKT", 0.01):
            self.wandle(format, **werte)
        self.assertEqual(len(staende), 2)
        return staende[0]

    def test_balken_steht_im_ersten_durchgang_nicht(self) -> None:
        """Die Farben eines GIF kosten so viel Zeit wie das GIF selbst. So lange stand dort „Wartet“."""
        lang = self.t / "lang.mp4"
        ffmpeg("-stream_loop", "4", "-i", Q, "-c", "copy", lang)
        with mock.patch.object(umwandler, "GROESSE", (0, 1)):
            for format, bis, werte in (("gif", 0.5, {}), ("gif", 0.5, {"stuecke": ((0.0, 4.0), (5.0, 9.0))}), ("webm", 0.135, {"groesse": 1}),
                                       ("webm", 0.135, {"groesse": 1, "anfang": 0.5, "tempo": 2})):
                with self.subTest(format, **werte):
                    anteile = self.balken_im_ersten_lauf(format, quelle=lang, **werte)
                    self.assertGreater(len([x for x in anteile if x < 0.8 * bis]), 1, anteile)
                    self.assertAlmostEqual(max(anteile), bis, delta=0.1 * bis)

    def test_laeuft_schon_beim_vorbereiten(self) -> None:
        bisher: list[str] = []
        echt = umwandler._untersuche

        def untersuche(*args: Any) -> Any:
            bisher.extend(n for n, _ in self.meldungen)
            return echt(*args)
        with mock.patch.object(umwandler, "_untersuche", untersuche):
            self.wandle("wav")
        self.assertEqual(bisher, ["laeuft"])

    def test_laenge_fehlt_im_kopf(self) -> None:
        """Nach einem Absturz des Aufnahmeprogramms fehlt sie. Die ganze Datei dafür zu lesen, dauerte bei vielen Gigabyte über eine Minute,
        und dann galt sie als unlesbar."""
        ohne = self.t / "ohne.mkv"
        ffmpeg("-i", Q, "-c", "copy", "-f", "matroska", "-live", "1", ohne)
        gefragt, echt = [], umwandler._frage
        with mock.patch.object(umwandler, "_frage", lambda *a: gefragt.append(a) or echt(*a)):
            self.assertAlmostEqual(umwandler.lies(ohne)["dauer"], 2.0, delta=0.05)
        self.assertEqual(len(gefragt), 1)

        def zu_langsam(argumente: list[str], *mehr: Any) -> str:
            if "null" in argumente:
                raise subprocess.TimeoutExpired("ffmpeg", 60)
            return echt(argumente, *mehr)
        with mock.patch.object(umwandler, "_frage", zu_langsam), mock.patch.object(umwandler, "_paketzeiten", lambda *a: None):
            self.assertEqual(umwandler.lies(ohne)["dauer"], 0.0)
            self.assertEqual(bilder(self.wandle("mkv", ohne)), 60)

    def test_grosse_kopie_nur_einmal_schreiben(self) -> None:
        mkv = self.t / "quelle.mkv"
        ffmpeg("-i", Q, "-c", "copy", mkv)
        for bis, vorn in ((aufnahme.FASTSTART_BIS, True), (1000, False)):
            with mock.patch.object(aufnahme, "FASTSTART_BIS", bis):
                daten = self.wandle("mp4", mkv).read_bytes()
            self.assertEqual(daten.index(b"moov") < daten.index(b"mdat"), vorn)

    def test_wav_ueber_vier_gigabyte(self) -> None:
        """Mehr passt nicht in die Längenangabe von WAV: FFmpeg schrieb eine falsche und meldete keinen Fehler."""
        self.assertEqual(self.wandle("wav").read_bytes()[:4], b"RIFF")
        with mock.patch.object(umwandler, "_WAV_BIS", 100_000):
            pfad = self.wandle("wav")
        self.assertEqual(pfad.read_bytes()[:4], b"RF64")
        self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 2.0, delta=0.05)

    def test_avi_bei_stehendem_bild(self) -> None:
        """Steht das Bild meistens, sagt die mittlere Bildrate nichts: Mit ihr ruckelte, was sich bewegt."""
        steht = self.t / "steht.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=160x90:r=60:d=20", "-vf", "select='lt(t,1)+not(mod(n,120))'", "-fps_mode", "vfr", "-c:v", "libx264", "-pix_fmt", "yuv420p", steht)
        roh = ffmpeg("-i", self.wandle("avi", steht, qualitaet="beste"), "-t", "1", "-fps_mode", "passthrough", "-f", "framecrc", "-")
        self.assertGreaterEqual(sum(not z.startswith(b"#") for z in roh.splitlines()), 59)


class Attrappe:
    """Steht für FFmpeg auf einem Rechner mit AMF oder Quick Sync: Aufrufe mit diesen Encodern laufen wie in `folge` bestellt.

    Eine Liste ersetzt den Encoder, „fehler“ endet sofort, „mitten“ nach etwas Fortschritt und „haengt“ nie.
    """

    def __init__(self, test: unittest.TestCase, encoder: str, *folge: Any) -> None:
        self.encoder, self.folge, self.aufrufe = encoder, list(folge), []
        self._echt = subprocess.Popen
        patch = mock.patch.object(umwandler.subprocess, "Popen", self._starte)
        patch.start()
        test.addCleanup(patch.stop)

    def _starte(self, befehl: list[str], *rest: Any, **mehr: Any) -> Any:
        karte = next((k for k in ("h264_nvenc", "h264_amf", "h264_qsv") if k in befehl), None)
        if karte is None:
            return self._echt(befehl, *rest, **mehr)
        self.aufrufe.append((karte, befehl))
        art = self.folge.pop(0) if karte == self.encoder and self.folge else "fehler"
        if isinstance(art, list):
            ab = befehl.index("-c:v")
            return self._echt(befehl[:ab] + art + befehl[befehl.index("-bf") + 2:], *rest, **mehr)
        code = {"fehler": "import sys; sys.exit(1)",
                "mitten": "import sys, time\nfor i in range(8): print(f'frame={i}\\nout_time_us={i * 250000}', flush=True); time.sleep(0.05)\n"
                          "sys.exit(1)",
                "haengt": "import time\nwhile True: print('frame=3\\nout_time_us=100000', flush=True); time.sleep(0.05)"}[art]
        return self._echt([sys.executable, "-c", code], *rest, **mehr)


class AndereKarten(Basis):
    """AMF und Quick Sync gibt es auf dem Rechner der Tests nicht: Hier zählen Auswahl, Merken und Rückfall."""

    def setUp(self) -> None:
        super().setUp()
        self.u._nvenc = False
        suche = mock.patch.object(umwandler, "_GESUCHT", umwandler._ANDERE_KARTEN)
        suche.start()
        self.addCleanup(suche.stop)

    def test_nvenc_bleibt_wie_es_war(self) -> None:
        a = Auftrag("1", Q, self.ziel, "x", "mp4", "mittel")
        info = {"breite": 1920, "hoehe": 1080, "sar": 1.0, "fps": 60.0, "ton": True}
        plan = umwandler._Plan(0, 1280, 720, 30.0, 2_000_000, 96_000)
        self.assertEqual(" ".join(umwandler._videoteil(a, info, "nvenc")),
                         "-vf crop=1920:1080,format=yuv420p -c:v h264_nvenc -preset p5 -rc vbr -cq 24 -b:v 0 -fps_mode vfr")
        self.assertEqual(" ".join(umwandler._videoteil_begrenzt(a, info, plan, "nvenc")),
                         "-vf crop=1920:1080,fps=30,scale=1280:720,format=yuv420p -fps_mode vfr -c:v h264_nvenc -preset p5 -rc vbr "
                         "-multipass fullres -spatial-aq 1 -b:v 2000000 -maxrate 3000000 -bufsize 4000000 -qmin 20")
        self.u._nvenc = True
        with mock.patch.object(umwandler, "_karte_taugt") as probe:
            self.assertEqual(self.u._karte(a), "nvenc")
            self.u._karte_scheitert("nvenc")
            self.assertEqual(self.u._karte(a), "nvenc")
        probe.assert_not_called()

    def test_auswahl_und_merken(self) -> None:
        attrappe = Attrappe(self, "h264_qsv", WENIG, WENIG, WENIG, WENIG)
        a = Auftrag("1", Q, self.ziel, "x", "mp4")
        self.assertEqual(self.u._karte(Auftrag("1", Q, self.ziel, "x", "webm")), "")
        self.assertEqual(attrappe.aufrufe, [])
        self.assertEqual(self.u._karte(a), "qsv")  # AMF kam zuerst dran und ging nicht
        self.assertEqual([k for k, _ in attrappe.aufrufe], ["h264_amf", "h264_qsv", "h264_qsv"])
        self.wandle("mp4", anfang=0.5)
        self.wandle("mkv", anfang=0.5)
        self.assertEqual(len(attrappe.aufrufe), 5)  # keine neue Probe
        for _, befehl in attrappe.aufrufe[3:]:
            self.assertIn("-global_quality 24 -bf 0", " ".join(befehl))

    def test_keine_karte(self) -> None:
        attrappe = Attrappe(self, "keine")
        self.wandle("mp4", anfang=0.5)
        self.wandle("mp4", anfang=0.5)
        self.assertEqual([k for k, _ in attrappe.aufrufe], ["h264_amf", "h264_qsv"])

    def test_sucht_spaeter_noch_einmal(self) -> None:
        """Belegt ein Spiel die Karte, soll es nicht bis zum Neustart beim Prozessor bleiben."""
        attrappe = Attrappe(self, "keine")
        with mock.patch.object(aufnahme, "nvenc_da", return_value=False) as frage:
            self.wandle("mp4", anfang=0.5)
            self.assertEqual((frage.call_count, len(attrappe.aufrufe)), (0, 2))
            with mock.patch.object(umwandler, "_NEU_SUCHEN", 0.0):
                self.wandle("mp4", anfang=0.5)
            self.assertEqual((frage.call_count, len(attrappe.aufrufe)), (1, 4))

    def test_raeumt_vor_dem_ersten_auftrag_auf(self) -> None:
        self.ziel.mkdir(parents=True, exist_ok=True)
        rest = self.ziel / f".{'a1' * 16}.teil"
        rest.write_bytes(b"x")
        os.utime(rest, (1e9, 1e9))
        self.wandle("mp4")
        self.assertFalse(rest.exists())

    def test_raeumt_nie_einen_laufenden_auftrag_weg(self) -> None:
        """Nach dem Ruhezustand sieht auch die Datei alt aus, an der FFmpeg gerade schreibt, und die Liste räumt in einem anderen Thread auf."""
        def melde(art: str, daten: dict) -> None:
            for pfad in list(self.ziel.rglob("*")) if art == "laeuft" and daten["anteil"] else []:
                try:
                    os.utime(pfad, (1e9, 1e9))
                except OSError:
                    pass
            reste.raeume(self.ziel)
            self.meldungen.append((art, daten))
        self.u._melde = melde
        lang = self.t / "lang.mp4"
        ffmpeg(*bild("640x360", 8), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", lang)
        self.u._nvenc = False
        self.wandle("webm", lang, qualitaet="klein")
        self.wandle("mp4", lang, qualitaet="beste", groesse=10, quellen=(lang, lang))

    def test_scheitert_im_auftrag(self) -> None:
        for encoder, art in (("h264_amf", "fehler"), ("h264_qsv", "mitten"), ("h264_amf", "haengt")):
            with self.subTest(f"{encoder} {art}"), mock.patch.object(umwandler, "_STILLSTAND", 0.6):
                self.u._andere = None
                attrappe = Attrappe(self, encoder, WENIG, WENIG, art, "fehler")
                self.meldungen.clear()
                with self.assertLogs(umwandler._log):
                    pfad = self.wandle("mp4", anfang=0.5)
                self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 1.5, delta=0.1)
                anteile = [d["anteil"] for n, d in self.meldungen if n == "laeuft"]
                self.assertEqual(anteile, sorted(anteile))
                self.assertFalse(any(n == "gescheitert" for n, _ in self.meldungen))  # der Nutzer merkt nichts
                davor = len(attrappe.aufrufe)
                self.wandle("mp4", anfang=0.5)  # neue Probe, sie scheitert jetzt: gleich der Prozessor
                self.assertGreater(len(attrappe.aufrufe), davor)
                self.assertEqual(self.u._andere, "")
        self.assertEqual(self.reste(), [])


class Hoechstgroesse(Basis):
    """Mit 1 MB statt 10, damit kurzes Rauschen als schwieriges Bild reicht."""
    rauschen: Path  # 4 s, 640x360, 30 fps, etwa 40 Mbit/s

    @classmethod
    def setUpClass(cls) -> None:
        cls.rauschen = Path(_ordner.name) / "rauschen.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4,noise=alls=60:allf=t", *sinus(4), "-c:v", "libx264", "-preset",
               "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", cls.rauschen)

    def setUp(self) -> None:
        super().setUp()
        self.temp = self.t / "temp"
        self.temp.mkdir()
        for ziel in (mock.patch.object(umwandler, "GROESSE", (0, 1, 50)), mock.patch.object(tempfile, "tempdir", str(self.temp))):
            ziel.start()
            self.addCleanup(ziel.stop)
        self.u._nvenc = False

    def passt(self, pfad: Path, mindestens: int) -> None:
        self.assertLessEqual(pfad.stat().st_size, 1_000_000)
        self.assertGreater(pfad.stat().st_size, mindestens)
        self.assertGreater(bilder(pfad), 0)
        anteile = [d["anteil"] for n, d in self.meldungen if n == "laeuft"]
        self.assertEqual(anteile, sorted(anteile))
        self.assertLessEqual(max(anteile, default=0), 1)
        self.assertEqual(self.reste() + [p.name for p in self.temp.iterdir()], [])

    def test_schwieriges_bild_passt(self) -> None:
        self.assertGreater(self.rauschen.stat().st_size, 5_000_000)
        for format in umwandler.MIT_GROESSE:
            with self.subTest(format):
                self.meldungen.clear()
                pfad = self.wandle(format, self.rauschen, groesse=1, qualitaet="klein" if format == "webm" else "beste")
                self.passt(pfad, 500_000)
                info = umwandler.lies(pfad)
                self.assertEqual((info["video_codec"], info["ton_codec"]), CODECS[format])
                self.assertAlmostEqual(info["dauer"], 4, delta=0.1)
        self.meldungen.clear()
        self.passt(self.wandle("mp4", self.rauschen, groesse=1, ausschnitt="hochkant", lautstaerke=0, anfang=1.0), 500_000)

    def test_kleine_quelle_bleibt_wie_sie_ist(self) -> None:
        bild_ = ["-map", "0:v", "-c", "copy", "-bsf:v", "h264_mp4toannexb", "-f", "h264", "-"]
        self.assertLess(Q.stat().st_size, 1_000_000)
        self.assertEqual(ffmpeg("-i", self.wandle("mov", groesse=1), *bild_), ffmpeg("-i", Q, *bild_))
        pfad = self.wandle("mp4", groesse=1, qualitaet="beste", anfang=0.5)  # geschnitten: neu kodiert, aber nicht verkleinert
        self.assertEqual(self.mass(pfad), (320, 180))
        self.assertLess(pfad.stat().st_size, 2 * Q.stat().st_size)  # und nicht auf die Grenze aufgebläht

    def test_grafikkarte_trifft_nicht(self) -> None:
        self.u._nvenc = True
        echt, wege = umwandler._videoteil_begrenzt, []

        def daneben(a: Auftrag, info: dict, plan: Any, karte: str) -> list[str]:
            wege.append((karte, plan.menge))
            return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "10"] if karte else echt(a, info, plan, karte)
        with mock.patch.object(umwandler, "_videoteil_begrenzt", daneben):
            self.passt(self.wandle("mp4", self.rauschen, groesse=1), 300_000)
        self.assertEqual([w for w, _ in wege][:3], ["nvenc", "nvenc", ""])
        self.assertEqual({w for w, _ in wege[2:]}, {""})  # auch der Prozessor darf mehrmals; wie oft, hängt von der Fassung von x264 ab
        self.assertGreater(wege[0][1], wege[1][1])  # am Anschlag: gleich ein kleineres Bild

    def test_knapp_daneben_behaelt_jedes_bild(self) -> None:
        """Ein kurzer Clip hat reichlich Bitrate und wurde trotzdem etwas zu groß: Er verlor dafür jedes zweite Bild."""
        for karte, zuviel, groesse, bleibt in ((True, 1.1, 50, True), (False, 1.1, 50, True), (True, 1.5, 50, False), (True, 1.1, 1, False)):
            plaene: list[Any] = []

            def versuche(a: Auftrag, info: dict, eingabe: Any, teil: Path, laenge: float, plan: Any, weg: str, *rest: Any) -> None:
                plaene.append(plan)
                with open(teil, "wb") as datei:
                    datei.truncate(int(umwandler._grenze(a) * (0.5 if len(plaene) > 1 else zuviel)))
            self.u._nvenc = karte
            info = {**umwandler._untersuche(self.rauschen), "breite": 1280, "hoehe": 720, "fps": 60.0}
            with self.subTest(karte=karte, zuviel=zuviel, groesse=groesse), mock.patch.object(self.u, "_versuche", versuche):
                self.u._begrenze(Auftrag("x", self.rauschen, self.ziel, "x", "mp4", groesse=groesse), info, [], self.t / "teil", 6.0, True)
                self.assertEqual(len(plaene), 2)
                self.assertEqual((plaene[1].menge == plaene[0].menge, plaene[1].bild < plaene[0].bild), (bleibt, True))

    def test_grenze_gilt_auch_mit_amf_und_quick_sync(self) -> None:
        for karte, folge in (("amf", (HOCH, HOCH)), ("qsv", (HOCH, HOCH)), ("amf", (WENIG,)), ("qsv", ("mitten",)), ("amf", (HOCH, "haengt"))):
            with self.subTest(f"{karte} {folge}"), mock.patch.object(umwandler, "_STILLSTAND", 0.6), \
                    self.assertLogs(umwandler._log, "INFO"):
                umwandler._log.info("damit immer etwas im Protokoll steht")
                self.u._andere = karte
                attrappe = Attrappe(self, f"h264_{karte}", *folge)
                self.meldungen.clear()
                self.passt(self.wandle("mp4", self.rauschen, groesse=1), 200_000)
                self.assertEqual(len(attrappe.aufrufe), len(folge))
                text = " ".join(attrappe.aufrufe[0][1])
                rate = int(text.split("-b:v ")[1].split()[0])
                self.assertLess(rate * 4 / 8, 1_000_000)
                self.assertIn(f"-maxrate {rate * 3 // 2} ", text)

    def test_grafikkarte_fehlt(self) -> None:
        self.u._nvenc = True
        echt = umwandler._videoteil_begrenzt
        with mock.patch.object(umwandler, "_videoteil_begrenzt", lambda a, info, plan, nvenc:
                               ["-c:v", "gibtsnicht"] if nvenc else echt(a, info, plan, nvenc)), self.assertLogs(umwandler._log):
            self.passt(self.wandle("mkv", self.rauschen, groesse=1), 700_000)

    def test_grafikkarte_bricht_mittendrin_ab(self) -> None:
        self.u._nvenc = True
        echt, laeufe = umwandler._videoteil_begrenzt, []
        ffmpeg_ = self.u._ffmpeg

        def teil(a: Auftrag, info: dict, plan: Any, karte: str) -> list[str]:
            laeufe.append(karte)
            return ["-c:v", "libx264", "-preset", "medium", "-b:v", "1M"] if karte else echt(a, info, plan, karte)

        def lauf(a: Auftrag, argumente: list[str], *mehr: Any) -> None:
            ffmpeg_(a, argumente, *(mehr[:3] if "1M" in argumente else mehr))
            if "1M" in argumente:
                raise umwandler._Scheitern(umwandler._SONST)
        with mock.patch.object(umwandler, "_videoteil_begrenzt", teil), mock.patch.object(self.u, "_ffmpeg", lauf), \
                mock.patch.object(umwandler, "_TAKT", 0.02):
            self.passt(self.wandle("mp4", self.rauschen, groesse=1), 500_000)  # prüft auch, dass der Balken nie zurückläuft
        self.assertEqual((laeufe[0], set(laeufe[1:])), ("nvenc", {""}))  # was die Karte nicht kann, versucht sie nicht noch einmal

    def test_unerreichbar(self) -> None:
        with mock.patch.object(umwandler, "_videoteil_begrenzt", return_value=["-c:v", "libx264", "-preset", "ultrafast", "-b:v", "40M"]):
            self.assertEqual(self.scheitert("mp4", self.rauschen, groesse=1), umwandler._zu_schwierig(1))
        lang = self.t / "lang.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=90,noise=alls=60:allf=t", "-c:v", "libx264", "-preset", "ultrafast", lang)
        self.assertEqual(self.scheitert("mp4", lang, groesse=1), "Für 1 MB ist das zu lang: Höchstens 1 Minuten passen hinein. "
                                                                  "Schneide kürzer oder wähle eine größere Grenze.")
        for mit_egal in (True, False):  # „Klein kopieren“ kennt kein „Egal“
            with mock.patch.object(umwandler, "_MINDESTRATE", 10 ** 9), mock.patch.object(umwandler, "_quellgroesse", return_value=10 ** 12):
                satz = self.scheitert("mp4", lang, groesse=50, mit_egal=mit_egal)
            self.assertIn("Für 50 MB ist das zu lang", satz)
            self.assertEqual(("Egal" in satz, "Egal" in umwandler._zu_schwierig(50, mit_egal)), (mit_egal, mit_egal))
        self.meldungen.clear()
        self.passt(self.wandle("mp4", lang, groesse=1, ende=30.0), 300_000)
        for format in ("avi", "gif", "mp3"):
            self.assertEqual(self.scheitert(format, groesse=1), "Das Umwandeln ist nicht gelungen.")
        self.assertEqual(self.scheitert("mp4", groesse=3), "Das Umwandeln ist nicht gelungen.")

    def test_abbruch_in_jedem_durchgang(self) -> None:
        lang = self.t / "lang.mp4"
        ffmpeg("-stream_loop", "9", "-i", self.rauschen, "-c", "copy", lang)
        for ab in (0.0, 0.2):  # bei WebM endet der erste Durchgang bei 0,135
            with self.subTest(ab):
                self.meldungen.clear()
                id = self.reihe_ein("webm", lang, groesse=1, qualitaet="klein")
                bis = time.monotonic() + 60
                while not any(n == "laeuft" and d["anteil"] > ab for n, d in list(self.meldungen)):
                    self.assertLess(time.monotonic(), bis)
                    time.sleep(0.01)
                self.u.brich_ab(id)
                self.assertEqual(self.ende(id)[0], "abgebrochen")
                self.assertEqual(list(self.ziel.iterdir()) + list(self.temp.iterdir()), [])

    def test_plan(self) -> None:
        def plan(mb: int, sekunden: float, breite: int = 2560, hoehe: int = 1440, quellrate: float = 5e7, **werte: Any) -> tuple:
            a = Auftrag("p", Q, self.ziel, "x", werte.pop("format", "mp4"), "beste", **werte)
            info = {"breite": breite, "hoehe": hoehe, "sar": 1.0, "fps": 60.0, "ton": True}
            p = umwandler._plane(a, info, mb * 7_700_000 / sekunden, quellrate)
            self.assertLessEqual(p.bild + p.ton, mb * 7_700_000 / sekunden)
            return p.breite, p.hoehe, p.fps or 60
        self.assertEqual(plan(10, 5), (2560, 1440, 60))
        self.assertEqual(plan(10, 30), (1280, 720, 60))
        self.assertEqual(plan(10, 60), (960, 540, 30))
        self.assertEqual(plan(50, 300), (960, 540, 30))
        self.assertEqual(plan(10, 300), (426, 240, 30))
        self.assertEqual(plan(10, 780), (426, 240, 15))
        self.assertEqual(plan(10, 30, ausschnitt="hochkant"), (720, 1280, 60))
        self.assertEqual(plan(10, 60, quellrate=1e6), (2560, 1440, 60))  # die Quelle kam schon mit weniger aus
        self.assertEqual(plan(10, 700, 320, 180), (320, 180, 15))  # nie größer als die Quelle


class Stuecke(Basis):
    """Jedes Quellbild trägt seine Nummer als acht helle oder dunkle Balken, der Ton ist eine Rampe: So verrät jedes Bild und
    jeder Abtastwert, aus welcher Sekunde der Quelle er stammt."""
    gezaehlt: Path  # 6 s, 160x90, 30 fps
    wechselnd: Path  # dieselben Bilder, aber von 2,5 bis 4,5 s steht das Bild
    originale: dict[Path, list[tuple[float, int]]] = {}  # `nummern` dieser Quellen
    BALKEN = ",".join(f"drawbox=x={k * 20}:w=20:h=90:t=fill:color=white:enable='bitand(n,{1 << k})'" for k in range(8))
    ZWEI = ((0.5, 1.5), (3.0, 4.2))

    @classmethod
    def setUpClass(cls) -> None:
        cls.gezaehlt, cls.wechselnd = Path(_ordner.name) / "gezaehlt.mkv", Path(_ordner.name) / "wechselnd.mkv"
        ffmpeg("-f", "lavfi", "-i", f"color=black:s=160x90:r=30:d=6,{cls.BALKEN}", "-f", "lavfi", "-i", "aevalsrc=t/10:s=48000:d=6",
               "-c:v", "libx264", "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "flac", cls.gezaehlt)
        ffmpeg("-i", cls.gezaehlt, "-vf", "select='not(between(t,2.51,4.49))'", "-fps_mode", "vfr", "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-c:a", "copy", cls.wechselnd)

    def nummern(self, pfad: Path) -> list[tuple[float, int]]:
        """(Zeit, Nummer) jedes Bildes."""
        zeilen = ffmpeg("-i", pfad, "-map", "0:v", "-c", "copy", "-f", "framecrc", "-").decode().splitlines()
        takt = next(z for z in zeilen if z.startswith("#tb")).split()[-1].split("/")
        zeiten = sorted(int(z.split(",")[2]) * int(takt[0]) / int(takt[1]) for z in zeilen if not z.startswith("#"))
        roh = ffmpeg("-i", pfad, "-map", "0:v", "-fps_mode", "passthrough", "-vf", "scale=160:90", "-f", "rawvideo", "-pix_fmt", "gray", "-")
        werte = [sum(1 << k for k in range(8) if roh[i + 45 * 160 + k * 20 + 10] > 128) for i in range(0, len(roh), 160 * 90)]
        self.assertEqual(len(zeiten), len(werte))
        return list(zip(zeiten, werte))

    @staticmethod
    def herkunft(stuecke: Any, tempo: float, zeit: float) -> float:
        """Aus welcher Sekunde der Quelle kommt diese Stelle des Ergebnisses?"""
        zeit = zeit * tempo + 1e-6
        for von, bis in stuecke:
            if zeit < bis - von:
                return von + zeit
            zeit -= bis - von
        return stuecke[-1][1]

    def pruefe_bilder(self, stuecke: Any, tempo: float, quelle: Path = None) -> None:
        quelle = quelle or self.gezaehlt
        original = self.originale[quelle] = self.originale.get(quelle) or self.nummern(quelle)
        ist = self.nummern(self.wandle("mp4", quelle, stuecke=stuecke, tempo=tempo, qualitaet="beste"))
        self.assertAlmostEqual(ist[0][0], 0, delta=0.001)
        for zeit, nummer in ist:
            soll = [n for z, n in original if z <= self.herkunft(stuecke, tempo, zeit) + 0.002][-1]
            self.assertLessEqual(abs(nummer - soll), 0 if tempo == 1 else 1, (zeit, nummer, soll))
        if quelle == self.gezaehlt:
            laenge = sum(bis - von for von, bis in stuecke) / tempo
            self.assertEqual(len(ist), round(laenge * min(60, 30 * tempo)))

    def test_bildgenau(self) -> None:
        for sprung in (umwandler._SPRUNG, 0.5):  # aus einer Eingabe und aus mehreren
            for tempo in umwandler.TEMPO:
                with self.subTest(sprung=sprung, tempo=tempo), mock.patch.object(umwandler, "_SPRUNG", sprung):
                    self.pruefe_bilder(self.ZWEI, tempo)
                    self.pruefe_bilder(((0.0, 0.3), (1.0, 1.1), (1.7, 2.5), (5.0, 6.0)), tempo)

    def test_stehendes_bild_an_der_schnittstelle(self) -> None:
        """Das zweite Stück fängt mitten in einem stehenden Bild an: Zu sehen ist sofort dieses, nicht noch das vorige Stück."""
        for sprung in (umwandler._SPRUNG, 0.5):
            for tempo in (1, 2):
                with self.subTest(sprung=sprung, tempo=tempo), mock.patch.object(umwandler, "_SPRUNG", sprung):
                    self.pruefe_bilder(((0.2, 0.9), (3.31, 5.0)), tempo, self.wechselnd)
                    self.pruefe_bilder(((0.2, 0.9), (2.0, 2.8), (3.6, 4.0), (4.3, 5.1)), tempo, self.wechselnd)

    def test_schnitt_in_einem_stehenden_bild(self) -> None:
        """Auch ein einfacher Schnitt zeigt das stehende Bild, in voller Länge und keines von hinter dem Ende."""
        for von, bis, erlaubt in ((3.0, 3.8, {75}), (3.0, 4.8, {75, *range(135, 144)}), (2.0, 3.8, set(range(60, 76)))):
            with self.subTest(von=von, bis=bis):
                ist = self.nummern(self.wandle("mp4", self.wechselnd, anfang=von, ende=bis, lautstaerke=0, qualitaet="beste"))
                self.assertEqual({n for _, n in ist}, erlaubt)
                self.assertAlmostEqual(ist[0][0], 0, delta=0.001)
                self.assertAlmostEqual(ist[-1][0], bis - von, delta=0.05)
        ist = self.nummern(self.wandle("mp4", self.wechselnd, stuecke=((0.5, 1.0), (2.0, 4.0)), lautstaerke=0, qualitaet="beste"))
        self.assertAlmostEqual(ist[-1][0], 2.5, delta=0.05)

    def test_avi_mit_vielen_bildern(self) -> None:
        """AVI hat höchstens 60 Bilder je Sekunde; das Weglassen darf das Bild nicht hinter den Ton schieben."""
        schnell = self.t / "schnell.mkv"
        ffmpeg("-f", "lavfi", "-i", f"color=black:s=160x90:r=120:d=2,{self.BALKEN}", "-c:v", "libx264", "-pix_fmt", "yuv420p", schnell)
        ist = self.nummern(self.wandle("avi", schnell, qualitaet="beste"))
        self.assertEqual(len(ist), 120)
        for zeit, nummer in ist:
            self.assertLessEqual(abs(nummer - zeit * 120), 1.1)

    def test_viele_stuecke_bei_kleiner_bildrate(self) -> None:
        """Jedes Stück brachte ein Bild zu viel mit: Das Ergebnis wurde länger als sein Ton, und das Bild hinkte nach."""
        quelle = Path(_ordner.name) / "langsam.mp4"
        ffmpeg(*bild("160x90", 3, 10), *sinus(3), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
        pfad = self.wandle("mp4", quelle, stuecke=((0.05, 0.3), (0.55, 0.8), (1.05, 1.3), (2.05, 2.3)))
        self.assertAlmostEqual(bilder(pfad), 10, delta=1)
        self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 1.0, delta=0.1)

    def test_wenige_bilder_je_sekunde(self) -> None:
        """Mit der Rate der Quelle gerechnet läge jeder Schnitt bis zu ein halbes Bild daneben, hier eine Viertelsekunde."""
        quelle = Path(_ordner.name) / "diaschau.mp4"
        ffmpeg(*bild("160x90", 4, 2), *sinus(4), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
        for werte, soll in (({"anfang": 0.7, "ende": 1.95}, 1.25), ({"stuecke": ((0.2, 0.9), (2.1, 2.8))}, 1.4), ({"anfang": 1.0, "ende": 2.2, "tempo": 2}, 0.6)):
            for format in ("mp4", "gif"):
                with self.subTest(format, **werte):
                    self.assertAlmostEqual(umwandler.lies(self.wandle(format, quelle, **werte))["dauer"], soll, delta=0.08)
        for fps, tbr, rate in ((30.0, 30.0, 30.0), (10.0, 10.0, 10.0), (23.98, 23.98, 23.98), (3.0, 7.0, 14.0), (45.0, 60.0, 60.0), (45.0, 0.0, 60.0)):
            self.assertEqual(umwandler._bildrate({"fps": fps, "tbr": tbr}), rate)

    def test_schnitt_in_einer_avi(self) -> None:
        """AVI zählt nur ganze Bilder: Sprang FFmpeg für den Ton etwas davor, fehlte das erste Bild, und die anderen kamen zu früh."""
        alt = self.t / "alt.avi"
        ffmpeg("-i", self.gezaehlt, "-c:v", "mpeg4", "-q:v", "2", "-c:a", "libmp3lame", alt)
        for sprung in (umwandler._SPRUNG, 0.5):
            for tempo in umwandler.TEMPO:
                with self.subTest(sprung=sprung, tempo=tempo), mock.patch.object(umwandler, "_SPRUNG", sprung):
                    self.pruefe_bilder(((0.5, 1.5), (1.7, 2.3), (3.0, 4.2)), tempo, alt)

    def test_kinofilm_ruckelt_nicht(self) -> None:
        """23,976 Bilder je Sekunde heißen bei FFmpeg 23,98. Damit gerechnet lagen die Bilder nach zwei Minuten genau zwischen zweien des
        Ergebnisses, und sekundenlang fehlte eines, und ein anderes kam doppelt."""
        film = self.t / "film.mkv"
        ffmpeg("-f", "lavfi", "-i", f"color=black:s=160x90:r=24000/1001:d=135,{self.BALKEN}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", film)
        for werte in ({"stuecke": ((0.0, 1.001), (2.002, 135.0))}, {"format": "avi"}):
            ist = [n for _, n in self.nummern(self.wandle(werte.pop("format", "mp4"), film, **werte))]
            spruenge = [(b - a) % 256 for a, b in zip(ist, ist[1:])]
            self.assertLessEqual(sum(s != 1 for s in spruenge), 1, spruenge)  # einer ist der Schnitt

    def test_ton_auf_den_abtastwert(self) -> None:
        werte = array("h", ffmpeg("-i", self.wandle("wav", self.gezaehlt, stuecke=self.ZWEI), "-f", "s16le", "-"))
        self.assertEqual(len(werte), round(2.2 * 48000))
        for i in range(0, len(werte), 11):
            if abs(i - 48000) > umwandler._BLENDE * 48000:
                self.assertAlmostEqual(werte[i] / 32768 * 10, self.herkunft(self.ZWEI, 1, i / 48000), delta=0.002)
        self.assertLess(max(abs(werte[i]) for i in range(47998, 48003)), 200)  # weich auf null statt eines Sprungs
        self.assertLess(max(abs(a - b) for a, b in zip(werte, werte[1:])), 100)

    def test_blitz_und_ton_bleiben_zusammen(self) -> None:
        blitz = self.t / "blitz.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=black:s=160x90:r=60:d=6,drawbox=t=fill:color=white:enable='lt(mod(t+0.001,1),0.1)'", "-f", "lavfi", "-i",
               "aevalsrc='0.5*sin(2*PI*880*t)*lt(mod(t,1),0.1)':s=48000:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", blitz)
        for tempo in umwandler.TEMPO:
            with self.subTest(tempo):
                pfad = self.wandle("mp4", blitz, stuecke=((0.5, 1.5), (2.7, 3.4), (4.5, 5.3)), tempo=tempo, qualitaet="beste")
                self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 2.5 / tempo, delta=0.03)
                grau = ffmpeg("-i", pfad, "-map", "0:v", "-vf", "fps=100,scale=2:2", "-f", "rawvideo", "-pix_fmt", "gray", "-")[::4]
                ton = array("h", ffmpeg("-i", pfad, "-map", "0:a", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"))
                laut = [max(ton[i:i + 480]) > 6000 for i in range(0, len(ton), 480)]
                for beginn in (0.5, 1.3, 2.2):  # Mitte des Blitzes und Mitte des Tons
                    von, bis = int((beginn / tempo - 0.12) * 100), min(int(((beginn + 0.1) / tempo + 0.12) * 100), len(grau), len(laut))
                    mitten = [sum(treffer) / len(treffer) for treffer in ([i for i in range(von, bis) if grau[i] > 128], [i for i in range(von, bis) if laut[i]])]
                    self.assertAlmostEqual(mitten[0], mitten[1], delta=2.5)  # Hundertstel

    def test_alle_formate(self) -> None:
        for format, (v, a) in CODECS.items():
            with self.subTest(format):
                info = umwandler._untersuche(self.wandle(format, self.gezaehlt, stuecke=self.ZWEI, tempo=2, ausschnitt="quadrat" if v else "original", lautstaerke=80))
                self.assertEqual((info["video_codec"], info["ton_codec"]), (v, a))
                self.assertAlmostEqual(info["dauer"], 1.1, delta=0.12)
                if v:
                    self.assertEqual((info["breite"], info["hoehe"]), (90, 90))
        self.assertEqual(self.reste(), [])

    def test_ohne_und_mit_zu_kurzem_ton(self) -> None:
        stumm, kurz = self.t / "stumm.mkv", self.t / "kurz.mkv"
        ffmpeg("-i", self.gezaehlt, "-map", "0:v", "-c", "copy", stumm)
        ffmpeg("-i", self.gezaehlt, "-t", "1", "-i", self.gezaehlt, "-map", "0:v", "-map", "1:a", "-c", "copy", kurz)
        for format in ("mp4", "gif"):
            self.assertIsNone(umwandler.lies(self.wandle(format, stumm, stuecke=self.ZWEI, tempo=0.5))["ton_codec"])
        self.assertEqual(self.scheitert("mp3", stumm, stuecke=self.ZWEI), "Dieses Video hat keinen Ton.")
        for sprung in (umwandler._SPRUNG, 0.5):
            with mock.patch.object(umwandler, "_SPRUNG", sprung):
                werte = array("h", ffmpeg("-i", self.wandle("wav", kurz, stuecke=self.ZWEI), "-f", "s16le", "-"))
            self.assertEqual(len(werte), round(2.2 * 48000))
            self.assertEqual(max(werte[30_000:]), 0)  # ein Tonpaket reicht etwas weiter
            for format, drei in (("wav", ((0.5, 1.5), (3.0, 3.5), (4.0, 4.5))), ("mp4", ((2.0, 2.5), (3.0, 3.5), (4.0, 5.0)))):
                self.assertAlmostEqual(umwandler.lies(self.wandle(format, kurz, stuecke=drei))["dauer"], 2.0, delta=0.05)

    def test_nur_bild_oder_nur_ton_im_abschnitt(self) -> None:
        """Das Bild beginnt später oder der Ton endet früher: Aus dem Rest darf keine leere Datei werden, die als fertig gilt."""
        ohne_bild, ohne_ton = self.t / "ohne_bild.mkv", self.t / "ohne_ton.mkv"
        ffmpeg("-itsoffset", "3.5", "-t", "1", "-i", self.gezaehlt, "-i", self.gezaehlt, "-map", "0:v", "-map", "1:a", "-c", "copy", ohne_bild)
        ffmpeg("-i", self.gezaehlt, "-t", "1", "-i", self.gezaehlt, "-map", "0:v", "-map", "1:a", "-c", "copy", ohne_ton)
        for format, werte in (("mp4", {}), ("gif", {}), ("mkv", {"blende": True}), ("webm", {"tempo": 2})):
            self.assertEqual(self.scheitert(format, ohne_bild, anfang=2.0, ende=3.0, **werte), "Im gewählten Abschnitt gibt es kein Bild.")
        self.wandle("mp3", ohne_bild, anfang=2.0, ende=3.0)
        for format in ("mp3", "wav", "opus"):
            self.assertEqual(self.scheitert(format, ohne_ton, anfang=2.0, ende=3.0), "Im gewählten Abschnitt gibt es keinen Ton.")
        for groesse in (0, 10):
            for format in ("webm", "mp4"):  # FFmpeg 9 bricht an der leeren Tonspur ab, ältere nicht
                self.assertAlmostEqual(umwandler.lies(self.wandle(format, ohne_ton, anfang=2.0, ende=3.0, groesse=groesse))["dauer"], 1.0, delta=0.05)

    def test_hoechstgroesse_rechnet_mit_dem_ergebnis(self) -> None:
        rauschen = self.t / "rauschen.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=480x270:r=30:d=6,noise=alls=60:allf=t", *sinus(6), "-c:v", "libx264", "-preset", "ultrafast",
               "-pix_fmt", "yuv420p", "-c:a", "aac", rauschen)
        self.u._nvenc = False
        with mock.patch.object(umwandler, "GROESSE", (0, 1)):
            for format, tempo in (("mp4", 1), ("webm", 2), ("mkv", 0.5)):
                with self.subTest(format):
                    self.meldungen.clear()
                    pfad = self.wandle(format, rauschen, groesse=1, stuecke=self.ZWEI, tempo=tempo, qualitaet="klein")
                    self.assertLessEqual(pfad.stat().st_size, 1_000_000)
                    self.assertGreater(pfad.stat().st_size, 500_000)
                    self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 2.2 / tempo, delta=0.1)
                    anteile = [d["anteil"] for n, d in self.meldungen if n == "laeuft"]
                    self.assertEqual(anteile, sorted(anteile))

    def test_kopieren_nur_ohne_schnitt_und_tempo(self) -> None:
        kopien = []
        with mock.patch.object(umwandler, "_kopierbar", side_effect=lambda a, info, geschnitten: kopien.append(geschnitten) or False):
            self.wandle("mkv", ende=2.0)
            self.wandle("mkv", ende=2.0, tempo=2)
            self.wandle("mkv", stuecke=((0.0, 0.5), (1.0, 2.0)))
        self.assertEqual(kopien, [False, True, True])

    def test_grenzfaelle(self) -> None:
        self.assertEqual(self.scheitert("mp4", stuecke=((7.0, 8.0), (9.0, 9.5))), "Der gewählte Abschnitt liegt außerhalb der Datei.")
        self.assertAlmostEqual(umwandler.lies(self.wandle("mp4", stuecke=((1.0, 1.5), (7.0, 8.0))))["dauer"], 0.5, delta=0.05)  # nur eins liegt darin
        self.assertAlmostEqual(umwandler.lies(self.wandle("mp4", stuecke=((0.0, 0.5), (1.5, 9.0))))["dauer"], 1.0, delta=0.05)
        for falsch in ({"tempo": 3}, {"tempo": 0}, {"stuecke": tuple((i / 10, i / 10 + 0.05) for i in range(21))}):
            self.assertEqual(self.scheitert("mp4", **falsch), "Das Umwandeln ist nicht gelungen.")

    def test_befehl_bleibt_unter_windows_kurz_genug(self) -> None:
        befehle, echt = [], subprocess.Popen

        def merke(befehl: list[str], **werte: Any) -> Any:
            befehle.append(subprocess.list2cmdline(befehl))
            return echt(befehl, **werte)
        viele = tuple((round(i * 0.3 + 0.0123, 4), round(i * 0.3 + 0.1567, 4)) for i in range(umwandler.MEISTE_STUECKE))
        with mock.patch.object(umwandler.subprocess, "Popen", merke), mock.patch.object(umwandler, "_SPRUNG", 0.1):
            pfad = self.wandle("mp4", self.gezaehlt, stuecke=viele, tempo=1.5, ausschnitt="hochkant", lautstaerke=130)
        self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 20 * 0.1444 / 1.5, delta=0.05)
        laengster = max(map(len, befehle)) + 5 * 260 + 2000  # lange Pfade und größere Zeiten
        self.assertLess(laengster, 32_767)
        self.assertLess(max(b.count(" -i ") for b in befehle), 5)

    def test_abbrechen(self) -> None:
        lang = self.t / "lang.mkv"
        ffmpeg("-stream_loop", "19", "-i", self.gezaehlt, "-c", "copy", lang)
        id = self.reihe_ein("webm", lang, stuecke=((0.0, 30.0), (60.0, 110.0)), tempo=0.5, qualitaet="beste")
        bis = time.monotonic() + 30
        while not any(n == "laeuft" and d["anteil"] for n, d in list(self.meldungen)):
            self.assertLess(time.monotonic(), bis)
            time.sleep(0.01)
        self.u.brich_ab(id)
        self.assertEqual(self.ende(id)[0], "abgebrochen")
        self.assertEqual(list(self.ziel.iterdir()), [])


class Standbild(Basis):
    def halte_fest(self, quelle: Path, zeit: float, **werte: Any) -> tuple[str, dict]:
        self.nummer += 1
        self.u.halte_fest(Auftrag(str(self.nummer), quelle, self.ziel, "aus (Bild)", "png", anfang=zeit, **werte))
        return self.ende(str(self.nummer))

    def test_das_gezeigte_bild(self) -> None:
        """Bei 1,05 s ist noch das Bild von 1,0 s zu sehen, nicht schon das nächste."""
        bunt = self.t / "bunt.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=red:s=64x36:r=5:d=1", "-f", "lavfi", "-i", "color=lime:s=64x36:r=5:d=0.2", "-f", "lavfi", "-i",
               "color=blue:s=64x36:r=5:d=1", "-filter_complex", "[0][1][2]concat=n=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", bunt)
        for zeit, farbe in ((0.0, 0), (0.95, 0), (1.0, 1), (1.15, 1), (1.2, 2), (2.2, 2), (9.0, 2)):
            with self.subTest(zeit):
                n, d = self.halte_fest(bunt, zeit)
                self.assertEqual(n, "fertig", d)
                self.assertEqual(d["pfad"].read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                roh = ffmpeg("-i", d["pfad"], "-vf", "crop=2:2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
                self.assertEqual(max(range(3), key=lambda i: roh[i]), farbe)
        self.assertEqual({p.name for p in self.ziel.iterdir()}, {"aus (Bild).png"} | {f"aus (Bild) ({i}).png" for i in range(2, 8)})
        self.assertEqual(Bibliothek(self.t / "vorschau").uebersicht(self.ziel), ([], []))  # Bilder stören die Clips nicht

    def test_ausschnitt_und_fehler(self) -> None:
        pfad = self.halte_fest(Q, 0.5, ausschnitt="hochkant")[1]["pfad"]
        self.assertEqual(int.from_bytes(pfad.read_bytes()[16:20], "big"), 100)
        self.assertEqual(int.from_bytes(pfad.read_bytes()[20:24], "big"), 180)
        self.assertEqual(self.halte_fest(self.t / "weg.mp4", 0)[1]["text"], "Die Datei ist nicht mehr da.")
        self.assertEqual(self.halte_fest(TONDATEI, 0)[1]["text"], "Diese Datei lässt sich nicht lesen.")
        with mock.patch.object(umwandler, "_zuschnitt", return_value=(["gibtsnicht"], 2, 2)), self.assertLogs(umwandler._log):
            self.assertEqual(self.halte_fest(Q, 0)[1]["text"], "Das Bild ließ sich nicht speichern.")
        self.assertEqual(self.reste(), [])

    def test_wartet_nicht_auf_das_umwandeln(self) -> None:
        lang = self.t / "lang.mp4"
        ffmpeg("-stream_loop", "59", "-i", Q, "-c", "copy", lang)
        laufend = self.reihe_ein("webm", lang, qualitaet="beste")
        self.assertEqual(self.halte_fest(Q, 1.0)[0], "fertig")
        self.assertFalse(any(d["id"] == laufend and n != "laeuft" for n, d in self.meldungen))


class Gescheitert(unittest.TestCase):
    def test_nennt_seine_quellen(self) -> None:
        """Der Ablauf sieht nach, ob es sie noch gibt."""
        a, b = Path("/nirgends/a.mp4"), Path("/nirgends/b.mp4")
        for quellen, erwartet in (((), (a,)), ((a, b), (a, b))):
            auftrag = Auftrag(id="1", quelle=a, ordner=a.parent, stamm="x", format="mp4", qualitaet="beste", quellen=quellen)
            art, daten = Umwandler._erledige(auftrag, mock.Mock(side_effect=OSError))
            self.assertEqual((art, daten["quellen"]), ("gescheitert", erwartet))


class Bank(unittest.TestCase):
    def test_groesse_geht_nur_wo_sie_wirkt(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            clip, arbeiter, saetze = Path(t) / "a.mp4", mock.Mock(), []
            clip.write_bytes(b"x" * 7)
            w = Werkbank(arbeiter, lambda: Path(t), mock.Mock(), saetze.append, mock.Mock())
            w.hinzu([(clip, {"art": "video", "dauer": 2.0})])
            self.assertEqual(w._sende.call_args[0][0]["dateien"][0]["bytes"], 7)
            for format, groesse in (("gif", 10), ("mp3", 10), ("mp4", 11), ("mp4", -10), ("mp4", 10.5)):
                w.umwandeln(format, "klein", groesse, ["d1"])
                w.schneide({"pfad": str(clip), "anfang": 0, "ende": 1, "lautstaerke": 100, "format": format, "ausschnitt": "original", "groesse": groesse})
            arbeiter.starte.assert_not_called()
            self.assertEqual(set(saetze), {"Dieser Clip lässt sich so nicht speichern."})
            w.umwandeln("mkv", "klein", 10.0, ["d1"])
            w.schneide({"pfad": str(clip), "anfang": 0, "ende": 1, "lautstaerke": 100, "format": "mp4", "ausschnitt": "original", "groesse": 50})
            self.assertEqual([a[0][0].groesse for a in arbeiter.starte.call_args_list], [10, 50])

    def test_umwandeln_nimmt_nur_die_genannten(self) -> None:
        """Die Seite sagt, welche Dateien sie meint; was nicht geht, lässt Python aus."""
        with tempfile.TemporaryDirectory() as t:
            clips = [Path(t) / n for n in ("a.mp4", "b.mp4", "c.wav")]
            for clip in clips:
                clip.touch()
            arbeiter, saetze = mock.Mock(), []
            w = Werkbank(arbeiter, lambda: Path(t), mock.Mock(), saetze.append, mock.Mock())
            w.hinzu([(c, {"art": "ton" if c.suffix == ".wav" else "video", "dauer": 2.0}) for c in clips])
            w.umwandeln("webm", "klein", 0, ["d2", "d3", "gibtsnicht"])  # d3 ist nur Ton
            self.assertEqual([a[0][0].quelle.name for a in arbeiter.starte.call_args_list], ["b.mp4"])
            w.umwandeln("webm", "klein", 0, ["d2"])  # läuft schon
            self.assertEqual((arbeiter.starte.call_count, saetze), (1, ["Es gibt nichts umzuwandeln."]))

    @unittest.skipIf(sys.platform != "win32" and os.geteuid() == 0, "root darf überall schreiben")
    def test_ergebnis_im_clip_ordner_wird_gesagt(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            stick, clips, gesendet = Path(t) / "stick", Path(t) / "clips", []
            stick.mkdir()
            clips.mkdir()
            (stick / "film.mp4").write_bytes(b"x")
            (clips / "clip.mp4").write_bytes(b"x")
            darf_schreiben(stick, False)
            try:
                w = Werkbank(mock.Mock(), lambda: clips, gesendet.append, mock.Mock(), mock.Mock())
                w.hinzu([(p, {"art": "video", "dauer": 1.0}) for p in (stick / "film.mp4", clips / "clip.mp4")])
                w.umwandeln("mkv", "mittel", 0, ["d1", "d2"])
            finally:
                darf_schreiben(stick, True)
            self.assertEqual([d["woanders"] for d in gesendet[-1]["dateien"]], [True, False])

    def test_ordner_der_quelle_antwortet_mit_einem_fehler(self) -> None:
        """Etwa ein Netzlaufwerk, das seit dem Hinzufügen weg ist. Die Datei bliebe sonst für immer bei „wartet“, und alle dahinter kämen nie dran."""
        with tempfile.TemporaryDirectory() as t:
            netz, clips, gesendet, echt = Path(t) / "netz", Path(t) / "clips", [], os.stat
            netz.mkdir()
            clips.mkdir()
            for pfad in (netz / "film.mp4", clips / "clip.mp4"):
                pfad.write_bytes(b"x")

            def stat(pfad: Any, *a: Any, **k: Any) -> os.stat_result:
                if str(pfad).startswith(str(netz)):
                    raise OSError(errno.EACCES, "nicht mehr da", str(pfad), 64)  # ERROR_NETNAME_DELETED; unter Linux darf man dort nicht mehr hinein
                return echt(pfad, *a, **k)
            w = Werkbank(mock.Mock(), lambda: clips, gesendet.append, mock.Mock(), mock.Mock())
            w.hinzu([(p, {"art": "video", "dauer": 1.0}) for p in (netz / "film.mp4", clips / "clip.mp4")])
            shutil.rmtree(netz)
            with mock.patch("os.stat", stat):
                w.umwandeln("mkv", "mittel", 0, ["d1", "d2"])
            self.assertEqual(w._arbeiter.starte.call_count, 2)
            self.assertEqual([d["woanders"] for d in gesendet[-1]["dateien"]], [True, False])

    def test_scheitern_meldet_sich(self) -> None:
        """Wer nicht gerade auf die Zeile mit dem Fortschritt schaut, erfährt es sonst nie. Abgebrochen hat er selbst."""
        with tempfile.TemporaryDirectory() as t:
            clips = [Path(t) / "a.mp4", Path(t) / "b.mp4"]
            for clip in clips:
                clip.touch()
            arbeiter, saetze = mock.Mock(), []
            w = Werkbank(arbeiter, lambda: Path(t), mock.Mock(), saetze.append, mock.Mock())
            schnitt = {"pfad": str(clips[0]), "anfang": 0, "ende": 1, "lautstaerke": 100, "format": "mp4", "ausschnitt": "original"}
            for starte in (lambda: w.schneide(schnitt), lambda: w.fuege_zusammen(clips, 0)):
                for art, daten, soll in (("gescheitert", {"text": "Der Datenträger ist voll."}, ["Der Datenträger ist voll."]), ("abgebrochen", {}, [])):
                    saetze.clear()
                    starte()
                    nummer = arbeiter.starte.call_args[0][0].id
                    for _ in range(2):  # auch doppelt gemeldet nur einmal
                        w.ereignis(art, {"id": nummer, **daten})
                    self.assertEqual(saetze, soll, art)

    def schneide(self, **daten: Any) -> Any:
        """Der Auftrag, der daraus wird, oder None nach einer Ablehnung."""
        with tempfile.TemporaryDirectory() as t:
            clip, arbeiter, toast = Path(t) / "a.mp4", mock.Mock(), mock.Mock()
            clip.touch()
            w = Werkbank(arbeiter, lambda: Path(t), mock.Mock(), toast, mock.Mock())
            w.schneide({"pfad": str(clip), "anfang": 0, "ende": 9, "lautstaerke": 100, "format": "mp4", "ausschnitt": "original", **daten})
            if arbeiter.starte.called:
                return arbeiter.starte.call_args[0][0]
            toast.assert_called_once_with("Dieser Clip lässt sich so nicht speichern.")
            return None

    def test_stuecke_und_tempo(self) -> None:
        a = self.schneide()  # ohne die neuen Felder wie bisher
        self.assertEqual((a.anfang, a.ende, a.stuecke, a.tempo), (0, 9, (), 1))
        a = self.schneide(stuecke=[[1, 2.5], [3, 4]], tempo=0.5)
        self.assertEqual((a.anfang, a.ende, a.stuecke, a.tempo), (1, 4, ((1, 2.5), (3, 4)), 0.5))
        self.assertEqual(self.schneide(stuecke=[[1, 2], [2, 3], [4, 5]]).stuecke, ((1, 3), (4, 5)))
        a = self.schneide(stuecke=[[1, 2], [2, 3]])
        self.assertEqual((a.anfang, a.ende, a.stuecke), (1, 3, ()))
        self.assertEqual(len(self.schneide(stuecke=[[i / 5, i / 5 + 0.1] for i in range(20)]).stuecke), 20)
        nan = float("nan")
        for falsch in ([], None, "x", [[1, 2], [1.5, 3]], [[3, 4], [1, 2]], [[2, 1]], [[1, 1.05]], [[-1, 2]], [[1, 9.5]], [[1, nan]], [[1]], [[1, 2, 3]],
                       [["1", 2]], [[True, 2]], [1, 2], [[i / 5, i / 5 + 0.1] for i in range(21)]):
            self.assertIsNone(self.schneide(stuecke=falsch), falsch)
        for falsch in (0, 3, -1, 1.25, nan, "2", None, True, [1]):
            self.assertIsNone(self.schneide(tempo=falsch), falsch)

    def test_lage_und_blende(self) -> None:
        a = self.schneide(ausschnitt="quadrat")
        self.assertEqual((a.lage, a.blende), (0.5, False))
        a = self.schneide(ausschnitt="quadrat", lage=0, blende=True)
        self.assertEqual((a.lage, a.blende), (0.0, True))
        self.assertEqual(self.schneide(lage=1).lage, 1)
        for falsch in (-0.01, 1.01, float("nan"), float("inf"), "0.5", None, True, [0.5]):
            self.assertIsNone(self.schneide(lage=falsch), falsch)
        for falsch in (0, 1, "true", None, [True]):
            self.assertIsNone(self.schneide(blende=falsch), falsch)

    def test_computerton_und_mikrofon(self) -> None:
        self.assertIsNone(self.schneide().stimmen)
        self.assertEqual(self.schneide(computer=100, mikrofon=0).stimmen, (100, 0))
        self.assertEqual(self.schneide(mikrofon=150.0).stimmen, (100, 150))
        for falsch in (-1, 151, float("nan"), "50", None, True, [50]):
            self.assertIsNone(self.schneide(computer=falsch, mikrofon=100), falsch)
            self.assertIsNone(self.schneide(computer=100, mikrofon=falsch), falsch)

    def test_standbild(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            clip, arbeiter, saetze = Path(t) / "a.mp4", mock.Mock(), []
            clip.touch()
            w = Werkbank(arbeiter, lambda: Path(t), mock.Mock(), saetze.append, mock.Mock())
            gut = {"pfad": str(clip), "zeit": 1.5, "ausschnitt": "quadrat"}
            for falsch in ({"pfad": "/etc/passwd"}, {"zeit": -1}, {"zeit": "1"}, {"zeit": float("inf")}, {"ausschnitt": "rund"}, {"lage": 2}, {"lage": "0"}):
                w.halte_fest({**gut, **falsch})
            arbeiter.halte_fest.assert_not_called()
            self.assertEqual(saetze, ["Dieses Bild lässt sich nicht speichern."] * 7)
            w.halte_fest(gut)
            w.halte_fest(gut)  # Doppelklick
            a = arbeiter.halte_fest.call_args_list
            self.assertEqual([(x[0][0].stamm, x[0][0].anfang, x[0][0].ausschnitt) for x in a], [("a (Bild)", 1.5, "quadrat")])
            w.ereignis("fertig", {"id": a[0][0][0].id, "pfad": Path(t) / "a (Bild).png"})
            self.assertEqual(saetze[-1], "„a (Bild).png“ gespeichert")
            w.halte_fest({**gut, "lage": 0.25})
            self.assertEqual([x[0][0].lage for x in a], [0.5, 0.25])
            w.ereignis("gescheitert", {"id": a[1][0][0].id, "text": "Der Datenträger ist voll."})
            self.assertEqual(saetze[-1], "Der Datenträger ist voll.")


class Meldungen(Basis):
    def test_saetze(self) -> None:
        muell = self.t / "muell.mp4"
        muell.write_bytes(b"kein Video" * 100)
        self.assertIsNone(umwandler.lies(muell))
        self.assertEqual(self.scheitert("mp4", muell), "Diese Datei lässt sich nicht lesen.")
        self.assertEqual(self.scheitert("mp4", self.t / "weg.mp4"), "Die Datei ist nicht mehr da.")
        self.assertEqual(self.scheitert("mp4", TONDATEI), "Diese Datei enthält nur Ton. Bitte ein Tonformat wählen.")
        self.assertEqual(self.scheitert("mp3", STUMM), "Dieses Video hat keinen Ton.")
        self.assertEqual(self.scheitert("mp4", anfang=5.0), "Der gewählte Abschnitt liegt außerhalb der Datei.")
        with mock.patch.object(umwandler.shutil, "which", return_value=None):
            self.assertEqual(self.scheitert("mp4"), "FFmpeg wurde nicht gefunden.")

    def test_platte_voll_recht_name(self) -> None:
        for nummer, satz in ((errno.ENOSPC, "Der Datenträger ist voll."),
                             (errno.EACCES, "In diesem Ordner darf nicht geschrieben werden."),
                             (errno.ENAMETOOLONG, "Der Dateiname ist zu lang.")):
            with mock.patch.object(umwandler, "_lege_ab", side_effect=OSError(nummer, "x")), \
                    self.assertLogs(umwandler._log):
                self.assertEqual(self.scheitert("wav", TONDATEI), satz)
        self.assertEqual(umwandler._satz("av_interleaved_write_frame(): No space left on device"),
                         "Der Datenträger ist voll.")
        self.assertEqual(umwandler._satz("aus.mp4: Permission denied"),
                         "In diesem Ordner darf nicht geschrieben werden.")
        with mock.patch("builtins.open", side_effect=PermissionError()):
            self.assertEqual(self.scheitert("wav", TONDATEI), "Die Datei darf nicht gelesen werden.")

    def test_unbekannt_und_verschwunden_im_lauf(self) -> None:
        with mock.patch.object(umwandler, "_tonteil", return_value=["-c:a", "gibtsnicht"]), \
                self.assertLogs(umwandler._log) as log:
            self.assertEqual(self.scheitert("flac", TONDATEI), "Das Umwandeln ist nicht gelungen.")
        self.assertIn("gibtsnicht", "".join(log.output))
        quelle = self.t / "fluechtig.wav"
        shutil.copyfile(TONDATEI, quelle)
        echt = umwandler._tonteil

        def weg(*alles: Any) -> list[str]:
            quelle.unlink()
            return echt(*alles)
        with mock.patch.object(umwandler, "_tonteil", weg), self.assertLogs(umwandler._log):
            self.assertEqual(self.scheitert("flac", quelle), "Die Datei ist nicht mehr da.")


class Hdr(Basis):
    """Eine weiße Fläche mit 203 nit. Ohne Anpassung käme sie grau heraus."""

    def quelle(self, trc: str, weiss: int, tags: str = "colorspace=bt2020nc:color_primaries=bt2020") -> Path:
        ziel = self.t / f"{trc}.mkv"
        ffmpeg("-f", "lavfi", "-i", "color=s=320x180:r=30:d=1", "-vf", f"format=yuv420p10le,geq=lum={weiss}:cb=512:cr=512,"
               f"setparams=range=tv:{tags}:color_trc={trc}", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-color_trc", trc, ziel)
        return ziel

    def hell(self, pfad: Path) -> int:
        return ffmpeg("-i", pfad, "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-")[320 * 90 + 160]

    def test_erkennt_nur_gekennzeichnetes(self) -> None:
        for strom, erwartet in (("hevc (Main 10), yuv420p10le(tv, bt2020nc/bt2020/smpte2084, progressive), 320x180", True),
                                ("vp9 (Profile 2), yuv420p10le(tv, bt2020nc/bt2020/arib-std-b67), 320x180", True),
                                ("hevc (Main 10), yuv420p10le(bt2020nc/bt2020/smpte2084), 320x180", True),
                                ("hevc (Main 10), yuv420p10le(tv, bt2020nc/bt2020/bt2020-10), 320x180", False),
                                ("h264 (High), yuv420p(tv, bt709, progressive), 320x180", False), ("hevc (Main 10), yuv420p10le(tv), 320x180", False)):
            self.assertIs("tonemap" in hdr.filter_dazu(strom), erwartet, strom)
        self.assertIn("setparams=color_primaries=bt2020,", hdr.filter_dazu("(tv, bt2020nc/unknown/smpte2084)"))

    def test_umwandeln_und_standbild(self) -> None:
        for trc, weiss in (("smpte2084", 573), ("arib-std-b67", 721)):  # je 203 nit
            quelle = self.quelle(trc, weiss)
            self.assertLess(self.hell(quelle), 195)
            for format, werte in (("mp4", {}), ("webm", {"qualitaet": "klein"}), ("gif", {}), ("mp4", {"groesse": 10}),
                                  ("mkv", {"stuecke": ((0.0, 0.3), (0.6, 0.9)), "ausschnitt": "quadrat"})):
                with self.subTest(trc, format=format, **werte):
                    ergebnis = self.wandle(format, quelle, **werte)
                    self.assertGreater(ffmpeg("-i", ergebnis, "-frames:v", "1", "-vf", "scale=320:180", "-pix_fmt", "gray", "-f", "rawvideo", "-")[320 * 90 + 160], 205)
                    self.assertEqual(umwandler._untersuche(ergebnis)["hdr"], "")
            self.meldungen.clear()
            self.u.halte_fest(Auftrag(id="b", quelle=quelle, ordner=self.ziel, stamm="bild", format="png"))
            art, daten = self.ende("b")
            self.assertEqual(art, "fertig")
            self.assertGreater(self.hell(daten["pfad"]), 205)

    def test_vorschaubild(self) -> None:
        clip = Bibliothek(self.t / "vorschau").eintrag(self.quelle("smpte2084", 573))
        self.assertIsNotNone(clip)
        self.assertGreater(self.hell(next((self.t / "vorschau").glob("*.jpg"))), 205)

    def test_filter_fehlt(self) -> None:
        """Dann bleibt es wie früher: blass, aber es geht."""
        quelle = self.quelle("smpte2084", 573)
        with mock.patch.object(hdr, "filter_dazu", return_value="gibtesnicht=1"):
            with self.assertLogs(umwandler._log, "WARNING"):
                self.wandle("mp4", quelle)
            with self.assertLogs(umwandler._log, "WARNING"):
                umwandler._halte_fest(Auftrag(id="b", quelle=quelle, ordner=self.ziel, stamm="bild", format="png"))
            clip = Bibliothek(self.t / "vorschau").eintrag(quelle)
        self.assertTrue(clip and clip["bild"])
        self.assertEqual(self.reste(), [])


if __name__ == "__main__":
    unittest.main()
