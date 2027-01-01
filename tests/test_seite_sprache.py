"""Die Seite auf Englisch: Tabelle und Aufrufe passen zusammen, nichts bleibt deutsch, und ein Wechsel der Sprache verliert nichts.

Mit CLIPSEL_BILDER=<Ordner> entstehen zusätzlich Bildschirmfotos aller Seiten in beiden Sprachen, bei 1360 und 900 Pixel Breite.
"""
import base64
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Callable

from tests import test_seite_bearbeiten as basis
from tests.test_bibliothek import mach_video

SKRIPTE = [p for p in sorted(basis.UI.glob("*.js")) if p.name not in ("englisch.js", "sprache.js")]
AUFRUF = re.compile(r"\bt\(\s*'((?:[^'\\]|\\.)*)'")
ZEILE = re.compile(r"^\s+'((?:[^'\\]|\\.)*)': '((?:[^'\\]|\\.)*)',$", re.M)
# Wörter, die es im Englischen nicht gibt; „die“, „in“ oder „was“ fehlen deshalb
DEUTSCH = re.compile(r"[äöüßÄÖÜ„]|\b(der|das|und|oder|ist|sind|nicht|kein\w*|eine?[mnrs]?|wird|werden|mit|auf|zu[mr]?|von|vom|im|noch|nur|hier|"
                     r"Ton|Bild\w*|Puffer|Taste\w*|Aufnahme\w*|Datei\w*|Ordner|Strg|Umschalt|Entf|Wartet|Fehler|Bereit|Mehr|Fertig|Prozent|Sekunden|Minuten)\b")


def platzhalter(satz: str) -> list[str]:
    return sorted(set(re.findall(r"\{(\w+)\}", satz)))


def ohne_kommentare(text: str) -> str:
    return re.sub(r"(^|\s)//[^\n]*|/\*.*?\*/", " ", text, flags=re.S)


class Tabelle(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = (basis.UI / "englisch.js").read_text(encoding="utf-8")
        cls.code = {p.name: ohne_kommentare(p.read_text(encoding="utf-8")) for p in SKRIPTE}
        html = (basis.UI / "index.html").read_text(encoding="utf-8")
        cls.fest = re.findall(r"data-t>([^<]+)<", html) + re.findall(r'aria-label="([^"]+)"', html)
        cls.html = html

    def test_jeder_satz_hat_eine_uebersetzung(self) -> None:
        benutzt = {satz for code in self.code.values() for satz in AUFRUF.findall(code)} | set(self.fest)
        self.assertGreater(len(benutzt), 200)
        da = dict(ZEILE.findall(self.text))
        self.assertEqual(sorted(benutzt - da.keys()), [], "ohne Übersetzung")
        self.assertEqual(sorted(da.keys() - benutzt), [], "nicht mehr benutzt")

    def test_eintraege(self) -> None:
        haupt, linux = self.text.split("Object.assign")
        eintraege = ZEILE.findall(haupt)
        self.assertEqual(len(eintraege), len(dict(eintraege)), "doppelte Schlüssel")
        self.assertEqual(len(eintraege) + len(ZEILE.findall(linux)), len(re.findall(r"^\s+'", self.text, re.M)), "nicht lesbare Zeilen")
        self.assertLessEqual({k for k, _ in ZEILE.findall(linux)}, dict(eintraege).keys())
        for satz, englisch in ZEILE.findall(self.text):
            with self.subTest(satz=satz):
                self.assertEqual(platzhalter(satz), platzhalter(englisch))
                self.assertIsNone(DEUTSCH.search(re.sub(r"\{\w+\}", "", englisch)), englisch)

    def test_kein_satz_an_der_uebersetzung_vorbei(self) -> None:
        for name, code in self.code.items():
            with self.subTest(datei=name):
                self.assertEqual(re.findall(r"(?<![\w.])t\((?!\s*')[^\n]*", code), [], "Schlüssel müssen wörtlich dastehen, sonst findet sie niemand")
                rest = re.findall(r"'((?:[^'\\\n]|\\.)*)'|`([^`]*)`", AUFRUF.sub("t(", code))
                saetze = [a or b for a, b in rest if re.search(r"[„“…]|[A-ZÄÖÜ]\w+ [\wäöü]|\w[äöüß]\w", a or b)]
                self.assertEqual([s for s in saetze if s not in ("Bild auf", "Bild ab")], [])  # so heißen die Tasten in den Einstellungen
        for text in re.findall(r"<(?:button|p|h\d|span)[^>]*>[^<]+<", self.html):
            self.assertIn("data-t", text)


# Setzt jede Übersetzung in ⟦ ⟧. Was danach außerhalb steht, ist an `t` vorbeigegangen.
KLAMMERN = """(() => { let tabelle; Object.defineProperty(window, 'ENGLISCH', { get: () => tabelle, set: (v) => {
  tabelle = new Proxy({}, { get: (_, satz) => '⟦' + (satz in v ? v[satz] : 'OHNE ÜBERSETZUNG: ' + satz) + '⟧' }); } }); })();"""
# Alles, was die Seite sagt, auch Verstecktes
TEXTE = """(() => { const aus = [], gang = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (gang.nextNode()) if (!gang.currentNode.parentElement.closest('script')) aus.push(gang.currentNode.data);
  for (const e of document.querySelectorAll('body *')) for (const a of ['title', 'aria-label', 'aria-valuetext', 'aria-description', 'placeholder', 'alt']) if (e.hasAttribute(a)) aus.push(e.getAttribute(a));
  return [...new Set(aus.map((x) => x.trim()).filter(Boolean))]; })()"""
# Ohne Übersetzung erlaubt: Einheiten, Formate, Tastennamen, die Namen der Sprachen und „x…“, die neutralen Sätze aus Python
NEUTRAL = re.compile(r"\b(MB|GB|KB|s|min|MP4|MKV|WebM|MOV|AVI|GIF|MP3|M4A|Opus|OGG|FLAC|WAV|Alt|F9|F10|R|Deutsch|English|x\w*)\b")
# Knöpfe, deren Text umbricht oder nicht hineinpasst
ENGE = """[...document.querySelectorAll('button, select')].filter((k) => k.checkVisibility() && !k.matches('.vorschau, .um-ablage, .textgriff'))
  .filter((k) => k.scrollWidth > k.clientWidth + 1 || k.offsetHeight > 46 && !k.matches('.schalter')).map((k) => k.textContent + ' ' + k.scrollWidth + '>' + k.clientWidth)"""


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Sprache(unittest.TestCase):
    js, warte, sende, breite = (getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite"))

    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        video = Path(cls.t.name) / "x1.mp4"
        mach_video(video, 6)
        cls.pfad = str(video)
        cls.clips = [{"pfad": cls.pfad if i == 0 else f"/c/{i}.mkv", "name": f"x{i}", "dauer": 6.0, "zeit": 1000 - i, "wann": "x 14:02",
                      "bytes": 1500 * 1024 ** 2, "adresse": video.as_uri(), "bild": None} for i in range(12)]
        cls.c = basis.Chromium(str(Path(cls.t.name) / "profil"))
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=basis.KANAL)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def setUp(self) -> None:
        self.breite(1360)

    def lade(self, anhang: str = "#en") -> None:
        self.c.rufe("Page.navigate", url="about:blank")  # sonst wechselte nur der Anhang
        self.c.rufe("Page.navigate", url=(basis.UI / "index.html").as_uri() + anhang)
        self.fertig()

    def fertig(self) -> None:
        self.warte("document.readyState === 'complete' && (window.__gesendet || []).length > 0")

    def stelle(self, **werte: Any) -> None:
        self.sende(clips_offen=0, tasten={}, einstellungen={
            "laenge": 30, "taste_clip": "Alt+F9", "taste_aufnahme": "Strg+Umschalt+F10", "taste_bild": "", "taste_clip2": "", "laenge2": 120, "ordner": "/x", "quelle": "bildschirm", "qualitaet": "hoch",
            "fps": 60, "aufloesung": "original", "ton": True, "mikrofon": False, "ton_laut": 100, "mikrofon_laut": 100, "mikrofon_geraet": "",
            "bereich": None, "klein_groesse": 20, "mitschneiden": "immer", "sprache": "auto", "willkommen_gezeigt": True, **werte},
            zustand={"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None, "stockt": False})

    def taste(self, wo: str, taste: str, **zusatz: Any) -> None:
        werte = json.dumps({"key": taste, "bubbles": True, "cancelable": True, **zusatz})
        self.js(f"void {wo}.dispatchEvent(new KeyboardEvent('keydown', {werte}))")

    def reise(self, schau: Callable[[str], None]) -> None:
        """Führt durch alle Ansichten und Zustände; `schau(name)` sieht sich jeden an."""
        def knopf(satz: str, wo: str = "main section:not([hidden])") -> None:
            self.js(f"[...document.querySelectorAll({json.dumps(wo + ' button')})].find((k) => k.checkVisibility() && k.textContent === t({json.dumps(satz)})).click()")
        schau("leer")
        for puffer in ("laeuft", "pausiert", "wartet", "fehler"):
            self.sende(zustand={"puffer": puffer, "text": "", "aufnahme_seit": None})
            schau("Kopf " + puffer)
        self.sende(zustand={"puffer": "laeuft", "text": "", "aufnahme_seit": 5, "stockt": True})
        schau("Kopf stockt")
        self.sende(zustand={"puffer": "laeuft", "text": "", "aufnahme_seit": 5, "stockt": False})
        schau("Kopf Aufnahme")
        self.sende(zustand={"puffer": "laeuft", "text": "", "aufnahme_seit": None, "speichert": 42})
        schau("Kopf speichert")
        self.sende(beenden=["5"])
        schau("Frage vor dem Beenden")
        self.sende(beenden=None, info={"version": "1", "bereit": True})
        for stand in ({"zustand": "frage", "unfertig": ["5"], "saetze": ["6"]}, {"zustand": "laeuft"}, {"zustand": "weg"},
                      {"zustand": "fehler", "text": "7", "befehl": "8"}, {"zustand": "frage", "setup": True}):
            self.sende(deinstallieren=stand)
            schau("Deinstallieren: " + stand["zustand"])
        self.sende(deinstallieren={"zustand": "bereit"})

        # Übersicht; die Begrüßung gibt es nur einmal je Laden, danach zeigt sie jeden Stand
        self.stelle(willkommen_gezeigt=False)
        self.sende(clips=[])
        self.assertTrue(self.js("document.querySelector('.willkommen').checkVisibility()"))
        for laenge in (30, 60, 120):
            for taste in ("Alt+F9", ""):
                self.stelle(laenge=laenge, taste_clip=taste, ordner="" if taste else "/x")
                schau("Willkommen" if (laenge, taste) == (30, "Alt+F9") else f"Willkommen {laenge} {taste}")
        self.sende(clips=self.clips[:1])
        for laenge in (30, 60, 120):
            for taste in ("Alt+F9", ""):
                self.stelle(laenge=laenge, taste_clip=taste)
                self.sende(clips=[])
                schau(f"Leer {laenge} {taste}")
        self.stelle()
        for n, offen in ((0, 1), (0, 1200), (1, 1), (12, 1), (12, 1200), (12, 0)):
            self.sende(clips=self.clips[:n], clips_offen=offen)
            schau(f"{n} Clips, {offen} offen")
        self.sende(tasten={"taste_clip": "x"})
        schau("Taste belegt")
        self.sende(tasten={})
        for text in ("x1", "x", "nichts"):
            self.js(f"(() => {{ const s = document.getElementById('clip-suche'); s.value = '{text}'; s.dispatchEvent(new Event('input')); }})()")
            schau("Suche " + text)
        self.sende(clips=self.clips[:1])
        schau("Suche mit einem Clip")
        self.js("(() => { const s = document.getElementById('clip-suche'); s.value = ''; s.dispatchEvent(new Event('input')); })()")
        self.sende(clips=self.clips)
        schau("Übersicht")
        self.sende(clips=[{**c, "stern": i == 1} for i, c in enumerate(self.clips)])
        knopf("Nur Sterne")
        schau("Nur Sterne")
        self.js("(() => { const s = document.getElementById('clip-suche'); s.value = 'nichts'; s.dispatchEvent(new Event('input')); })()")
        schau("Nur Sterne, nichts gefunden")
        self.js("(() => { const s = document.getElementById('clip-suche'); s.value = ''; s.dispatchEvent(new Event('input')); })()")
        self.sende(clips=self.clips)
        schau("Nur Sterne, keine da")
        knopf("Nur Sterne")
        self.js("document.querySelector('.punkte').click()")
        schau("Menü")
        knopf("Umbenennen", ".menue")
        schau("Umbenennen")
        self.taste("document.querySelector('.umbenennen input')", "Escape")
        self.taste("document.querySelector('.vorschau')", "Delete")
        schau("Frage")
        knopf("Abbrechen", "dialog")
        knopf("Auswählen")
        knopf("Alle auswählen")
        schau("Auswahl")
        knopf("In den Papierkorb", ".wahlleiste")
        schau("Frage nach vielen")
        knopf("Abbrechen", "dialog")
        knopf("Zusammenfügen", ".wahlleiste")
        schau("Zusammenfügen")
        self.js("document.querySelector('.pfeil:enabled').click()")
        schau("Zusammenfügen umgestellt")
        knopf("Zusammenfügen", ".verbinden")
        for zustand in ("wartet", "laeuft", "fertig", "fehler", "abgebrochen"):
            self.sende(verbund={"zustand": zustand, "anteil": 0.42, "text": "x", "ergebnis": "/x"})
            schau("Verbund " + zustand)
            if zustand == "laeuft":
                self.js("(App.empfange({ typ: 'stand', clips: App.stand.clips.slice(0, 5) }), document.querySelector('.titelzeile.mit-wahl .b:not([hidden])').click())")
                knopf("Alle auswählen")
                knopf("Zusammenfügen", ".wahlleiste")
                schau("Verbund läuft noch")
                knopf("Fertig", ".wahlleiste")
                self.sende(clips=self.clips)
        self.sende(verbund=None)
        for zustand in ("wartet", "laeuft", "fertig", "fehler"):
            self.sende(klein={"pfad": self.pfad, "name": "x1", "zustand": zustand, "anteil": 0.42, "text": "x"})
            schau("Klein " + zustand)
        self.sende(klein=None)

        self.js(f"App.empfange({json.dumps({'typ': 'oeffne', 'pfad': self.pfad})})")
        self.js("document.querySelector('#seite-clips video').dispatchEvent(new Event('error'))")
        schau("Abspielen")
        knopf("Mehr")
        schau("Abspielen Menü")

        self.js("App.gehe('clips'); App.bearbeite('/c/fehlt.mp4')")
        schau("Bearbeiten lädt")
        self.js(f"App.bearbeite({json.dumps(self.pfad)}); window.V = document.querySelector('#seite-bearbeiten video')")
        self.warte("V.readyState >= 2")
        for name in ("text", "stueck", "ton", "ausgabe", "bild"):
            self.js(f"document.getElementById('reiter-{name}').click()")
            schau("Bearbeiten " + name)
        self.js("V.dispatchEvent(new Event('error'))")
        knopf("Teilen")
        schau("Teilen am Rand")
        def zeiger(sekunden: float) -> None:
            self.js(f"V.currentTime = {sekunden}")
            self.warte(f"!V.seeking && Math.abs(parseFloat(document.querySelector('.zeiger').style.left) - {sekunden / 6 * 100}) < 0.1")
        zeiger(2)
        knopf("Teilen")
        schau("Bearbeiten geteilt")
        knopf("Entfernen")
        schau("Bearbeiten entfernt")
        zeiger(4)
        knopf("Teilen")
        schau("Bearbeiten zwei entfernt")
        zeiger(1)
        schau("Bearbeiten letztes Stück")
        self.js("for (let i = 0; i < 9; i++) document.querySelectorAll('#seite-bearbeiten .griff')[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'PageDown', cancelable: true }));"
                " for (let i = 0; i < 25; i++) document.querySelectorAll('#seite-bearbeiten .griff')[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', cancelable: true }))")
        self.warte("!V.seeking")
        zeiger(5)
        knopf("Teilen")
        schau("Teilen außerhalb")
        for _ in range(8):
            self.js("document.getElementById('reiter-text').click()")
            knopf("Text hinzufügen")
        schau("Bearbeiten Text")
        self.js("Editor.aendere(() => { Editor.wahl().texte[0].text = ' '; })")
        schau("Bearbeiten leerer Text")
        self.js("Editor.aendere(() => { Editor.wahl().texte = []; })")
        self.js("V.dispatchEvent(new Event('play'))")
        schau("Abspielen beim Bearbeiten")
        self.js("V.dispatchEvent(new Event('pause'))")
        self.js("document.getElementById('reiter-ausgabe').click()")
        knopf("Weitere Formate")
        for wert in self.js("[...document.querySelectorAll('#seite-bearbeiten [data-wert]')].map((k) => k.dataset.wert)"):
            self.js(f"document.querySelector('#seite-bearbeiten [data-wert=\"{wert}\"]').click()")
            schau("Bearbeiten " + wert)
        self.js("document.querySelector('#seite-bearbeiten [data-wert=\"mp4\"]').click()")
        for mb in (10, 0):
            self.js(f"document.querySelector('#tafel-ausgabe [data-wert=\"{mb}\"]').click()")
            schau(f"Bearbeiten {mb} MB")
        self.js("document.querySelector('#seite-bearbeiten .schalter').click()")
        for wert, hoch in (("quadrat", False), ("klassisch", True)):
            if hoch:  # wie bei einem Video vom Handy, dann geht es nach oben und unten
                self.js("Object.defineProperty(V, 'videoWidth', { value: 90, configurable: true }); Object.defineProperty(V, 'videoHeight', { value: 160, configurable: true })")
            self.js(f"document.querySelector('#seite-bearbeiten [data-wert=\"{wert}\"]').click()")
            for lage in (50, 20, 70):
                self.js(f"(() => {{ const r = document.querySelector('.lage input'); r.value = {lage}; r.dispatchEvent(new Event('input')); }})()")
                schau(f"Ausschnitt {wert} {lage}")
        self.js("delete V.videoWidth; delete V.videoHeight; document.querySelector('#seite-bearbeiten [data-wert=\"original\"]').click()")
        for n in (0, 50, 150):
            self.js(f"(() => {{ const r = document.querySelector('#seite-bearbeiten .lautschild input'); r.value = {n}; r.dispatchEvent(new Event('input')); }})()")
            schau(f"Lautstärke {n}")
        zeiger(1)  # in ein Stück, das bleibt
        for i, n in ((0, 0), (0, 120), (1, 2), (1, 1)):
            self.js(f"(() => {{ const r = document.querySelectorAll('.stueckort input')[{i}]; r.value = {n}; r.dispatchEvent(new Event('input')); }})()")
            schau(f"Stück {i} {n}")
        self.sende(clips=[{**c, "einzeln": True} for c in self.clips])
        self.js(f"App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)})")
        for paar in ((100, 100), (150, 0), (0, 150)):
            self.js(f"{json.dumps(paar)}.forEach((n, i) => {{ const r = document.querySelectorAll('.lautschild input')[i + 1]; r.value = n; r.dispatchEvent(new Event('input')); }})")
            schau(f"Computerton und Mikrofon {paar}")
        for zustand in ("wartet", "laeuft", "fertig", "fehler"):
            for pfad in (self.pfad, "/c/1.mkv"):
                self.sende(schnitt={"pfad": pfad, "zustand": zustand, "anteil": 0.4, "text": "x", "ergebnis": "/x" if zustand == "fertig" else None})
                schau("Speichern " + zustand)

        self.js("App.gehe('umwandeln')")
        schau("Umwandeln leer")
        for dauer in (6, 100, 400, 5000):
            self.sende(dateien=[{"id": f"d{i}", "name": f"x{i}", "art": "ton" if i == 5 else "video", "dauer": dauer, "bytes": 9e9, "zustand": z, "anteil": 0.6,
                                 "text": "x" if z in ("fertig", "fehler") else "", "ergebnis": "/x" if z == "fertig" else None}
                                for i, z in enumerate(("bereit", "wartet", "laeuft", "fertig", "fehler", "bereit", "abgebrochen"))])
            for mb in (0, 10, 50):
                self.js(f"document.querySelector('.um-groesse [data-wert=\"{mb}\"]').click()")
                schau("Umwandeln" if (dauer, mb) == (100, 10) else f"Umwandeln {dauer} {mb}")
        for wert in (*self.js("[...document.querySelectorAll('.um-video button, .um-ton button')].map((k) => k.dataset.wert)"), "mp4", "klein", "beste"):
            self.js(f"document.querySelector('#seite-umwandeln [data-wert=\"{wert}\"]').click()")
            schau("Umwandeln " + wert)
        self.sende(dateien=[{"id": "d9", "name": "x", "art": "video", "dauer": 6, "bytes": 9, "zustand": "bereit", "anteil": 0, "text": "", "ergebnis": None}])
        schau("Umwandeln eine Datei")

        self.js("App.gehe('einstellungen'); document.getElementById('e-mehr-knopf').click()")
        self.sende(autostart=False, mikrofone=[{"id": "a", "name": "x"}], platz={"frei": 90 * 1024 ** 3, "wenig": False, "puffer_frei": None},
                   monitore=[{"name": "x1", "haupt": True, "breite": 2560, "hoehe": 1440}, {"name": "x2", "haupt": False, "breite": 1920, "hoehe": 1080}])
        self.stelle(mikrofon=True)
        schau("Einstellungen")
        self.sende(menue=False)  # Linux: anderer Name für den Autostart, dazu das Anwendungsmenü
        for filter_ in (True, False):
            self.sende(rauschfilter=filter_)
            schau(f"Einstellungen, Rauschfilter {filter_}")
        for zustand in ("bereit", "sucht", "aktuell", "neu", "woanders", "leer", "offline", "stumm"):  # Suche nach Updates
            self.sende(update={"zustand": zustand, "version": "1"})
            schau("Update " + zustand)
        self.sende(platz={"frei": 3 * 1024 ** 3, "wenig": True, "puffer_frei": 2 * 1024 ** 3}, tasten={"taste_clip": "x"}, mikrofone=[])
        self.stelle(laenge=300, quelle="bildschirm:x9", mikrofon=True, mikrofon_geraet="weg")
        schau("Einstellungen mit Meldungen")
        self.stelle(mitschneiden="vollbild")
        schau("Nur im Vollbild")
        self.sende(mikrofone=[{"id": "a", "name": "x"}])
        for quelle, bereich in (("fenster", None), ("bereich", None), ("bereich", [10, 20, 640, 480])):
            self.stelle(quelle=quelle, bereich=bereich, mikrofon=True, mikrofon_geraet="weg")
            schau(f"Einstellungen {quelle} {bereich}")
        self.sende(mikrofone=None)
        schau("Einstellungen ohne Mikrofonliste")
        self.stelle(taste_bild="Strg+Alt+Umschalt+Bild auf")
        schau("Taste für Bilder")
        for laenge2 in (15, 300):
            self.stelle(taste_clip2="Strg+Alt+Umschalt+Bild auf", laenge2=laenge2)
            schau(f"Zweiter Clip {laenge2}")
        self.stelle()
        feld = "document.getElementById('e-taste_clip')"
        self.js(f"{feld}.click()")
        schau("Taste gesucht")
        for taste, zusatz in (("ö", {}), ("r", {}), ("F10", {"ctrlKey": True, "shiftKey": True}), ("F10", {"modifierAltGraph": True})):
            self.taste(feld, taste, **zusatz)
            schau(f"Taste {taste} {zusatz}")
        self.taste(feld, "Escape")
        for name in ("Strg+Alt+Pos1", "Druck", "Rollen", "Strg+Einfg", "Alt+Entf", "Alt+Ende", "Alt+Bild auf", "Alt+Bild ab", "Super+Ende"):
            self.stelle(taste_clip=name)
            schau("Taste " + name)

    def test_alles_laeuft_durch_die_uebersetzung(self) -> None:
        nummer = self.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=KLAMMERN)["identifier"]
        self.addCleanup(lambda: self.c.rufe("Page.removeScriptToEvaluateOnNewDocument", identifier=nummer))
        self.lade()
        gesehen: set[str] = set()

        def schau(name: str) -> None:
            for text in self.js(TEXTE):
                rest, vorher = text, ""
                while rest != vorher:
                    gesehen.update(re.findall(r"⟦([^⟦⟧]*)⟧", rest))
                    vorher, rest = rest, re.sub(r"⟦[^⟦⟧]*⟧", " ", rest)
                self.assertNotIn("OHNE ÜBERSETZUNG", text, name)
                self.assertIsNone(re.search(r"[^\W\d_]", NEUTRAL.sub("", rest)), f"{name}: {text}")
        self.reise(schau)
        # Die Reise ist nur so viel wert, wie sie sieht: Fast jeder Satz der Tabelle muss einmal dagewesen sein
        muster = {satz: re.compile(re.sub(r"\\\{\w+\\\}", ".*", re.escape(englisch)), re.S)
                  for satz, englisch in ZEILE.findall((basis.UI / "englisch.js").read_text(encoding="utf-8").split("Object.assign")[0])}
        fehlt = {satz for satz, m in muster.items() if not any(m.fullmatch(g) for g in gesehen)}
        self.assertLessEqual(fehlt, {
            "Marke am Bildschirmrand", "Clipsel läuft weiter, wenn du dieses Fenster schließt. Ein Klick auf die Marke öffnet es wieder.",  # nur Linux
            "Diese Taste braucht zusätzlich Strg, Alt oder Super.",  # auch nur dort
            "Mehr als {n} Stücke gehen nicht.", "Das sind zu viele auf einmal. Höchstens {n} Clips gehen zusammen.",
            "Höchstens {n} Clips lassen sich zusammenfügen.", "Diese Clips sind nicht mehr da.",
            "Der Clip ist nicht mehr im Ordner.", "Hineinziehen geht hier nicht. Klicke auf die Fläche und wähle die Dateien aus."})

    def test_keine_deutschen_reste_und_kein_enger_knopf(self) -> None:
        bilder = os.environ.get("CLIPSEL_BILDER")
        for anhang in ("#en", "#de"):
            for breite in (1360, 900):
                self.breite(breite)
                self.lade(anhang)

                def schau(name: str) -> None:
                    if anhang == "#en":
                        for text in self.js(TEXTE):
                            self.assertIsNone(DEUTSCH.search(text), f"{name}: {text}")
                    self.assertEqual(self.js(ENGE), [], f"{anhang} {name} bei {breite}")
                    self.assertLessEqual(self.js("document.documentElement.scrollWidth"), breite, name)
                    if bilder:
                        daten = self.c.rufe("Page.captureScreenshot", captureBeyondViewport=not self.js("!!document.querySelector('.menue')"))["data"]
                        (Path(bilder) / f"{re.sub(r'[^-\w ]', '_', name)} {breite} {anhang[1:]}.png").write_bytes(base64.b64decode(daten))
                self.reise(schau)

    def test_zahlen_und_tasten(self) -> None:
        for anhang, sprache, teile in (("", "de", ["12 Clips · 17,6 GB", "Letzte 30 s speichern", "6,0 s", "0,5×", "Strg + Umschalt + F10", "3,1 GB"]),
                                       ("#en", "en", ["12 clips · 17.6 GB", "Save last 30 s", "6.0 s", "0.5×", "Ctrl + Shift + F10", "3.1 GB"])):
            with self.subTest(anhang=anhang):
                self.lade(anhang)
                self.stelle(laenge=30)
                self.sende(clips=self.clips)
                self.assertEqual(self.js("document.documentElement.lang"), sprache)
                self.js(f"App.bearbeite({json.dumps(self.pfad)})")
                self.assertEqual(self.js("[document.querySelector('.anzahl').textContent.replace('\\u00a0', ' '), document.getElementById('knopf-clip').textContent,"
                                         " document.querySelector('.auswahldauer').textContent, document.querySelector('[data-wert=\"0.5\"]').textContent,"
                                         " document.getElementById('e-taste_aufnahme').textContent]"), teile[:-1])
                self.stelle(laenge=300)
                self.assertIn(teile[-1], self.js("document.getElementById('e-qualitaet-platz').textContent"))
        # Gesendet wird die Taste immer so, wie Python sie speichert
        self.js("App.gehe('einstellungen'); document.getElementById('e-taste_clip').click(); window.__gesendet = []")
        self.taste("document.getElementById('e-taste_clip')", "Home", ctrlKey=True, shiftKey=True)
        self.assertEqual(self.js("__gesendet[0]"), {"typ": "setze", "name": "taste_clip", "wert": "Strg+Umschalt+Pos1"})

    def test_platzhalter_und_unbekannte_saetze(self) -> None:
        self.lade()
        self.assertEqual(self.js("[t('{name} öffnen', { name: '{n} $& <b>' }), t('Gibt es nicht {x}', { x: 1 }), t('{fehlt}')]"),
                         ["Open {n} $& <b>", "Gibt es nicht 1", "{fehlt}"])
        self.assertEqual(self.js("t('In den Papierkorb')"), "Move to Recycle Bin")

    def test_papierkorb_unter_linux(self) -> None:
        self.lade()
        text = json.dumps((basis.UI / "englisch.js").read_text(encoding="utf-8"))
        self.assertEqual(self.js(f"(() => {{ const kanal = chrome.webview; delete chrome.webview; (0, eval)({text}); chrome.webview = kanal; return t('In den Papierkorb'); }})()"),
                         "Move to trash")

    def test_wechsel_landet_wieder_bei_der_auswahl(self) -> None:
        self.lade("#de")
        self.stelle(willkommen_gezeigt=False)
        self.sende(clips=[])
        self.js("App.gehe('einstellungen'); window.F = document.getElementById('e-sprache'); window.__gesendet = []")
        self.assertEqual(self.js("[...F.options].map((o) => [o.value, o.textContent])"), [["auto", "Automatisch"], ["de", "Deutsch"], ["en", "English"]])
        self.js("F.value = 'en'; void F.dispatchEvent(new Event('change'))")
        self.assertEqual(self.js("[F.value, __gesendet]"), ["auto", [{"typ": "setze", "name": "sprache", "wert": "en"}]])
        self.js("window.alt = true; location.hash = '#en'")  # nur der Anhang ist neu: Die Seite lädt sich selbst
        self.warte("window.alt === undefined")
        self.fertig()
        self.stelle(sprache="en")
        self.sende(clips=[])
        # „bereit“ zuerst, sonst schaltete Python den Pegel gleich wieder ab
        self.assertEqual(self.js("__gesendet"), [{"typ": "bereit"}, {"typ": "einstellungen_offen", "an": True}, {"typ": "info"}])
        self.assertEqual(self.js("[document.documentElement.lang, document.activeElement.id, document.activeElement.value, document.getElementById('seite-einstellungen').hidden]"),
                         ["en", "e-sprache", "en", False])
        self.js("App.gehe('clips')")
        self.assertEqual(self.js("document.querySelector('.willkommen').checkVisibility() && document.querySelector('.willkommen h2').textContent"), "Welcome to Clipsel")
        # Danach beginnt ein Neuladen wieder vorn, und die Begrüßung ist vorbei
        self.js("window.alt = true; location.reload()")
        self.warte("window.alt === undefined")
        self.fertig()
        self.stelle(sprache="en")
        self.sende(clips=[])
        self.assertEqual(self.js("[document.getElementById('seite-clips').hidden, document.querySelector('.willkommen').hidden, __gesendet.length]"), [False, True, 1])


if __name__ == "__main__":
    unittest.main()
