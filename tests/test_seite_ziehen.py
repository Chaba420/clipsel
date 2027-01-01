"""Clips aus der Übersicht hinausziehen, in Chromium: wann ein Zug beginnt, welche Clips er nimmt und dass Klicks bleiben, was sie waren."""
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from clipping.gemeinsam import pruefe_nachricht
from tests import test_seite_bearbeiten as basis
from tests.test_seite_ordnung import MAUS, STRG, UMSCHALT, clip


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Hinausziehen(unittest.TestCase):
    js, warte, sende, breite = (getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite"))

    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.datei = Path(cls.t.name) / "clip.mp4"
        cls.datei.write_bytes(b"x")
        cls.c = basis.Chromium(str(Path(cls.t.name) / "profil"), MAUS)
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=basis.KANAL)
        # echte Bilder: Die zieht der Browser sonst von selbst
        cls.clips = [{**clip(i, f"Clip {i}"), "bild": (basis.UI / "clipsel.png").as_uri()} for i in range(5)]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def setUp(self) -> None:
        self.breite(1360)
        self.c.rufe("Page.navigate", url=(basis.UI / "index.html").as_uri())
        self.warte("document.readyState === 'complete' && window.__gesendet.length > 0")
        self.sende(clips=self.clips, clips_offen=0, einstellungen={"laenge": 30, "taste_clip": "Alt+F9"})
        self.warte("[...document.querySelectorAll('.vorschau img')].every((b) => b.complete && b.naturalWidth)")
        self.js("window.__gesendet = []; window.offen = () => !document.querySelector('#seite-clips video').parentNode.hidden;"
                "window.gewaehlt = () => [...document.querySelectorAll('.gewaehlt .name')].map((e) => e.textContent)")

    def ort(self, i: int) -> tuple[float, float]:
        x, y = self.js(f"(() => {{ const r = document.querySelectorAll('.karte')[{i}].querySelector('.vorschau').getBoundingClientRect();"
                       " return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        return x, y

    def maus(self, art: str, x: float, y: float, gedrueckt: bool = True, zusatz: int = 0) -> None:
        self.c.rufe("Input.dispatchMouseEvent", type="mouse" + art, x=x, y=y, button="left" if gedrueckt else "none",
                    buttons=1 if gedrueckt and art != "Released" else 0, clickCount=1, modifiers=zusatz)

    def zieh(self, i: int, dx: float = 40, zusatz: int = 0) -> tuple[float, float]:
        """Drücken und bewegen, ohne loszulassen."""
        x, y = self.ort(i)
        self.maus("Moved", x, y, False)
        self.maus("Pressed", x, y, zusatz=zusatz)
        for teil in (0.25, 0.5, 1):
            self.maus("Moved", x + dx * teil, y, zusatz=zusatz)
        return x + dx, y

    def zuege(self) -> list[Any]:
        return [n["pfade"] for n in self.js("__gesendet") if n["typ"] == "ziehen"]

    def drag(self, art: str, x: float = 300, y: float = 300) -> None:
        self.c.rufe("Input.dispatchDragEvent", type=art, x=x, y=y, data={"items": [], "files": [str(self.datei)], "dragOperationsMask": 1})

    def test_ein_clip(self) -> None:
        for i, dx in ((1, 40), (0, 500)):  # der zweite verlässt das Bild sofort
            self.js("__gesendet = []")
            self.zieh(i, dx)
            self.assertEqual(self.zuege(), [[self.clips[i]["pfad"]]])
            self.assertIsNotNone(pruefe_nachricht(json.dumps(self.js("__gesendet")[0])))
            self.assertTrue(self.js("App.ziehtHinaus()"))
            self.js("App.empfange({ typ: 'gezogen' })")  # losgelassen wurde in einem anderen Programm, hier kommt davon nichts an
            self.maus("Moved", 5, 5, False)
            self.maus("Moved", *self.ort(2), False)
            self.assertEqual(self.js("[App.ziehtHinaus(), offen(), __gesendet.length]"), [False, False, 1])
        x, y = self.ort(2)  # danach geht alles wie immer
        self.maus("Pressed", x, y)
        self.maus("Released", x, y)
        self.assertTrue(self.js("offen()"))

    def test_klick_bleibt_klick(self) -> None:
        self.maus("Released", *self.zieh(1, 4))  # ein wenig gewackelt
        self.assertEqual([self.zuege(), self.js("offen()")], [[], True])
        self.js("App.empfange({ typ: 'gehe', seite: 'clips' })")
        # eine andere Karte, an derselben Stelle wäre es so schnell ein Doppelklick
        self.maus("Released", *self.zieh(2, 20))  # losgelassen, bevor Python so weit war: Es fängt dann keinen Zug an
        self.js("App.empfange({ typ: 'gezogen' })")
        self.assertEqual([len(self.zuege()), self.js("offen()")], [1, True])

    def test_strg_und_umschalt_waehlen_aus(self) -> None:
        self.maus("Released", *self.zieh(0, 30, STRG), zusatz=STRG)
        self.assertEqual(self.js("gewaehlt()"), ["Clip 0"])
        self.maus("Released", *self.zieh(2, 30, UMSCHALT), zusatz=UMSCHALT)
        self.assertEqual(self.js("gewaehlt()"), ["Clip 0", "Clip 1", "Clip 2"])
        self.assertEqual(self.zuege(), [])

    def test_mehrere(self) -> None:
        for i in (3, 0):
            x, y = self.ort(i)
            self.maus("Pressed", x, y, zusatz=STRG)
            self.maus("Released", x, y, zusatz=STRG)
        self.zieh(3)
        self.js("App.empfange({ typ: 'gezogen' })")
        self.zieh(1)  # gehört nicht zur Auswahl
        self.js("App.empfange({ typ: 'gezogen' })")
        self.assertEqual(self.zuege(), [[self.clips[0]["pfad"], self.clips[3]["pfad"]], [self.clips[1]["pfad"]]])
        self.assertEqual(self.js("gewaehlt()"), ["Clip 0", "Clip 3"])

    def test_esc_bricht_nur_den_zug_ab(self) -> None:
        def esc() -> None:
            for art in ("rawKeyDown", "keyUp"):
                self.c.rufe("Input.dispatchKeyEvent", type=art, key="Escape", code="Escape", windowsVirtualKeyCode=27)
        x, y = self.ort(0)
        self.maus("Pressed", x, y, zusatz=STRG)
        self.maus("Released", x, y, zusatz=STRG)
        self.zieh(0)
        esc()
        self.assertEqual(self.js("gewaehlt()"), ["Clip 0"])
        self.js("App.empfange({ typ: 'gezogen' })")
        esc()
        self.assertEqual(self.js("gewaehlt()"), [])

    def test_loslassen_nach_dem_zug_ist_kein_klick(self) -> None:
        """Esc bricht den Zug ab, oder er ging gar nicht. Die Maustaste ist dann noch unten, oft noch über derselben Karte."""
        x, y = self.ort(2)
        self.maus("Pressed", x, y, zusatz=STRG)
        self.maus("Released", x, y, zusatz=STRG)
        for wahl in (["Clip 2"], []):
            for i in (2, 0):
                hier = self.zieh(i)
                self.js("App.empfange({ typ: 'gezogen' })")
                self.maus("Released", *hier)
                self.assertEqual(self.js("[offen(), gewaehlt()]"), [False, wahl])
            self.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))")
        self.zieh(0)
        self.js("App.empfange({ typ: 'gezogen' })")
        self.js("document.querySelector('.vorschau').focus()")  # losgelassen in einem anderen Programm, und weiter mit der Tastatur
        for art in ("keyDown", "keyUp"):
            self.c.rufe("Input.dispatchKeyEvent", type=art, key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r" if art == "keyDown" else "")
        self.assertTrue(self.js("offen()"))
        self.js("App.empfange({ typ: 'gehe', seite: 'clips' })")
        self.zieh(0)
        self.js("App.empfange({ typ: 'gezogen' })")
        self.maus("Pressed", *self.ort(1))  # der nächste Klick zählt wieder
        self.maus("Released", *self.ort(1))
        self.assertTrue(self.js("offen()"))

    def test_loslassen_kommt_hier_an_statt_bei_windows(self) -> None:
        """Der Zug läuft schon eine Weile, die Maus ist zurück über der Karte, und `gezogen` kommt erst nach dem Loslassen."""
        for i in (1, 0):
            hier = self.zieh(i)
            time.sleep(0.4)
            self.maus("Released", *hier)
            self.js("App.empfange({ typ: 'gezogen' })")
            self.assertEqual(self.js("[offen(), App.ziehtHinaus()]"), [False, False])
        self.maus("Pressed", *self.ort(1))  # der nächste Klick zählt wieder
        self.maus("Released", *self.ort(1))
        self.assertTrue(self.js("offen()"))

    def test_nur_die_linke_taste_auf_dem_bild(self) -> None:
        x, y = self.ort(0)
        self.c.rufe("Input.dispatchMouseEvent", type="mousePressed", x=x, y=y, button="right", buttons=2, clickCount=1)
        self.c.rufe("Input.dispatchMouseEvent", type="mouseMoved", x=x + 40, y=y, button="right", buttons=2)
        self.c.rufe("Input.dispatchMouseEvent", type="mouseReleased", x=x + 40, y=y, button="right", clickCount=1)
        nx, ny = self.js("(() => { const r = document.querySelector('.karte .name').getBoundingClientRect(); return [r.x + 5, r.y + 5]; })()")
        self.maus("Pressed", nx, ny)
        self.maus("Moved", nx + 60, ny)
        self.maus("Released", nx + 60, ny)
        self.assertEqual(self.zuege(), [])

    def test_ueber_clipsel_losgelassen(self) -> None:
        """Wer es sich anders überlegt, landet nicht auf „Umwandeln“. Fremde Dateien nimmt die Übersicht weiter an."""
        seite = "[document.getElementById('seite-clips').hidden, document.querySelector('.um-darueber') === null, location.pathname.split('/').pop()]"
        self.zieh(0)
        for art in ("dragEnter", "dragOver", "drop"):
            self.drag(art)
            self.assertEqual(self.js(seite), [False, True, "index.html"])
        self.js("App.empfange({ typ: 'gezogen' }); window.angekommen = 0; window.chrome.webview.postMessageWithAdditionalObjects = () => { angekommen++; }")
        for art in ("dragEnter", "dragOver", "drop"):
            self.drag(art)
        self.assertEqual(self.js("[angekommen, document.getElementById('seite-umwandeln').hidden]"), [1, False])
        self.js("App.gehe('clips')")
        self.zieh(0)
        self.js("App.empfange({ typ: 'gehe', seite: 'umwandeln' })")  # dort ist klar, was gemeint ist
        for art in ("dragEnter", "dragOver", "drop"):
            self.drag(art)
        self.assertEqual(self.js("angekommen"), 2)

    def test_zu_viele(self) -> None:
        self.sende(clips=[{**clip(i, f"Clip {i}"), "bild": None} for i in range(5001)])
        self.js("document.querySelector('.clipleiste .b:last-child').click(); [...document.querySelectorAll('.wahlleiste .b')].find((k) => k.textContent === 'Alle auswählen').click()")
        self.zieh(1)
        self.assertEqual(self.zuege(), [])
        self.assertIn("zu viele", self.js("document.getElementById('toast').textContent"))

    def test_hinweis(self) -> None:
        self.assertEqual(self.js("document.querySelector('.vorschau img').title"), "Du kannst Clips in andere Programme ziehen, etwa in einen Chat.")
        self.assertEqual(self.js("document.querySelector('.vorschau').getAttribute('aria-label')"), "Clip 0 öffnen")


if __name__ == "__main__":
    unittest.main()
