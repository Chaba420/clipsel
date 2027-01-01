"""Gestaltung der Seite in Chromium: Karten, Farben, Umbrüche, Abspielen und der pausierte Puffer. Dazu die Schrift der kleinen Fenster."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from tests import test_seite_bearbeiten as basis
from tests.test_seite_ordnung import clip

GELB, KANTE = "rgb(255, 192, 77)", "rgb(107, 114, 119)"


class Schrift(unittest.TestCase):
    def test_keine_schrift_die_nicht_beiliegt(self) -> None:
        paket = basis.UI.parent
        for pfad in (basis.UI / "stil.css", paket / "clipfenster.py", paket / "anzeige.py", paket / "bereich.py"):
            with self.subTest(datei=pfad.name):
                self.assertNotIn("Figtree", pfad.read_text(encoding="utf-8"))


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Gestaltung(unittest.TestCase):
    js, warte, sende, breite = (getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite"))

    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.c = basis.Chromium(str(Path(cls.t.name) / "profil"))
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=basis.KANAL)
        cls.clips = [{**clip(i, f"Ein recht langer Name für Clip {i}"), "wann": "29. Dezember, 18:05", "bytes": 24 * 1024 ** 2} for i in range(12)]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def setUp(self) -> None:
        self.breite(1360)
        self.c.rufe("Page.navigate", url=(basis.UI / "index.html").as_uri())
        self.warte("document.readyState === 'complete' && window.__gesendet.length > 0")
        self.stelle()

    def stelle(self, puffer: str = "laeuft", **werte) -> None:
        self.sende(clips=self.clips, clips_offen=0, einstellungen={"laenge": 30, "taste_clip": "Alt+F9"}, **werte,
                   zustand={"puffer": puffer, "text": "", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None})
        self.js("new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(() => f(true))))")

    def stil(self, wo: str, name: str) -> str:
        return self.js(f"getComputedStyle(document.querySelector('{wo}'))['{name}']")

    def test_karten(self) -> None:
        lage = """(() => [...document.querySelectorAll('.karte')].slice(0, 6).map((k) => {
            const r = (s) => k.querySelector(s).getBoundingClientRect(), mitte = (b) => Math.round(b.y + b.height / 2);
            const groesse = k.querySelector('.wann').lastElementChild;
            return { hoehe: Math.round(k.getBoundingClientRect().height), name: Math.round(r('.name').width - k.getBoundingClientRect().width),
              zeile: [mitte(r('.wann')), mitte(r('.verweis')), mitte(r('.punkte'))], unter: r('.wann').y >= r('.name').bottom,
              hoch: Math.round(r('.wann').height), text: k.querySelector('.wann').textContent.replaceAll('\\u00a0', ' '),
              groesse: groesse && groesse.scrollWidth <= groesse.clientWidth && r('.wann').right >= groesse.getBoundingClientRect().right - 0.5 };
          }))()"""
        for breite in (1360, 1224, 912, 800):  # 1224 und 912: die schmalsten Karten, 270 Pixel
            with self.subTest(breite=breite):
                self.breite(breite)
                self.stelle()
                karten = self.js(lage)
                self.assertEqual(len({k["hoehe"] for k in karten}), 1)
                for k in karten:
                    self.assertEqual(k["name"], 0)
                    self.assertTrue(k["unter"])
                    self.assertLess(max(k["zeile"]) - min(k["zeile"]), 3, k)
                    self.assertLess(k["hoch"], 30)
                    self.assertEqual(k["text"], "29. Dez., 18:05 · 24 MB")
                    self.assertTrue(k["groesse"])

    def test_umbenennen_bleibt_unter_dem_bild(self) -> None:
        self.js("document.querySelector('.karte .vorschau').focus()")
        self.js("document.querySelector('.karte').dispatchEvent(new KeyboardEvent('keydown', { key: 'F2', bubbles: true }))")
        lage = ("[...['.umbenennen input', '.umbenennen span', '.vorschau'].map((s) => document.querySelector('.karte ' + s).getBoundingClientRect()),"
                " document.querySelector('.karte').getBoundingClientRect()].map((r) => [r.top, r.bottom, r.width])")
        feld, hilfe, bild, karte = self.js(lage)
        self.assertGreaterEqual(feld[0], bild[1])
        self.assertLessEqual(hilfe[1], karte[1])
        self.assertEqual(feld[2], karte[2])

    def test_kontrastdesign(self) -> None:
        """Kontrastdesigns von Windows nehmen jeder Fläche ihre Farbe. Was an ist und was gewählt, muss trotzdem zu sehen sein."""
        def bild(wo: str) -> str:
            self.js("new Promise((f) => setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(() => f(0))), 200))")
            x, y, b, h = self.js(f"(() => {{ const r = document.querySelector('{wo}').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }})()")
            return self.c.rufe("Page.captureScreenshot", format="png", clip={"x": x, "y": y, "width": b, "height": h, "scale": 1})["data"]
        self.c.rufe("Emulation.setEmulatedMedia", features=[{"name": "forced-colors", "value": "active"}])
        self.addCleanup(self.c.rufe, "Emulation.setEmulatedMedia", features=[])
        self.js("App.gehe('einstellungen')")
        for wo, name, aus, an in (("#seite-einstellungen .schalter", "aria-checked", "false", "true"), ("nav .b", "aria-current", "false", "page")):
            bilder = []
            for wert in (aus, an):
                self.js(f"document.querySelector('{wo}').setAttribute('{name}', '{wert}')")
                bilder.append(bild(wo))
            self.assertNotEqual(*bilder, wo)

    def test_monate_kurz(self) -> None:
        for lang, kurz in (("3. März 2025, 09:00", "3. März 2025, 09:00"), ("3. September, 09:00", "3. Sept., 09:00"),
                           ("Heute, 14:02", "Heute, 14:02"), ("1. Mai, 09:00", "1. Mai, 09:00")):
            self.sende(clips=[{**self.clips[0], "wann": lang, "bytes": 0}])
            self.assertEqual(self.js("document.querySelector('.wann').textContent"), kurz)
        self.c.rufe("Page.navigate", url="about:blank")
        self.c.rufe("Page.navigate", url=(basis.UI / "index.html").as_uri() + "#en")
        self.warte("document.readyState === 'complete' && (window.__gesendet || []).length > 0")
        self.sende(clips=[{**self.clips[0], "wann": "December 29, 18:05", "bytes": 0}])
        self.assertEqual(self.js("document.querySelector('.wann').textContent"), "Dec 29, 18:05")

    def test_verweise_sind_gelb(self) -> None:
        self.sende(tasten={"taste_clip": "Schon vergeben"},
                   dateien=[{"pfad": "/c/a.mp4", "name": "a.mp4", "zustand": "fertig", "ergebnis": "/c/b.mp4"}])
        for wo in (".karte", ".abspielkopf", ".titelzeile", ".um-knoepfe"):
            self.assertEqual(self.stil(wo + " .verweis", "color"), GELB)

    def test_800_keiner_allein(self) -> None:
        self.breite(800)
        oben = "(s) => Math.round(document.querySelector(s).getBoundingClientRect().top)"
        self.assertLess(self.js(f"(({oben})('.titelzeile > button.b:not(.verweis)'))"), self.js(f"(({oben})('.titelzeile h1'))") + 30)
        self.js("document.querySelector('.clipleiste .b:not(.filter)').click()")
        reihen = "[...document.querySelectorAll('.wahlleiste button')].map((k) => Math.round(k.getBoundingClientRect().top))"
        self.assertEqual(len(set(self.js(reihen))), 1, self.js(reihen))

    def test_abspielen_knoepfe_ganz_zu_sehen(self) -> None:
        name = "Ein sehr langer Name, der nie und nimmer in eine Zeile passt, auch nicht in eine breite, und noch ein Stück weiter " * 2
        self.sende(clips=[{**self.clips[0], "name": name}])
        for breite, hoehe in ((1360, 700), (800, 640)):
            with self.subTest(breite=breite):
                self.breite(breite, hoehe)
                self.js("App.gehe('clips'); App.empfange({ typ: 'oeffne', pfad: '/c/0.mp4' })")
                self.warte("document.documentElement.style.getPropertyValue('--kopf') === document.getElementById('kopf').offsetHeight + 'px'")
                self.warte("!document.querySelector('.buehne + p').hidden")  # die Datei gibt es nicht
                for satz in (True, False):
                    self.js(f"document.querySelector('.buehne + p').hidden = {'false' if satz else 'true'}")
                    unten = self.js("document.querySelector('#seite-clips .knopfreihe').getBoundingClientRect().bottom")
                    self.assertLessEqual(unten, hoehe)
                    if not satz:
                        self.assertGreater(unten, hoehe - 45)  # sonst bliebe Platz verschenkt, den das Video brauchen kann
                self.assertLess(self.js("document.getElementById('abspiel-titel').offsetHeight"), 40)
                self.assertEqual(self.js("document.getElementById('abspiel-titel').title"), name)

    def test_kanten_und_balken(self) -> None:
        for wo in (".suche", "#clip-sortierung", "#seite-einstellungen .sel"):
            self.assertEqual(self.stil(wo, "borderTopColor"), KANTE, wo)
        for wo in ("#clip-sortierung", "#seite-einstellungen .sel"):
            self.assertEqual(self.stil(wo, "appearance"), "none", wo)
        self.assertEqual(self.js("getComputedStyle(document.querySelector('.schalter[aria-checked=false]'), '::before').backgroundColor"), KANTE)
        self.sende(dateien=[{"pfad": "/c/a.mp4", "name": "a.mp4", "zustand": "laeuft", "anteil": 0.2}])
        self.assertEqual(self.stil(".um-liste .balken", "backgroundColor"), "rgb(58, 63, 67)")
        self.js("App.gehe('einstellungen')")
        rand = self.js("[...document.querySelectorAll('#seite-einstellungen .row > .schalter')].filter((s) => s.offsetWidth).map((s) =>"
                       " Math.round(s.parentElement.getBoundingClientRect().right - (s.getBoundingClientRect().left + 4 + 52)))")
        self.assertTrue(rand)
        self.assertEqual(set(rand), {0})

    def test_pausiert_ist_fortsetzen_die_hauptaktion(self) -> None:
        farben = "['knopf-pause', 'knopf-clip'].map((i) => document.getElementById(i).className)"
        self.assertEqual(self.js(farben), ["b q", "b p"])
        self.stelle("pausiert")
        self.assertEqual(self.js(farben), ["b p", "b"])
        self.stelle()
        self.assertEqual(self.js(farben), ["b q", "b p"])


if __name__ == "__main__":
    unittest.main()
