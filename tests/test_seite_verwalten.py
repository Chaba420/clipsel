"""Clips verwalten in Chromium: Menü „Mehr“, Umbenennen, Rückfrage vor dem Papierkorb, Tastatur und das Loslassen des Videos.

Mit CLIPSEL_BILDER=<Ordner> entstehen zusätzlich Bildschirmfotos.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tests import test_seite_bearbeiten as basis

TASTEN = {"ArrowDown": 40, "ArrowUp": 38, "Home": 36, "End": 35, "Escape": 27, "Tab": 9, "Enter": 13, "Delete": 46, "F2": 113}


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Verwalten(unittest.TestCase):
    js, warte, sende, breite = (getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite"))

    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory()
        cls.clips = []
        for name in ("eins <b>", "zwei", "drei"):
            video = Path(cls.t.name) / f"{name}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=6", "-c:v", "libx264",
                            "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(video)], check=True)
            cls.clips.append({"pfad": str(video), "name": name, "dauer": 6.0, "zeit": 0, "wann": "Heute, 14:02", "adresse": video.as_uri(),
                              "bild": None})
        cls.c = basis.Chromium(str(Path(cls.t.name) / "profil"))
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=basis.KANAL)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def setUp(self) -> None:
        self.breite(1360)
        self.c.rufe("Page.navigate", url=(basis.UI / "index.html").as_uri())
        self.warte("document.readyState === 'complete' && window.__gesendet.length > 0")
        self.sende(clips=self.clips, schnitt=None, einstellungen={"laenge": 30},
                   zustand={"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None})
        self.js("window.__gesendet = []; window.fokus = () => document.activeElement.getAttribute('aria-label') || document.activeElement.textContent;"
                "window.karte = (i) => document.querySelectorAll('.karte')[i]; window.V = document.querySelector('#seite-clips video')")

    def taste(self, *namen: str) -> None:
        for name in namen:
            for art in ("keyDown", "keyUp"):
                self.c.rufe("Input.dispatchKeyEvent", type=art, key=name, code=name, windowsVirtualKeyCode=TASTEN[name],
                            **({"text": "\r"} if name == "Enter" and art == "keyDown" else {}))

    def tippe(self, text: str) -> None:
        self.c.rufe("Input.insertText", text=text)

    def neuer(self, i: int, name: str) -> dict[str, Any]:
        return {**self.clips[i], "name": name, "pfad": f"{self.t.name}/{name}.mp4"}

    def antwort(self, i: int, clip: Any) -> None:
        self.js(f"App.empfange({json.dumps({'typ': 'umbenannt', 'pfad': self.clips[i]['pfad'], 'clip': clip})})")

    def test_menue_mit_tastatur(self) -> None:
        self.js("karte(1).querySelector('.punkte').focus()")
        self.taste("Enter")
        self.assertEqual(self.js("[...document.querySelectorAll('[role=menu] [role=menuitem]')].map((e) => e.textContent)"),
                         ["Klein kopieren", "Bearbeiten", "Umwandeln", "Umbenennen", "In den Papierkorb"])
        self.assertEqual(self.js("karte(1).querySelector('.punkte').getAttribute('aria-expanded')"), "true")
        folge = []
        for t in ("ArrowDown", "End", "ArrowDown", "ArrowUp", "Home"):
            self.taste(t)
            folge.append(self.js("fokus()"))
        self.assertEqual(folge, ["Bearbeiten", "In den Papierkorb", "Klein kopieren", "In den Papierkorb", "Klein kopieren"])
        for t in ("Escape", "Tab"):
            self.taste(t)
            self.assertEqual(self.js("[document.querySelector('[role=menu]'), fokus()]"), [None, "Mehr zu zwei"])
            self.taste("Enter")
        self.c.rufe("Input.dispatchMouseEvent", type="mousePressed", x=5, y=500, button="left", clickCount=1)
        self.c.rufe("Input.dispatchMouseEvent", type="mouseReleased", x=5, y=500, button="left", clickCount=1)
        self.assertIsNone(self.js("document.querySelector('[role=menu]')"))
        self.assertEqual(self.js("karte(1).querySelector('.punkte').getAttribute('aria-expanded')"), "false")
        self.js("karte(1).querySelector('.punkte').focus()")
        self.taste("Enter", "ArrowDown", "ArrowDown", "Enter")
        self.assertEqual(self.js("__gesendet"), [{"typ": "zum_umwandeln", "pfad": self.clips[1]["pfad"]}])

    def test_groesse_auf_der_karte(self) -> None:
        """Namen aus Datum und Uhrzeit sind abgeschnitten alle gleich: Welche der Fassungen die kleine ist, sagt nur die Größe."""
        self.sende(clips=[{**self.clips[0], "bytes": 9_600_000}, {**self.clips[1], "bytes": 174_197_959, "pfad": "/x/zwei.webm"}, self.clips[2]])
        self.assertEqual(self.js("[...document.querySelectorAll('.wann')].map((e) => e.textContent.replaceAll('\\u00a0', ' '))"),
                         ["Heute, 14:02 · 9 MB", "Heute, 14:02 · 166 MB · WEBM", "Heute, 14:02"])

    def test_menue_bleibt_im_fenster(self) -> None:
        for breite, hoehe in ((1360, 860), (420, 500)):
            self.breite(breite, hoehe)
            for i in range(3):
                self.js(f"karte({i}).querySelector('.punkte').scrollIntoView({{ block: 'end' }})")
                self.warte("new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(() => f(true))))")
                self.js(f"karte({i}).querySelector('.punkte').click()")
                self.assertTrue(self.js("(() => { const r = document.querySelector('[role=menu]').getBoundingClientRect();"
                                        " return r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight; })()"))
                self.taste("Escape")
        self.assertTrue(self.js("document.documentElement.scrollWidth === document.documentElement.clientWidth"))

    def test_umbenennen_auf_der_karte(self) -> None:
        self.js("karte(0).querySelector('.vorschau').focus()")
        self.taste("F2")
        self.assertEqual(self.js("[document.activeElement.value, document.activeElement.selectionEnd, fokus()]"),
                         ["eins <b>", 8, "Neuer Name für eins <b>"])
        self.taste("Delete")  # im Feld löscht Entf nur Text
        self.assertFalse(self.js("document.querySelector('dialog').open"))
        self.taste("Escape")
        self.assertEqual(self.js("[document.querySelector('.umbenennen'), fokus(), __gesendet.length]"), [None, "eins <b> öffnen", 0])
        self.taste("F2", "Enter")  # unverändert
        self.assertEqual(self.js("[document.querySelector('.umbenennen'), __gesendet.length]"), [None, 0])
        self.taste("F2")
        self.tippe("  da? ")
        self.taste("Enter", "Enter")
        self.assertEqual(self.js("__gesendet"), [{"typ": "umbenennen", "pfad": self.clips[0]["pfad"], "name": "da?"}])
        self.antwort(0, None)
        self.assertEqual(self.js("[document.activeElement.value, document.activeElement.readOnly]"), ["  da? ", False])
        self.js("document.activeElement.select(); window.erste = karte(0)")
        self.tippe("neu")
        self.taste("Enter")
        neu = self.neuer(0, "neu")
        self.antwort(0, neu)
        self.assertEqual(self.js("[karte(0) === erste, karte(0).querySelector('.name').textContent, document.querySelector('.umbenennen'), fokus()]"),
                         [True, "neu", None, "neu öffnen"])
        self.sende(clips=[neu, *self.clips[1:]])
        self.js("__gesendet = []; karte(0).querySelector('.verweis').click()")
        self.assertEqual(self.js("__gesendet"), [{"typ": "kopieren", "pfad": neu["pfad"]}])

    def test_papierkorb_auf_der_karte(self) -> None:
        self.js("karte(1).querySelector('.vorschau').focus()")
        self.taste("Delete")
        self.assertEqual(self.js("[document.querySelector('dialog').open, fokus(), document.querySelector('dialog p').textContent]"),
                         [True, "In den Papierkorb", "zwei"])
        self.taste("Escape")
        self.assertEqual(self.js("[document.querySelector('dialog').open, fokus(), __gesendet.length]"), [False, "zwei öffnen", 0])
        self.taste("Delete", "Enter")
        self.assertEqual(self.js("[document.querySelector('dialog').open, __gesendet]"),
                         [False, [{"typ": "loeschen", "pfad": self.clips[1]["pfad"]}]])
        self.sende(clips=[self.clips[0], self.clips[2]])
        self.assertEqual(self.js("fokus()"), "drei öffnen")  # der Nachbar
        self.taste("Delete")
        self.sende(clips=[])  # inzwischen anderswo gelöscht
        self.assertEqual(self.js("[document.querySelector('dialog').open, fokus()]"), [False, "Ordner öffnen"])

    def spiele(self, i: int) -> None:
        self.js(f"karte({i}).querySelector('.vorschau').click()")
        self.warte("V.currentTime > 0.3")

    def test_umbenennen_beim_abspielen(self) -> None:
        self.spiele(1)
        self.js("[...document.querySelectorAll('#seite-clips .knopfreihe button')].pop().focus()")
        self.taste("Enter", "Enter")
        self.tippe("neu")
        self.assertTrue(self.js("V.hasAttribute('src')"))
        self.taste("Enter")
        self.assertEqual(self.js("[V.hasAttribute('src'), __gesendet[0].typ]"), [False, "umbenennen"])  # losgelassen
        self.warte("V.networkState === 0")
        self.antwort(1, None)
        self.warte("!V.paused && V.currentTime > 0.25")
        self.assertEqual(self.js("[V.getAttribute('src'), document.activeElement.value]"), [self.clips[1]["adresse"], "neu"])
        self.taste("Enter")
        neu = self.neuer(1, "neu")
        self.antwort(1, neu)
        self.sende(clips=[self.clips[0], neu, self.clips[2]])
        self.warte("!V.paused && V.currentTime > 0.25")
        self.assertEqual(self.js("[document.querySelector('#seite-clips .abspielkopf h1').textContent, fokus(), document.querySelector('.umbenennen')]"),
                         ["neu", "Mehr", None])
        self.assertNotIn("nicht mehr", self.js("document.getElementById('toast').textContent"))
        self.js("[...document.querySelectorAll('#seite-clips button')].find((k) => k.textContent === 'Zurück zu den Clips').click()")
        self.assertEqual(self.js("fokus()"), "neu öffnen")

    def test_papierkorb_beim_abspielen(self) -> None:
        self.spiele(1)
        self.js("V.focus()")
        self.taste("Delete", "Enter")
        self.assertEqual(self.js("[V.hasAttribute('src'), __gesendet, fokus(), karte(1).checkVisibility()]"),
                         [False, [{"typ": "loeschen", "pfad": self.clips[1]["pfad"]}], "zwei öffnen", True])
        self.sende(clips=[self.clips[0], self.clips[2]])
        self.assertEqual(self.js("[fokus(), document.getElementById('toast').textContent]"), ["drei öffnen", ""])

    def test_bearbeiten_folgt_dem_neuen_namen(self) -> None:
        self.js(f"App.bearbeite({json.dumps(self.clips[0]['pfad'])})")
        self.js("for (let i = 0; i < 2; i++) document.querySelector('#seite-bearbeiten .griff').dispatchEvent(new KeyboardEvent('keydown', { key: 'PageUp', cancelable: true }))")
        neu = self.neuer(0, "neu")
        self.antwort(0, neu)
        self.sende(clips=[neu, *self.clips[1:]])
        self.assertEqual(self.js("[document.getElementById('seite-bearbeiten').hidden, document.querySelector('#seite-bearbeiten h1').textContent,"
                                 " document.querySelector('#seite-bearbeiten .griff').getAttribute('aria-valuenow')]"), [False, "neu", "2"])

    def test_seitenwechsel_raeumt_auf(self) -> None:
        self.js("karte(0).querySelector('.vorschau').focus()")
        self.taste("F2")
        self.js("App.gehe('einstellungen'); App.gehe('clips'); karte(0).querySelector('.punkte').click(); App.gehe('umwandeln')")
        self.assertEqual(self.js("[document.querySelector('.umbenennen'), document.querySelector('[role=menu]')]"), [None, None])

    def test_getippter_name_uebersteht_den_seitenwechsel(self) -> None:
        """Python holt Seiten von selbst nach vorn, etwa wenn jemand im kleinen Fenster einen neuen Clip ansieht. Das ist kein Abbrechen."""
        def feld() -> Any:
            return self.js("(() => { const f = document.querySelector('.umbenennen input'); return f && [f.value, f.checkVisibility(), document.activeElement === f]; })()")
        gehe = "App.empfange({{ typ: 'gehe', seite: '{}' }})".format
        self.js("karte(0).querySelector('.vorschau').focus()")
        self.taste("F2")
        self.tippe("halb")
        self.js(gehe("clips"))
        self.assertEqual(feld(), ["halb", True, True])
        self.js(gehe("umwandeln"))
        self.js(gehe("clips"))
        self.assertEqual(feld(), ["halb", True, True])
        self.js(f"App.empfange({{ typ: 'oeffne', pfad: {json.dumps(self.clips[2]['pfad'])} }})")
        self.assertEqual(feld(), ["halb", False, False])
        self.js("[...document.querySelectorAll('#seite-clips button')].find((k) => k.textContent === 'Zurück zu den Clips').click()")
        self.assertEqual(feld(), ["halb", True, False])
        self.js("(document.querySelector('.umbenennen input').focus(), __gesendet = [])")
        self.taste("Enter")
        self.js(gehe("clips"))  # während Python noch arbeitet
        self.antwort(0, None)
        self.assertEqual(feld(), ["halb", True, True])
        self.assertEqual(self.js("__gesendet"), [{"typ": "umbenennen", "pfad": self.clips[0]["pfad"], "name": "halb"}])
        self.taste("Escape")
        self.assertEqual(self.js("[document.querySelector('.umbenennen'), document.querySelector('.benennt'), fokus()]"), [None, None, "eins <b> öffnen"])

    def test_getippter_name_zieht_auf_die_karte_um(self) -> None:
        """Beim Abspielen begonnen: Schließt die Ansicht, geht es auf der Karte des Clips weiter."""
        self.spiele(1)
        self.js("V.focus()")
        self.taste("F2")
        self.tippe("halb")
        self.js("App.empfange({ typ: 'gehe', seite: 'clips' })")
        self.assertEqual(self.js("[karte(1).querySelector('.umbenennen input').value, fokus(), V.hasAttribute('src'), document.querySelectorAll('.benennt').length]"),
                         ["halb", "Neuer Name für zwei", False, 1])
        self.taste("Enter")
        neu = self.neuer(1, "halb")
        self.antwort(1, neu)
        self.assertEqual(self.js("[karte(1).querySelector('.name').textContent, document.querySelector('.umbenennen'), fokus()]"), ["halb", None, "halb öffnen"])
        self.spiele(1)
        self.js("V.focus()")
        self.taste("F2")  # nichts getippt, nichts zu retten
        self.js("App.empfange({ typ: 'gehe', seite: 'clips' })")
        self.assertIsNone(self.js("document.querySelector('.umbenennen')"))

    def test_getippter_name_in_der_ansicht_desselben_clips(self) -> None:
        """Etwa ein Klick auf „Ansehen“ im kleinen Fenster, während der Clip hier schon offen ist: Das Feld verschwand auf der verdeckten Karte."""
        def feld() -> Any:
            return self.js("(() => { const f = document.querySelector('.abspielkopf .umbenennen input');"
                           " return f && [f.value, f.checkVisibility(), document.activeElement === f, document.querySelectorAll('.benennt').length]; })()")
        self.spiele(1)
        self.js("V.focus()")
        self.taste("F2")
        self.tippe("halb")
        self.js(f"App.empfange({{ typ: 'oeffne', pfad: {json.dumps(self.clips[1]['pfad'])} }})")
        self.assertEqual(feld(), ["halb", True, True, 1])
        self.taste("Escape")
        self.assertEqual(self.js("[document.querySelector('.umbenennen'), document.activeElement.getAttribute('role')]"), [None, "group"])
        self.js("App.empfange({ typ: 'gehe', seite: 'clips' }); karte(1).querySelector('.vorschau').focus()")
        self.taste("F2")
        self.tippe("halb")
        self.js("karte(1).querySelector('.vorschau').click()")  # auf der Karte begonnen, dann abgespielt
        self.assertEqual(feld(), ["halb", True, True, 1])
        self.js("App.empfange({ typ: 'gehe', seite: 'clips' })")
        self.assertEqual(self.js("[karte(1).querySelector('.umbenennen input').value, fokus()]"), ["halb", "Neuer Name für zwei"])

    def test_fokus_beim_oeffnen(self) -> None:
        """F2 und Entf gelten beim Abspielen sofort, auch wenn der Clip aus dem kleinen Fenster geöffnet wurde."""
        self.js("karte(1).querySelector('.vorschau').focus()")
        self.taste("Enter")
        self.taste("Delete")
        self.assertEqual(self.js("document.getElementById('frage-name').textContent"), "zwei")
        self.taste("Escape")
        self.js("[...document.querySelectorAll('#seite-clips .knopfreihe button')].find((k) => k.textContent === 'Umwandeln').click()")
        self.assertEqual(self.js("document.activeElement.id"), "seite-umwandeln")
        self.js("App.gehe('clips')")
        self.assertEqual(self.js("fokus()"), "zwei öffnen")
        self.js("document.querySelector('[data-seite=umwandeln]').focus(); document.querySelector('[data-seite=umwandeln]').click()")
        self.assertEqual(self.js("fokus()"), "Umwandeln")  # wer ihn hat, behält ihn
        self.js(f"document.activeElement.blur(); App.empfange({{ typ: 'oeffne', pfad: {json.dumps(self.clips[2]['pfad'])} }})")
        self.taste("F2")
        self.assertEqual(self.js("document.activeElement.value"), "drei")

    def test_fokus_wenn_der_offene_clip_schliesst(self) -> None:
        """Verschwindet der Clip oder holt Python die Übersicht nach vorn, stand der Fokus sonst in der versteckten Ansicht."""
        oeffne = "(karte(1).querySelector('.vorschau').focus(), karte(1).querySelector('.vorschau').click())"
        self.js(oeffne)
        self.js("App.empfange({ typ: 'gehe', seite: 'clips' })")
        self.warte("document.activeElement !== document.body")
        self.assertEqual(self.js("[document.activeElement.className, fokus()]"), ["vorschau", "zwei öffnen"])
        self.js(oeffne)
        self.sende(clips=[self.clips[0], self.clips[2]])
        self.assertEqual(self.js("document.activeElement.id"), "seite-clips")
        self.js("(document.querySelector('.titelzeile .b:not([hidden])').focus(), App.empfange({ typ: 'gehe', seite: 'clips' }))")
        self.assertEqual(self.js("fokus()"), "Auswählen")  # wer ihn hat, behält ihn

    def test_doppelklick_trifft_nur_das_erste(self) -> None:
        """Der zweite Klick landete sonst im offenen Clip oder auf einer fremden Karte."""
        def doppelt(ziel: str) -> None:
            self.js("new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(() => f(0))))")  # vorher liegt alles woanders
            x, y = self.js(f"(() => {{ const r = {ziel}.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }})()")
            for n in (1, 2):
                for art in ("mousePressed", "mouseReleased"):
                    self.c.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", clickCount=n)
        mehr = [{**self.clips[2], "pfad": f"/x/{i}.mp4", "name": str(i)} for i in range(30)]
        self.sende(clips=[*self.clips, *mehr])  # dann liegt auch hinter der Rückfrage eine Karte
        self.js("window.klicks = []; document.addEventListener('click', (e) => klicks.push(e.target.className))")
        doppelt("karte(0).querySelector('.vorschau')")
        self.warte("V.currentTime > 0.3")  # der zweite Klick hätte das Video angehalten
        self.assertEqual(self.js("[V.paused, klicks.length]"), [False, 1])
        self.js("[...document.querySelectorAll('#seite-clips button')].find((k) => k.textContent === 'Zurück zu den Clips').click()")
        self.js("karte(1).querySelector('.vorschau').focus()")
        self.taste("Delete")
        doppelt("document.querySelector('dialog .p')")
        self.assertEqual(self.js("[document.querySelector('dialog').open, V.hasAttribute('src'), __gesendet]"),
                         [False, False, [{"typ": "loeschen", "pfad": self.clips[1]["pfad"]}]])

    def test_gehaltenes_enter_trifft_nur_einen_knopf(self) -> None:
        """Beim Halten wiederholt Windows die Taste. Der Fokus ist dann schon weiter: Aus dem Menü läge der Clip ungefragt im Papierkorb."""
        def halte() -> None:
            for wieder in (False, True, True, True):
                self.c.rufe("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r", autoRepeat=wieder)
            self.c.rufe("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)
        self.js("(karte(1).querySelector('.punkte').click(), [...document.querySelectorAll('.menue .b')].pop().focus())")
        halte()
        self.assertEqual(self.js("[document.querySelector('dialog').open, fokus(), __gesendet]"), [True, "In den Papierkorb", []])
        self.taste("Enter")  # neu gedrückt gilt es
        self.assertEqual(self.js("__gesendet"), [{"typ": "loeschen", "pfad": self.clips[1]["pfad"]}])

    @unittest.skipUnless(basis.BILDER, "nur mit CLIPSEL_BILDER")
    def test_bilder(self) -> None:
        Path(str(basis.BILDER)).mkdir(parents=True, exist_ok=True)
        for breite in (1360, 420):
            for name, tasten in (("menue", ("Enter",)), ("umbenennen", ("Enter", "ArrowDown", "ArrowDown", "Enter")), ("frage", ("Delete",))):
                self.breite(breite)
                self.js("App.gehe('clips'); karte(1).querySelector('.punkte').focus()")
                self.taste(*tasten)
                bild = self.c.rufe("Page.captureScreenshot")["data"]
                Path(str(basis.BILDER), f"{name}-{breite}.png").write_bytes(basis.base64.b64decode(bild))


if __name__ == "__main__":
    unittest.main()
