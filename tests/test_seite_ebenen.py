"""Text im Bild auf der Seite „Bearbeiten“ in Chromium, bis zum Vergleich der Vorschau mit dem fertigen Clip.

Mit CLIPSEL_BILDER=<Ordner> entstehen zusätzlich die verglichenen Bilder.
"""
import base64
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from clipping import ebenen, umwandler
from clipping.gemeinsam import pruefe_nachricht
from tests import test_seite_bearbeiten as basis

TASTEN = {"Escape": 27, "Delete": 46, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39, "ArrowDown": 40, "Enter": 13, " ": 32, "t": 84, "i": 73, "o": 79, "z": 90}


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class TextImBild(unittest.TestCase):
    js, warte, sende, breite, setUp, klick = (getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite", "setUp", "klick"))

    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        video = Path(cls.t.name) / "Ruhig.mp4"  # steht still: Die Vorschau und der Clip zeigen sicher dasselbe Bild
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "gradients=s=1280x720:r=10:d=6:c0=0x203040:c1=0x8090a0:x0=0:y0=0:x1=1280:y1=720:speed=0.00001",
                        "-vf", "scale=out_color_matrix=bt709,format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv",
                        "-c:v", "libx264", "-preset", "ultrafast", "-qp", "8", str(video)], check=True)
        cls.pfad = str(video)
        cls.clip = {"pfad": cls.pfad, "name": video.stem, "dauer": 6.03, "zeit": 0, "wann": "Heute, 14:02", "adresse": video.as_uri(), "bild": None, "ton": False}
        cls.c = basis.Chromium(str(Path(cls.t.name) / "profil"))
        cls.c.rufe("Page.enable")
        cls.c.rufe("Page.addScriptToEvaluateOnNewDocument", source=basis.KANAL)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.c.beende()
        cls.t.cleanup()

    def taste(self, name: str, zusatz: int = 0) -> None:
        text = {"Enter": "\r"}.get(name, name) if len(name) == 1 or name == "Enter" else ""
        for art in ("keyDown" if text and not zusatz & 2 else "rawKeyDown", "keyUp"):
            self.c.rufe("Input.dispatchKeyEvent", type=art, key=name, code=name, windowsVirtualKeyCode=TASTEN[name], modifiers=zusatz,
                        **({"text": text} if art == "keyDown" else {}))

    def tippe(self, text: str) -> None:
        self.c.rufe("Input.insertText", text=text)

    def maus(self, art: str, x: float, y: float, gedrueckt: bool = True) -> None:
        self.c.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left" if gedrueckt else "none", buttons=int(gedrueckt), clickCount=1)

    def texte(self) -> list[dict[str, Any]]:
        return self.js("Editor.wahl().texte")

    def ort(self, was: str) -> list[float]:
        return self.js(f"(() => {{ const r = $('{was}').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }})()")

    def springe(self, sekunden: float) -> None:
        self.js(f"$('video').currentTime = {sekunden}")
        self.warte(f"!$('video').seeking && Math.abs($('video').currentTime - {sekunden}) < 0.01")

    def nachricht(self, typ: str) -> dict[str, Any]:
        """Die letzte dieser Art, so wie Python sie annimmt."""
        geprueft = pruefe_nachricht(self.js(f"JSON.stringify(window.__gesendet.filter((n) => n.typ === '{typ}').pop())"))
        self.assertIsNotNone(geprueft)
        return geprueft[1]

    def test_hinzufuegen_und_tippen(self) -> None:
        self.js("Editor.zeigeReiter('text')")
        self.assertEqual(self.js("[...document.querySelectorAll('.text button')].filter((k) => k.checkVisibility()).map((k) => k.textContent)"), ["Text hinzufügen"])
        self.springe(2.04)
        self.klick("Text hinzufügen")
        self.assertEqual([(t["text"], t["x"], t["y"], t["von"], t["bis"]) for t in self.texte()], [("Dein Text", 0.5, 0.5, 20, 50)])
        self.tippe("Hallo")  # ersetzt den Vorschlag
        for taste in ("t", "i", "o", " ", "Enter"):
            self.taste(taste)
        self.assertEqual(self.texte()[0]["text"], "Hallotio \n")
        self.taste("Delete")
        self.taste("z", 2)
        self.assertEqual(len(self.texte()), 1)  # „Rückgängig“ der Seite hätte ihn entfernt
        self.assertEqual(self.js("[Editor.wahl().teile.length, Editor.wahl().anfang, $('video').paused]"), [1, 0, True])
        self.taste("Escape")
        self.assertEqual(self.js("[document.activeElement.className, $('.textfeld').checkVisibility(), document.getElementById('seite-bearbeiten').hidden]"), ["textgriff", False, False])

    def test_tippen_ist_ein_schritt(self) -> None:
        self.klick("Text hinzufügen")
        for text in ("E", "r", "wischt"):
            self.tippe(text)
        self.assertEqual(self.js("Editor.wahl().frueher.length"), 2)
        self.taste("Escape")
        self.taste("z", 2)
        self.assertEqual(self.texte()[0]["text"], "Dein Text")
        self.taste("z", 2)
        self.assertEqual(self.texte(), [])
        self.assertEqual(self.js("document.querySelectorAll('.textbild, .textbalken i').length"), 0)
        self.assertEqual(self.js("document.activeElement.className"), "schnitt")  # dort gelten die Tasten weiter

    def test_rueckgaengig_beim_tippen(self) -> None:
        """WebKitGTK kennt Strg+Z in Textfeldern nicht, deshalb macht es die Seite."""
        self.klick("Text hinzufügen")
        self.tippe("Hallo")
        self.taste("z", 2)
        self.assertEqual([t["text"] for t in self.texte()], ["Dein Text"])
        self.taste("z", 2 | 8)
        self.assertEqual([t["text"] for t in self.texte()], ["Hallo"])

    def test_flaechen_ohne_grafikkarte(self) -> None:
        """Sonst zeigt WebKitGTK einen größeren Text nicht wieder, wenn er einmal ausgeblendet war."""
        self.klick("Text hinzufügen")
        self.warte("$('.streifen canvas') !== null")
        for wo in (".textbild canvas", ".streifen canvas"):
            self.assertTrue(self.js(f"$('{wo}').getContext('2d').getContextAttributes().willReadFrequently"), wo)

    def test_tafeln_rollen_nicht_waagerecht(self) -> None:
        self.klick("Text hinzufügen")
        self.js("Editor.aendere(() => Object.assign(Editor.wahl(), { ausschnitt: 'hochkant', lage: 0.2 }))")
        for breite in (1360, 1100, 900, 840):
            self.breite(breite, 720)
            for name in ("bild", "text", "stueck", "ton", "ausgabe"):
                self.js(f"Editor.zeigeReiter('{name}')")
                with self.subTest(breite=breite, reiter=name):
                    self.assertEqual(self.js(f"(() => {{ const e = document.getElementById('tafel-{name}'); return e.scrollWidth - e.clientWidth; }})()"), 0)

    def test_stehendes_bild_nach_anderer_anordnung(self) -> None:
        """In WebKitGTK ist es dann weg, bis ein Sprung es zurückholt."""
        for stelle in (2.5, 6.0):
            self.breite(1000)
            self.springe(stelle)
            self.js("window.__spruenge = 0; $('video').addEventListener('seeking', () => { window.__spruenge += 1; }, { once: true })")
            self.breite(800)
            self.warte("window.__spruenge === 1 && !$('video').seeking")
            self.assertAlmostEqual(self.js("$('video').currentTime"), stelle, delta=0.001)

    def test_am_ende_bleibt_die_stelle(self) -> None:
        """WebKitGTK meldet „ended“ auch nach einem Sprung im Stand."""
        self.springe(5.9)
        self.js("$('video').dispatchEvent(new Event('ended'))")
        self.assertAlmostEqual(self.js("$('video').currentTime"), 5.9, places=2)

    def test_leerer_text_verschwindet(self) -> None:
        self.klick("Text hinzufügen")
        self.taste("Delete")
        self.assertEqual(self.texte()[0]["text"], "")
        self.klick("Neuen Clip speichern")
        self.assertNotIn("texte", self.nachricht("schneiden"))
        self.taste("Escape")
        self.assertEqual(self.texte(), [])

    def test_ziehen_rasten_pfeiltasten(self) -> None:
        self.klick("Text hinzufügen")
        self.taste("Escape")
        x, y, b, h = self.ort(".textbild")
        bx, by, bb, bh = self.ort(".textrahmen")
        mitte = x + b / 2, y + h / 2

        def ziehe(dx: float, dy: float, los: bool = True) -> list[float]:
            self.maus("mousePressed", *mitte)
            for teil in (0.5, 1):
                self.maus("mouseMoved", mitte[0] + dx * teil, mitte[1] + dy * teil)
            linien = self.js("$('.textrahmen').className.split(' ').slice(1)")
            self.maus("mouseReleased", mitte[0] + dx, mitte[1] + dy)
            t = self.texte()[0]
            self.taste("z", 2)  # ein Zug ist ein Schritt
            self.assertEqual([self.texte()[0][n] for n in "xy"], [0.5, 0.5])
            return [round(t["x"], 2), round(t["y"], 2), linien]
        self.assertEqual(ziehe(100, 60), [round(0.5 + 100 / bb, 2), round(0.5 + 60 / bh, 2), []])
        self.assertEqual(ziehe(100, 4), [round(0.5 + 100 / bb, 2), 0.5, ["mitte-y"]])
        self.assertEqual(ziehe(-5, 60), [0.5, round(0.5 + 60 / bh, 2), ["mitte-x"]])
        rand = 0.04 * bh  # von der kürzeren Seite
        self.assertEqual(ziehe(0, bh / 2 - h / 2 - rand - 5), [0.5, round(1 - 0.04 - h / 2 / bh, 2), ["mitte-x"]])
        self.assertEqual(ziehe(-900, 900)[:2], [round(b / 2 / bb, 2), round(1 - h / 2 / bh, 2)])  # nie aus dem Bild
        self.js("$('.textgriff').focus()")
        self.taste("ArrowRight")
        self.taste("ArrowUp", 8)
        self.assertEqual([self.texte()[0][n] for n in "xy"], [round(0.5 + 0.005 * 9 / 16, 4), 0.45])
        self.assertTrue(self.js("$('video').paused"))
        self.maus("mousePressed", *mitte)
        self.maus("mouseReleased", *mitte)
        self.assertEqual(self.js("document.activeElement.className"), "textfeld")
        self.taste("Escape")
        self.taste("Delete")
        self.assertEqual((self.texte(), self.js("Editor.wahl().teile.some((s) => s.weg)")), ([], False))

    def test_zeiten(self) -> None:
        self.springe(1)
        self.klick("Text hinzufügen")
        self.springe(2.34)
        self.klick("Ab hier")
        self.assertEqual((self.texte()[0]["von"], self.texte()[0]["bis"]), (23, 40))
        self.assertTrue(self.js("$('.textbild').checkVisibility()"))
        self.springe(3.5)
        self.klick("Bis hier")
        self.assertEqual((self.texte()[0]["von"], self.texte()[0]["bis"]), (23, 35))
        self.taste("Escape")
        self.warte("!$('.textbild').checkVisibility()")
        self.springe(5)
        self.klick("Ab hier")  # hinter dem Ende: Die Länge bleibt, soweit Platz ist
        self.assertEqual((self.texte()[0]["von"], self.texte()[0]["bis"]), (50, 60))
        self.springe(6.0)
        self.assertTrue(self.js("$('.textbild').checkVisibility()"))  # bis zum Schluss auch auf dem letzten Bild
        self.springe(1)
        self.klick("Bis hier")
        self.assertEqual((self.texte()[0]["von"], self.texte()[0]["bis"]), (0, 10))
        balken = self.js("(() => { const r = $('.textbalken i').getBoundingClientRect(), s = $('.spur').getBoundingClientRect(); return [(r.x - s.x) / s.width, r.width / s.width]; })()")
        self.assertAlmostEqual(balken[0], 0, places=2)
        self.assertAlmostEqual(balken[1], 1 / 6, places=2)
        x, y, b, h = self.ort(".spur")  # der Balken lässt Klicks durch
        for art in ("mousePressed", "mouseReleased"):
            self.maus(art, x + b * 0.1, y + h - 6)
        self.warte("Math.abs($('video').currentTime - 0.6) < 0.05")

    def test_aussehen_und_liste(self) -> None:
        self.klick("Text hinzufügen")
        self.js("$('.textfarben button:nth-child(2)').click(); $('.textgrund .schalter').click();"
                "(() => { const r = $('.textgroesse input'); r.value = 15; r.dispatchEvent(new Event('input')); })()")
        for _ in range(8):
            self.klick("Text hinzufügen")
        texte = self.texte()
        self.assertEqual(len(texte), 8)
        self.assertEqual({(t["farbe"], t["grund"], t["groesse"]) for t in texte}, {("#ffd23f", True, 15)})
        self.assertNotEqual(texte[0]["y"], texte[1]["y"])
        self.assertEqual(self.js("[knopf('Text hinzufügen').disabled, knopf('Text hinzufügen').title]"), [True, "Mehr als 8 Texte gehen nicht."])
        self.assertEqual(len(ebenen.lies(self.nachricht_nach("Neuen Clip speichern")["texte"])), 8)
        self.js("document.querySelectorAll('.textliste .b')[0].click()")
        self.klick("Text entfernen")
        self.assertEqual(self.js("[Editor.wahl().texte.length, document.querySelectorAll('.textbild').length, document.querySelectorAll('.textliste .b').length]"), [7, 7, 7])
        self.js("Editor.aendere(() => { Editor.wahl().format = 'mp3'; })")
        self.assertFalse(self.js("$('.textrahmen').checkVisibility()"))
        self.assertNotIn("texte", self.nachricht_nach("Neuen Clip speichern"))

    def nachricht_nach(self, knopf: str) -> dict[str, Any]:
        self.sende(schnitt=None)  # gibt die Knöpfe wieder frei
        self.klick(knopf)
        return self.nachricht("standbild" if knopf == "Bild speichern" else "schneiden")

    def test_bleibt_gemerkt_ohne_png(self) -> None:
        self.klick("Text hinzufügen")
        self.tippe("Bleibt")
        self.js("App.gehe('clips')")
        gemerkt = self.js("sessionStorage.getItem('schnitte')")
        self.assertIn("Bleibt", gemerkt)
        self.assertNotIn("iVBOR", gemerkt)
        self.js(f"App.bearbeite({json.dumps(self.pfad)})")
        self.warte("$('.textbild') && $('.textbild').checkVisibility()")
        self.assertEqual(self.js("[Editor.wahl().texte.length, $('.textfeld').checkVisibility()]"), [1, False])

    def test_speichern_wartet_auf_das_bild(self) -> None:
        """Solange das Video sein Maß nicht kennt, ließe sich der Text nicht malen und fehlte still im neuen Clip."""
        self.js("knopf('Text hinzufügen').click()")
        gesperrt = self.js(f"(() => {{ App.gehe('clips'); App.bearbeite({json.dumps(self.pfad)}); __gesendet = [];"
                           " const k = ['Neuen Clip speichern', 'Bild speichern'].map(knopf), aus = k.map((x) => x.disabled);"
                           " k.forEach((x) => x.click()); return [$('video').readyState, aus, __gesendet.filter((n) => ['schneiden', 'standbild'].includes(n.typ)).length]; })()")
        self.assertEqual(gesperrt, [0, [True, True], 0])
        self.warte("!knopf('Neuen Clip speichern').disabled && !knopf('Bild speichern').disabled")
        self.assertEqual(len(self.js("(() => { knopf('Neuen Clip speichern').click(); return __gesendet.find((n) => n.typ === 'schneiden').texte; })()")), 1)

    def test_standbild_nur_was_zu_sehen_ist(self) -> None:
        self.klick("Text hinzufügen")
        self.springe(2)
        self.klick("Text hinzufügen")
        self.springe(1)
        self.assertEqual(len(self.nachricht_nach("Bild speichern")["texte"]), 1)
        self.springe(5.5)
        self.assertNotIn("texte", self.nachricht_nach("Bild speichern"))

    def vergleiche(self, name: str, hoechstens: float, **wahl: Any) -> None:
        """Bild der Vorschau gegen das Standbild und ein Bild aus dem fertigen Clip, im Mittel je Farbwert."""
        self.js(f"Editor.aendere(() => Object.assign(Editor.wahl(), {json.dumps(wahl)}))")
        self.springe(1)
        self.js("document.activeElement.blur()")
        self.maus("mouseMoved", 2, 2, False)
        x, y, b, h = self.ort(".textrahmen")
        x, y, b, h = round(x) + 2, round(y) + 2, int(b) - 4, int(h) - 4  # am Rand teilen sich Bild und Bühne einen Bildpunkt
        self.warte("new Promise((f) => requestAnimationFrame(() => requestAnimationFrame(() => f(true))))")
        bild = self.c.rufe("Page.captureScreenshot", format="png", clip={"x": x, "y": y, "width": b, "height": h, "scale": 1})["data"]
        ordner = Path(basis.BILDER or self.t.name)
        vorschau = ordner / f"ebenen-{name}-vorschau.png"
        vorschau.write_bytes(base64.b64decode(bild))
        n, standbild = self.nachricht_nach("Neuen Clip speichern"), self.nachricht_nach("Bild speichern")
        fertig: list[Any] = []
        u = umwandler.Umwandler(lambda art, d: fertig.append((art, d)) if art != "laeuft" else None)
        gemeinsam = {"quelle": Path(self.pfad), "ordner": ordner, "stamm": f"ebenen-{name}", "ausschnitt": n["ausschnitt"]}
        u.starte(umwandler.Auftrag(id="a", format=n["format"], qualitaet="beste", anfang=n["anfang"], ende=n["ende"], texte=ebenen.lies(n["texte"]), **gemeinsam))
        u.halte_fest(umwandler.Auftrag(id="b", format="png", anfang=standbild["zeit"], texte=ebenen.lies(standbild["texte"]), **gemeinsam))
        ende = time.monotonic() + 60
        while len(fertig) < 2 and time.monotonic() < ende:
            time.sleep(0.05)
        u.beende()
        self.assertEqual([art for art, _ in fertig], ["fertig"] * 2)

        def roh(pfad: Path, filter_: str = "null", *vorn: str) -> bytes:
            return subprocess.run(["ffmpeg", "-v", "error", *vorn, "-i", str(pfad), "-frames:v", "1", "-vf", filter_, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                  check=True, capture_output=True).stdout
        # Die Vorschau liegt auf Bruchteilen von Bildpunkten. Verkleinert zählt nicht mehr, wie jede Kante geglättet ist
        grob = f"scale={b // 3}:{h // 3}:flags=area"
        soll = roh(vorschau, grob)
        for _, d in fertig:
            sprung = [] if d["pfad"].suffix == ".png" else ["-ss", "1"]
            ganz_b, ganz_h = b + 4, h + 4
            ist = roh(d["pfad"], f"scale={ganz_b}:{ganz_h}:flags=area,crop={b}:{h}:2:2,{grob}", *sprung)
            self.assertEqual(len(ist), len(soll))
            abstand = sum(abs(p - q) for p, q in zip(ist, soll)) / len(soll)
            self.assertLess(abstand, hoechstens, d["pfad"].name)

    def test_vorschau_gleicht_dem_ergebnis(self) -> None:
        texte = [{"text": "Erwischt! Äg 😂", "groesse": 14, "farbe": "#ffffff", "grund": False, "x": 0.5, "y": 0.2, "von": 0, "bis": 30},
                 {"text": "Roter Text\nauf zwei Zeilen", "groesse": 9, "farbe": "#ff5a4d", "grund": True, "x": 0.3, "y": 0.7, "von": 0, "bis": 30},
                 {"text": "nicht mehr zu sehen", "groesse": 24, "farbe": "#6ee787", "grund": True, "x": 0.5, "y": 0.5, "von": 0, "bis": 8}]
        lang = [{**texte[1], "text": "Ein langer Text, der umbrochen wird, mit Donaudampfschifffahrtsgesellschaftskapitänsmütze " * 2, "x": 0.5, "y": 0.5}]
        self.vergleiche("quer", 4, texte=texte)
        self.vergleiche("hochkant", 4, texte=texte, ausschnitt="hochkant")
        self.vergleiche("lang", 8, texte=lang, ausschnitt="hochkant")
        self.vergleiche("gif", 4, texte=texte, ausschnitt="original", format="gif")
        # Gegenprobe: Ein um ein Hundertstel verschobener Text fiele auf
        self.js("Editor.haken.senden.push(() => { const n = window.__texte(); for (const e of n.texte) e.x += 0.01; return n; });"
                "window.__texte = Editor.haken.senden.find((tu) => tu([]).texte)")
        with self.assertRaises(AssertionError):
            self.vergleiche("daneben", 4, texte=texte, format="mp4")
