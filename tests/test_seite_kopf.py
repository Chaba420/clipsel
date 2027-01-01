"""Die Kopfzeile bleibt beim Rollen stehen, dazu Willkommen und Speicherplatz, in Chromium.

Mit CLIPSEL_BILDER=<Ordner> entstehen zusätzlich Bildschirmfotos.
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from tests import test_seite_bearbeiten as basis
from tests.test_seite_ordnung import UMSCHALT, clip

GB = 1024 ** 3


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Kopf(unittest.TestCase):
    js, warte, sende, breite = (getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite"))

    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.c = basis.Chromium(str(Path(cls.t.name) / "profil"))
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=basis.KANAL)
        cls.clips = [clip(i, f"Clip {i}") for i in range(24)]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def setUp(self) -> None:
        self.breite(1360, 700)
        self.c.rufe("Page.navigate", url=(basis.UI / "index.html").as_uri())
        self.warte("document.readyState === 'complete' && window.__gesendet.length > 0")
        self.stelle()
        self.js("window.K = document.getElementById('kopf'); window.unten = () => K.getBoundingClientRect().bottom;"
                "window.da = (s) => document.querySelector(s).checkVisibility()")

    def stelle(self, **werte) -> None:
        self.sende(clips_offen=0, einstellungen={"laenge": 30, "taste_clip": "Alt+F9", "ordner": "/v/Clips", **werte},
                   zustand={"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None})

    def test_frage_vor_dem_beenden(self) -> None:
        """Vorgabe ist „Weiter speichern“, auch mit Esc. Ein fertiger Auftrag schließt sie."""
        offen = "Boolean(document.querySelector('dialog.frage[open]'))"
        gesagt = "window.__gesendet.map((n) => n.typ).filter((t) => t.startsWith('beenden'))"
        self.sende(beenden=["„a“ wird umgewandelt."])
        self.assertEqual(self.js(f"[{offen}, document.activeElement.textContent, document.getElementById('beenden-was').textContent]"),
                         [True, "Weiter speichern", "„a“ wird umgewandelt."])
        for weg in (self.esc, lambda: self.js("document.activeElement.click()")):
            self.js("window.__gesendet.length = 0")
            self.sende(beenden=["x"])
            weg()
            self.assertEqual(self.js(f"[{offen}, {gesagt}]"), [False, ["beenden_nicht"]])
        self.sende(beenden=["x"])
        self.js("window.__gesendet.length = 0; document.querySelector('.frage[open] .b:not(.p)').click()")
        self.assertEqual(self.js(f"[{offen}, {gesagt}]"), [False, ["beenden_doch"]])
        self.sende(beenden=["x"])
        self.js("window.__gesendet.length = 0")
        self.sende(beenden=None)
        self.assertEqual(self.js(f"[{offen}, {gesagt}]"), [False, []])

    def esc(self) -> None:
        for art in ("rawKeyDown", "keyUp"):
            self.c.rufe("Input.dispatchKeyEvent", type=art, key="Escape", code="Escape", windowsVirtualKeyCode=27)

    def test_strg_q_und_strg_w(self) -> None:
        self.js("window.__gesendet.length = 0")
        for taste, zahl in (("q", 81), ("w", 87)):
            for art in ("rawKeyDown", "keyUp"):
                self.c.rufe("Input.dispatchKeyEvent", type=art, key=taste, code="Key" + taste.upper(), windowsVirtualKeyCode=zahl, modifiers=2)
        self.assertEqual(self.js("window.__gesendet"), [{"typ": "beenden"}, {"typ": "fenster", "was": "close"}])

    def test_bleibt_stehen(self) -> None:
        self.sende(clips=self.clips)
        for breite in (1360, 900, 660):
            with self.subTest(breite=breite):
                self.breite(breite, 700)
                self.warte("document.documentElement.style.getPropertyValue('--kopf') === K.offsetHeight + 'px'")
                self.js("window.scrollTo(0, 500)")
                self.assertEqual(self.js("[window.scrollY, K.getBoundingClientRect().top]"), [500, 0])
                # nichts von der Seite liegt darüber, die Meldung steht ganz darunter, aber vor dem Inhalt
                self.assertTrue(self.js("[...Array(12)].every((_, i) => K.contains(document.elementFromPoint(20 + i * 50, unten() - 3)))"))
                self.js("App.toast('Hallo')")
                self.assertTrue(self.js("document.getElementById('toast').getBoundingClientRect().top >= unten()"))
        self.assertLess(self.js("+getComputedStyle(document.querySelector('#kopf')).zIndex"), self.js("+getComputedStyle(document.querySelector('.wahlleiste')).zIndex"))

    def test_langer_zustand_macht_keine_dritte_zeile(self) -> None:
        self.sende(zustand={"puffer": "fehler", "text": "Die Aufnahme startet nicht. Clipsel versucht es weiter.", "gefuellt": 0, "aufnahme_seit": None})
        breiter = "document.head.append(Object.assign(document.createElement('style'), {textContent: '*{font-family:\"DejaVu Sans\",Verdana!important}'}))"
        for schrift in ("", breiter):  # welche Schrift da ist, hängt vom System ab
            self.js(schrift or "0")
            for breite in (980, 907, 860, 700, 600):
                with self.subTest(breite=breite, breiter=bool(schrift)):
                    self.breite(breite, 700)
                    self.assertLess(self.js("K.offsetHeight"), 150)
                    self.assertLessEqual(self.js("document.documentElement.scrollWidth"), breite)

    def test_aufnahme_wird_gespeichert(self) -> None:
        """Bei einer langen Aufnahme dauert das Minuten. Vorgelesen wird nur der Satz, nicht jede Zahl."""
        stand = {"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None, "speichert": 0}
        lies = "[document.querySelector('#zustand [role=status]').textContent, document.querySelector('#zustand .uhr').textContent]"
        for n in (0, 42):
            self.sende(zustand={**stand, "speichert": n})
            self.assertEqual(self.js(lies), ["Aufnahme wird gespeichert", f"{n} %"])
        for breite in (1360, 900, 660):
            self.breite(breite, 700)
            self.assertLess(self.js("K.offsetHeight"), 150)
            self.assertLessEqual(self.js("document.documentElement.scrollWidth"), breite)
        self.sende(zustand={**stand, "speichert": 42, "aufnahme_seit": 5})  # schon die nächste
        self.assertEqual(self.js(lies)[0], "Aufnahme")
        self.sende(zustand={**stand, "speichert": None})
        self.assertEqual(self.js(lies), ["Bereit", ""])

    def test_im_niedrigen_fenster_rollt_sie_mit(self) -> None:
        self.sende(clips=self.clips)
        self.breite(900, 420)
        self.js("window.scrollTo(0, 500)")
        self.assertLess(self.js("unten()"), 0)

    def test_fokus_nie_darunter(self) -> None:
        self.sende(clips=self.clips)
        self.breite(900, 700)
        self.js("window.scrollTo(0, 99999); [...document.querySelectorAll('.karte .punkte')].pop().focus()")
        schritte = 0
        while self.js("!K.contains(document.activeElement)"):
            self.assertTrue(self.js("document.activeElement.getBoundingClientRect().top >= unten()"), schritte)
            for art in ("rawKeyDown", "keyUp"):
                self.c.rufe("Input.dispatchKeyEvent", type=art, key="Tab", code="Tab", windowsVirtualKeyCode=9, modifiers=UMSCHALT)
            schritte += 1
            self.assertLess(schritte, 200)
        self.assertGreater(schritte, 24 * 3)

    def test_rollposition(self) -> None:
        self.sende(clips=self.clips)
        ruhe = "new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(f, 50))))"
        self.js("window.scrollTo(0, 333)")
        self.js(ruhe)  # erst jetzt haben die Karten ihr echtes Maß statt des geschätzten
        lage = "[window.scrollY, Math.round(document.querySelectorAll('.karte')[6].getBoundingClientRect().top)]"
        vorher = self.js(lage)
        self.js("App.gehe('einstellungen')")
        self.assertEqual(self.js("window.scrollY"), 0)
        self.js("App.gehe('clips')")
        self.js(ruhe)
        self.assertEqual(self.js(lage), vorher)
        self.js("document.querySelectorAll('.karte .vorschau')[6].click()")
        self.assertEqual(self.js("window.scrollY"), 0)
        self.js("document.querySelector('.abspielkopf .verweis').click()")
        self.js(ruhe)
        self.assertEqual(self.js(lage), vorher)

    def test_willkommen_nur_beim_ersten_start(self) -> None:
        self.js("window.__gesendet = []")
        self.sende(clips=[])
        self.assertEqual(self.js("[da('.willkommen'), da('.leer'), window.__gesendet]"), [False, True, []])  # frühere Einstellungen
        self.stelle(willkommen_gezeigt=False)
        self.assertEqual(self.js("[da('.willkommen'), da('.leer'), window.__gesendet]"),
                         [True, False, [{"typ": "setze", "name": "willkommen_gezeigt", "wert": True}]])
        self.stelle(willkommen_gezeigt=True)  # die Antwort: bis zum ersten Clip bleibt er stehen
        text = self.js("document.querySelector('.willkommen').innerText")
        for teil in ("Alt + F9", "/v/Clips", "Symbol neben der Uhr"):
            self.assertIn(teil, text)
        self.sende(tasten={"taste_clip": "Schon vergeben"})
        self.assertNotIn("Alt + F9", self.js("document.querySelector('.willkommen').innerText"))
        self.sende(clips=self.clips[:1])
        self.sende(clips=[])
        self.assertEqual(self.js("[da('.willkommen'), da('.leer'), window.__gesendet.length]"), [False, True, 1])

    def test_kein_willkommen_mit_clips(self) -> None:
        self.stelle(willkommen_gezeigt=False)
        self.sende(clips=self.clips)
        self.stelle(willkommen_gezeigt=True)
        self.sende(clips=[])
        self.assertFalse(self.js("da('.willkommen')"))

    def test_speicherplatz(self) -> None:
        self.js("App.gehe('einstellungen')")
        satz = "[document.getElementById('e-frei').hidden, document.getElementById('e-frei').textContent, document.getElementById('e-frei').classList.contains('knapp')]"
        self.assertEqual(self.js(satz), [True, "", False])
        self.sende(clips=self.clips[:2], platz={"frei": 120 * GB, "wenig": False, "puffer_frei": None})
        self.assertEqual(self.js(satz), [False, "Deine Clips belegen 7\u00a0MB. Auf diesem Datenträger sind 120,0\u00a0GB frei.", False])
        self.sende(clips_offen=3)  # noch nicht alle gelesen
        self.assertEqual(self.js(satz)[1], "Auf diesem Datenträger sind 120,0\u00a0GB frei.")
        self.sende(clips=[], clips_offen=0, platz={"frei": 3 * GB, "wenig": True, "puffer_frei": GB})
        self.assertEqual(self.js(satz), [False, "Auf diesem Datenträger sind nur noch 3,0\u00a0GB frei. "
                                                "Auf dem Datenträger des Puffers sind nur noch 1,0\u00a0GB frei.", True])


if __name__ == "__main__":
    unittest.main()
