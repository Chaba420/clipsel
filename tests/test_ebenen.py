"""Text über dem Bild: Prüfung, Zeiten und das Ergebnis, nachgemessen an grauen Flächen (läuft unter Linux und Windows)."""
import base64
import math
import struct
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import ebenen, reste, umwandler
from clipping.ebenen import Text
from clipping.umwandler import Auftrag
from clipping.werkbank import Werkbank
from tests.test_umwandler import Basis, ffmpeg, sinus

_ordner: tempfile.TemporaryDirectory
Q: Path  # 2 s grau, 320x180, mit Ton


def setUpModule() -> None:
    global _ordner, Q
    _ordner = tempfile.TemporaryDirectory()
    Q = Path(_ordner.name) / "grau.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=0x808080:s=320x180:r=30:d=2", *sinus(2), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", Q)


def tearDownModule() -> None:
    _ordner.cleanup()


def png(breite: int = 32, hoehe: int = 16, farbe: tuple[int, int, int, int] = (255, 255, 255, 255)) -> bytes:
    def teil(art: bytes, daten: bytes) -> bytes:
        return struct.pack(">I", len(daten)) + art + daten + struct.pack(">I", zlib.crc32(art + daten))
    zeilen = (b"\0" + bytes(farbe) * breite) * hoehe
    return b"\x89PNG\r\n\x1a\n" + teil(b"IHDR", struct.pack(">IIBBBBB", breite, hoehe, 8, 6, 0, 0, 0)) + teil(b"IDAT", zlib.compress(zeilen)) + teil(b"IEND", b"")


def text(von: float = 0, bis: float = 9, x: float = 0.5, y: float = 0.5, farbe: tuple[int, int, int, int] = (255, 255, 255, 255)) -> Text:
    return Text(png(farbe=farbe), x, y, 0.1, von, bis)


def roh(**anders: Any) -> dict[str, Any]:
    return {"bild": base64.b64encode(png()).decode(), "x": 0.1, "y": 0.2, "b": 0.3, "von": 1, "bis": 2.5, **anders}


class Pruefen(unittest.TestCase):
    def test_gut(self) -> None:
        self.assertEqual(ebenen.lies([]), ())
        self.assertEqual(ebenen.lies([roh()]), (Text(png(), 0.1, 0.2, 0.3, 1.0, 2.5),))
        self.assertEqual(len(ebenen.lies([roh()] * 8)), 8)
        self.assertIsNotNone(ebenen.lies([roh(bild=base64.b64encode(png(4096, 1)).decode())]))

    def test_schlecht(self) -> None:
        def b64(daten: bytes) -> str:
            return base64.b64encode(daten).decode()
        for liste in (None, {}, "x", [roh()] * 9, [None], [[]], [roh(), {}]):
            self.assertIsNone(ebenen.lies(liste))
        for anders in ({"x": -0.1}, {"x": 1.1}, {"y": math.nan}, {"y": True}, {"b": 0}, {"b": 2}, {"b": "1"}, {"von": 3}, {"von": 2.5}, {"bis": math.inf},
                       {"bild": None}, {"bild": ""}, {"bild": "ä"}, {"bild": "%%%"}, {"bild": b64(b"GIF89a" + bytes(99))}, {"bild": b64(png()[:-1])},
                       {"bild": b64(png(4097, 1))}, {"bild": b64(png(1, 4097))}, {"bild": b64(png(0, 1))}, {"bild": b64(png()[:-12] + bytes(1 << 20) + png()[-12:])},
                       {"bild": b64(png() + png(9999, 9999)[:50] + png()[-12:])}, {"bild": b64(png() + png())}, {"bild": b64(png()[:-12] + b"\0\0\0\x09tEXt" + png()[-12:])}, {"bild": "A" * 9_000_000}):
            with self.subTest(str(anders)[:60]):
                self.assertIsNone(ebenen.lies([roh(**anders)]))

    def zeiten(self, von: float, bis: float, *stuecke: tuple[float, float, float]) -> list[tuple[float, float]]:
        return [(round(t.von, 6), round(t.bis, 6)) for t in ebenen.im_ergebnis([text(von, bis)], stuecke)]

    def test_zeiten_im_ergebnis(self) -> None:
        self.assertEqual(self.zeiten(1, 2, (0, 5, 1)), [(1, 2)])
        self.assertEqual(self.zeiten(1, 2, (0.5, 5, 2)), [(0.25, 0.75)])
        self.assertEqual(self.zeiten(0, 2, (1, 5, 1)), [(0, 1)])
        self.assertEqual(self.zeiten(4, 9, (1, 5, 1)), [(3, math.inf)])  # bis zum Schluss
        self.assertEqual(self.zeiten(4, 5, (1, 5, 1)), [(3, math.inf)])
        self.assertEqual(self.zeiten(0, 1, (1, 5, 1)), [])
        self.assertEqual(self.zeiten(5, 7, (1, 5, 1)), [])
        self.assertEqual(self.zeiten(1, 2, (0, math.inf, 1)), [(1, 2)])
        luecke = (0, 2, 1), (4, 8, 0.5), (8, 9, 2)
        self.assertEqual(self.zeiten(1, 5, *luecke), [(1, 4)])  # darüber hinweg, im langsamen Stück doppelt so lang
        self.assertEqual(self.zeiten(3, 5, *luecke), [(2, 4)])
        self.assertEqual(self.zeiten(1, 3, *luecke), [(1, 2)])
        self.assertEqual(self.zeiten(2, 4, *luecke), [])
        self.assertEqual(self.zeiten(7, 8.5, *luecke), [(8, 10.25)])

    def test_werkbank(self) -> None:
        arbeiter, toasts = mock.Mock(), []
        w = Werkbank(arbeiter, lambda: Q.parent, lambda n: None, toasts.append, lambda *a: None)
        daten = {"pfad": str(Q), "anfang": 0, "ende": 2, "lautstaerke": 100, "format": "mp4", "ausschnitt": "original", "groesse": 0}
        w.schneide({**daten, "texte": [roh(b=7)]})
        self.assertEqual((len(toasts), arbeiter.starte.call_count), (1, 0))
        w.schneide({**daten, "texte": [roh()]})
        self.assertEqual([t.breite for t in arbeiter.starte.call_args[0][0].texte], [0.3])
        bild = {"pfad": str(Q), "zeit": 1, "ausschnitt": "original"}
        w.halte_fest({**bild, "texte": "nein"})
        self.assertEqual((len(toasts), arbeiter.halte_fest.call_count), (2, 0))
        w.halte_fest({**bild, "texte": [roh()]})
        self.assertEqual(len(arbeiter.halte_fest.call_args[0][0].texte), 1)


    def test_schmales_wird_nicht_riesig(self) -> None:
        """Ein Strich auf volle Breite gezogen wäre 320 × 1.310.720 groß. Was die Seite malt, passt ins Bild und bleibt, wie es war."""
        def hoehe(bild: bytes, breite: float) -> str:
            return ebenen.filter_dazu([Text(bild, 0, 0, breite, 0, 9)], 1, 320, 180).split("scale=")[1].split(":")[1]
        self.assertEqual((hoehe(png(1, 4096), 1), hoehe(png(320, 180), 1), hoehe(png(16, 180), 0.05)), ("180", "-2", "-2"))


class ImBild(Basis):
    def an(self, pfad: Path, x: float = 0.55, y: float = 0.54) -> list[bool]:
        """Je Bild, ob an dieser Stelle (Anteile) ein weißer Text steht. Oben links bleibt das Bild, wie es war."""
        b, h = (320, 180) if pfad.suffix == ".png" else self.mass(pfad)
        daten = ffmpeg("-xerror", "-i", pfad, "-map", "0:v", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-")
        self.assertTrue(daten and len(daten) % (b * h) == 0)
        bilder = [daten[n:n + b * h] for n in range(0, len(daten), b * h)]
        for bild in bilder:
            self.assertAlmostEqual(bild[b + 2], 128, delta=12)
        return [bild[round(y * h) * b + round(x * b)] > 200 for bild in bilder]

    def pruefe(self, erwartet: list[tuple[float, float]], format: str = "mp4", rate: float = 30, quelle: Path = None, **werte: Any) -> Path:
        pfad = self.wandle(format, quelle or Q, **werte)
        an = self.an(pfad)
        soll = [any(von <= n / rate + 1e-6 and n / rate + 1e-6 < bis for von, bis in erwartet) for n in range(len(an))]
        # an jeder Grenze darf ein Bild fehlen oder zu viel sein, wenn die Bildrate gerundet wird
        daneben = sum(ist != s for ist, s in zip(an, soll))
        self.assertLessEqual(daneben, 0 if rate == 30 else 2 * len(erwartet), (format, werte, an))
        self.assertTrue(any(an) or not erwartet)
        self.assertEqual(self.reste(), [])
        return pfad

    def test_formate(self) -> None:
        for format in umwandler.VIDEO:
            with self.subTest(format):
                self.pruefe([(0.5, 1)], format, 15 if format == "gif" else 30, texte=(text(0.5, 1),))

    def test_mehrere_mit_wasserzeichen_und_ausschnitt(self) -> None:
        zwei = text(0.5, 1), text(1.5, 2)
        for werte in ({}, {"ausschnitt": "quadrat", "lage": 0.0}, {"wasserzeichen": True}, {"lautstaerke": 0}):
            self.pruefe([(0.5, 1), (1.5, 9)], texte=zwei, **werte)

    def test_stuecke_und_tempo(self) -> None:
        stuecke = (0.2, 0.6), (1.2, 1.8)
        for format in ("mp4", "webm"):
            self.pruefe([(0.2, 0.6)], format, stuecke=stuecke, texte=(text(0.4, 1.4), text(0.7, 1.1)))  # der zweite liegt ganz im Entfernten
        self.pruefe([(0.1, 0.3)], stuecke=stuecke, tempo=2, rate=60, texte=(text(0.4, 1.4),))
        self.pruefe([(0.5, 9)], anfang=0.5, ende=1.5, texte=(text(1, 2),))

    def test_alles_zusammen(self) -> None:
        """Text, Tempo, Lautstärke und Zoom je Stück, Ausschnitt, Blende, Wasserzeichen und Höchstgröße in einem Auftrag."""
        self.u._nvenc = False
        for format in ("mp4", "webm", "gif"):
            with self.subTest(format):
                pfad = self.wandle(format, Q, stuecke=((0.2, 0.6), (1.2, 1.8)), eigen=((0.5, 100, (0.2, 0.8, 2.0)), (1.0, 40, None)), ausschnitt="quadrat", lage=0.2,
                                   blende=True, wasserzeichen=True, groesse=0 if format == "gif" else 10, texte=(text(0.4, 1.4),))
                self.assertAlmostEqual(umwandler.lies(pfad)["dauer"], 1.4, delta=0.1)
                self.assertEqual(self.reste(), [])

    def test_blende(self) -> None:
        pfad = self.wandle("mp4", Q, blende=True, texte=(text(),))
        b, h = self.mass(pfad)
        daten = ffmpeg("-i", pfad, "-map", "0:v", "-f", "rawvideo", "-pix_fmt", "gray", "-")
        self.assertLess(max(daten[:b * h]), 20)
        self.assertGreater(max(daten[30 * b * h:31 * b * h]), 200)

    def test_hoechstgroesse(self) -> None:
        for format in ("mp4", "webm"):
            self.u._nvenc = False  # zwei Durchgänge
            self.pruefe([(0.5, 1)], format, groesse=10, texte=(text(0.5, 1),))

    def test_steht_lange(self) -> None:
        """Ein einziges Bild über zwei Sekunden: Der Text kommt und geht trotzdem pünktlich."""
        quelle = self.t / "steht.mkv"
        ffmpeg("-i", Q, "-map", "0:v", "-vf", "select='eq(n,0)+eq(n,59)'", "-fps_mode", "vfr", "-c:v", "libx264", quelle)
        an = self.an(self.wandle("mp4", quelle, texte=(text(0.5, 1),)))
        self.assertAlmostEqual(sum(an) / len(an), 0.25, delta=0.05)

    def test_farben(self) -> None:
        """Auch wenn die Quelle BT.709 oder vollen Farbbereich nennt, hat der Text die Farbe aus der Vorschau."""
        rot = (255, 90, 77)
        for name, filter_ in (("ohne", "null"), ("709", "scale=out_color_matrix=bt709,setparams=colorspace=bt709:range=tv"),
                              ("pc", "scale=out_color_matrix=bt709:out_range=pc,format=yuvj420p,setparams=colorspace=bt709:range=pc")):
            quelle = self.t / f"{name}.mp4"
            ffmpeg("-i", Q, "-vf", filter_, "-t", "0.3", "-c:v", "libx264", "-qp", "4", quelle)
            for format in ("mp4", "gif"):
                with self.subTest(name, format=format):
                    pfad = self.wandle(format, quelle, qualitaet="beste", texte=(text(farbe=(*rot, 255)),), stamm=name)
                    punkt = ffmpeg("-i", pfad, "-frames:v", "1", "-vf", "crop=8:4:176:94,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
                    self.assertLess(max(abs(p - q) for p, q in zip(punkt, rot)), 9, tuple(punkt))

    def test_farben_mit_zoom_aus_hdr(self) -> None:
        """Auch mit Zoom ist das Bild schon BT.709, wenn der Text dazukommt. FFmpeg bis 6 gleicht das nicht selbst an."""
        quelle = self.t / "hdr.mkv"
        ffmpeg("-i", Q, "-map", "0:v", "-t", "0.2", "-vf", "format=yuv420p10le,setparams=colorspace=bt2020nc:color_primaries=bt2020:color_trc=smpte2084", "-c:v", "ffv1",
               "-colorspace", "bt2020nc", "-color_primaries", "bt2020", "-color_trc", "smpte2084", quelle)
        info = {**umwandler._untersuche(quelle), "texte": 1}
        self.assertTrue(info["hdr"])
        a = Auftrag("1", quelle, self.ziel, "x", "mp4", texte=(text(),))
        for zooms in ([], [(0, 9, (0.5, 0.5, 2.0))]):
            self.assertIn("out_color_matrix=bt709", ",".join(umwandler._bildfilter(a, {**info, "zooms": zooms})))

    def test_schmales_png_im_clip(self) -> None:
        self.assertTrue(self.wandle("mp4", Q, texte=(Text(png(1, 4096), 0, 0, 1, 0, 9),)).exists())

    @unittest.skipIf(sys.platform == "win32", "Rechte erbt der Ordner dort vom Konto")
    def test_zwischendateien_nur_fuer_das_eigene_konto(self) -> None:
        rechte, echt = [], ebenen.eingabe

        def eingabe(datei: Path) -> list[str]:
            rechte.append(datei.parent.stat().st_mode & 0o777)
            return echt(datei)
        with mock.patch.object(ebenen, "eingabe", eingabe):
            self.wandle("mp4", Q, texte=(text(),))
        self.assertEqual(rechte, [0o700])

    def test_ton_und_kopie(self) -> None:
        self.assertTrue(self.wandle("m4a", Q, qualitaet="mittel", texte=(text(),)).exists())
        info = {"video_codec": "h264", "ton": False, "ton_codec": None, "breite": 640, "hoehe": 360, "yuv420p": True, "drehung": 0}
        a = Auftrag("1", Path("x"), Path("."), "x", "mp4")
        self.assertTrue(umwandler._kopierbar(a, info, False))
        self.assertFalse(umwandler._kopierbar(umwandler.replace(a, texte=(text(),)), info, False))

    def test_standbild(self) -> None:
        for n, texte in enumerate(((), (text(),), (text(), text(x=0.1)))):
            self.u.halte_fest(Auftrag(id=f"b{n}", quelle=Q, ordner=self.ziel, stamm=f"bild{n}", format="png", anfang=1, texte=texte))
            art, daten = self.ende(f"b{n}")
            self.assertEqual(art, "fertig")
            self.assertEqual((self.an(daten["pfad"]), self.an(daten["pfad"], 0.15)), ([n > 0], [n > 1]))
        self.assertEqual(self.reste(), [])

    def test_nichts_bleibt_liegen(self) -> None:
        kaputt = Text(png()[:60], 0, 0, 0.5, 0, 9)  # der Kopf stimmt, der Rest fehlt
        self.u._nvenc = False
        self.scheitert("mp4", Q, texte=(kaputt,))
        lang = self.t / "lang.mp4"
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=60:d=20", "-c:v", "libx264", "-preset", "ultrafast", lang)
        id = self.reihe_ein("webm", lang, texte=(text(),))
        bis = time.monotonic() + 30
        while not any(p.endswith(".teil") and (self.ziel / p / "0.png").exists() for p in self.reste()) and time.monotonic() < bis:
            time.sleep(0.01)
        self.assertEqual(len(reste.in_arbeit), 2)  # Ordner und Ergebnis: Das Aufräumen lässt beide in Ruhe
        self.assertTrue(all(reste.EIGENE.fullmatch(p) for p in self.reste()))  # nach einem Absturz räumt sie der nächste Start weg
        self.u.brich_ab(id)
        self.assertEqual(self.ende(id)[0], "abgebrochen")
        self.assertEqual((self.reste(), reste.in_arbeit), ([], set()))
