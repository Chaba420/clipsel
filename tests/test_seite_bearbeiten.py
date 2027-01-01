"""Die Seite „Bearbeiten“ in Chromium (WebView2 ist Chromium), stumm und ohne Fenster.

Chromium wird über `--remote-debugging-pipe` gesteuert, so braucht es weder Pakete noch Netzwerk.
Mit CLIPSEL_BILDER=<Ordner> entstehen zusätzlich Bildschirmfotos.
"""
import base64
import fcntl
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from clipping import umwandler, wasserzeichen

UI = Path(__file__).resolve().parent.parent / "clipping" / "ui"
CHROME = shutil.which("google-chrome") or shutil.which("chromium")
BILDER = os.environ.get("CLIPSEL_BILDER")
# Stellt den Kanal von WebView2 nach und merkt sich alles, was die Seite schickt. Bitten um Vorschaubilder kommen von selbst
# und irgendwann, deshalb stehen sie für sich.
KANAL = ("window.__gesendet = []; window.__bilder = []; window.chrome = window.chrome || {}; window.chrome.webview = { postMessage: (s) => {"
         " const n = JSON.parse(s); (n.typ === 'vorschau' ? window.__bilder : window.__gesendet).push(n); } };")


class Chromium:
    def __init__(self, profil: str, *mehr: str) -> None:
        hin, her = os.pipe(), os.pipe()
        # weit nach oben, damit das Umlegen auf 3 und 4 nichts überschreibt
        lesen, schreiben = (fcntl.fcntl(fd, fcntl.F_DUPFD, 20) for fd in (hin[0], her[1]))
        os.close(hin[0])
        os.close(her[1])

        def lege() -> None:
            os.dup2(lesen, 3)
            os.dup2(schreiben, 4)

        self.prozess = subprocess.Popen(
            [str(CHROME), "--headless=new", "--remote-debugging-pipe", "--no-sandbox", "--mute-audio", "--no-first-run",
             "--disable-background-networking", "--disable-component-update",
             "--autoplay-policy=no-user-gesture-required", "--disable-gpu", f"--user-data-dir={profil}", *mehr, "about:blank"],
            preexec_fn=lege, pass_fds=(3, 4), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(lesen)
        os.close(schreiben)
        self.aus, self.ein = hin[1], her[0]
        self.rest = b""
        self.nummer = 0
        self.sitzung = ""
        ziel = next(t for t in self.rufe("Target.getTargets")["targetInfos"] if t["type"] == "page")
        self.sitzung = self.rufe("Target.attachToTarget", targetId=ziel["targetId"], flatten=True)["sessionId"]

    def rufe(self, methode: str, **werte: Any) -> dict:
        self.nummer += 1
        nachricht = {"id": self.nummer, "method": methode, "params": werte}
        if self.sitzung:
            nachricht["sessionId"] = self.sitzung
        daten = json.dumps(nachricht).encode() + b"\0"
        while daten:
            daten = daten[os.write(self.aus, daten):]
        ende = time.monotonic() + 20
        while time.monotonic() < ende:
            while b"\0" in self.rest:
                eine, self.rest = self.rest.split(b"\0", 1)
                antwort = json.loads(eine)
                if antwort.get("id") == self.nummer:
                    if "error" in antwort:
                        raise RuntimeError(f"{methode}: {antwort['error']}")
                    return antwort["result"]
            if select.select([self.ein], [], [], 0.5)[0]:
                stueck = os.read(self.ein, 1 << 20)
                if not stueck:
                    break
                self.rest += stueck
        raise RuntimeError(f"keine Antwort auf {methode}")

    def beende(self) -> None:
        try:
            self.rufe("Browser.close")
        except (RuntimeError, OSError):
            pass
        try:
            self.prozess.wait(10)
        except subprocess.TimeoutExpired:
            self.prozess.kill()
            self.prozess.wait()
        os.close(self.aus)
        os.close(self.ein)


@unittest.skipUnless(sys.platform != "win32" and CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Bearbeiten(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        video = Path(cls.t.name) / "Aussicht am Gipfel.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=6",
                        "-f", "lavfi", "-i", "sine=duration=6", "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)], check=True)
        cls.pfad = str(video)
        cls.clip = {"pfad": cls.pfad, "name": video.stem, "dauer": 6.0, "zeit": 0, "wann": "Heute, 14:02",
                    "adresse": video.as_uri(), "bild": None}
        cls.c = Chromium(str(Path(cls.t.name) / "profil"))
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=KANAL)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def js(self, ausdruck: str) -> Any:
        antwort = self.c.rufe("Runtime.evaluate", expression=ausdruck, returnByValue=True, awaitPromise=True)
        self.assertNotIn("exceptionDetails", antwort, ausdruck)
        return antwort["result"].get("value")

    def warte(self, ausdruck: str) -> None:
        ende = time.monotonic() + 10
        while time.monotonic() < ende:
            try:
                if self.js(ausdruck) is True:
                    return
            except RuntimeError as e:  # die Seite lädt gerade neu
                if "navigated" not in str(e):
                    raise
            time.sleep(0.03)
        self.fail(ausdruck)

    def sende(self, **stand: Any) -> None:
        self.js(f"App.empfange({json.dumps({'typ': 'stand', **stand})})")

    def breite(self, breite: int, hoehe: int = 860) -> None:
        self.c.rufe("Emulation.setDeviceMetricsOverride", width=breite, height=hoehe, deviceScaleFactor=1, mobile=False)

    def setUp(self) -> None:
        self.breite(1360)
        self.c.rufe("Runtime.evaluate", expression="sessionStorage.clear()")  # sonst erbte ein Test den Schnitt des vorigen
        self.c.rufe("Page.navigate", url=(UI / "index.html").as_uri())
        self.warte("document.readyState === 'complete' && window.__gesendet.length > 0")
        self.sende(clips=[self.clip], schnitt=None, einstellungen={"laenge": 30},
                   zustand={"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None})
        self.js(f"App.bearbeite({json.dumps(self.pfad)}); window.__gesendet = []")
        self.js("window.$ = (s) => document.querySelector('#seite-bearbeiten ' + s);"
                "window.knopf = (t) => [...document.querySelectorAll('#seite-bearbeiten button')].find((k) => k.textContent === t);"
                # stellt einen Griff (0: Anfang, 1: Ende) mit seinen Pfeiltasten und nennt, wo er steht
                "window.wert = (i) => Number(document.querySelectorAll('#seite-bearbeiten .griff')[i].getAttribute('aria-valuenow'));"
                "window.regler = (i, w) => { const g = document.querySelectorAll('#seite-bearbeiten .griff')[i];"
                " for (let d; (d = Math.round((w - wert(i)) * 10));) { const vorher = wert(i);"
                " g.dispatchEvent(new KeyboardEvent('keydown', { key: d > 0 ? 'ArrowRight' : 'ArrowLeft', shiftKey: Math.abs(d) >= 10, bubbles: true, cancelable: true }));"
                " if (wert(i) === vorher) break; } return wert(i); }")
        self.warte("$('video').readyState >= 2")

    def klick(self, text: str) -> None:
        self.js(f"knopf({json.dumps(text)}).click()")

    def taste(self, name: str, code: int) -> None:
        for art in ("keyDown", "keyUp"):
            self.c.rufe("Input.dispatchKeyEvent", type=art, key=name, code=name, windowsVirtualKeyCode=code)

    def test_regler_halten_abstand(self) -> None:
        self.assertEqual(self.js("regler(0, 2)"), 2)
        self.assertEqual(self.js("regler(1, 1)"), 2.5)
        self.assertEqual(self.js("regler(0, 6)"), 2)
        self.assertEqual(self.js("$('.auswahldauer').textContent"), "0,5 s")
        self.warte("Math.abs($('video').currentTime - 2) < 0.05")
        self.js("regler(0, 0); regler(1, 6); $('video').currentTime = 5.8")
        self.klick("Anfang hier")
        self.assertEqual(self.js("wert(0)"), 5.5)
        self.js("$('video').currentTime = 0.1")
        self.klick("Ende hier")
        self.assertEqual(self.js("wert(1)"), 6)

    def test_abspielen_bleibt_in_den_grenzen(self) -> None:
        self.js("regler(0, 2); regler(1, 3.2)")
        self.js("window.zeiten = []; const v = $('video'); v.currentTime = 5;"
                "v.addEventListener('timeupdate', () => { if (!v.paused) zeiten.push(v.currentTime); })")
        self.klick("Abspielen")
        self.warte("!$('video').paused")
        self.warte("$('video').paused && !$('video').seeking")
        zeiten = self.js("zeiten")
        self.assertTrue(zeiten)
        self.assertGreaterEqual(min(zeiten), 1.95)
        self.assertLessEqual(max(zeiten), 3.3)
        self.assertAlmostEqual(self.js("$('video').currentTime"), 2, delta=0.05)
        self.assertEqual(self.js("$('.spielen').textContent"), "Abspielen")

    def test_zeitleiste_klick_und_tastatur(self) -> None:
        r = self.js("(() => { const r = $('.spur').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")
        for art in ("mousePressed", "mouseReleased"):
            self.c.rufe("Input.dispatchMouseEvent", type=art, x=r[0] + r[2] / 2, y=r[1] + r[3] / 2, button="left", clickCount=1)
        self.warte("Math.abs($('video').currentTime - 3) < 0.05")
        self.js("$('.spur').focus()")
        self.taste("ArrowRight", 39)
        self.warte("Math.abs($('video').currentTime - 3.1) < 0.02")
        self.taste("Home", 36)
        self.warte("$('video').currentTime === 0")

    def bei(self, sekunden: float) -> None:
        """Den Zeiger setzen und warten, bis die Seite ihn dort zeichnet."""
        self.js(f"$('video').currentTime = {sekunden}")
        self.warte(f"!$('video').seeking && Math.abs(parseFloat($('.zeiger').style.left) - {sekunden / 6 * 100}) < 0.1")

    def stuecke(self) -> list[str]:
        return self.js("[...document.querySelectorAll('#seite-bearbeiten .stueck')].map((s) => s.className)")

    def schnitt(self) -> dict:
        """Was die Seite beim Speichern schickt."""
        self.sende(schnitt=None)
        self.js("__gesendet = []")
        self.klick("Neuen Clip speichern")
        return self.js("__gesendet")[0]

    def verlasse_und_oeffne(self, pfad: str = "") -> None:
        self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(pfad or self.pfad)})")
        self.warte("$('video').readyState >= 2")

    def kopie(self, name: str) -> dict:
        """Ein zweiter Clip mit demselben Bild."""
        datei = Path(self.pfad).with_name(f"{name}.mp4")
        shutil.copyfile(self.pfad, datei)
        self.addCleanup(datei.unlink)
        return {**self.clip, "pfad": str(datei), "name": name, "adresse": datei.as_uri()}

    def frei(self, text: str) -> bool:
        """Zu sehen ist der Knopf immer, gesperrt nur, wenn er nichts bewirken würde."""
        return self.js(f"knopf({json.dumps(text)}).offsetParent !== null && !knopf({json.dumps(text)}).disabled")

    def reiter(self, name: str) -> None:
        self.js(f"$('#reiter-{name}').click()")

    def stelle_regler(self, waehler: str, wert: float) -> None:
        self.js(f"{{ const r = $({json.dumps(waehler)}); r.value = {wert}; r.dispatchEvent(new Event('input')); }}")

    def test_seitenwechsel_behaelt_den_schnitt(self) -> None:
        self.bei(2)
        self.klick("Teilen")
        self.klick("Entfernen")
        self.bei(1)
        self.klick("2×")
        self.bei(2.5)
        vorher = self.schnitt()
        laeuft = {"pfad": self.pfad, "zustand": "laeuft", "anteil": 0.4, "text": "", "ergebnis": None}
        self.sende(schnitt=laeuft)
        for seite in ("clips", "umwandeln"):  # „umwandeln“: dorthin springt die Seite, wenn Dateien hineingezogen werden
            self.js(f"App.empfange({{ typ: 'gehe', seite: '{seite}' }})")
            self.js(f"App.bearbeite({json.dumps(self.pfad)})")
            self.warte("$('video').readyState >= 2 && !$('video').seeking && $('video').currentTime === 2.5")
            self.assertIn("40 %", self.js("$('.lauf').innerText"))
        self.assertEqual(self.schnitt(), vorher)
        self.verlasse_und_oeffne()
        self.klick("Rückgängig")  # gleich nach der Rückkehr
        self.assertNotIn("tempo", self.schnitt())
        self.assertEqual(self.schnitt()["ende"], 2)  # das entfernte zweite Stück bleibt entfernt

    def test_jeder_clip_hat_seinen_schnitt(self) -> None:
        zwei, neu = self.kopie("Zwei"), self.kopie("Neuer Name")
        self.sende(clips=[self.clip, zwei])
        self.js("regler(0, 1)")
        self.verlasse_und_oeffne(zwei["pfad"])
        self.assertEqual(self.schnitt()["anfang"], 0)
        self.js("regler(0, 2)")
        self.verlasse_und_oeffne()
        self.assertEqual(self.schnitt()["anfang"], 1)
        # umbenannt, während ein anderer offen ist: Der Schnitt geht mit
        self.js(f"App.empfange({json.dumps({'typ': 'umbenannt', 'pfad': zwei['pfad'], 'clip': neu})})")
        self.verlasse_und_oeffne(neu["pfad"])
        self.assertEqual(self.schnitt()["anfang"], 2)
        # solange noch Clips gelesen werden, fehlt mancher nur vorerst
        self.sende(clips=[neu], clips_offen=1)
        self.sende(clips=[self.clip, neu], clips_offen=0)
        self.verlasse_und_oeffne()
        self.assertEqual(self.schnitt()["anfang"], 1)
        # der offene Clip wird umbenannt
        self.js(f"App.empfange({json.dumps({'typ': 'umbenannt', 'pfad': self.pfad, 'clip': zwei})})")
        self.sende(clips=[zwei, neu])
        self.assertEqual((self.schnitt()["pfad"], self.schnitt()["anfang"]), (zwei["pfad"], 1))
        # gelöscht, offen oder nicht: Ein neuer Clip mit dem Namen beginnt von vorn
        self.sende(clips=[])
        self.sende(clips=[zwei, neu])
        for c in (zwei, neu):
            self.verlasse_und_oeffne(c["pfad"])
            self.assertEqual(self.schnitt()["anfang"], 0)

    def test_ohne_ton(self) -> None:
        """Ohne Tonspur gibt es weder Tonformate noch Lautstärke; ein Satz sagt, warum."""
        saetze = "[...document.querySelectorAll('.wahlen p.grund')].filter((p) => !p.hidden && p.textContent.includes('Ton')).map((p) => p.textContent)"
        gesperrt = "[...document.querySelectorAll('.wahlen button:disabled')].map((k) => k.dataset.wert).concat(document.querySelector('.lautschild:not([hidden]) input').disabled)"
        self.assertEqual((self.js(saetze), self.js(gesperrt)), ([], [False]))  # ohne Angabe: mit Ton
        for format_ in ("MP4", "GIF"):
            self.sende(clips=[{**self.clip, "ton": False}])
            self.verlasse_und_oeffne()
            self.klick(format_)
            self.assertEqual(self.js(saetze), ["Dieser Clip hat keinen Ton."])
            self.assertEqual([w for w in self.js(gesperrt) if w in ("mp3", "m4a", "opus", "ogg", "flac", "wav", True)], ["mp3", "m4a", "opus", "ogg", "flac", "wav", True])
        self.sende(clips=[{**self.clip, "ton": True}])
        self.klick("MP4")
        self.assertEqual((self.js(saetze), self.js(gesperrt)), ([], [False]))

    def test_schnitt_uebersteht_das_neuladen(self) -> None:
        """Nach einem Wechsel der Sprache lädt Python die Seite neu, das Programm läuft aber weiter."""
        self.js("regler(1, 4); App.gehe('clips'); location.reload()")
        self.warte("document.readyState === 'complete' && window.__gesendet.length > 0 && !window.knopf")
        self.sende(clips=[self.clip])
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.assertEqual(self.js("document.querySelector('#seite-bearbeiten .griff.ende').getAttribute('aria-valuenow')"), "4")

    def test_offener_schnitt_uebersteht_einen_absturz(self) -> None:
        """Dann lädt Clipsel die Seite neu, ohne dass sie den offenen Schnitt noch ablegen konnte."""
        gemerkt = "(JSON.parse(sessionStorage.getItem('schnitte') || '[]')[0] || [0, {}])[1].wahl"
        self.js("regler(1, 4)")
        self.warte(f"(({gemerkt}) || {{}}).ende === 40")
        self.klick("Rückgängig")
        self.warte(f"{gemerkt}.ende === 60 && {gemerkt}.spaeter.length > 0")
        self.klick("Wiederholen")
        self.warte(f"{gemerkt}.ende === 40")
        self.js("location.reload()")
        self.warte("!window.$ && document.readyState === 'complete' && window.__gesendet.length > 0")
        self.sende(clips=[self.clip], schnitt=None)
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.assertEqual(self.js("Editor.wahl().ende"), 40)

    def test_andere_laenge_verwirft_den_schnitt(self) -> None:
        self.js("regler(1, 4)")
        self.js("App.gehe('clips')")
        self.sende(clips=[{**self.clip, "dauer": 3.0}])
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.assertEqual(self.schnitt()["ende"], 3)
        self.assertFalse(self.frei("Rückgängig"))

    def test_rueckgaengig_nimmt_alles_zurueck(self) -> None:
        self.sende(clips=[{**self.clip, "einzeln": True}])
        self.verlasse_und_oeffne()
        anfang = self.schnitt()
        self.assertFalse(self.frei("Rückgängig"))
        self.klick("Original")  # ohne Wirkung: kein Schritt
        self.klick("MP4")
        self.assertFalse(self.frei("Rückgängig"))
        computer, mikrofon = ".lautschild.einzeln input", ".lautschild.einzeln + .einzeln input"
        schritte = [lambda: self.js("regler(0, 1)"), lambda: self.js("regler(1, 5)"), lambda: self.klick("Quadrat"),
                    lambda: self.stelle_regler(".lage input", 20), lambda: self.klick("2×"), lambda: self.js("$('.schalter').click()"),
                    lambda: self.stelle_regler(computer, 50), lambda: self.stelle_regler(mikrofon, 30), lambda: self.klick("10 MB"),
                    lambda: self.klick("GIF")]
        staende = [anfang]
        for schritt in schritte:
            schritt()
            staende.append(self.schnitt())
            self.assertNotEqual(staende[-1], staende[-2])
        for erwartet in reversed(staende[:-1]):
            self.klick("Rückgängig")
            self.assertEqual(self.schnitt(), erwartet)
        self.assertFalse(self.frei("Rückgängig"))

    def test_reglerzug_ist_ein_schritt(self) -> None:
        for wert in (0.5, 1, 1.5):  # schnell hintereinander, wie gehaltene Pfeiltasten
            self.js(f"regler(0, {wert})")
        time.sleep(1.2)
        self.js("regler(0, 2)")
        self.klick("Rückgängig")
        self.assertEqual(self.schnitt()["anfang"], 1.5)
        self.klick("Rückgängig")
        self.assertEqual(self.schnitt()["anfang"], 0)
        self.assertFalse(self.frei("Rückgängig"))
        self.js("regler(0, 1); regler(0, 0)")  # hin und zurück: nichts geschehen
        self.assertFalse(self.frei("Rückgängig"))
        x, y, breite = self.kante(0)
        self.zug("mousePressed", x, y)
        self.zug("mouseMoved", x + breite * 0.3, y)
        time.sleep(1.2)  # wer beim Ziehen innehält, macht trotzdem nur einen Schritt
        self.zug("mouseMoved", x + breite * 0.6, y)
        self.zug("mouseReleased", x + breite * 0.6, y)
        self.assertGreater(self.schnitt()["anfang"], 3)
        self.klick("Rückgängig")
        self.assertEqual(self.schnitt()["anfang"], 0)
        self.assertFalse(self.frei("Rückgängig"))

    def zug(self, art: str, x: float, y: float) -> None:
        self.c.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", buttons=0 if art == "mouseReleased" else 1, clickCount=1)

    def kante(self, i: int) -> list[float]:
        """x der Grenze (0: Anfang, 1: Ende), Mitte der Leiste und ihre Breite."""
        return self.js(f"(() => {{ const r = $('.spur').getBoundingClientRect(); return [r.x + wert({i}) / 6 * r.width, r.y + r.height / 2, r.width]; }})()")

    def test_raender_ziehen(self) -> None:
        for i, daneben, ziel, bild in ((0, -9, 2, 2), (1, 9, 4, 3.95)):
            with self.subTest(griff=i):
                x, y, breite = self.kante(i)
                x += daneben  # neben die Grenze gefasst: Der Griff springt nicht dorthin
                self.assertEqual(self.js(f"getComputedStyle(document.elementFromPoint({x}, {y})).cursor"), "ew-resize")
                self.zug("mousePressed", x, y)
                self.zug("mouseMoved", x + 1, y)
                self.assertEqual(self.js(f"wert({i})"), [0, 6][i])
                weit = x + (ziel - [0, 6][i]) / 6 * breite
                self.zug("mouseMoved", weit, y - 300)  # die Maus hat die Leiste verlassen
                self.assertEqual(self.js(f"wert({i})"), ziel)
                self.warte(f"!$('video').seeking && Math.abs($('video').currentTime - {bild}) < 0.02")
                self.zug("mouseReleased", weit, y - 300)
                self.zug("mouseMoved", x, y)  # losgelassen ist losgelassen
                self.assertEqual(self.js(f"wert({i})"), ziel)
        n = self.schnitt()
        self.assertEqual((n["anfang"], n["ende"]), (2, 4))
        x, y, breite = self.kante(0)
        self.zug("mousePressed", x, y)
        self.zug("mouseMoved", x + breite / 6, y)
        self.zug("mouseMoved", x, y)
        self.zug("mouseReleased", x, y)
        for erwartet in ((2, 6), (0, 6)):  # der Zug zurück zum Ausgangspunkt war keiner
            self.klick("Rückgängig")
            n = self.schnitt()
            self.assertEqual((n["anfang"], n["ende"]), erwartet)
        self.assertFalse(self.frei("Rückgängig"))

    def test_griffe_bleiben_erreichbar(self) -> None:
        trifft = "(() => { const r = $('.spur').getBoundingClientRect(), y = r.y + r.height / 2;" \
                 " return [%s].map((x) => document.elementFromPoint(x, y).getAttribute('aria-label')); })()"
        # am Anschlag ragen sie über die Leiste hinaus und sind nicht halbiert
        self.assertEqual(self.js(trifft % "r.left - 10, r.left + 2, r.right - 2, r.right + 10"), ["Anfang", "Anfang", "Ende", "Ende"])
        self.assertGreaterEqual(self.js("Math.min(...[...document.querySelectorAll('#seite-bearbeiten .griff')].map((g) => g.offsetWidth))"), 16)
        self.sende(clips=[{**self.clip, "dauer": 9000.0}])  # die kürzeste Auswahl ist hier schmaler als ein Bildpunkt
        self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)});"
                " Editor.aendere(() => Object.assign(Editor.wahl(), { anfang: 44990, ende: 45010 })); regler(0, 4500); regler(1, 4500)")
        x = "r.left + wert(0) / 9000 * r.width"
        self.assertEqual(self.js(trifft % f"{x} - 8, {x} + 8"), ["Anfang", "Ende"])

    def test_griffe_mit_der_tastatur(self) -> None:
        name = "[document.activeElement.getAttribute('role'), document.activeElement.getAttribute('aria-label')]"
        self.js("$('.spur').focus()")
        self.c.rufe("Input.dispatchKeyEvent", type="keyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9, modifiers=8)
        self.c.rufe("Input.dispatchKeyEvent", type="keyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9, modifiers=8)
        self.assertTrue(self.js("$('.werkzeuge').contains(document.activeElement)"))  # erst die Werkzeuge, dann die Zeitleiste
        folge = []
        for _ in range(3):
            self.taste("Tab", 9)
            folge.append(self.js(name))
        self.assertEqual(folge, [["slider", "Anfang"], ["slider", "Abspielposition"], ["slider", "Ende"]])
        self.assertNotEqual(self.js("getComputedStyle(document.activeElement).outlineStyle"), "none")
        werte = "['valuemin', 'valuenow', 'valuemax', 'valuetext'].map((n) => document.activeElement.getAttribute('aria-' + n))"
        for name_, code, mehr, erwartet in (("ArrowLeft", 37, {}, 5.9), ("ArrowDown", 40, {}, 5.8), ("ArrowRight", 39, {}, 5.9),
                                            ("ArrowUp", 38, {}, 6), ("ArrowLeft", 37, {"modifiers": 8}, 5), ("PageDown", 34, {}, 4),
                                            ("PageUp", 33, {}, 5), ("Home", 36, {}, 0.5), ("End", 35, {}, 6)):
            self.druecke(name_, code, code=name_, **mehr)
            self.assertEqual(self.js("wert(1)"), erwartet, name_)
        self.assertEqual(self.js(werte), ["0", "6", "6", "6,0 s"])
        self.klick("Rückgängig") if self.frei("Rückgängig") else None
        self.assertEqual(self.schnitt()["ende"], 6)
        self.js("document.querySelectorAll('#seite-bearbeiten .griff')[0].focus()")
        self.druecke("ArrowRight", 39, code="ArrowRight", modifiers=8)
        self.warte("!$('video').seeking && Math.abs($('video').currentTime - 1) < 0.02")
        self.druecke("End", 35, code="End")
        self.assertEqual(self.js("wert(0)"), 5.5)
        self.druecke("Home", 36, code="Home")
        self.assertEqual(self.js("wert(0)"), 0)
        self.assertFalse(self.frei("Rückgängig"))  # schnell hintereinander und wieder am Anfang: nichts geschehen

    def test_werkzeugzeile(self) -> None:
        """Alles in einer Zeile, nichts abgeschnitten, und wo der Text fehlt, sagen `title` und `aria-label`, was der Knopf tut."""
        self.assertEqual(self.js("document.querySelectorAll('#seite-bearbeiten .schnitt input[type=range]').length"), 0)
        for sprache in ("de", "en"):
            if sprache == "en":
                self.c.rufe("Page.navigate", url=(UI / "index.html").as_uri() + "#en")
                self.warte("document.readyState === 'complete' && window.__gesendet.length > 0 && SPRACHE === 'en'")
                self.sende(clips=[{**self.clip, "dauer": 9000.0}])
                self.js(f"App.bearbeite({json.dumps(self.pfad)})")
            for breite, mit_text in ((1360, True), (1340, True), (1100, False), (900, False)):
                with self.subTest(sprache=sprache, breite=breite):
                    self.breite(breite)
                    knoepfe = self.js("[...document.querySelectorAll('#seite-bearbeiten .werkzeuge button')].map((k) => { const r = k.getBoundingClientRect();"
                                      " return [r.top, r.height, k.scrollWidth - k.clientWidth, !!k.title, k.getAttribute('aria-label') === k.textContent, k.lastChild.offsetParent !== null]; })")
                    self.assertEqual(len(knoepfe), 13)
                    self.assertEqual({tuple(k[:2]) for k in knoepfe}, {(knoepfe[0][0], 44)})
                    self.assertEqual({tuple(k[2:5]) for k in knoepfe}, {(0, True, True)})
                    self.assertEqual(sum(k[5] for k in knoepfe), 5 if mit_text else 0)

    def test_speichern_bleibt_erreichbar(self) -> None:
        frei = "(() => { const k = %s, r = k.getBoundingClientRect(); return r.bottom <= innerHeight &&" \
               " k.contains(document.elementFromPoint(r.x + r.width / 2, r.y + 3)) && k.contains(document.elementFromPoint(r.x + r.width / 2, r.bottom - 3)); })()"
        klein = {"name": "a", "zustand": "fertig", "text": "Kopiert.", "anteil": 1, "kopiert": True}
        for breite in (800, 1100):
            self.breite(breite)
            self.js("scrollTo(0, 0)")
            for text in ("Neuen Clip speichern", "Speichern und kopieren"):
                self.assertTrue(self.js(frei % f"knopf('{text}')"), (breite, text))
            # auch über dem Hinweis „Klein kopieren“
            self.js("{ const k = document.getElementById('klein'); k.hidden = false; k.textContent = 'Klein kopieren'; k.style.height = '70px';"
                    " document.documentElement.style.setProperty('--klein', '70px'); }")
            self.assertTrue(self.js(frei % "knopf('Neuen Clip speichern')"), breite)
            self.assertTrue(self.js("$('.speichern').getBoundingClientRect().bottom <= document.getElementById('klein').getBoundingClientRect().top"), breite)
            # beim Tabben verschwindet nichts unter den Knöpfen
            self.js("scrollTo(0, 0); $('.schnitt').focus()")
            for _ in range(40):
                self.taste("Tab", 9)
                if self.js("$('.speichern').contains(document.activeElement)"):
                    break
                self.assertTrue(self.js(frei % "document.activeElement"), (breite, self.js("document.activeElement.outerHTML")))
            stand = self.js("scrollY")
            self.taste("Tab", 9)  # die klebenden Knöpfe sind schon zu sehen: Die Seite rollt nicht weg
            self.assertEqual(self.js("scrollY"), stand, breite)
            self.js("document.getElementById('klein').hidden = true")

    def test_alles_zuruecksetzen(self) -> None:
        self.assertFalse(self.frei("Alles zurücksetzen"))
        self.js("regler(0, 1)")
        self.klick("2×")
        geschnitten = self.schnitt()
        self.js("knopf('Alles zurücksetzen').focus()")
        self.klick("Alles zurücksetzen")
        self.assertEqual((self.schnitt()["anfang"], "tempo" in self.schnitt()), (0, False))
        self.assertFalse(self.frei("Alles zurücksetzen"))
        self.assertEqual(self.js("document.activeElement.textContent"), "Rückgängig")
        self.verlasse_und_oeffne()
        self.klick("Rückgängig")
        self.assertEqual(self.schnitt(), geschnitten)

    def druecke(self, name: str, nummer: int, **mehr: Any) -> None:
        for art in ("keyDown", "keyUp"):
            if art == "keyUp":
                mehr.pop("text", None)  # sonst käme das Zeichen zweimal
            self.c.rufe("Input.dispatchKeyEvent", type=art, key=name, windowsVirtualKeyCode=nummer, **mehr)

    def test_leertaste(self) -> None:
        # die Aufrufe zählen, die Ereignisse „play“ kommen verspätet an
        self.js("window.plays = 0; const v = $('video'), spiele = v.play.bind(v); v.play = () => { plays++; return spiele(); }")
        for ziel in ("$('.schnitt')", "document.body", "$('.griff')"):
            self.js(f"document.activeElement.blur(); {ziel}.focus()")
            for laeuft in (True, False):
                self.druecke(" ", 32, code="Space", text=" ")
                self.warte(f"$('video').paused === {json.dumps(not laeuft)}")
        for ziel in ("$('.spielen')", "$('.spur')"):
            with self.subTest(ziel=ziel):
                self.js(f"plays = 0; {ziel}.focus()")
                self.druecke(" ", 32, code="Space", text=" ")
                self.warte("!$('video').paused")
                time.sleep(0.2)
                self.assertEqual(self.js("[plays, $('video').paused]"), [1, False])
                self.js("$('video').pause()")
        self.reiter("stueck")
        self.js("knopf('2×').focus()")
        self.druecke(" ", 32, code="Space", text=" ")
        self.assertEqual(self.js("[$('video').playbackRate, $('video').paused]"), [2, True])

    def test_strg_z_und_esc(self) -> None:
        self.klick("2×")
        self.reiter("stueck")
        self.js("knopf('2×').focus()")  # auch von den Wahlen rechts aus
        self.druecke("z", 90, code="KeyZ", modifiers=2)
        self.assertNotIn("tempo", self.schnitt())
        offen = "!document.getElementById('seite-bearbeiten').hidden"
        self.js("window.d = document.body.appendChild(document.createElement('dialog')); d.showModal()")
        self.druecke("Escape", 27, code="Escape")
        self.assertTrue(self.js(offen))
        self.js("d.close(); d.remove()")
        self.js("regler(0, 1); $('.schnitt').focus()")
        self.druecke("Escape", 27, code="Escape")
        self.assertFalse(self.js(offen))
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.assertEqual(self.schnitt()["anfang"], 1)

    def test_wasserzeichen_in_der_vorschau(self) -> None:
        """An derselben Stelle und gleich groß wie im fertigen Clip, gemessen in Bildpunkten des neuen Bildes."""
        self.assertFalse(self.js("$('.zeichenrahmen').checkVisibility()"))
        self.sende(einstellungen={"laenge": 30, "wasserzeichen": True})
        self.warte("$('.zeichenrahmen img').complete && $('.zeichenrahmen img').naturalWidth > 0")
        self.klick("Weitere Formate")
        for ausschnitt, format, mass in (("Original", "MP4", (640, 360)), ("Quadrat", "MP4", (360, 360)), ("Hochkant 9:16", "WebM", None), ("Klassisch 4:3", "GIF", (480, 360))):
            for breite in (1360, 700):
                with self.subTest(ausschnitt, breite=breite):
                    self.breite(breite)
                    self.klick(ausschnitt)
                    self.klick(format)
                    if mass is None:  # 202 Bildpunkte breit: Das Zeichen passt nicht
                        self.assertFalse(self.js("$('.zeichenrahmen').checkVisibility()"))
                        continue
                    ist = self.js("(() => { const v = $('video').getBoundingClientRect(), z = $('.zeichenrahmen img').getBoundingClientRect();"
                                  f" return [z.width, z.height, z.x - v.x, z.y - v.y].map((x) => x / v.width * {mass[0]}); }})()")
                    for soll, wert in zip(wasserzeichen.lage(*mass), ist):
                        self.assertAlmostEqual(wert, soll, delta=1.6)
        self.breite(1360)
        self.klick("Original")
        self.klick("MP3")
        self.assertFalse(self.js("$('.zeichenrahmen').checkVisibility()"))
        self.klick("MP4")
        self.assertTrue(self.js("$('.zeichenrahmen').checkVisibility()"))
        v = self.js("(() => { const r = $('.zeichenrahmen img').getBoundingClientRect(); return document.elementFromPoint(r.x + 5, r.y + 5).tagName; })()")
        self.assertEqual(v, "VIDEO")  # ein Klick darauf spielt ab
        self.sende(einstellungen={"laenge": 30, "wasserzeichen": False})
        self.assertFalse(self.js("$('.zeichenrahmen').checkVisibility()"))

    def test_bis_zum_wahren_ende(self) -> None:
        """Der Regler rundet auf Zehntel; wer ihn nicht anfasst, will trotzdem den ganzen Clip."""
        for dauer, ende in ((6.04, 6.04), (5.96, 6), (0.04, 0.1)):
            self.sende(clips=[{**self.clip, "dauer": dauer}])
            self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)})")
            self.assertEqual(self.schnitt()["ende"], ende)
        self.sende(clips=[{**self.clip, "dauer": 6.04}])
        self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)}); regler(1, 5.9)")
        self.assertEqual(self.schnitt()["ende"], 5.9)

    def test_stueck_aus_der_mitte_entfernen(self) -> None:
        benutzbar = "[...document.querySelectorAll('#seite-bearbeiten .werkzeuge button')].filter((k) => !k.disabled && !window.Editor.orte.zoom.contains(k)).map((k) => k.textContent)"
        einfach = ["Teilen", "Anfang hier", "Ende hier", "Zum Anfang", "Ein Bild zurück", "Abspielen", "Ein Bild vor"]
        dauer = "$('.auswahldauer').textContent"
        self.assertEqual(self.js(benutzbar), einfach)
        self.assertEqual([self.stuecke(), self.js("$('.hilfe').hidden")], [[], True])
        self.assertNotIn("stuecke", self.schnitt())
        self.bei(2)
        self.klick("Teilen")
        self.bei(3.504)
        self.klick("Teilen")
        self.assertEqual(self.stuecke(), ["stueck", "stueck", "stueck hier"])
        self.assertIn("Klicke in der Zeitleiste auf das Stück", self.js("$('.hilfe').innerText"))
        self.assertNotIn("stuecke", self.schnitt())  # geteilt, aber nichts entfernt
        r = self.js("(() => { const r = $('.spur').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")
        for art in ("mousePressed", "mouseReleased"):  # mit der Maus auf das mittlere Stück
            self.c.rufe("Input.dispatchMouseEvent", type=art, x=r[0] + r[2] * 0.45, y=r[1] + r[3] / 2, button="left", clickCount=1)
        self.warte("document.querySelectorAll('#seite-bearbeiten .stueck')[1].classList.contains('hier')")
        # Träfe der Klick das Stück selbst, ginge in WebKitGTK der Fokus verloren und Entf ins Leere: Es wird dabei neu gezeichnet
        self.assertFalse(self.js(f"document.elementFromPoint({r[0] + r[2] * 0.4}, {r[1] + r[3] / 2}).classList.contains('stueck')"))
        self.taste("Delete", 46)
        self.assertEqual(self.stuecke(), ["stueck", "stueck weg hier", "stueck"])
        self.assertEqual(self.js(dauer), "4,5 s")
        self.assertIn("1 Stück ist entfernt.", self.js("$('.hilfe').innerText"))
        self.assertIn("Stück 2 von 3, entfernt", self.js("$('.spur').getAttribute('aria-valuetext')"))
        n = self.schnitt()
        self.assertEqual([n["anfang"], n["ende"], n["stuecke"], "tempo" in n], [0, 6, [[0, 2], [3.504, 6]], False])
        self.js("regler(0, 1); regler(1, 5)")
        self.assertEqual(self.schnitt()["stuecke"], [[1, 2], [3.504, 5]])
        self.js("regler(0, 3)")  # der Anfang liegt im entfernten Stück: übrig ist nur noch eins
        n = self.schnitt()
        self.assertEqual([n["anfang"], n["ende"], "stuecke" in n], [3.504, 5, False])
        self.js("regler(1, 3.6)")
        self.assertEqual(self.js("wert(1)"), 4.1)  # 0,5 s bleiben übrig
        self.js("regler(1, 6); regler(0, 0)")
        self.bei(2.5)
        self.klick("Zurückholen")
        self.assertEqual(self.js(dauer), "6,0 s")
        self.klick("Rückgängig")
        self.assertEqual(self.js(dauer), "4,5 s")
        while self.frei("Rückgängig"):
            self.klick("Rückgängig")
        self.assertEqual(self.js(benutzbar), [*einfach, "Wiederholen"])
        self.assertEqual(self.stuecke(), [])

    def test_stuecke_mit_der_tastatur(self) -> None:
        self.js("$('.spur').focus()")
        for sekunden in (1, 2, 4):
            self.bei(sekunden)
            self.taste("t", 84)
        self.bei(1.5)
        self.taste("Delete", 46)
        self.bei(3)
        self.taste("Delete", 46)
        self.assertEqual(self.stuecke(), ["stueck", "stueck weg", "stueck weg hier", "stueck"])
        self.assertIn("2 Stücke sind entfernt.", self.js("$('.hilfe').innerText"))
        self.assertEqual(self.schnitt()["stuecke"], [[0, 1], [4, 6]])
        self.taste("Delete", 46)  # auf einem entfernten: wieder da
        self.assertEqual(self.schnitt()["stuecke"], [[0, 1], [2, 6]])
        self.c.rufe("Input.dispatchKeyEvent", type="keyDown", key="z", code="KeyZ", windowsVirtualKeyCode=90, modifiers=2)
        self.assertEqual(self.schnitt()["stuecke"], [[0, 1], [4, 6]])
        self.js("App.bearbeite('/gibt/es/nicht')")
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.assertEqual(self.schnitt()["stuecke"], [[0, 1], [4, 6]])  # der Schnitt ist noch da

    def test_tasten_nach_einem_klick_ins_bild(self) -> None:
        self.js("$('video').currentTime = 2.5")
        self.warte("!$('video').seeking")
        x, y = self.js("(() => { const r = $('video').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        for _ in range(2):  # abspielen und wieder anhalten
            for art in ("mousePressed", "mouseReleased"):
                self.c.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", clickCount=1)
        self.taste("t", 84)
        self.assertEqual(self.js("document.querySelectorAll('#seite-bearbeiten .stueck').length"), 2)

    def test_grenzen_beim_teilen(self) -> None:
        toast = "document.getElementById('toast').textContent"
        self.bei(0.1)
        self.klick("Teilen")
        self.assertIn("zu nah an einem Rand", self.js(toast))
        self.js("regler(0, 2)")
        self.bei(1)
        self.klick("Teilen")
        self.assertIn("außerhalb von Anfang und Ende", self.js(toast))
        self.js("regler(0, 0)")
        self.bei(0.4)
        self.klick("Teilen")
        self.bei(3)
        self.klick("Entfernen")  # übrig wären 0,4 s
        self.assertTrue(self.js("knopf('Entfernen').disabled"))
        self.assertEqual(self.stuecke(), ["stueck", "stueck hier"])
        self.js("$('.spur').focus()")
        self.taste("Delete", 46)
        self.assertEqual(self.stuecke(), ["stueck", "stueck hier"])
        for i in range(2, umwandler.MEISTE_STUECKE):
            self.bei(0.4 + (i - 1) * 0.25)
            self.klick("Teilen")
        self.assertEqual(len(self.stuecke()), umwandler.MEISTE_STUECKE)
        self.bei(5.7)
        self.klick("Teilen")
        self.assertIn(f"Mehr als {umwandler.MEISTE_STUECKE} Stücke", self.js(toast))
        self.assertEqual(len(self.stuecke()), umwandler.MEISTE_STUECKE)

    def test_vorschau_ueberspringt_entferntes(self) -> None:
        for sekunden in (1, 4):
            self.bei(sekunden)
            self.klick("Teilen")
        self.bei(2)
        self.klick("Entfernen")
        self.js("regler(1, 4.6); window.zeiten = []; const v = $('video'); v.currentTime = 0.5;"
                "const merke = () => { if (!v.paused && !v.seeking) zeiten.push(v.currentTime); requestAnimationFrame(merke); }; merke()")
        self.klick("Abspielen")
        self.warte("!$('video').paused")
        self.warte("$('video').paused && !$('video').seeking")
        zeiten = self.js("zeiten")
        self.assertTrue([z for z in zeiten if z < 1] and [z for z in zeiten if z >= 4])
        self.assertLessEqual(len([z for z in zeiten if 1.05 < z < 3.95]), 1)  # höchstens der Augenblick vor dem Sprung
        self.assertLessEqual(max(zeiten), 4.7)
        self.assertAlmostEqual(self.js("$('video').currentTime"), 0, delta=0.05)
        self.bei(2)
        self.klick("Abspielen")  # aus dem entfernten Stück heraus geht es beim nächsten weiter
        self.warte("!$('video').paused && $('video').currentTime >= 4")

    def test_tempo(self) -> None:
        grund = "[...$('.wahlen').querySelectorAll('.grund')].map((g) => g.innerText).join(' ')"
        self.assertEqual(self.js("[...knopf('1×').parentNode.children].map((k) => [k.textContent, k.getAttribute('aria-pressed')])"),
                         [["0,5×", "false"], ["1×", "true"], ["1,5×", "false"], ["2×", "false"]])
        self.assertEqual(self.js("[...knopf('1×').parentNode.children].map((k) => Number(k.dataset.wert))"), list(umwandler.TEMPO))
        self.assertNotIn("tempo", self.schnitt())
        self.klick("0,5×")
        self.assertEqual(self.js("[$('.auswahldauer').textContent, $('video').playbackRate, $('video').preservesPitch]"), ["12,0 s", 0.5, True])
        self.assertEqual(self.schnitt()["tempo"], 0.5)
        self.js("App.stand.clips[0].bytes = 9e7")
        self.klick("10 MB")
        self.assertIn("etwas kleiner", self.js(grund))  # 10 MB auf 12 s
        self.klick("2×")
        self.assertIn("bleibt unter 10 MB", self.js(grund))  # 10 MB auf 3 s
        self.js("App.empfange({ typ: 'umbenannt', pfad: App.stand.clips[0].pfad, clip: { ...App.stand.clips[0], pfad: '/neu.mp4' } })")
        self.warte("$('video').readyState >= 2")
        self.assertEqual(self.js("[$('.auswahldauer').textContent, $('video').playbackRate]"), ["3,0 s", 2])  # auch nach dem Neuladen

    def test_umbenannt_behaelt_stuecke_und_tempo(self) -> None:
        neu = Path(self.pfad).with_name("Neuer Name.mp4")
        shutil.copyfile(self.pfad, neu)
        self.addCleanup(neu.unlink)
        self.js("$('video').currentTime = 2.5")
        self.klick("Teilen")
        self.klick("Entfernen")
        self.bei(1)
        self.klick("2×")
        self.klick("Quadrat")
        self.js("{ const l = $('.lage input'); l.value = 20; l.dispatchEvent(new Event('input')); } $('.schalter').click()")
        clip = {**self.clip, "pfad": str(neu), "name": neu.stem, "adresse": neu.as_uri()}
        self.js(f"App.empfange({json.dumps({'typ': 'umbenannt', 'pfad': self.pfad, 'clip': clip})})")
        self.sende(clips=[clip])
        self.warte("$('video').readyState >= 2 && $('video').playbackRate === 2")
        self.js("__gesendet = []")
        self.klick("Neuen Clip speichern")
        gesendet = self.js("__gesendet")[0]
        self.assertEqual((gesendet["pfad"], gesendet["anfang"], gesendet["ende"], gesendet["tempo"]), (str(neu), 0, 2.5, 2))
        self.assertEqual((gesendet["ausschnitt"], gesendet["lage"], gesendet["blende"]), ("quadrat", 0.2, True))

    def test_standbild(self) -> None:
        self.klick("Hochkant 9:16")
        self.bei(2.5)
        self.klick("Bild speichern")
        self.klick("MP3")
        self.klick("Bild speichern")
        self.assertEqual(self.js("__gesendet"), [{"typ": "standbild", "pfad": self.pfad, "zeit": 2.5, "ausschnitt": a} for a in ("hochkant", "original")])

    def maus(self, *orte: tuple[float, float]) -> None:
        """Drückt am ersten Ort, zieht über die anderen und lässt am letzten los."""
        self.c.rufe("Input.dispatchMouseEvent", type="mousePressed", x=orte[0][0], y=orte[0][1], button="left", clickCount=1)
        for x, y in orte[1:]:
            self.c.rufe("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y, button="left", buttons=1)
        self.c.rufe("Input.dispatchMouseEvent", type="mouseReleased", x=orte[-1][0], y=orte[-1][1], button="left", clickCount=1)

    def rahmen(self) -> list[float]:
        return self.js("(() => { const r = $('video').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")

    LAGE = "$('.lage input').getAttribute('aria-valuetext')"

    def test_ausschnitt_ziehen(self) -> None:
        self.assertTrue(self.js("$('.lage').hidden"))
        self.klick("Quadrat")
        self.assertEqual(self.js(f"[$('.lage').hidden, {self.LAGE}, getComputedStyle($('.lage button')).visibility]"), [False, "Mitte", "hidden"])
        self.assertNotIn("lage", self.schnitt())
        x, y, b, h = self.rahmen()
        self.js("window.gespielt = 0; $('video').addEventListener('play', () => { gespielt += 1; })")
        # Neben dem Quadrat bleiben 280 von 640 Bildpunkten. Das Bild folgt der Maus: nach rechts gezogen kommt links mehr zum Vorschein
        weg = 280 * h / 360
        mitte = (x + b / 2, y + h / 2)
        self.maus(mitte, (mitte[0] + 10, mitte[1]), (mitte[0] + weg / 4, mitte[1] + 30))
        self.assertAlmostEqual(self.schnitt()["lage"], 0.25, delta=0.005)
        self.assertEqual(self.js(self.LAGE), "50 % nach links")
        self.maus(mitte, (mitte[0] - weg * 3, mitte[1]))  # weit über den Rand des Videos hinaus
        self.assertEqual(self.schnitt()["lage"], 1)
        self.assertEqual(self.js("[gespielt, $('video').paused, $('.schnitt').classList.contains('zieht')]"), [0, True, False])
        self.c.rufe("Input.dispatchMouseEvent", type="mouseMoved", x=mitte[0], y=mitte[1])
        self.assertEqual(self.schnitt()["lage"], 1)  # losgelassen ist losgelassen
        self.klick("Bild speichern")
        self.assertEqual(self.js("[__gesendet.at(-1).ausschnitt, __gesendet.at(-1).lage]"), ["quadrat", 1])
        # Ein Klick mit etwas Zittern spielt weiter ab und verschiebt nichts
        self.maus(mitte, (mitte[0] + 2, mitte[1] + 1))
        self.warte("gespielt === 1 && !$('video').paused")
        self.maus(mitte, (mitte[0] + 40, mitte[1]))
        self.assertFalse(self.js("$('video').paused"))  # Ziehen hält nicht an
        self.maus(mitte)
        self.warte("$('video').paused")
        self.klick("Zur Mitte")
        self.assertEqual(self.js(f"[{self.LAGE}, document.activeElement === $('.lage input')]"), ["Mitte", True])
        self.assertNotIn("lage", self.schnitt())

    def test_ausschnitt_mit_der_tastatur(self) -> None:
        self.klick("Hochkant 9:16")
        self.js("$('.lage input').focus()")
        for taste, code, lage, satz in (("ArrowRight", 39, 0.51, "2 % nach rechts"), ("Home", 36, 0, "100 % nach links"), ("End", 35, 1, "100 % nach rechts")):
            self.taste(taste, code)
            self.assertEqual([self.schnitt()["lage"], self.js(self.LAGE)], [lage, satz])
        self.klick("MP3")
        self.assertTrue(self.js("$('.lage').hidden"))
        self.assertNotIn("lage", self.schnitt())
        self.klick("GIF")
        self.assertEqual(self.schnitt()["lage"], 1)
        self.klick("Original")
        self.assertTrue(self.js("$('.lage').hidden"))
        self.assertNotIn("lage", self.schnitt())
        x, y, b, h = self.rahmen()
        self.maus((x + 50, y + 50), (x + 150, y + 50))  # hier gibt es nichts zu ziehen, es bleibt ein Klick
        self.warte("!$('video').paused")
        self.js("App.bearbeite('/gibt/es/nicht')")
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.klick("Hochkant 9:16")
        self.assertEqual(self.schnitt()["lage"], 1)  # die Lage ist noch da

    def test_vorschau_zeigt_das_ergebnis(self) -> None:
        """Das Bild in der Vorschau gegen das, was der Umwandler aus derselben Nachricht macht: quer, schmale Bildpunkte, gedreht."""
        ordner = Path(self.t.name)
        kodiert = ["-c:v", "libx264", "-preset", "ultrafast", "-qp", "10", "-pix_fmt", "yuv420p"]
        bild = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=1,trim=end_frame=1,loop=29:1,setpts=N/30/TB"]
        subprocess.run([*bild, *kodiert, str(ordner / "quer.mp4")], check=True)
        subprocess.run([*bild, "-vf", "scale=320:360,setsar=2", *kodiert, str(ordner / "sar.mp4")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(ordner / "quer.mp4"), "-c", "copy", str(ordner / "hoch.mp4")], check=True)
        clips = [{**self.clip, "pfad": str(p), "adresse": p.as_uri(), "dauer": 1.0} for p in (ordner / f"{n}.mp4" for n in ("quer", "sar", "hoch"))]
        self.sende(clips=clips)
        meldungen: list = []
        arbeiter = umwandler.Umwandler(lambda *m: meldungen.append(m))
        self.addCleanup(arbeiter.beende)

        def grau(quelle: Any, filter_: str, daten: bytes = None) -> bytes:
            return subprocess.run(["ffmpeg", "-v", "error", "-i", str(quelle), "-vf", filter_, "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                  input=daten, capture_output=True, check=True).stdout
        for clip in clips:
            for wahl, zug in (("Quadrat", 0.7), ("Klassisch 4:3", -0.4)):
                with self.subTest(Path(clip["pfad"]).name, wahl=wahl):
                    self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(clip['pfad'])}); $('video').pause()")
                    self.warte("$('video').readyState >= 2")
                    self.klick(wahl)
                    self.klick("Zur Mitte")  # der Schnitt vom vorigen Durchgang ist noch da
                    x, y, b, h = self.rahmen()
                    strecke = min(b, h) * zug / 3
                    self.maus((x + b / 2, y + h / 2), (x + b / 2 + strecke, y + h / 2 + strecke))
                    self.js("__gesendet = []")
                    self.klick("Bild speichern")
                    n = self.js("__gesendet[0]")
                    self.assertNotIn(n["lage"], (0, 0.5, 1))
                    meldungen.clear()
                    arbeiter.halte_fest(umwandler.Auftrag("1", Path(n["pfad"]), ordner / "bilder", "b", "png", anfang=n["zeit"],
                                                          ausschnitt=n["ausschnitt"], lage=n["lage"]))
                    ende = time.monotonic() + 20
                    while not meldungen and time.monotonic() < ende:
                        time.sleep(0.02)
                    self.assertEqual(meldungen[0][0], "fertig")
                    time.sleep(0.2)
                    foto = base64.b64decode(self.c.rufe("Page.captureScreenshot", clip={"x": x, "y": y, "width": b, "height": h, "scale": 1})["data"])
                    # auf 90 Bildpunkte verkleinert, der Rand mit den runden Ecken und halben Bildpunkten zählt nicht
                    ist, soll = (grau(q, "scale=90:90:flags=area,crop=80:80", d) for q, d in (("-", foto), (meldungen[0][1]["pfad"], None)))
                    hier = sum(abs(p - q) for p, q in zip(ist, soll)) / len(soll)
                    self.assertLess(hier, 6)
                    quer = Path(clip["pfad"]).name != "hoch.mp4"
                    for d in (-2, 2):  # um gut zwei Hundertstel verschoben passt es deutlich schlechter
                        schub = [abs(ist[r * 80 + s] - soll[(r + (0 if quer else d)) * 80 + s + (d if quer else 0)]) for r in range(2, 78) for s in range(2, 78)]
                        self.assertGreater(sum(schub) / len(schub), hier * 1.5)

    def test_blende(self) -> None:
        self.assertEqual(self.js("[$('.schalter').getAttribute('role'), $('.schalter').getAttribute('aria-checked'), $('#blend-satz').hidden]"), ["switch", "false", True])
        self.assertNotIn("blende", self.schnitt())
        self.js("$('.schalter').focus()")
        self.c.rufe("Input.dispatchKeyEvent", type="keyDown", key=" ", code="Space", windowsVirtualKeyCode=32, text=" ")
        self.c.rufe("Input.dispatchKeyEvent", type="keyUp", key=" ", code="Space", windowsVirtualKeyCode=32)
        self.assertEqual(self.js("[$('.schalter').getAttribute('aria-checked'), $('#blend-satz').hidden, $('video').paused]"), ["true", False, True])
        self.assertIs(self.schnitt()["blende"], True)
        self.js("$('.schalter').click()")
        self.assertNotIn("blende", self.schnitt())

    def test_wahlen_und_nachricht(self) -> None:
        self.js("regler(0, 1.3); regler(1, 4.7)")
        self.klick("Hochkant 9:16")
        masse = self.js("[$('video').clientWidth / $('video').clientHeight, getComputedStyle($('video')).objectFit]")
        self.assertAlmostEqual(masse[0], 9 / 16, delta=0.01)
        self.assertEqual(masse[1], "cover")
        laut = "{ const l = $('.lautschild input'); l.value = %d; l.dispatchEvent(new Event('input')); }"
        self.js(laut % 60)
        self.assertAlmostEqual(self.js("$('video').volume"), 0.6)
        self.js(laut % 0)
        self.assertIn("Lautstärke: stumm", self.js("$('.lautschild').textContent"))
        self.js(laut % 130)
        self.assertEqual(self.js("$('video').volume"), 1)
        self.reiter("ton")
        self.assertIn("Über 100 % hörst du erst im fertigen Clip.", self.js("$('.wahlen').innerText"))
        self.klick("Neuen Clip speichern")
        self.klick("Speichern und kopieren")  # gesperrt, solange Python nicht geantwortet hat
        nachricht = {"typ": "schneiden", "pfad": self.pfad, "anfang": 1.3, "ende": 4.7, "ausschnitt": "hochkant",
                     "lautstaerke": 130, "format": "mp4", "groesse": 0, "kopieren": False}
        self.assertEqual(self.js("__gesendet"), [nachricht])
        self.sende(schnitt={"pfad": self.pfad, "zustand": "fertig", "anteil": 1, "text": "Fertig: x.mp4", "ergebnis": "/x.mp4"})
        self.js("__gesendet = []")
        self.klick("Speichern und kopieren")
        self.assertEqual(self.js("__gesendet"), [{**nachricht, "kopieren": True}])

    def test_computerton_und_mikrofon(self) -> None:
        """Nur ein Clip mit einzelnen Tonspuren hat zwei Regler; die Vorschau verspricht nicht mehr, als zu hören ist."""
        self.reiter("ton")
        schilder = "[...document.querySelectorAll('.lautschild')].filter((s) => s.offsetParent).map((s) => s.textContent)"
        saetze = "[...document.querySelectorAll('.lautschild ~ .grund')].filter((s) => s.offsetParent).map((s) => s.textContent)"
        self.assertEqual(self.js(schilder), ["Lautstärke: 100 %"])
        self.sende(clips=[{**self.clip, "einzeln": True}])
        self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)})")
        self.assertEqual(self.js(schilder), ["Computerton: 100 %", "Mikrofon: 100 %"])
        self.assertEqual(self.js(saetze), [])
        self.assertLessEqual(self.js("scrollY + knopf('Speichern und kopieren').getBoundingClientRect().bottom"), 860)
        self.assertFalse({"computer", "mikrofon"} & self.schnitt().keys())

        def stelle(computer: int, mikrofon: int) -> tuple[dict, float, bool, list[str]]:
            self.js("{ const [, c, m] = document.querySelectorAll('.lautschild input');"
                    f"for (const [r, n] of [[c, {computer}], [m, {mikrofon}]]) {{ r.value = n; r.dispatchEvent(new Event('input')); }} }}")
            s = self.schnitt()
            self.assertEqual(s["lautstaerke"], 100)
            return ({n: s[n] for n in ("computer", "mikrofon") if n in s}, *self.js("[Math.round($('video').volume * 100), $('video').muted]"), self.js(saetze))
        noch = "In der Vorschau hörst du beides noch wie aufgenommen. Deine Änderung hörst du im fertigen Clip."
        self.assertEqual(stelle(100, 0), ({"computer": 100, "mikrofon": 0}, 100, False, [noch]))
        self.assertEqual(self.js(schilder), ["Computerton: 100 %", "Mikrofon: stumm"])
        self.assertEqual(stelle(50, 50), ({"computer": 50, "mikrofon": 50}, 50, False, []))
        self.assertEqual(stelle(0, 0), ({"computer": 0, "mikrofon": 0}, 0, True, []))
        self.assertEqual(stelle(120, 120)[1:], (100, False, ["Über 100 % hörst du erst im fertigen Clip."]))
        self.klick("GIF")
        self.assertEqual(self.js("[...document.querySelectorAll('.lautschild input')].map((r) => r.disabled)"), [True] * 3)
        self.assertEqual((self.js(saetze), "computer" in self.schnitt()), (["GIF hat keinen Ton."], False))

    def test_lautregler_nennen_ihren_hinweis(self) -> None:
        """Was die Vorschau nicht hören lässt, steht unter den Reglern; ein Screenreader liest es nur, wenn es mit ihnen verknüpft ist."""
        self.reiter("ton")
        self.sende(clips=[{**self.clip, "einzeln": True}])
        self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)})")
        for computer, mikrofon, anfang in ((100, 100, None), (100, 0, "In der Vorschau"), (120, 120, "Über 100 %"), (50, 50, None)):
            with self.subTest(computer=computer, mikrofon=mikrofon):
                gelesen = self.js("(() => { const [, c, m] = document.querySelectorAll('.lautschild input');"
                                  f"for (const [r, n] of [[c, {computer}], [m, {mikrofon}]]) {{ r.value = n; r.dispatchEvent(new Event('input')); }}"
                                  "return [c, m].map((r) => { const s = document.getElementById(r.getAttribute('aria-describedby')); return s && s.offsetParent ? s.textContent : null; }); })()")
                for satz in gelesen:
                    self.assertEqual(satz and satz.startswith(anfang or "?"), anfang and True)

    def test_rueckgaengig_und_umbenennen_bei_lautstaerken(self) -> None:
        clip = {**self.clip, "einzeln": True}
        self.sende(clips=[clip])
        self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)})")
        self.js("$('video').currentTime = 2")
        self.warte("!$('video').seeking && $('video').currentTime === 2")
        self.klick("Teilen")
        self.js("{ const m = document.querySelectorAll('.lautschild input')[2]; m.value = 30; m.dispatchEvent(new Event('input')); }")
        self.klick("Rückgängig")  # zuerst die Lautstärke, dann die Teilung
        self.assertEqual((self.schnitt().get("mikrofon"), len(self.stuecke())), (None, 2))
        self.klick("Rückgängig")
        self.assertEqual(self.stuecke(), [])
        self.js("{ const m = document.querySelectorAll('.lautschild input')[2]; m.value = 30; m.dispatchEvent(new Event('input')); }")
        self.js(f"App.empfange({json.dumps({'typ': 'umbenannt', 'pfad': self.pfad, 'clip': {**clip, 'name': 'Neu', 'pfad': '/neu.mp4'}})})")
        self.assertEqual({n: self.schnitt().get(n) for n in ("pfad", "mikrofon")}, {"pfad": "/neu.mp4", "mikrofon": 30})

    def test_gif_und_mp3_sperren(self) -> None:
        sichtbar = "$('.wahlen').innerText.includes(%s)"
        self.klick("Quadrat")
        self.klick("GIF")
        self.assertTrue(self.js("$('.lautschild input').disabled && $('video').muted"))
        self.reiter("ton")
        self.assertTrue(self.js(sichtbar % "'GIF hat keinen Ton.'"))
        self.reiter("bild")
        self.klick("MP3")
        self.assertTrue(self.js("knopf('Quadrat').disabled && !$('.lautschild input').disabled"))
        self.assertTrue(self.js(sichtbar % "'MP3 hat kein Bild.'"))
        self.klick("Neuen Clip speichern")
        self.assertEqual(self.js("[__gesendet[0].ausschnitt, __gesendet[0].format]"), ["original", "mp3"])

    def test_weitere_formate_behalten_den_schnitt(self) -> None:
        self.reiter("ausgabe")
        sichtbar = "[...$('#tafel-ausgabe').querySelectorAll('[data-wert]')].filter((k) => k.offsetParent).map((k) => k.textContent)"
        self.assertEqual(self.js(sichtbar)[:-4], ["MP4", "GIF", "MP3"])
        self.js("regler(0, 1.3); regler(1, 4.7)")
        self.klick("Quadrat")
        self.klick("Weitere Formate")
        self.assertEqual(self.js(sichtbar)[:-4], ["MP4", "GIF", "MP3", "MKV", "WebM", "MOV", "AVI", "M4A", "Opus", "OGG", "FLAC", "WAV"])
        self.klick("WebM")
        self.klick("Weniger Formate")
        self.assertEqual(self.js(sichtbar)[:-4], ["MP4", "GIF", "MP3", "WebM"])
        self.klick("Neuen Clip speichern")
        self.assertEqual(self.js("__gesendet"), [{"typ": "schneiden", "pfad": self.pfad, "anfang": 1.3, "ende": 4.7, "ausschnitt": "quadrat",
                                                  "lautstaerke": 100, "format": "webm", "groesse": 0, "kopieren": False}])
        self.klick("Weitere Formate")
        self.klick("FLAC")
        self.reiter("bild")
        self.assertTrue(self.js("knopf('Quadrat').disabled && $('.wahlen').innerText.includes('FLAC hat kein Bild.')"))

    def test_groesse(self) -> None:
        grund = "[...$('.wahlen').querySelectorAll('.grund')].map((g) => g.innerText).join(' ')"
        gedrueckt = "[...knopf('Egal').parentNode.querySelectorAll('[aria-pressed=true]')].map((k) => k.textContent)"
        self.assertEqual(self.js(gedrueckt), ["Egal"])
        self.klick("10 MB")
        self.assertEqual(self.js(gedrueckt), ["10 MB"])
        self.assertIn("Das Ergebnis bleibt unter 10 MB.", self.js(grund))
        self.klick("GIF")
        self.assertTrue(self.js("knopf('10 MB').disabled && knopf('Egal').disabled"))
        self.assertIn("nur für MP4, MKV, WebM und MOV", self.js(grund))
        self.klick("Neuen Clip speichern")
        self.klick("MP4")  # die Wahl kommt mit dem Format zurück
        self.sende(schnitt=None)
        self.klick("Neuen Clip speichern")
        self.assertEqual(self.js("__gesendet.map((n) => [n.format, n.groesse])"), [["gif", 0], ["mp4", 10]])
        for sekunden, mb, satz in ((60, 10, "sichtbar unschärfer"), (200, 10, "deutlich unscharf"), (30, 10, "etwas kleiner")):
            self.assertIn(satz, self.js(f"App.groessenSatz({mb}, {sekunden})"))
        self.assertIn("bleibt unter 10 MB", self.js("App.groessenSatz(10, 200, 9e6)"))  # schon klein genug
        for mb in umwandler.GROESSE[1:]:  # dieselbe Grenze und derselbe Satz wie in Python
            self.assertEqual(self.js(f"App.groessenSatz({mb}, {mb * 80 + 1})"), umwandler._zu_lang(mb))
            self.assertNotIn("zu lang", self.js(f"App.groessenSatz({mb}, {mb * 80 - 1})"))
        self.assertEqual(self.js("Object.keys(App.GROESSEN).map(Number)"), list(umwandler.GROESSE))
        self.assertEqual(self.js(f"{json.dumps(umwandler.VIDEO + umwandler.TON)}.filter(App.mitGroesse)"), list(umwandler.MIT_GROESSE))

    def farben(self) -> list[tuple[int, int, int]]:
        """Je Vorschaubild der Spur die Farbe in seiner Mitte, aus einem Bildschirmfoto: Zurücklesen darf die Seite nicht."""
        orte = self.js("[...document.querySelectorAll('.streifen canvas')].map((b) => { const r = b.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })")
        png = base64.b64decode(self.c.rufe("Page.captureScreenshot")["data"])
        roh = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], input=png, capture_output=True, check=True).stdout
        return [tuple(roh[(int(y) * 1360 + int(x)) * 3:][:3]) for x, y in orte]

    def test_bildstreifen(self) -> None:
        bunt = Path(self.t.name) / "bunt #1 ä.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=640x360:r=30:d=4", "-f", "lavfi", "-i", "color=blue:s=640x360:r=30:d=4",
                        "-filter_complex", "[0][1]concat", "-c:v", "libx264", "-g", "250", "-pix_fmt", "yuv420p", str(bunt)], check=True)
        self.js("window.videos = []; { const echt = document.createElement.bind(document);"
                " document.createElement = (t) => { const e = echt(t); if (t === 'video') videos.push(e); return e; }; }")
        self.sende(clips=[self.clip, {**self.clip, "pfad": str(bunt), "adresse": bunt.as_uri(), "dauer": 8.0}])
        self.js(f"App.bearbeite({json.dumps(str(bunt))})")
        self.warte("videos.length > 0 && $('.spur').classList.contains('mit-bildern') && videos.every((v) => !v.getAttribute('src'))")
        farben = self.farben()
        self.assertGreaterEqual(len(farben), 4)
        rot = [r > 200 and b < 60 for r, _, b in farben]
        blau = [b > 200 and r < 60 for r, _, b in farben]
        haelfte = len(farben) // 2
        self.assertTrue(all(rot[:haelfte]) and all(blau[-haelfte:]), farben)
        self.js("regler(1, 2)")  # außerhalb der Auswahl abgedunkelt, innen nicht
        farben = self.farben()
        self.assertGreater(farben[0][0], 200)
        self.assertLess(max(farben[-1]), 120)
        self.js("regler(1, 8)")
        # Wer mittendrin geht, lässt die Datei sofort los
        self.js(f"App.gehe('clips'); videos = []; App.bearbeite({json.dumps(self.pfad)})")
        self.warte("videos.length > 0")
        self.js("App.gehe('clips')")
        self.assertTrue(self.js("videos.every((v) => !v.getAttribute('src')) && !$('.streifen').children.length && !$('.spur').classList.contains('mit-bildern')"))

    def test_bildstreifen_wartet_beim_abspielen(self) -> None:
        self.js("App.gehe('clips'); window.gezeichnet = 0; { const p = CanvasRenderingContext2D.prototype, echt = p.drawImage;"
                " p.drawImage = function (...a) { if (!$('video').paused) gezeichnet += 1; return echt.apply(this, a); }; }")
        self.js(f"App.bearbeite({json.dumps(self.pfad)}); $('video').addEventListener('loadeddata', () => $('video').play(), {{ once: true }})")
        self.warte("!$('video').paused && $('video').currentTime > 0.7")
        self.assertLessEqual(self.js("gezeichnet"), 1)
        self.js("$('video').pause()")
        self.warte("$('.spur').classList.contains('mit-bildern')")

    def test_nur_ton_ist_eine_stoerung(self) -> None:
        """Fehlt der Decoder für das Bild, etwa für HEVC vom Handy, spielt der Browser nur den Ton und meldet keinen Fehler."""
        ton = Path(self.t.name) / "handy.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=2", "-c:a", "aac", str(ton)], check=True)
        self.assertTrue(self.js("$('.stoerung').hidden"))
        self.sende(clips=[self.clip, {**self.clip, "pfad": str(ton), "adresse": ton.as_uri(), "dauer": 2.0}])
        self.js(f"App.bearbeite({json.dumps(str(ton))})")
        self.warte("!$('.stoerung').hidden && !$('.streifen').children.length")
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.warte("$('video').videoWidth > 0 && $('.stoerung').hidden")
        self.js(f"App.empfange({{ typ: 'gehe', seite: 'clips' }}); App.empfange({{ typ: 'oeffne', pfad: {json.dumps(str(ton))} }});"
                " window.satz = [...document.querySelectorAll('#seite-clips p')].find((p) => p.textContent.startsWith('Dieser Clip lässt'))")
        self.warte("!satz.hidden")
        self.js(f"App.empfange({{ typ: 'oeffne', pfad: {json.dumps(self.pfad)} }})")
        self.warte("satz.hidden && document.querySelector('#seite-clips video').videoWidth > 0")

    def test_lange_clips_zeigen_stunden(self) -> None:
        """„5231,4 s“ ließe sich mit keiner anderen Zeitangabe vergleichen, die Übersicht und der Abspieler sagen 1:27:11."""
        self.sende(clips=[self.clip, {**self.clip, "pfad": self.pfad + "x", "dauer": 9000.04}])
        self.js(f"App.bearbeite({json.dumps(self.pfad + 'x')}); regler(0, 59.9)")
        texte = "[...document.querySelectorAll('#seite-bearbeiten .griff')].map((g) => g.title).concat($('.auswahldauer').textContent)"
        self.assertEqual(self.js(texte), ["Anfang: 59,9 s", "Ende: 2:30:00,0", "2:29:00,1"])
        self.js("regler(0, 5231.4)")
        self.assertEqual(self.js(texte)[0], "Anfang: 1:27:11,4")

    def test_ohne_bildstreifen_bleibt_die_spur(self) -> None:
        self.js("App.gehe('clips'); CanvasRenderingContext2D.prototype.drawImage = () => { throw new Error('nein'); };")
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.warte("$('video').readyState >= 2")
        time.sleep(1)
        self.assertEqual(self.js("[$('.streifen').children.length, $('.spur').classList.contains('mit-bildern'), $('.auswahldauer').textContent]"), [0, False, "6,0 s"])

    def test_fortschritt_abbrechen_fehler_fertig(self) -> None:
        schnitt = {"pfad": self.pfad, "zustand": "laeuft", "anteil": 0.42, "text": "", "ergebnis": None}
        text = "$('.lauf').innerText"
        self.sende(schnitt=schnitt)
        self.assertIn("Wird gespeichert … 42 %", self.js(text))
        ansage = "$('.speichern > [role=status]').textContent"
        self.assertEqual(self.js(ansage), "Wird gespeichert …")  # nicht jede Zahl vorlesen
        self.assertTrue(self.js("knopf('Neuen Clip speichern').disabled && knopf('Speichern und kopieren').disabled"))
        self.klick("Abbrechen")
        self.assertEqual(self.js("__gesendet"), [{"typ": "schnitt_abbrechen"}])
        self.sende(schnitt={**schnitt, "zustand": "fehler", "text": "Der Datenträger ist voll."})
        self.assertEqual(self.js(ansage), "Der Datenträger ist voll.")
        self.assertEqual(self.js(text).strip(), "Der Datenträger ist voll.")
        self.assertFalse(self.js("knopf('Neuen Clip speichern').disabled"))
        self.sende(schnitt={**schnitt, "zustand": "fertig", "text": "Fertig: neu.mp4", "ergebnis": "/c/neu.mp4"})
        self.js("__gesendet = []")
        self.klick("Kopieren")
        self.assertEqual(self.js("__gesendet"), [{"typ": "kopieren", "pfad": "/c/neu.mp4"}])
        self.sende(schnitt={**schnitt, "pfad": "/anderer.mp4"})
        self.assertNotIn("42", self.js(text))
        self.assertTrue(self.js("knopf('Neuen Clip speichern').disabled"))

    def test_speichern_ohne_rollen(self) -> None:
        """860 ist die Höhe beim ersten Start, 795 bleibt auf einem Bildschirm mit 1080 Zeilen bei 125 Prozent."""
        for hoehe, text in ((860, "Speichern und kopieren"), (795, "Neuen Clip speichern")):
            with self.subTest(hoehe=hoehe):
                self.breite(1360, hoehe)
                self.assertLessEqual(self.js(f"scrollY + knopf('{text}').getBoundingClientRect().bottom"), hoehe)

    def test_im_ersten_fenster_verdeckt_speichern_nichts(self) -> None:
        """Auch ein langer Name schiebt nichts nach unten, und die Bühne wächst nie in schwarze Balken."""
        name = "Ein sehr langer Name, der nicht in eine Zeile passt und deshalb gekürzt wird " * 3
        self.sende(clips=[{**self.clip, "name": name}])
        self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)})")
        self.assertEqual(self.js("$('h1').title"), name)
        for breite in (1360, 1100):
            with self.subTest(breite=breite):
                self.breite(breite)
                for name in ("bild", "text", "stueck", "ton", "ausgabe"):
                    self.reiter(name)
                    self.assertGreaterEqual(self.js(f"$('.speichern').getBoundingClientRect().top - $('#tafel-{name}').getBoundingClientRect().bottom"), 0)
                self.assertLessEqual(self.js("$('.vorschaubuehne').offsetHeight / $('.vorschaubuehne').offsetWidth"), 9 / 16 + 0.002)

    def test_fortschritt_ist_im_kleinen_fenster_zu_sehen(self) -> None:
        self.breite(900, 650)
        self.js("knopf('Neuen Clip speichern').scrollIntoView({ block: 'end' })")
        self.klick("Neuen Clip speichern")
        self.sende(schnitt={"pfad": self.pfad, "zustand": "wartet", "anteil": 0, "text": "", "ergebnis": None})
        self.assertTrue(self.js("$('.lauf').getBoundingClientRect().bottom <= innerHeight"))

    def test_verlassen_fehlender_clip_und_knoepfe(self) -> None:
        self.klick("Zurück zu den Clips")
        self.assertTrue(self.js("!document.getElementById('seite-clips').hidden && !$('video').getAttribute('src') && $('video').paused"))
        self.sende(clips=[])
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.assertTrue(self.js("$('.spalten').hidden"))
        self.sende(clips=[self.clip])
        self.warte("!$('.spalten').hidden && $('video').readyState >= 1")
        self.sende(clips=[])
        self.assertTrue(self.js("document.getElementById('seite-bearbeiten').hidden"))
        self.assertIn("nicht mehr im Ordner", self.js("document.getElementById('toast').textContent"))
        # Die Knöpfe beim großen Abspielen
        self.sende(clips=[self.clip])
        clips = "[...document.querySelectorAll('#seite-clips .knopfreihe button')].find((k) => k.textContent === '%s').click()"
        for name in ("Bearbeiten", "Umwandeln"):
            self.js(f"App.gehe('clips'); document.querySelector('.vorschau').click(); __gesendet = []; {clips % name}")
            self.assertFalse(self.js(f"document.getElementById('seite-{name.lower()}').hidden"))
        self.assertEqual(self.js("__gesendet"), [{"typ": "zum_umwandeln", "pfad": self.pfad}])
        self.assertNotIn("kommt bald", self.js("document.getElementById('seite-clips').textContent"))

    def foto(self, name: str, breite: int) -> None:
        self.breite(breite)
        hoehe = self.js("document.documentElement.scrollHeight")
        self.breite(breite, max(860, hoehe))
        time.sleep(0.3)
        bild = self.c.rufe("Page.captureScreenshot", captureBeyondViewport=True)["data"]
        Path(str(BILDER), f"{name}-{breite}.png").write_bytes(base64.b64decode(bild))

    def test_fokus_geht_nicht_verloren(self) -> None:
        """Verschwindet oder sperrt sich der Knopf unter dem Fokus, gingen T, Entf und Strg+Z ins Leere, und Tab begänne ganz oben."""
        wo = "document.activeElement.className"
        self.js("App.gehe('clips')")
        self.js("document.querySelector('.punkte').focus(); document.querySelector('.punkte').click(); document.querySelector('.menue .b:nth-child(2)').click()")
        self.assertEqual(self.js(wo), "schnitt")
        self.warte("$('video').readyState >= 2")
        self.bei(3)
        self.taste("t", 84)
        self.assertEqual(len(self.stuecke()), 2)
        self.js("knopf('Rückgängig').focus(); knopf('Rückgängig').click()")
        self.assertEqual(self.js("document.activeElement.textContent"), "Wiederholen")
        schnitt = {"pfad": self.pfad, "zustand": "laeuft", "anteil": 0.4, "text": "", "ergebnis": None}
        self.js("knopf('Neuen Clip speichern').focus(); knopf('Neuen Clip speichern').click()")
        self.sende(schnitt=schnitt)
        self.assertEqual(self.js(wo), "speichern")  # nicht „Abbrechen“: Das träfe ein zweites Enter
        self.taste("Tab", 9)
        self.assertEqual(self.js("document.activeElement.textContent"), "Abbrechen")
        self.sende(schnitt={**schnitt, "zustand": "abgebrochen", "text": "Abgebrochen"})
        self.assertEqual(self.js(wo), "speichern")
        self.js("$('.verweis').focus(); $('.verweis').click()")
        self.assertEqual(self.js("document.activeElement.getAttribute('aria-label')"), "Aussicht am Gipfel öffnen")

    @unittest.skipUnless(BILDER, "nur mit CLIPSEL_BILDER")
    def test_bilder(self) -> None:
        Path(str(BILDER)).mkdir(parents=True, exist_ok=True)
        schnitt = {"pfad": self.pfad, "zustand": "laeuft", "anteil": 0.42, "text": "", "ergebnis": None}
        self.js("regler(0, 1.2); regler(1, 4.5); $('video').currentTime = 2.4")
        for breite in (1360, 800):
            self.sende(schnitt=None)
            self.klick("Original")
            self.klick("MP4")
            self.foto("normal", breite)
            self.klick("Hochkant 9:16")
            self.js("{ const l = $('.lage input'); l.value = 20; l.dispatchEvent(new Event('input')); }")
            self.foto("hochkant", breite)
            self.sende(schnitt=schnitt)
            self.foto("laeuft", breite)
            self.sende(schnitt={**schnitt, "zustand": "fehler", "text": "Speichern ging nicht: Der Datenträger ist voll."})
            self.klick("GIF")
            self.foto("fehler", breite)


if __name__ == "__main__":
    unittest.main()
