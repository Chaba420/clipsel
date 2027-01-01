"""Clips zusammenfügen mit kleinen künstlichen Videos (läuft unter Linux und Windows).

Jede Sekunde wird das Bild 0,1 Sekunden lang weiß, und genau so lange ist ein Ton zu hören. So zeigt sich an jeder Naht, ob Bild
und Ton noch zusammengehören.
"""
import hashlib
import subprocess
import tempfile
import time
import unittest
from array import array
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import hdr, umwandler, verbinden
from clipping.umwandler import Auftrag
from clipping.werkbank import Werkbank
from tests.test_umwandler import WENIG, Attrappe, Basis, ffmpeg

# Wie die Aufnahme: kein B-Bild, jede Sekunde ein Schlüsselbild
AUFNAHME = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-sc_threshold", "0", "-g", "60", "-bf", "0"]
B_BILDER = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
_ordner: tempfile.TemporaryDirectory


def setUpModule() -> None:
    global _ordner
    _ordner = tempfile.TemporaryDirectory()


def tearDownModule() -> None:
    _ordner.cleanup()


def blitze(name: str, dauer: int = 2, mass: str = "320x180", rate: int = 60, ton: int = 48000, kanaele: int = 2, filter_: str = "null",
           bild: list[str] = AUFNAHME, laut: list[str] = ["-c:a", "aac"]) -> Path:
    ziel = Path(_ordner.name) / name
    if not ziel.exists():
        an = "lt(mod(t+0.0001,1),0.1)"
        eingang = ["-f", "lavfi", "-i", f"color=0x202020:s={mass}:r={rate}:d={dauer},drawbox=t=fill:color=white:enable='{an}',{filter_}"]
        if ton:
            eingang += ["-f", "lavfi", "-i", f"aevalsrc='if({an.replace('t+0.0001', 't')},0.5*sin(2*PI*1000*t),0)':s={ton}:d={dauer}",
                        "-ac", kanaele, *laut]
        ffmpeg(*eingang, *bild, ziel)
    return ziel


def clipsel(name: str, dauer: int) -> Path:
    """Aus Stücken des Puffers, wie der Motor es macht: Bild und Ton beginnen und enden dann nicht genau zusammen."""
    ziel = Path(_ordner.name) / name
    if not ziel.exists():
        ganz = blitze(f"{name}.ts", dauer + 2, laut=["-c:a", "aac", "-b:a", "192k", "-f", "mpegts"])
        ffmpeg("-i", ganz, "-map", "0", "-c", "copy", "-f", "segment", "-segment_time", "1", "-segment_format", "mpegts", ziel.with_suffix(".%d.ts"))
        stuecke = b"".join(ziel.with_suffix(f".{i}.ts").read_bytes() for i in range(1, 1 + dauer))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "mpegts", "-i", "pipe:0", "-map", "0", "-c", "copy", str(ziel)], input=stuecke, check=True)
    return ziel


class Zusammenfuegen(Basis):
    def fuege(self, *quellen: Path, **werte: Any) -> Path:
        vorher = {q: (hashlib.sha256(q.read_bytes()).digest(), q.stat().st_mtime_ns) for q in quellen}
        pfad = self.wandle("mp4", quellen[0], quellen=quellen, qualitaet="beste", **werte)
        self.assertEqual({q: (hashlib.sha256(q.read_bytes()).digest(), q.stat().st_mtime_ns) for q in quellen}, vorher)
        self.assertEqual(self.reste(), [])
        anteile = [d["anteil"] for n, d in self.meldungen if n == "laeuft"]
        self.assertEqual(anteile, sorted(anteile))
        self.meldungen.clear()
        return pfad

    def bildzeiten(self, pfad: Path) -> list[float]:
        zeilen = ffmpeg("-i", pfad, "-map", "0:v", "-c", "copy", "-f", "framecrc", "-").decode().splitlines()
        zaehler, nenner = next(z for z in zeilen if z.startswith("#tb")).split()[-1].split("/")
        return sorted(int(z.split(",")[2]) * int(zaehler) / int(nenner) for z in zeilen if not z.startswith("#"))

    def blitzzeiten(self, pfad: Path) -> list[float]:
        zeiten = self.bildzeiten(pfad)
        # nur die Mitte: Balken stören dort nicht
        roh = ffmpeg("-xerror", "-i", pfad, "-map", "0:v", "-vf", "crop=iw/8:ih/8,scale=2:2,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-")
        hell = [roh[i] > 130 for i in range(0, len(roh), 4)]
        self.assertEqual(len(hell), len(zeiten))
        return [z for i, z in enumerate(zeiten) if hell[i] and (i == 0 or not hell[i - 1])]

    def tonzeiten(self, pfad: Path) -> list[float]:
        werte = array("h", ffmpeg("-i", pfad, "-map", "0:a", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"))
        aus, zuletzt = [], -48000
        for i, w in enumerate(werte):
            if abs(w) > 3000:
                if i - zuletzt > 12000:
                    aus.append(i / 48000)
                zuletzt = i
        return [z for z in aus if z < len(werte) / 48000 - 0.03]  # im letzten Tonpaket steckt oft schon der Anfang vom nächsten Ton

    def pruefe(self, pfad: Path, blitz: list[float], ton: Any = None, dauer: float = 0, rate: int = 60) -> None:
        """`blitz`: wann das Bild weiß werden muss, `ton`: wann etwas zu hören sein muss, sonst dasselbe."""
        ist = self.blitzzeiten(pfad)
        self.assertEqual(len(ist), len(blitz), ist)
        for soll, z in zip(blitz, ist):
            self.assertAlmostEqual(z, soll, delta=1.01 / rate)
        # Der Ton gehört zum Bild, nicht zu einer runden Zeit
        gehoert = ist if ton is None else [min(ist, key=lambda z, t=t: abs(z - t)) for t in ton]
        laut = self.tonzeiten(pfad) if ton != [] else []
        self.assertEqual(len(laut), len(gehoert), laut)
        for soll, z in zip(gehoert, laut):
            self.assertAlmostEqual(z, soll, delta=0.015)
        self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], dauer or len(blitz), delta=0.06)

    def gleichmaessig(self, pfad: Path, rate: int = 60) -> None:
        zeiten = self.bildzeiten(pfad)
        self.assertAlmostEqual(min(b - a for a, b in zip(zeiten, zeiten[1:])), 1 / rate, delta=0.0002)
        self.assertAlmostEqual(max(b - a for a, b in zip(zeiten, zeiten[1:])), 1 / rate, delta=0.0002)

    def ohne_kodieren(self) -> Any:
        """Kein Encoder für Bilder darf laufen."""
        return mock.patch.object(umwandler, "_videoteil", side_effect=AssertionError("neu kodiert"))

    def test_eigene_clips_bleiben_unveraendert(self) -> None:
        quellen = (clipsel("e1.mp4", 2), clipsel("e2.mp4", 1), clipsel("e3.mp4", 3))
        with self.ohne_kodieren():
            pfad = self.fuege(*quellen)
        self.pruefe(pfad, [0, 1, 2, 3, 4, 5])
        self.gleichmaessig(pfad)  # an der Naht steht das Bild nicht

        def bilder(p: Path) -> list[str]:
            return [z.split(",")[-1] for z in ffmpeg("-i", p, "-map", "0:v", "-f", "framemd5", "-").decode().splitlines() if z[:1] != "#"]
        self.assertEqual(bilder(pfad), [b for q in quellen for b in bilder(q)])

    def test_b_bilder_und_stumme(self) -> None:
        a, stumm, b = blitze("b1.mp4", bild=B_BILDER), blitze("b2.mp4", 1, bild=B_BILDER, ton=0), blitze("b3.mp4", bild=B_BILDER)
        with self.ohne_kodieren():
            self.pruefe(self.fuege(a, stumm, b), [0, 1, 2, 3, 4], [0, 1, 3, 4])
            pfad = self.fuege(stumm, a)
            self.pruefe(pfad, [0, 1, 2], [1, 2])
            self.gleichmaessig(pfad)
            ohne = self.fuege(stumm, blitze("b4.mp4", bild=B_BILDER, ton=0))
            self.pruefe(ohne, [0, 1, 2], [])
            self.assertFalse(umwandler.lies(ohne)["ton"])

    def test_verschiedene(self) -> None:
        """Maß, Bildrate, Abtastrate, Kanäle, Codec und Container wechseln, einer ist stumm, einer hat variable Bildrate."""
        quellen = (clipsel("e1.mp4", 2), blitze("hoch.mp4", 1, "180x320", 30, 44100, 1, bild=B_BILDER), blitze("alt.mkv", 1, "160x120", 25, 0),
                   blitze("netz.webm", 2, rate=30, bild=["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8"], laut=["-c:a", "libopus"]),
                   blitze("wechselnd.mp4", 2, filter_="select='not(between(mod(n,20),12,17))'", bild=["-fps_mode", "vfr", *B_BILDER]),
                   blitze("voll.mov", 1, "640x360", 60, bild=["-vf", "scale=out_range=pc,format=yuvj420p", "-c:v", "libx264"]))
        pfad = self.fuege(*quellen)
        self.pruefe(pfad, list(range(9)), [0, 1, 2, 4, 5, 6, 7, 8])
        self.gleichmaessig(pfad)
        info = umwandler._untersuche(pfad)
        self.assertEqual((info["breite"], info["hoehe"], info["fps"], info["farbe"]), (640, 360, 60, ("tv", "bt709")))

    def test_balken_statt_verzerren(self) -> None:
        breit = blitze("breit.mp4", 2)
        hoch = blitze("grau.mp4", 1, "90x160", 30, filter_="lutyuv=y=150:u=128:v=128")
        pfad = self.fuege(breit, hoch)
        self.assertEqual(self.mass(pfad), (320, 180))
        roh = ffmpeg("-ss", "2.5", "-i", pfad, "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-")[320 * 90:320 * 91]
        self.assertLess(max(roh[:105]), 8)
        self.assertLess(max(roh[-105:]), 8)
        self.assertGreater(min(roh[115:-115]), 100)  # 180 hoch, 101 breit

    def test_kurzes_letztes_bild_bleibt(self) -> None:
        """Dauert das letzte Bild laut Datei kürzer als eines im Ergebnis, ließ `fps` es weg, und bis zum Ende des Tons stand das vorige."""
        quelle = self.t / "ende.mp4"
        ffmpeg("-f", "lavfi", "-i", "color=black:s=320x180:r=120:d=2,drawbox=t=fill:color=white:enable='gte(n,121)',select='eq(n,0)+eq(n,121)'", "-f", "lavfi", "-i", "sine=d=2",
               "-fps_mode", "passthrough", "-enc_time_base", "1/90000", "-c:v", "libx264", "-bf", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", quelle)
        roh = ffmpeg("-i", self.fuege(quelle, blitze("a.mp4")), "-vf", "fps=60,scale=1:1,format=gray", "-f", "rawvideo", "-")
        self.assertLess(roh[50], 20)
        self.assertGreater(min(roh[63:118]), 200)

    def test_farben_bleiben(self) -> None:
        """Rot nach BT.601 und Rot nach BT.709 sehen auch im gemeinsamen Clip gleich aus."""
        clips = [blitze(f"rot{matrix}.mp4", 1, filter_="format=rgb24,geq=r=200:g=40:b=40", bild=[
            "-vf", f"scale=out_color_matrix={matrix}:out_range=tv,format=yuv420p", "-colorspace", tag, "-color_range", "tv", "-c:v", "libx264", "-qp", "5"])
            for matrix, tag in (("bt601", "smpte170m"), ("bt709", "bt709"))]
        pfad = self.fuege(*clips)
        for zeit in ("0.5", "1.5"):
            r, g, b = ffmpeg("-ss", zeit, "-i", pfad, "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709,crop=2:2", "-pix_fmt", "rgb24", "-f", "rawvideo", "-")[:3]
            for ist, soll in ((r, 200), (g, 40), (b, 40)):
                self.assertAlmostEqual(ist, soll, delta=8)

    def test_hdr_neben_sdr(self) -> None:
        weiss = Path(_ordner.name) / "hdr.mkv"
        ffmpeg("-f", "lavfi", "-i", "color=s=320x180:r=30:d=1", "-vf", "format=yuv420p10le,geq=lum=573:cb=512:cr=512,setparams=range=tv:"
               "colorspace=bt2020nc:color_primaries=bt2020:color_trc=smpte2084", "-c:v", "libx265", "-x265-params", "log-level=none:chromaloc=2",
               "-color_primaries", "bt2020", "-colorspace", "bt2020nc", "-color_trc", "smpte2084", weiss)
        self.assertTrue(umwandler._untersuche(weiss)["hdr"])
        koepfe: list[bytes] = []

        def merke(ordner: Path) -> None:
            koepfe.extend(ffmpeg("-i", p, "-c", "copy", "-f", "framecrc", "-").split(b"\n")[0] for p in sorted(ordner.glob("[0-9].mp4")))
            aufraeumen(ordner)
        aufraeumen = umwandler._entferne_ordner
        with mock.patch.object(umwandler, "_entferne_ordner", merke):
            pfad = self.fuege(blitze("breit.mp4", 2), weiss)
        self.assertEqual((len(koepfe), len(set(koepfe))), (2, 1), koepfe)  # der Decoder merkt von der Naht nichts
        grau = ffmpeg("-ss", "2.5", "-i", pfad, "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-")
        self.assertGreater(grau[320 * 90 + 160], 205)
        self.assertEqual(umwandler._untersuche(pfad)["hdr"], "")

    def test_mono_wird_nicht_leiser(self) -> None:
        def spitze(pfad: Path) -> float:
            return max(map(abs, array("h", ffmpeg("-ss", "2.02", "-t", "0.05", "-i", pfad, "-map", "0:a", "-f", "s16le", "-")))) / 32768
        self.assertAlmostEqual(spitze(self.fuege(blitze("breit.mp4", 2), blitze("mono.mp4", 1, kanaele=1))), 0.5, delta=0.05)

    def test_hoechstgroesse(self) -> None:
        rauschen = [blitze(f"r{i}.mp4", 2, "1280x720", 30, filter_="noise=alls=80:allf=t", bild=["-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
                                                                                                "-pix_fmt", "yuv420p"]) for i in (1, 2)]
        self.assertGreater(sum(r.stat().st_size for r in rauschen), 12_000_000)
        pfad = self.fuege(*rauschen, groesse=10)
        self.assertLessEqual(pfad.stat().st_size, 10_000_000)
        self.pruefe(pfad, [0, 1, 2, 3], rate=30)
        with self.ohne_kodieren(), mock.patch.object(umwandler, "_videoteil_begrenzt", side_effect=AssertionError("neu kodiert")):
            self.assertEqual(self.mass(self.fuege(clipsel("e1.mp4", 2), clipsel("e2.mp4", 1), groesse=10)), (320, 180))  # passt schon

    def test_kopie_misslingt(self) -> None:
        """Kommt beim Kopieren etwas Falsches heraus, wird neu kodiert."""
        echt = verbinden.liste
        rufe: list[int] = []

        def falsch(eintraege: Any) -> bytes:
            rufe.append(1)
            return echt(eintraege[:1] if len(rufe) == 1 else eintraege)
        with mock.patch.object(verbinden, "liste", falsch), self.assertLogs(umwandler._log, "ERROR"):
            self.pruefe(self.fuege(clipsel("e1.mp4", 2), clipsel("e2.mp4", 1)), [0, 1, 2])
        self.assertEqual(len(rufe), 2)

    def test_grafikkarte_faellt_aus(self) -> None:
        self.u._nvenc = False
        with mock.patch.object(umwandler, "_GESUCHT", ("amf",)):
            attrappe = Attrappe(self, "h264_amf", WENIG, WENIG, WENIG, "mitten")  # zwei Proben, der erste Clip, dann ist Schluss
            with self.assertLogs(umwandler._log):
                self.pruefe(self.fuege(clipsel("e1.mp4", 2), blitze("hoch.mp4", 1, "180x320", 30, 44100, 1, bild=B_BILDER)), [0, 1, 2])
        self.assertEqual(len(attrappe.aufrufe), 4)

    def test_namen(self) -> None:
        namen = ("it's 'so' %d #1.mp4", "ä 🎮 [x].mp4", "-i.mp4")
        quellen = []
        for name in namen:
            quellen.append(self.t / name)
            quellen[-1].write_bytes(clipsel("e2.mp4", 1).read_bytes())
        self.ziel.mkdir()
        (self.ziel / "aus.mp4").write_bytes(b"schon da")
        with self.ohne_kodieren():
            pfad = self.fuege(*quellen)
        self.pruefe(pfad, [0, 1, 2])
        self.assertEqual((pfad.name, (self.ziel / "aus.mp4").read_bytes()), ("aus (2).mp4", b"schon da"))

    def test_ein_graph_fuer_bild_und_ton(self) -> None:
        """Mit zwei Graphen an derselben Eingabe bleibt FFmpeg 8.0 manchmal stehen."""
        self.assertEqual(umwandler._ein_graph(["-i", "a", "-map", "0:0", "-vf", "fps=30", "-y", "b.mp4", "-map", "0:1", "-af", "apad", "-y", "c"]),
                         ["-i", "a", "-filter_complex", "[0:0]fps=30[aus0];[0:1]apad[aus1]", "-map", "[aus0]", "-y", "b.mp4", "-map", "[aus1]", "-y", "c"])
        einer = ["-i", "a", "-map", "0:0", "-vf", "fps=30", "-map", "0:1", "-c:a", "copy", "b.mp4"]
        self.assertEqual(umwandler._ein_graph(einer), einer)

    def test_viele_brauchen_keinen_langen_befehl(self) -> None:
        befehle, echt = [], subprocess.Popen

        def merke(befehl: list[str], **werte: Any) -> Any:
            befehle.append(subprocess.list2cmdline(befehl))
            return echt(befehl, **werte)
        quellen = (clipsel("e2.mp4", 1), blitze("hoch.mp4", 1, "180x320", 30, 44100, 1, bild=B_BILDER)) * 8
        with mock.patch.object(umwandler.subprocess, "Popen", merke):
            pfad = self.fuege(*quellen)
        self.pruefe(pfad, list(range(16)))
        self.assertLess(max(map(len, befehle)) + 3 * 260, 8000)
        self.assertLessEqual(max(b.count(" -i ") for b in befehle), 2)

    def test_scheitert_verstaendlich(self) -> None:
        echt = umwandler._pruefe_laenge
        gut, kaputt, ton = clipsel("e2.mp4", 1), self.t / "kaputt.mp4", self.t / "ton.mp4"
        kaputt.write_bytes(b"nichts")
        ffmpeg("-f", "lavfi", "-i", "sine=d=1", "-c:a", "aac", ton)
        self.assertEqual(self.scheitert("mp4", gut, quellen=(gut, self.t / "weg.mp4")), "„weg.mp4“ ist nicht mehr da.")
        for datei in (kaputt, ton):
            self.assertEqual(self.scheitert("mp4", gut, quellen=(gut, datei)), f"„{datei.name}“ lässt sich nicht lesen.")
        for quellen, werte in (((gut,), {}), ((gut, gut), {"groesse": 11}), ((gut,) * 101, {})):
            self.assertEqual(self.scheitert("mp4", gut, quellen=quellen, **werte), umwandler._SONST)
        self.assertEqual(self.scheitert("mkv", gut, quellen=(gut, gut)), umwandler._SONST)
        with mock.patch.object(umwandler, "_MINDESTRATE", 10 ** 9), mock.patch.object(umwandler, "_pruefe_laenge", lambda a, laenge, _: echt(a, laenge, 1e9)):
            self.assertIn("Für 10 MB ist das zu lang", self.scheitert("mp4", gut, quellen=(gut, gut), groesse=10))
        with mock.patch.object(umwandler.shutil, "disk_usage", return_value=mock.Mock(free=5)):
            self.assertEqual(self.scheitert("mp4", gut, quellen=(gut, gut)), umwandler._VOLL)

    def test_balken_laeuft_gleichmaessig(self) -> None:
        """Kopieren und Ton kodieren kosten am Ende die meiste Zeit. Bei zwei Stunden stand der Balken erst auf 0 und dann minutenlang über 90 %."""
        quellen, staende, echt = (clipsel("a.mp4", 3), clipsel("b.mp4", 2)), [], self.u._ffmpeg

        def lauf(*args: Any) -> None:
            echt(*args)
            staende.append(max((d["anteil"] for n, d in self.meldungen if n == "laeuft"), default=0))
        with mock.patch.object(self.u, "_ffmpeg", lauf):
            self.fuege(*quellen)
        self.assertEqual(len(staende), 5)  # zweimal lesen, zweimal Ton, zusammen
        self.assertGreater(staende[1], 0.05)
        self.assertLess(staende[3], 0.4)

    def test_abbrechen(self) -> None:
        lang = self.t / "lang.mp4"
        ffmpeg("-stream_loop", "59", "-i", blitze("breit.mp4", 2), "-c", "copy", lang)
        id = self.reihe_ein("mp4", lang, quellen=(lang, blitze("hoch.mp4", 1, "180x320", 30, 44100, 1, bild=B_BILDER)), qualitaet="beste")
        bis = time.monotonic() + 30
        while not any(n == "laeuft" and d["anteil"] > 0 for n, d in list(self.meldungen)):
            self.assertLess(time.monotonic(), bis)
            time.sleep(0.01)
        self.u.brich_ab(id)
        self.assertEqual(self.ende(id)[0], "abgebrochen")
        self.assertEqual(list(self.ziel.iterdir()), [])


class Rechnen(unittest.TestCase):
    def test_rahmen_und_rate(self) -> None:
        self.assertEqual(verbinden.rahmen([(1280, 720, 20), (2160, 3840, 30), (1920, 1080, 20)]), (1920, 1080))  # das meiste ist quer
        self.assertEqual(verbinden.rahmen([(1366, 768, 5), (1920, 1080, 5), (1080, 1920, 9)]), (1920, 1080))
        self.assertEqual(verbinden.rahmen([(640, 480, 5), (480, 640, 5)]), (640, 480))
        self.assertEqual([verbinden.bildrate(r) for r in ([30, 60], [30, 30], [240, 60])], [60, 30, 120])

    def test_pakete(self) -> None:
        kopf = ["#extradata 0:       40, 0x2ad10db0", "#software: x", "#tb 0: 1/100", "#dimensions 0: 2x2"]
        p = verbinden.lies_pakete([*kopf, "0,  2,  2,  2,  9, 0x1", "0,  4,  4,  2,  9, 0x1, F=0x0"], 0.5)
        self.assertEqual((p.kopf, p.beginn, p.ende, p.sauber), (("#extradata 0: 40, 0x2ad10db0", "#tb 0: 1/100", "#dimensions 0: 2x2"), 0.02, 0.06, True))
        for zeilen, grund in ((["0, 0, 0, 2, 9, 0x1, F=0x0"], "kein Schlüsselbild"), (["0, 0, 0, 2, 9, 0x1", "0, 0, 2, 2, 9, 0x1"], "steht"),
                              (["0, 0, 0, 2, 9, 0x1", "0, NOPTS, NOPTS, 2, 9, 0x1"], "ohne Zeit"), (["0, -4, -2, 2, 9, 0x1, F=0x5", "0, 0, 0, 2, 9, 0x1"], "verworfen")):
            self.assertFalse(verbinden.lies_pakete([*kopf, *zeilen], 0.5).sauber, grund)
        self.assertEqual(verbinden.lies_pakete([*kopf, "0, 0, 0, 0, 9, 0x1"], 0.5).ende, 0.5)
        self.assertIsNone(verbinden.lies_pakete(kopf, 0.5))
        self.assertEqual(verbinden.grenzen(p, 0.09), (0.02, 0.06))
        self.assertEqual(verbinden.grenzen(p, 0.9), (0.02, 0.9))  # der Ton geht viel weiter

    def test_beginnt_neu(self) -> None:
        self.assertTrue(verbinden.beginnt_neu(b"\0\0\0\1\x67xx\0\0\0\1\x68x\0\0\1\x06x\0\0\1\x65x"))
        self.assertFalse(verbinden.beginnt_neu(b"\0\0\0\1\x67xx\0\0\1\x41x\0\0\1\x65"))
        self.assertFalse(verbinden.beginnt_neu(b""))

    def test_farbe(self) -> None:
        with mock.patch.object(umwandler, "_frage") as frage:
            for angabe, farbe in (("yuv420p", ("", "")), ("yuv420p(progressive)", ("", "progressive")), ("yuv420p(tv, bt709, progressive)", ("tv", "bt709")),
                                  ("yuvj420p(pc, bt470bg/unknown/unknown, progressive)", ("pc", "bt470bg")), ("yuv420p(tv)", ("tv", "")),
                                  ("yuv420p(tv, progressive)", ("tv", "progressive"))):
                frage.return_value = ("Input #0, x\n  Duration: 00:00:01.00\n"
                                      f"  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), {angabe}, 640x360 [SAR 1:1 DAR 16:9], 60 fps, 60 tbr\n"
                                      "  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, mono, fltp, 191 kb/s\n")
                info = umwandler._untersuche(Path("x"))
                self.assertEqual((info["farbe"], info["mono"], info["breite"]), (farbe, True, 640), angabe)
        self.assertEqual(hdr.filter_dazu("(tv, bt709, progressive)"), "")


class Bank(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        self.clips = [self.t / f"{n}.mp4" for n in "abc"]
        for c in self.clips:
            c.touch()
        self.arbeiter, self.saetze, self.sende, self.fertig = mock.Mock(), [], mock.Mock(), mock.Mock()
        self.w = Werkbank(self.arbeiter, lambda: self.t, self.sende, self.saetze.append, self.fertig)

    def stand(self) -> Any:
        return [c[0][0]["verbund"] for c in self.sende.call_args_list if "verbund" in c[0][0]][-1]

    def test_auftrag_und_stand(self) -> None:
        folge = [self.clips[2], self.clips[0]]
        self.w.fuege_zusammen(folge, 20.0)
        a: Auftrag = self.arbeiter.starte.call_args[0][0]
        self.assertEqual((a.quellen, a.quelle, a.ordner, a.stamm, a.format, a.qualitaet, a.groesse),
                         (tuple(folge), folge[0], self.t, "c (zusammengefügt)", "mp4", "beste", 20))
        self.assertEqual(self.stand(), {"zustand": "wartet", "anteil": 0.0, "text": "", "ergebnis": None})
        self.assertEqual([self.w.in_arbeit(c) for c in self.clips], [True, False, True])
        self.w.fuege_zusammen(self.clips, 0)  # einer nach dem anderen
        self.assertEqual((self.arbeiter.starte.call_count, self.saetze), (1, ["Es werden noch Clips zusammengefügt."]))
        self.w.ereignis("laeuft", {"id": a.id, "anteil": 0.5})
        self.assertEqual((self.stand()["zustand"], self.stand()["anteil"]), ("laeuft", 0.5))
        self.w.brich_verbund_ab()
        self.arbeiter.brich_ab.assert_called_once_with(a.id)
        neu = self.t / "c (zusammengefügt).mp4"
        neu.touch()
        self.w.ereignis("fertig", {"id": a.id, "pfad": neu})
        self.assertEqual(self.stand(), {"zustand": "fertig", "anteil": 1.0, "text": f"Fertig: {neu.name}", "ergebnis": str(neu)})
        self.fertig.assert_called_once_with(neu, False)
        self.assertFalse(self.w.in_arbeit(self.clips[0]))
        anders = self.t / "anders.mp4"
        self.w.umbenannt(neu, anders)
        self.assertEqual((self.stand()["ergebnis"], self.stand()["text"]), (str(anders), "Fertig: anders.mp4"))
        self.w.geloescht(anders)
        self.assertIsNone(self.stand())

    def test_falsches(self) -> None:
        for pfade, groesse in ((self.clips[:1], 0), ([], 0), (self.clips, 11), (self.clips, -10), (self.clips, 10.5),
                               ([self.clips[0], self.t / "weg.mp4"], 0), ([self.clips[0], Path(__file__)], 0), ([self.clips[0], self.t], 0),
                               (self.clips * 34, 0)):
            self.w.fuege_zusammen(pfade, groesse)
        self.arbeiter.starte.assert_not_called()
        self.assertEqual(self.saetze, ["Diese Clips lassen sich so nicht zusammenfügen."] * 9)

    def test_langer_name(self) -> None:
        lang = self.t / ("ü" * 110 + ".mp4")
        lang.touch()
        self.w.fuege_zusammen([lang, self.clips[0]], 0)
        stamm = self.arbeiter.starte.call_args[0][0].stamm
        self.assertTrue(stamm.endswith("ü (zusammengefügt)"))
        self.assertLess(len(f"{stamm} (99).mp4".encode()), 256)


if __name__ == "__main__":
    unittest.main()
