"""Suchen, Sortieren, Mehrfachauswahl und das Nachladen der Vorschaubilder in Chromium.

Mit CLIPSEL_BILDER=<Ordner> entstehen zusätzlich Bildschirmfotos.
"""
import base64
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from tests import test_seite_bearbeiten as basis

NAMEN = ("Übung", "uebung zwei", "Roblox 10", "Roblox 9", "Straße", "Clip a", "Clip b", "Clip c", "Clip d", "Clip e", "Clip f", "<b>fett</b>")
TASTEN = {"Tab": 9, "Escape": 27, "Delete": 46, "Enter": 13, "a": 65, "f": 70}
STRG, UMSCHALT = 2, 8
MAUS = "--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4"  # auch auf Rechnern ohne


def clip(i: int, name: str) -> dict[str, Any]:
    return {"pfad": f"/c/{i}.mp4", "name": name, "dauer": 10.0 + (i * 7) % 12, "zeit": 1000 - i, "wann": "Heute, 14:02",
            "bytes": 1024 ** 2 * (1 + (i * 5) % 12), "adresse": f"file:///c/{i}.mp4", "bild": f"file:///c/{i}.jpg"}


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Ordnung(unittest.TestCase):
    js, warte, sende, breite = (getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite"))

    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.c = basis.Chromium(str(Path(cls.t.name) / "profil"), MAUS)
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=basis.KANAL)
        cls.clips = [clip(i, n) for i, n in enumerate(NAMEN)]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def setUp(self) -> None:
        self.breite(1360)
        self.c.rufe("Page.navigate", url=(basis.UI / "index.html").as_uri())
        self.warte("document.readyState === 'complete' && window.__gesendet.length > 0")
        self.sende(clips=self.clips, clips_offen=0, einstellungen={"laenge": 30, "taste_clip": "Alt+F9"},
                   zustand={"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None})
        self.js("window.__gesendet = []; window.S = document.getElementById('clip-suche');"
                "window.da = (s) => document.querySelector(s).checkVisibility();"
                "window.knopf = (t) => [...document.querySelectorAll('.wahlleiste button')].find((k) => k.textContent === t);"
                "window.sicht = (s = '.karte') => [...document.querySelectorAll(s)].filter((k) => !k.hidden).map((k) => k.querySelector('.name').textContent)")

    def warte_auf_bild(self) -> None:
        """Vor dem ersten gezeichneten Bild sind Karten nur geschätzt hoch (content-visibility)."""
        self.js("(window.__gezeichnet = false, requestAnimationFrame(() => requestAnimationFrame(() => { window.__gezeichnet = true; }))) && 0")
        self.warte("window.__gezeichnet")

    def taste(self, name: str, zusatz: int = 0) -> None:
        for art in ("rawKeyDown", "keyUp"):
            self.c.rufe("Input.dispatchKeyEvent", type=art, key=name, code=name, windowsVirtualKeyCode=TASTEN[name], modifiers=zusatz)

    def klick(self, i: int, zusatz: int = 0, ziel: str = ".vorschau") -> None:
        x, y = self.js(f"(() => {{ const e = [...document.querySelectorAll('.karte')].filter((k) => !k.hidden)[{i}].querySelector('{ziel}');"
                       " e.scrollIntoView({ block: 'center' }); const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        for art in ("mousePressed", "mouseReleased"):
            self.c.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", clickCount=1, modifiers=zusatz)

    def suche(self, text: str) -> list[str]:
        self.js(f"(S.value = {json.dumps(text)}, S.dispatchEvent(new Event('input')))")
        return self.js("sicht()")

    def test_tausende_clips(self) -> None:
        """Gebaut werden nur Karten, die bald zu sehen sind; Suche, Zahlen und Auswahl meinen trotzdem alle."""
        viele = [clip(i, f"Clip {i:04d}") for i in range(3000)]
        self.sende(clips=viele)
        gebaut = "document.querySelectorAll('.karte:not([hidden])').length"
        self.assertEqual(self.js(gebaut), 200)
        self.assertIn("3.000 Clips", self.js("document.querySelector('.anzahl').textContent"))
        self.warte_auf_bild()
        hoehe = self.js("document.documentElement.scrollHeight")
        self.assertGreater(hoehe, 3000 / 5 * 150)  # der Rollbalken zeigt, dass noch mehr kommt
        self.assertEqual(self.suche("2999"), ["Clip 2999"])
        self.assertEqual(len(self.suche("")), 200)
        self.js("(document.getElementById('clip-sortierung').value = 'aelteste', document.getElementById('clip-sortierung').dispatchEvent(new Event('change')))")
        self.assertEqual(self.js("sicht()")[:2], ["Clip 2999", "Clip 2998"])
        self.js("(document.getElementById('clip-sortierung').value = 'neueste', document.getElementById('clip-sortierung').dispatchEvent(new Event('change')))")
        self.assertEqual(self.js("sicht()"), [f"Clip {i:04d}" for i in range(200)])
        self.klick(0, STRG)
        self.js("[...document.querySelectorAll('.wahlleiste button')].find((k) => k.textContent === 'Alle auswählen').click()")
        self.assertEqual(self.js("document.querySelector('.zaehler').textContent"), "3.000 ausgewählt")
        self.js("knopf('Kopieren').click()")
        self.assertEqual(self.js("window.__gesendet.filter((n) => n.typ === 'kopieren_mehrere')[0].pfade.length"), 3000)
        self.js("knopf('Fertig').click()")
        mitte = """(() => { const k = [...document.querySelectorAll('.karte:not([hidden])')].find((k) => { const r = k.getBoundingClientRect();
            return r.top < innerHeight / 2 && r.bottom + 30 > innerHeight / 2; }); return k ? k.querySelector('.name').textContent : ''; })()"""
        for anteil, erwartet in ((0.5, range(1400, 1600)), (1, range(2980, 3000)), (0.1, range(250, 350)), (0, range(0, 12))):  # weit gesprungen
            self.js(f"window.scrollTo(0, {anteil} * document.documentElement.scrollHeight)")
            self.warte(mitte + " !== ''")
            self.warte_auf_bild()
            self.assertIn(int(self.js(mitte)[5:]), erwartet, anteil)
            self.assertLessEqual(self.js(gebaut), 210)
            sicht = self.js("sicht()")
            self.assertEqual(sicht, [f"Clip {i:04d}" for i in range(int(sicht[0][5:]), int(sicht[0][5:]) + len(sicht))])
        # Schritt für Schritt: Nichts springt, wenn der Ausschnitt nachrückt, und es sammelt sich nichts an
        vorher = 0
        for _ in range(40):
            self.js("window.scrollBy(0, 600)")
            self.warte_auf_bild()
            jetzt = int(self.js(mitte)[5:])
            self.assertIn(jetzt - vorher, range(4, 17))
            vorher = jetzt
        self.assertLess(self.js("document.querySelectorAll('.karte').length"), 810)
        stelle = self.js(mitte)
        self.sende(clips=viele)  # etwa ein Stern: Die Liste kommt neu, zu sehen bleibt dasselbe
        self.assertEqual(self.js(mitte), stelle)
        for breite in (900, 1360, 900, 1360):  # andere Spaltenzahl: Der Ausschnitt bleibt voll und in der Reihenfolge
            self.breite(breite)
            for _ in range(3):
                self.warte_auf_bild()
            self.warte(mitte + " !== ''")
            sicht = self.js("sicht()")
            self.assertEqual(sicht, [f"Clip {i:04d}" for i in range(int(sicht[0][5:]), int(sicht[0][5:]) + len(sicht))])
            self.assertLess(abs(int(self.js(mitte)[5:]) - int(stelle[5:])), 12, breite)
            if basis.BILDER:
                Path(str(basis.BILDER), f"tausende-{breite}.png").write_bytes(base64.b64decode(self.c.rufe("Page.captureScreenshot")["data"]))

    def test_fokus_beim_rollen_durch_tausende(self) -> None:
        """Verschwindet die Karte mit dem Fokus, geht keine Taste ins Leere, und kommt sie wieder, hat sie ihn wieder. Getipptes bleibt."""
        self.sende(clips=[clip(i, f"Clip {i:04d}") for i in range(3000)])
        self.js("[...document.querySelectorAll('.karte .vorschau')][2].focus()")
        for unten, erwartet in ((True, "seite-clips"), (False, "Clip 0002 öffnen")):
            self.js(f"window.scrollTo(0, {'document.documentElement.scrollHeight' if unten else 0})")
            self.warte(f"(document.activeElement.getAttribute('aria-label') || document.activeElement.id) === '{erwartet}'")
        self.js("[...document.querySelectorAll('.karte')][2].dispatchEvent(new KeyboardEvent('keydown', { key: 'F2', bubbles: true }))")
        self.js("document.querySelector('.umbenennen input').value = 'halb getippt'")
        for ziel in ("document.documentElement.scrollHeight", "document.documentElement.scrollHeight / 2", "0"):
            self.js(f"window.scrollTo(0, {ziel})")
            self.warte_auf_bild()
        self.warte("document.activeElement.value === 'halb getippt'")

    def test_leiste_erst_bei_vielen(self) -> None:
        self.assertEqual(self.js("[da('.clipleiste'), da('.wahlleiste'), document.querySelector('.anzahl').textContent]"), [True, False, "12 Clips · 78\u00a0MB"])
        self.sende(clips=self.clips[:8])
        self.assertFalse(self.js("da('.clipleiste')"))
        self.taste("f", STRG)
        self.assertTrue(self.js("da('.clipleiste') && document.activeElement === S"))
        self.assertEqual(self.suche("strasse"), ["Straße"])
        self.sende(clips=self.clips[:1])
        self.assertEqual(self.js("[da('.clipleiste'), document.querySelector('.anzahl').textContent]"), [True, "0 von 1 Clip"])
        self.sende(clips=[], clips_offen=3)
        self.assertEqual(self.js("[document.querySelector('.leer').textContent, document.querySelector('.anzahl').textContent]"),
                         ["Clips werden geladen …", "3 Clips werden gelesen"])

    def test_suche(self) -> None:
        for text, namen in (("ÜBUNG", ["Übung", "uebung zwei"]), ("ubung", ["Übung"]), ("uebung", ["Übung", "uebung zwei"]), ("9 rob", ["Roblox 9"]),
                            ("  ", list(NAMEN)), ("<b>", ["<b>fett</b>"])):
            self.assertEqual(self.suche(text), namen, text)
        self.assertEqual(self.suche("gibt es nicht"), [])
        self.assertEqual(self.js("[da('.leer'), document.querySelector('.leer').textContent]"), [True, "Kein Clip passt zu „gibt es nicht“."])
        self.js("S.focus()")
        self.taste("Escape")
        self.assertEqual(self.js("[S.value, sicht().length, da('.leer'), document.activeElement === S]"), ["", 12, False, True])
        self.suche("roblox")
        self.sende(clips=[clip(20, "Neu"), clip(21, "Roblox 11"), *self.clips])  # neue Clips halten sich an die Suche
        self.assertEqual(sorted(self.js("sicht()")), ["Roblox 10", "Roblox 11", "Roblox 9"])
        self.js("document.activeElement.blur()")
        self.taste("Escape")
        self.assertEqual(self.js("S.value"), "")

    def test_sortierung(self) -> None:
        nach = {"neueste": lambda c: -c["zeit"], "aelteste": lambda c: c["zeit"], "laengste": lambda c: -c["dauer"], "groesste": lambda c: -c["bytes"]}
        for art in ("aelteste", "laengste", "groesste", "name", "neueste"):
            self.js(f"(document.getElementById('clip-sortierung').value = '{art}', document.getElementById('clip-sortierung').dispatchEvent(new Event('change')))")
            if art == "name":
                self.assertEqual(self.js("sicht()"), ["<b>fett</b>", *(f"Clip {b}" for b in "abcdef"), "Roblox 9", "Roblox 10", "Straße",
                                                      "Übung", "uebung zwei"])
            else:
                self.assertEqual(self.js("sicht()"), [c["name"] for c in sorted(self.clips, key=nach[art])], art)

    def test_auswahl_mit_maus(self) -> None:
        self.klick(1, STRG)
        self.klick(4, UMSCHALT)
        self.klick(2, STRG, ".verweis")  # auch auf einem Knopf der Karte, der dann nicht auslöst
        self.assertEqual(self.js("sicht('.gewaehlt')"), [NAMEN[1], NAMEN[3], NAMEN[4]])
        self.klick(8)  # während der Auswahl reicht ein Klick
        self.assertEqual(self.js("[document.querySelector('.zaehler').textContent, da('.wahlleiste'), String(getSelection()), __gesendet]"),
                         ["4 ausgewählt", True, "", []])
        self.assertEqual(self.js("[...document.querySelectorAll('.vorschau')].slice(0, 2).map((k) => [k.getAttribute('aria-pressed'), k.getAttribute('aria-label')])"),
                         [["false", "Übung auswählen"], ["true", "uebung zwei auswählen"]])
        self.js("knopf('Kopieren').click()")
        pfade = [self.clips[i]["pfad"] for i in (1, 3, 4, 8)]
        self.assertEqual(self.js("__gesendet"), [{"typ": "kopieren_mehrere", "pfade": pfade}])
        self.js("(__gesendet = [], knopf('Umwandeln').click())")
        self.assertEqual(self.js("[__gesendet, da('#seite-umwandeln')]"), [[{"typ": "umwandeln_mehrere", "pfade": pfade}], True])
        self.js("App.gehe('clips')")
        self.assertEqual(self.js("[sicht('.gewaehlt'), da('.wahlleiste'), document.querySelector('.vorschau').getAttribute('aria-pressed')]"), [[], False, None])
        self.klick(1, STRG)
        self.klick(1, STRG)  # der letzte ist abgewählt: ein Klick öffnet wieder
        self.assertFalse(self.js("da('.wahlleiste')"))

    def test_auswahl_mit_knopf_und_tasten(self) -> None:
        self.js("document.querySelector('.clipleiste .b:last-child').click()")
        self.assertEqual(self.js("[da('.wahlleiste'), knopf('Kopieren').disabled, knopf('In den Papierkorb').disabled]"), [True, True, True])
        self.taste("a", STRG)
        self.assertEqual(self.js("[sicht('.gewaehlt').length, knopf('Alle auswählen').disabled]"), [12, True])
        self.taste("Escape")
        self.js("(document.querySelector('.clipleiste .b:last-child').click(), knopf('Alle auswählen').focus(), knopf('Alle auswählen').click())")
        self.assertEqual(self.js("document.activeElement.textContent"), "Kopieren")  # der eigene Knopf ist jetzt gesperrt
        self.taste("Escape")
        self.assertFalse(self.js("da('.wahlleiste')"))
        self.js("S.focus()")
        self.taste("a", STRG)  # im Suchfeld gilt es dem Text
        self.assertFalse(self.js("da('.wahlleiste')"))
        self.js("document.activeElement.blur()")
        self.taste("a", STRG)
        self.assertEqual(self.suche("roblox"), ["Roblox 10", "Roblox 9"])  # Unsichtbares ist nicht mehr gewählt
        self.assertEqual(self.js("document.querySelector('.zaehler').textContent"), "2 ausgewählt")
        self.suche("")
        self.assertEqual(self.js("sicht('.gewaehlt')"), ["Roblox 10", "Roblox 9"])

    def test_auswahl_endet_mit_dem_letzten_sichtbaren(self) -> None:
        """Fällt der letzte gewählte Clip aus der Suche oder dem Filter, bliebe sonst „0 ausgewählt“ stehen."""
        self.klick(2, STRG)
        self.js("S.focus()")
        self.assertEqual(self.suche("clip"), [f"Clip {b}" for b in "abcdef"])
        self.assertEqual(self.js("[da('.wahlleiste'), document.activeElement === S, document.querySelector('.vorschau').hasAttribute('aria-pressed')]"),
                         [False, True, False])
        self.assertEqual(self.suche(""), list(NAMEN))
        self.assertEqual(self.js("sicht('.gewaehlt')"), [])
        # ebenso über „Auswählen“ begonnen, mit dem Fokus in der Leiste, die verschwindet
        self.mit_sternen(1, 4)
        self.js("(document.querySelector('.filter').click(), document.querySelector('.clipleiste .b:last-child').click())")
        self.klick(0)
        self.js("knopf('Umwandeln').focus()")
        self.mit_sternen(4)
        self.assertEqual(self.js("[da('.wahlleiste'), document.activeElement.textContent, sicht()]"), [False, "Auswählen", ["Straße"]])
        # Wer noch nichts gewählt hat, darf dabei weiter suchen
        self.js("(document.querySelector('.filter').click(), document.querySelector('.clipleiste .b:last-child').click())")
        self.suche("roblox")
        self.assertEqual(self.js("[da('.wahlleiste'), document.querySelector('.zaehler').textContent]"), [True, "0 ausgewählt"])

    def test_sortierung_bleibt_erreichbar(self) -> None:
        self.js("(document.getElementById('clip-sortierung').value = 'aelteste', document.getElementById('clip-sortierung').dispatchEvent(new Event('change')))")
        self.sende(clips=self.clips[:3])
        self.assertEqual(self.js("[da('.clipleiste'), sicht()[0]]"), [True, NAMEN[2]])

    def test_nichts_liegt_unter_der_wahlleiste(self) -> None:
        for breite, schrift in ((900, ""), (900, "DejaVu Sans Mono"), (640, ""), (480, "")):
            with self.subTest(breite=breite, schrift=schrift):
                self.setUp()
                self.breite(breite, 720)
                if schrift:
                    self.js("document.head.appendChild(Object.assign(document.createElement('style'),"
                            " { textContent: '*{font-family:\"%s\"!important}' })) && 0" % schrift)
                self.js("document.querySelector('.clipleiste .b:not(.filter)').click()")
                self.warte_auf_bild()  # sonst rollt der Browser zu kurz
                self.js("document.querySelector('.vorschau').focus()")
                for i in range(6):
                    self.taste("Tab")
                    self.warte_auf_bild()
                    self.warte("document.activeElement.getBoundingClientRect().bottom < document.querySelector('.wahlleiste').getBoundingClientRect().top")
                # Auch der letzte Name steht am Ende über der Leiste. Beim Rollen wächst die Seite noch, darum jedes Mal ans neue Ende
                self.warte("(window.scrollTo(0, 99999), [...document.querySelectorAll('.karte')].at(-1).getBoundingClientRect().bottom"
                           " < document.querySelector('.wahlleiste').getBoundingClientRect().top)")

    def test_seitenwechsel_beginnt_oben(self) -> None:
        self.breite(900, 650)
        self.js("window.scrollTo(0, 700)")
        for seite in ("umwandeln", "einstellungen"):
            self.js(f"App.gehe('{seite}')")
            self.assertEqual(self.js("scrollY"), 0, seite)
            self.js("window.scrollTo(0, 100)")
        self.js("App.gehe('clips')")
        self.assertEqual(self.js("scrollY"), 700)

    def test_rollt_zum_angesehenen_clip_zurueck(self) -> None:
        """Auch wenn man aus dem offenen Clip heraus zum Bearbeiten geht oder oben auf „Clips“ klickt."""
        self.breite(900, 650)
        for folge in ("App.bearbeite('/c/9.mp4'); App.gehe('clips')", "document.querySelector('nav [data-seite=clips]').click()"):
            self.js("window.scrollTo(0, 700)")
            self.js(f"document.querySelectorAll('.karte .vorschau')[9].click(); {folge}")
            self.assertEqual(self.js("scrollY"), 700, folge)

    def test_umbenannt_und_nicht_mehr_gesucht(self) -> None:
        self.suche("roblox")
        self.js("document.querySelectorAll('.karte:not([hidden]) .vorschau')[0].focus()")
        self.sende(clips=[{**c, "name": "Anders"} if c["name"] == "Roblox 10" else c for c in self.clips])
        self.assertEqual(self.js("document.activeElement.getAttribute('aria-label')"), "Roblox 9 öffnen")

    def test_strg_a_markiert_nie_die_seite(self) -> None:
        self.sende(clips=[])
        self.taste("a", STRG)
        self.assertEqual(self.js("String(getSelection())"), "")

    def mit_sternen(self, *nummern: int) -> None:
        self.sende(clips=[{**c, "stern": i in nummern} for i, c in enumerate(self.clips)])

    def test_stern_mit_maus_und_tasten(self) -> None:
        zustand = "[...document.querySelectorAll('.stern')].slice(0, 2).map((s) => [s.getAttribute('aria-label'), s.getAttribute('aria-pressed')])"
        self.assertEqual(self.js(zustand), [["Stern für Übung", "false"], ["Stern für uebung zwei", "false"]])
        self.js("requestAnimationFrame(() => requestAnimationFrame(() => { window.__gezeichnet = true; })) && 0")
        self.warte("window.__gezeichnet")  # vorher trifft ein Klick nur die Karte
        self.klick(0, ziel=".stern")
        self.assertEqual(self.js("__gesendet"), [{"typ": "stern", "pfad": "/c/0.mp4", "an": True}])
        self.assertEqual(self.js(zustand)[0][1], "true")  # sofort, ohne auf Python zu warten
        self.js("document.querySelectorAll('.vorschau')[1].focus()")
        self.taste("Tab")
        self.assertEqual(self.js("[document.activeElement.className, getComputedStyle(document.activeElement).opacity]"), ["stern", "1"])
        self.c.rufe("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r")
        self.taste("Enter")
        self.assertEqual(self.js(zustand)[1][1], "true")
        self.klick(0, ziel=".stern")
        self.assertEqual(self.js("__gesendet.map((n) => [n.pfad, n.an])"), [["/c/0.mp4", True], ["/c/1.mp4", True], ["/c/0.mp4", False]])
        self.js("App.empfange({ typ: 'stern', pfad: '/c/2.mp4', an: true })")
        self.assertEqual(self.js("document.querySelectorAll('.stern[aria-pressed=true]').length"), 2)

    def test_stern_nur_bei_bedarf_zu_sehen(self) -> None:
        self.mit_sternen(1)
        deckt = "[...document.querySelectorAll('.stern')].slice(0, 3).map((s) => getComputedStyle(s).opacity)"
        self.c.rufe("Input.dispatchMouseEvent", type="mouseMoved", x=5, y=5)
        self.assertEqual(self.js(deckt), ["0", "1", "0"])
        x, y = self.js("(() => { const r = document.querySelector('.vorschau').getBoundingClientRect(); return [r.x + 20, r.y + 60]; })()")
        self.c.rufe("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
        self.assertEqual(self.js(deckt), ["1", "1", "0"])
        self.c.rufe("Input.dispatchMouseEvent", type="mouseMoved", x=5, y=5)
        self.c.rufe("Emulation.setTouchEmulationEnabled", enabled=True)  # ein Gerät ohne Maus
        self.addCleanup(self.c.rufe, "Emulation.setTouchEmulationEnabled", enabled=False)
        self.assertEqual(self.js(f"[matchMedia('(hover: none)').matches, ...{deckt}]"), [True, "1", "1", "1"])

    def test_nur_sterne(self) -> None:
        lage = ("[...document.querySelectorAll('.clipleiste > *, .titelzeile > *, .karte')].map((e) => {"
                " const r = e.getBoundingClientRect(); return [r.x, r.y, r.width]; })")
        sichtbar = "document.querySelector('.filter').checkVisibility({ visibilityProperty: true })"
        for breite in (1360, 900, 640, 480):
            self.breite(breite)
            self.sende(clips=self.clips)
            self.warte_auf_bild()
            vorher = self.js(lage)
            self.assertFalse(self.js(sichtbar))
            self.mit_sternen(1, 2, 3)
            self.assertTrue(self.js(sichtbar))
            self.warte_auf_bild()
            self.assertEqual(self.js(lage), vorher, breite)  # der erste Stern verschiebt nichts
        self.js("document.querySelector('.filter').click()")
        self.assertEqual(self.js("[sicht(), document.querySelector('.filter').getAttribute('aria-pressed'), document.querySelector('.anzahl').textContent]"),
                         [list(NAMEN[1:4]), "true", "3 von 12 Clips · 21\u00a0MB"])
        self.assertEqual(self.suche("roblox"), ["Roblox 10", "Roblox 9"])
        self.js("(document.getElementById('clip-sortierung').value = 'name', document.getElementById('clip-sortierung').dispatchEvent(new Event('change')))")
        self.assertEqual(self.js("sicht()"), ["Roblox 9", "Roblox 10"])
        self.assertEqual(self.suche("strasse"), [])
        self.assertEqual(self.js("document.querySelector('.leer').textContent"), "Kein Clip mit Stern passt zu „strasse“.")
        self.suche("")
        self.js("document.activeElement.blur()")
        self.taste("a", STRG)  # nur, was zu sehen ist
        self.assertEqual(self.js("sicht('.gewaehlt').length"), 3)
        self.klick(0, ziel=".stern")  # während der Auswahl gehört der Klick der Karte
        self.assertEqual(self.js("[sicht('.gewaehlt').length, sicht().length, __gesendet]"), [2, 3, []])
        self.taste("Escape")
        self.sende(clips=[{**self.clips[1], "stern": True}])  # die Leiste bleibt, sonst ließe sich der Filter nicht mehr lösen
        self.assertTrue(self.js(f"da('.clipleiste') && {sichtbar}"))

    def test_letzter_stern_weg(self) -> None:
        self.mit_sternen(1, 4)
        self.js("document.querySelector('.filter').click()")
        for danach in ("Straße öffnen", "Ordner öffnen"):
            self.js("(() => { const s = document.querySelector('.karte:not([hidden]) .stern'); s.focus(); s.click(); })()")
            self.assertEqual(self.js("document.activeElement.getAttribute('aria-label') || document.activeElement.textContent"), danach)
        self.assertEqual(self.js("[da('.leer'), document.querySelector('.leer').textContent]"), [True, "Kein Clip hat einen Stern."])
        self.js("(document.querySelector('.filter').focus(), document.querySelector('.filter').click())")
        self.assertEqual(self.js("[sicht().length, document.activeElement.className]"), [12, "b filter"])
        self.js("document.activeElement.blur()")
        self.sende(clips=self.clips)
        self.assertFalse(self.js("document.querySelector('.filter').checkVisibility({ visibilityProperty: true })"))

    def test_mehrere_in_den_papierkorb(self) -> None:
        self.klick(0, STRG)
        self.klick(2, UMSCHALT)
        self.taste("Delete")
        self.assertEqual(self.js("[...document.querySelectorAll('dialog h2, dialog p')].map((e) => e.textContent)"),
                         ["3 Clips in den Papierkorb legen?", "Zusammen 18\u00a0MB"])
        self.taste("Escape")
        self.assertEqual(self.js("[document.querySelector('dialog').open, sicht('.gewaehlt').length, __gesendet]"), [False, 3, []])
        self.taste("Delete")
        self.sende(clips=self.clips[1:])  # einer ist inzwischen verschwunden
        self.assertIn("2 Clips", self.js("document.querySelector('dialog h2').textContent"))
        self.js("document.querySelector('dialog .p').click()")
        self.assertEqual(self.js("[da('.wahlleiste'), __gesendet]"),
                         [False, [{"typ": "loeschen_mehrere", "pfade": [c["pfad"] for c in self.clips[1:3]]}]])

    def test_bilder_nur_fuer_sichtbare(self) -> None:
        viele = [{**clip(i, f"Clip {i}"), "bild": None} for i in range(200)]
        self.sende(clips=viele)
        self.warte("__bilder.length > 0")
        erste = self.js("__bilder.at(-1).pfade")
        self.assertIn("/c/0.mp4", erste)
        self.assertLess(len(erste), 40)
        self.js("App.empfange({ typ: 'vorschau', pfad: '/c/0.mp4', bild: 'file:///c/0.jpg' })")
        self.js("App.empfange({ typ: 'vorschau', pfad: '/c/1.mp4', bild: null })")
        self.assertEqual(self.js("[...document.querySelectorAll('.karte img')].slice(0, 2).map((b) => [b.getAttribute('src'), b.hidden, b.loading])"),
                         [["file:///c/0.jpg", False, "lazy"], [None, True, "lazy"]])
        self.js("(__bilder = [], window.scrollTo(0, 1e6))")
        self.warte("__bilder.length > 0 && __bilder.at(-1).pfade.includes('/c/199.mp4')")
        self.assertNotIn("/c/0.mp4", self.js("__bilder.at(-1).pfade"))
        self.js("(__bilder = [], window.scrollTo(0, 0))")
        self.warte("__bilder.length > 0 && __bilder.at(-1).pfade.includes('/c/2.mp4')")
        self.assertFalse(self.js("__bilder.at(-1).pfade.some((p) => p === '/c/0.mp4' || p === '/c/1.mp4')"))  # da oder unmöglich

    @unittest.skipUnless(basis.BILDER, "nur mit CLIPSEL_BILDER")
    def test_bilder(self) -> None:
        for breite in (1360, 900):
            self.breite(breite)
            self.klick(1, STRG)
            Path(str(basis.BILDER), f"auswahl-{breite}.png").write_bytes(base64.b64decode(self.c.rufe("Page.captureScreenshot")["data"]))
            self.taste("Escape")
        for breite in (1360, 900, 480):
            self.breite(breite)
            self.mit_sternen(1, 4)
            self.js("window.scrollTo(0, 0)")
            self.c.rufe("Input.dispatchMouseEvent", type="mouseMoved", x=100, y=400)  # ein leerer Stern unter der Maus
            Path(str(basis.BILDER), f"sterne-{breite}.png").write_bytes(base64.b64decode(self.c.rufe("Page.captureScreenshot")["data"]))


if __name__ == "__main__":
    unittest.main()
