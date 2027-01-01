"""Die Zeitleiste im Editor, in Chromium: Maßstab, Zoom, genaue Griffe, Einrasten, Bildstreifen und Tonwelle."""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from clipping.gemeinsam import pruefe_nachricht
from tests import test_seite_bearbeiten as basis

STRG, UMSCHALT = 2, 8
STRECKE = "(() => { const r = $('.spur').getBoundingClientRect(), f = $('.rahmen').getBoundingClientRect(); return [r.x, r.width, r.y + 50, f.x, f.width]; })()"


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Zeitleiste(unittest.TestCase):
    js, warte, sende, breite, klick, taste, schnitt, stuecke = (getattr(basis.Bearbeiten, n) for n in (
        "js", "warte", "sende", "breite", "klick", "taste", "schnitt", "stuecke"))

    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        video = Path(cls.t.name) / "Lang.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=60:duration=30", "-f", "lavfi", "-i", "sine=duration=30",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
        cls.pfad = str(video)
        cls.clip = {"pfad": cls.pfad, "name": video.stem, "dauer": 30.0, "fps": 60, "zeit": 0, "wann": "Heute, 14:02", "adresse": video.as_uri(), "bild": None}
        cls.c = basis.Chromium(str(Path(cls.t.name) / "profil"))
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=basis.KANAL)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def setUp(self) -> None:
        self.breite(1360)
        self.c.rufe("Runtime.evaluate", expression="sessionStorage.clear()")
        self.c.rufe("Page.navigate", url=(basis.UI / "index.html").as_uri())
        self.warte("document.readyState === 'complete' && window.__gesendet.length > 0")
        self.js("window.$ = (s) => document.querySelector('#seite-bearbeiten ' + s);"
                "window.knopf = (t) => [...document.querySelectorAll('#seite-bearbeiten button')].find((k) => k.textContent === t);"
                "window.zoomknopf = (i) => document.querySelectorAll('.zoomort button')[i];"
                "window.grenzen = () => [Editor.wahl().anfang / 10, Editor.wahl().ende / 10]; window.zoom = () => $('.spur').offsetWidth / ($('.rahmen').clientWidth - 24);"
                "window.videos = []; { const echt = document.createElement.bind(document);"
                " document.createElement = (t) => { const e = echt(t); if (t === 'video') videos.push(e); return e; }; }")
        # feste Breite, damit die Erwartungen nicht an der übrigen Seite hängen
        self.js("Object.assign($('.bahn').style, { flex: 'none', width: '900px' })")
        self.oeffne()

    def oeffne(self, **anders: Any) -> None:
        self.js("App.gehe('clips')")
        self.sende(clips=[{**self.clip, **anders}], schnitt=None, einstellungen={"laenge": 30})
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.warte("$('video').readyState >= 2")
        self.js("$('.bahn').scrollIntoView({ block: 'center' })")

    def bei(self, sekunden: float) -> None:
        self.js(f"$('video').currentTime = {sekunden}")
        self.warte(f"!$('video').seeking && Math.abs($('video').currentTime - {sekunden}) < 0.001")

    def x(self, sekunden: float, dauer: float = 30) -> float:
        links, breit, *_ = self.js(STRECKE)
        return links + sekunden / dauer * breit

    def maus(self, art: str, x: float, **werte: Any) -> None:
        unten = {"buttons": 1, "button": "left"} if art != "mouseMoved" or werte.pop("gedrueckt", False) else {}
        self.c.rufe("Input.dispatchMouseEvent", type=art, x=x, y=self.js(STRECKE)[2], clickCount=1, **{**unten, **werte})

    def rad(self, x: float, weit: float, **werte: Any) -> None:
        self.c.rufe("Input.dispatchMouseEvent", type="mouseWheel", x=x, y=self.js(STRECKE)[2], deltaX=0, deltaY=weit, **werte)

    def ziehe(self, griff: str, zu: float, *, lasse: bool = True, **werte: Any) -> None:
        """Den Griff an seiner Grenze fassen und auf `zu` (px im Fenster) ziehen."""
        ab = self.x(self.js(f"grenzen()[{0 if griff == 'anfang' else 1}]"))
        self.maus("mousePressed", ab, **werte)
        self.maus("mouseMoved", (ab + zu) / 2, gedrueckt=True, **werte)
        self.maus("mouseMoved", zu, gedrueckt=True, **werte)
        if lasse:
            self.maus("mouseReleased", zu, **werte)

    def taste_zurueck(self) -> None:
        self.c.rufe("Input.dispatchKeyEvent", type="keyDown", key="z", code="KeyZ", windowsVirtualKeyCode=90, modifiers=STRG)

    def zoome(self, stufen: int) -> None:
        for _ in range(stufen):
            self.taste("+", 187)

    def massstab(self) -> list[str]:
        return self.js("new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(() => f("
                       "[...document.querySelectorAll('.massstab .haupt')].map((e) => e.textContent).filter(Boolean)))))")

    def test_massstab(self) -> None:
        self.assertEqual(self.massstab()[:4], ["0:00", "0:05", "0:10", "0:15"])
        self.assertEqual(self.js("['.massstab', '.streifen', '.welle', '.spur'].map((s) => $(s).offsetHeight)"), [20, 60, 36, 116])
        for dauer, erwartet in ((600, ["0:00", "1:00", "2:00"]), (1, ["0:00,0", "0:00,1", "0:00,2"]), (9000, ["0:00", "15:00", "30:00"])):
            self.oeffne(dauer=dauer)
            texte = self.massstab()
            self.assertEqual(texte[:3], erwartet)
            kanten = self.js("[...document.querySelectorAll('.massstab .haupt')].filter((e) => e.textContent).map((e) => { const r = e.getBoundingClientRect(); return [r.left, r.left + e.scrollWidth]; })")
            self.assertTrue(all(a[1] < b[0] for a, b in zip(kanten, kanten[1:])), kanten)
            self.assertLessEqual(kanten[-1][1], self.js("$('.spur').getBoundingClientRect().right"))

    def test_zoom_an_der_maus(self) -> None:
        self.assertTrue(self.js("zoomknopf(0).disabled && zoomknopf(2).disabled && !zoomknopf(1).disabled"))
        x = self.x(20)
        for _ in range(4):
            self.rad(x, -100, modifiers=STRG)
        self.warte("Math.abs(zoom() - 1.25 ** 4) < 0.01")
        self.assertAlmostEqual(self.x(20), x, delta=1.5)  # was unter der Maus lag, liegt dort noch
        links = self.js("$('.rahmen').scrollLeft")
        self.rad(x, 120)  # ohne Strg rollt es waagerecht, die Seite bleibt stehen
        self.warte(f"Math.abs($('.rahmen').scrollLeft - {links + 120}) < 1")
        self.js("$('.rahmen').scrollLeft = 0")
        self.js("zoomknopf(2).click()")
        self.assertEqual(self.js("[zoom(), $('.rahmen').scrollLeft]"), [1, 0])

    def test_tasten_und_hoechster_zoom(self) -> None:
        self.bei(15)
        x = self.x(15)
        self.zoome(1)
        self.assertEqual(self.js("zoom()"), 2)
        self.assertAlmostEqual(self.x(15), x, delta=1.5)
        self.zoome(9)
        jebild = self.js("$('.spur').offsetWidth") / 1800
        self.assertTrue(10 <= jebild <= 11, jebild)
        self.assertTrue(self.js("zoomknopf(1).disabled"))
        self.assertIn(",", self.massstab()[0])  # Zehntel
        self.taste("-", 189)
        self.assertAlmostEqual(self.js("$('.spur').offsetWidth") / 1800, jebild / 2, delta=0.01)
        self.oeffne(dauer=7200)
        self.zoome(9)
        self.assertEqual(self.js("zoom()"), 64)
        self.js("{ const f = document.body.appendChild(document.createElement('input')); f.type = 'text'; f.focus(); }")
        self.taste("-", 189)  # beim Schreiben zählen sie nicht
        self.assertEqual(self.js("zoom()"), 64)

    def test_griff_auf_die_millisekunde(self) -> None:
        self.ziehe("anfang", self.x(3.02))
        ohne = self.js("grenzen()[0]")
        self.assertAlmostEqual(ohne, 3.02, delta=0.06)
        self.assertEqual(round(ohne * 20) / 20, ohne)  # ohne Zoom glatte Zeiten
        self.taste_zurueck()
        self.bei(0)
        self.zoome(9)
        self.ziehe("anfang", self.x(0.123), lasse=False)
        self.assertEqual(self.js("[$('.zeitschild').hidden, $('.zeitschild').className, $('.zeitschild').textContent]"), [False, "zeitschild am-griff", "0:00,12"])
        self.maus("mouseReleased", self.x(0.123))
        self.assertTrue(self.js("$('.zeitschild').hidden"))
        anfang = self.js("grenzen()[0]")
        self.assertAlmostEqual(anfang, 0.123, delta=0.0021)  # ein Bildpunkt ist hier 1,6 ms breit
        self.assertEqual(round(anfang, 3), anfang)
        self.assertEqual(self.schnitt()["anfang"], anfang)

    def test_griff_rastet_ein(self) -> None:
        self.bei(10.004)
        self.ziehe("anfang", self.x(10.004) + 4)
        self.assertAlmostEqual(self.js("grenzen()[0]"), 10.004, places=6)
        self.taste_zurueck()
        self.bei(10.004)
        self.ziehe("anfang", self.x(10.004) + 4, modifiers=UMSCHALT)
        self.assertAlmostEqual(self.js("grenzen()[0]"), 10.1, delta=0.06)
        self.taste_zurueck()
        self.bei(20.008)
        self.taste("t", 84)
        self.bei(3)
        self.ziehe("ende", self.x(20.008) - 5)
        self.assertAlmostEqual(self.js("grenzen()[1]"), 20.008, places=6)
        self.warte("!$('video').seeking && $('video').currentTime === 3")  # losgelassen steht der Zeiger wieder, wo er war
        self.ziehe("ende", self.x(20.008) - 9)
        self.assertLess(self.js("grenzen()[1]"), 19.9)
        self.maus("mousePressed", self.x(0))  # ein Klick mit ruhiger Hand verschiebt nichts
        self.maus("mouseMoved", self.x(0) + 1, gedrueckt=True)
        self.maus("mouseReleased", self.x(0) + 1)
        self.assertEqual(self.js("grenzen()[0]"), 0)

    def test_pfeiltasten_am_griff(self) -> None:
        self.js("document.querySelector('.griff.anfang').focus()")
        self.taste("ArrowRight", 39)
        self.assertEqual(self.js("grenzen()[0]"), 0.1)
        self.bei(0)
        self.zoome(2)
        self.taste("ArrowRight", 39)
        self.assertEqual(self.js("grenzen()[0]"), 0.2)
        self.zoome(1)
        for erwartet in (0.217, 0.234, 0.25):  # ab 8fach Bild für Bild: 13/60, 14/60 und 15/60, nie mit einem Rest des Bildes davor
            self.taste("ArrowRight", 39)
            self.assertAlmostEqual(self.js("grenzen()[0]"), erwartet, places=6)
        self.taste("ArrowLeft", 37)
        self.assertAlmostEqual(self.js("grenzen()[0]"), 0.234, places=6)
        self.js("document.querySelector('.griff.ende').focus()")
        self.taste("ArrowLeft", 37)
        self.assertAlmostEqual(self.js("grenzen()[1]"), 29.983, places=6)
        self.warte("!$('video').seeking && Math.abs($('video').currentTime - 29.9747) < 0.002")  # das letzte Bild, das bleibt

    def test_ausschnitt_folgt_dem_zeiger(self) -> None:
        zusehen = "(() => { const z = $('.zeiger').getBoundingClientRect().x, r = $('.rahmen').getBoundingClientRect(); return z >= r.left && z <= r.right; })()"
        self.zoome(4)
        self.assertEqual(self.js("$('.rahmen').scrollLeft"), 0)
        self.js("$('video').play()")
        self.warte("$('video').currentTime > 2.3")
        self.assertGreater(self.js("$('.rahmen').scrollLeft"), 0)
        self.assertTrue(self.js(zusehen))
        self.js("$('video').pause(); $('video').currentTime = 25")
        self.warte(f"!$('video').seeking && {zusehen}")
        self.js("$('.rahmen').scrollLeft = 0")  # wer selbst rollt, bleibt dort
        time.sleep(0.2)
        self.assertEqual(self.js("$('.rahmen').scrollLeft"), 0)

    def test_ziehen_am_rand_rollt_mit(self) -> None:
        self.zoome(4)
        rand = sum(self.js(STRECKE)[3:])
        self.ziehe("anfang", rand - 5, lasse=False)
        erst = self.js("grenzen()[0]")
        self.warte(f"grenzen()[0] > {erst + 2}")  # die Maus hält still
        self.maus("mouseReleased", rand - 5)
        stand = self.js("[$('.rahmen').scrollLeft, grenzen()[0]]")
        self.assertGreater(stand[0], 100)
        time.sleep(0.2)
        self.assertEqual(self.js("[$('.rahmen').scrollLeft, grenzen()[0]]"), stand)

    def test_entferntes_stueck_beim_abspielen_waehlen(self) -> None:
        for sekunden in (10, 20):
            self.bei(sekunden)
            self.taste("t", 84)
        self.bei(15)
        self.taste("Delete", 46)
        self.bei(2)
        self.js("$('video').play()")
        self.warte("!$('video').paused && $('video').currentTime > 2.1")
        for art in ("mousePressed", "mouseReleased"):
            self.maus(art, self.x(12))
        self.warte("$('video').paused && !$('video').seeking && Math.abs($('video').currentTime - 12) < 0.1")
        self.assertEqual(self.stuecke(), ["stueck", "stueck weg hier", "stueck"])
        self.js("$('video').play()")
        self.warte("$('video').currentTime > 20")  # das Abspielen überspringt es weiterhin
        for art in ("mousePressed", "mouseReleased"):
            self.maus(art, self.x(5))
        self.assertFalse(self.js("$('video').paused"))  # ein Klick auf ein Stück, das bleibt, hält nicht an

    def test_zeit_unter_der_maus(self) -> None:
        self.maus("mouseMoved", self.x(12.04))
        self.assertRegex(self.js("$('.zeitschild').textContent"), r"^0:12,0\d$")
        self.assertEqual(self.js("[$('.zeitschild').hidden, $('.zeitschild').className]"), [False, "zeitschild"])
        self.maus("mouseMoved", self.x(0.3))
        self.assertGreaterEqual(self.js("$('.zeitschild').getBoundingClientRect().left"), self.js(STRECKE)[3] - 1)
        self.c.rufe("Input.dispatchMouseEvent", type="mouseMoved", x=5, y=5)
        self.assertTrue(self.js("$('.zeitschild').hidden"))

    def test_bildstreifen_beim_zoomen(self) -> None:
        frei = "videos.every((v) => !v.getAttribute('src'))"
        self.warte("$('.spur').classList.contains('mit-bildern')")
        self.warte(frei)
        self.js("videos = []; window.gezeichnet = window.lose = 0; { const p = CanvasRenderingContext2D.prototype, echt = p.drawImage;"
                " p.drawImage = function (q, ...a) { if (q.tagName === 'VIDEO') { gezeichnet += 1; if (!q.isConnected) lose += 1; } return echt.call(this, q, ...a); }; }")
        self.bei(15)
        self.zoome(3)
        self.warte("gezeichnet > 4")
        self.warte(frei)  # danach ist die Datei wieder frei
        self.assertEqual(self.js("[lose, document.querySelectorAll('.helfer').length]"), [0, 0])  # WebKitGTK zeichnet nur ab, was im Dokument hängt
        self.assertEqual(self.js("videos.length"), 1)  # drei Tasten schnell nacheinander: einmal geöffnet
        luecken = self.js("(() => { const r = $('.rahmen').getBoundingClientRect(), b = [...document.querySelectorAll('.streifen canvas')].map((e) => e.getBoundingClientRect());"
                          " return [b.length, b[0].left <= r.left, b[b.length - 1].right >= r.right]; })()")
        self.assertTrue(luecken[1] and luecken[2] and luecken[0] < 60, luecken)
        bisher = self.js("gezeichnet")
        self.js("$('.rahmen').scrollLeft += 900")
        self.warte(f"gezeichnet > {bisher + 4}")
        self.warte(frei)
        bisher = self.js("gezeichnet")
        self.js("zoomknopf(2).click()")  # die Bilder des ganzen Clips sind noch da
        time.sleep(0.6)
        self.assertEqual(self.js("gezeichnet"), bisher)
        self.zoome(2)
        self.js("App.gehe('clips')")
        self.assertTrue(self.js(frei))

    def test_tonwelle(self) -> None:
        self.assertEqual([pruefe_nachricht(json.dumps(n)) for n in self.js("__gesendet.filter((n) => n.typ === 'welle')")], [("welle", {"pfad": self.pfad})])
        hoehen = ("new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(() => { const c = $('.welle'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;"
                  " f([0.1, 0.4, 0.6, 0.9].map((s) => { let n = 0; for (let y = 0; y < c.height; y++) n += d[(y * c.width + Math.floor(s * c.width)) * 4 + 3] > 128; return n; })); })))")
        self.assertEqual(self.js(hoehen), [0, 0, 0, 0])
        welle = {"typ": "welle", "pfad": self.pfad, "werte": [0] * 500 + [25] * 1000 + [100] * 500}
        self.js(f"App.empfange({json.dumps({**welle, 'pfad': 'ein anderer'})})")
        self.assertEqual(self.js(hoehen), [0, 0, 0, 0])
        self.js(f"App.empfange({json.dumps(welle)})")
        still, leise, auch, laut = self.js(hoehen)
        self.assertEqual(leise, auch)
        self.assertTrue(still <= 2 < 10 < leise < laut <= 36, (still, leise, laut))
        self.bei(0)
        self.zoome(3)
        self.assertTrue(all(h <= 2 for h in self.js(hoehen)))  # gezeigt wird jetzt nur der leise Anfang, auch im Vorrat daneben
        self.oeffne(ton=False)
        self.assertEqual(self.js(hoehen), [0, 0, 0, 0])


if __name__ == "__main__":
    unittest.main()
