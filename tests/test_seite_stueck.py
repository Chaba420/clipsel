"""Tempo, Lautstärke und Zoom je Stück beim Bearbeiten, in Chromium."""
import json
import shutil
import sys
import unittest
from typing import Any

from tests import test_seite_bearbeiten as basis

_B = [basis.Bearbeiten]  # in einer Liste, sonst liefen seine Tests hier noch einmal


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Stueck(unittest.TestCase):
    js, warte, sende, breite, klick, bei, schnitt, zug, verlasse_und_oeffne = (
        getattr(_B[0], n) for n in ("js", "warte", "sende", "breite", "klick", "bei", "schnitt", "zug", "verlasse_und_oeffne"))
    setUpClass, tearDownClass = (classmethod(getattr(_B[0], n).__func__) for n in ("setUpClass", "tearDownClass"))

    def setUp(self) -> None:
        _B[0].setUp(self)
        self.js("window.Editor.zeigeReiter('stueck');window.S = (t) => [...document.querySelectorAll('.stueckort button')].find((k) => k.textContent === t);"
                "window.stelle = (i, w) => { const r = document.querySelectorAll('.stueckort input')[i]; r.value = w; r.dispatchEvent(new Event('input')); };"
                "window.schild = () => [...document.querySelectorAll('.schilder div')].map((d) => [parseFloat(d.style.left).toFixed(1), ...[...d.children].map((s) => s.textContent)])")

    def teile(self, *stellen: float) -> None:
        for s in stellen:
            self.bei(s)
            self.klick("Teilen")

    def titel(self) -> str:
        return self.js("$('.stueckort h2').textContent")

    def test_ohne_teilung_gilt_es_fuer_alles(self) -> None:
        self.assertEqual(self.titel(), "Ganzer Clip")
        self.assertIn("„Teilen“", self.js("$('.stueckort .grund').innerText"))
        self.assertEqual(self.js("[S('1×').getAttribute('aria-pressed'), S('Für alle Stücke übernehmen').hidden, $('.zoomstelle').hidden]"), ["true", True, True])
        self.assertNotIn("eigen", self.schnitt())
        self.js("S('0,5×').click()")
        self.assertEqual(self.js("[$('.auswahldauer').textContent, $('video').playbackRate]"), ["12,0 s", 0.5])
        n = self.schnitt()
        self.assertEqual(("stuecke" in n, "eigen" in n, n["tempo"]), (False, False, 0.5))  # eines für alles
        self.js("S('1×').click()")
        n = self.schnitt()
        self.assertEqual(("eigen" in n, "stuecke" in n, "tempo" in n), (False, False, False))

    def test_je_stueck(self) -> None:
        self.teile(2, 4)
        self.bei(1)
        self.assertEqual(self.titel(), "Stück 1 von 3")
        self.js("stelle(0, 0)")
        self.bei(3)
        self.js("S('0,5×').click(); stelle(1, 2.5)")
        self.assertEqual(self.js("schild()"), [["0.0", "stumm"], ["33.3", "0,5×", "Zoom"]])
        self.assertEqual(self.js("$('.auswahldauer').textContent"), "8,0 s")
        n = self.schnitt()
        self.assertEqual(n["stuecke"], [[0, 2], [2, 4], [4, 6]])
        self.assertEqual(n["eigen"], [[1, 0, None], [0.5, 100, [0.5, 0.5, 2.5]], [1, 100, None]])
        # Was Ton oder Bild nicht hat, schickt auch nichts davon
        self.klick("GIF")
        self.assertEqual(self.schnitt()["eigen"], [[1, 100, None], [0.5, 100, [0.5, 0.5, 2.5]], [1, 100, None]])
        self.klick("MP3")
        self.assertEqual([e[2] for e in self.schnitt()["eigen"]], [None] * 3)
        self.assertEqual(self.js("$('video').style.transform"), "")
        self.assertEqual(self.js("[...document.querySelectorAll('.stueckort > label')].map((l) => l.hidden)"), [False, True])

    def test_nachbarn_und_rueckgaengig(self) -> None:
        self.teile(2, 4)
        self.bei(3)
        self.js("stelle(0, 50)")
        self.js("S('Für alle Stücke übernehmen').click()")
        n = self.schnitt()
        self.assertEqual((n["stuecke"], n["eigen"]), ([[0, 6]], [[1, 50, None]]))  # alle gleich: wieder ein Stück
        self.klick("Rückgängig")
        self.assertEqual(self.schnitt()["eigen"], [[1, 100, None], [1, 50, None], [1, 100, None]])
        self.klick("Rückgängig")
        self.assertNotIn("eigen", self.schnitt())
        self.js("stelle(0, 60); stelle(0, 70)")  # ein Zug, ein Schritt
        self.verlasse_und_oeffne()
        self.assertEqual(self.schnitt()["eigen"][1], [1, 70, None])
        self.klick("Rückgängig")
        self.assertNotIn("eigen", self.schnitt())
        self.klick("Entfernen")
        self.assertEqual(self.js("[$('.stueckort .grund').textContent, S('2×').disabled, S('Für alle Stücke übernehmen').disabled]"), ["Dieses Stück ist entfernt.", True, True])

    def test_groessensatz_und_mindestlaenge(self) -> None:
        grund = "[...document.querySelectorAll('.wahlen .grund')].filter((g) => !g.hidden).map((g) => g.textContent).join(' ')"
        self.js("App.stand.clips[0].bytes = 9e7")
        self.klick("10 MB")
        self.js("S('2×').click()")
        self.assertIn("bleibt unter 10 MB", self.js(grund))
        self.js("S('0,5×').click()")
        self.assertIn("etwas kleiner", self.js(grund))
        self.js("S('2×').click(); regler(1, 0.5)")
        self.assertEqual(self.js("$('.auswahldauer').textContent"), "0,5 s")  # eine halbe Sekunde im Ergebnis bleibt

    def test_vorschau_wechselt_an_der_naht(self) -> None:
        self.teile(1, 1.5)
        self.bei(1.2)
        self.js("S('0,5×').click(); stelle(0, 40); stelle(1, 2); stelle(2, 100); stelle(3, 0)")
        zustand = "JSON.stringify([$('video').playbackRate, $('video').volume, $('video').style.transform, $('video').style.transformOrigin, $('.stueckort h2').textContent])"
        self.assertEqual(json.loads(self.js(zustand)), [0.5, 0.4, "scale(2)", "100% 0%", "Stück 2 von 3"])
        self.bei(0.5)
        self.js(f"window.gesehen = []; (function schau() {{ const n = {zustand}; if (n !== gesehen[gesehen.length - 1]) gesehen.push(n); requestAnimationFrame(schau); }})()")
        self.klick("Abspielen")
        self.warte("$('video').currentTime > 1.8")
        self.js("$('video').pause()")
        self.assertEqual([json.loads(z) for z in self.js("gesehen")], [[1, 1, "", "", "Stück 1 von 3"], [0.5, 0.4, "scale(2)", "100% 0%", "Stück 2 von 3"],
                                                                       [1, 1, "", "", "Stück 3 von 3"]])

    def test_tempo_springt_an_der_naht_nicht_zurueck(self) -> None:
        # WebKitGTK nennt nach einem Tempowechsel kurz eine ältere Stelle, hier nachgestellt.
        self.teile(1, 1.5)
        self.bei(1.2)
        self.js("S('0,5×').click()")
        self.bei(0.5)
        self.js("""(() => { const v = $('video'), P = HTMLMediaElement.prototype, zeit = Object.getOwnPropertyDescriptor(P, 'currentTime');
            const tempo = Object.getOwnPropertyDescriptor(P, 'playbackRate'); let bis = 0; window.wechsel = [];
            Object.defineProperty(v, 'playbackRate', {configurable: true, get() { return tempo.get.call(v); },
              set(w) { wechsel.push(w); bis = performance.now() + 250; tempo.set.call(v, w); }});
            Object.defineProperty(v, 'currentTime', {configurable: true, set(w) { zeit.set.call(v, w); },
              get() { return zeit.get.call(v) - (performance.now() < bis ? 0.15 : 0); }}); })()""")
        self.klick("Abspielen")
        self.warte("$('video').currentTime > 2")
        self.js("$('video').pause()")
        self.assertEqual(self.js("wechsel"), [0.5, 1])

    def lage(self) -> list[float]:
        return self.js("(() => { const r = $('.bildrahmen').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2, r.width, r.height]; })()")

    def ziehe(self, dx: float, dy: float) -> None:
        x, y, _, _ = self.lage()
        self.zug("mousePressed", x, y)
        self.zug("mouseMoved", x + dx / 2, y + dy / 2)
        self.zug("mouseMoved", x + dx, y + dy)
        self.zug("mouseReleased", x + dx, y + dy)

    def test_im_bild_ziehen(self) -> None:
        self.js("stelle(1, 3)")
        _, _, breit, hoch = self.lage()
        self.ziehe(breit * 0.2, -hoch * 0.4)
        zoom = self.schnitt()["eigen"][0][2]
        for ist, soll in zip(zoom, (0.4, 0.7, 3)):
            self.assertAlmostEqual(ist, soll, delta=0.01)
        self.assertTrue(self.js("$('video').paused"))  # ein Zug ist kein Klick
        self.js("__gesendet = []")
        self.klick("Bild speichern")
        self.assertEqual(self.js("__gesendet")[0]["zoom"], zoom)
        self.klick("Rückgängig")
        self.assertEqual(self.schnitt()["eigen"][0][2], [0.5, 0.5, 3])
        self.ziehe(1, 1)
        self.warte("!$('video').paused")  # ein Klick spielt ab
        # Was übersteht, schneidet der Rahmen ab
        self.assertEqual(self.js("getComputedStyle($('.bildrahmen')).overflow"), "hidden")

    def test_vorrang_vor_dem_ausschnitt(self) -> None:
        self.klick("Quadrat")
        self.js("stelle(1, 2)")
        self.ziehe(-60, 0)
        n = self.schnitt()
        self.assertNotIn("lage", n)
        self.assertGreater(n["eigen"][0][2][0], 0.55)
        self.js("window.Editor.zeigeReiter('ton')")  # ein anderer Reiter ist offen
        self.ziehe(-60, 0)
        self.assertEqual((self.schnitt()["eigen"], self.schnitt()["lage"] > 0.5), (n["eigen"], True))
        self.js("window.Editor.zeigeReiter('stueck'); stelle(1, 1)")  # ohne Zoom zieht man wieder den Ausschnitt
        lage = self.schnitt()["lage"]
        self.ziehe(30, 0)
        self.assertLess(self.schnitt().get("lage", 0.5), lage)


if __name__ == "__main__":
    unittest.main()
