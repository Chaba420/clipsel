"""Aufbau des Editors: Bühne, Reiter, Werkzeugzeile und Zeitleiste, dazu die Tasten und das Wiederholen."""
import json
import time
import unittest

from tests import test_seite_bearbeiten as basis

ENTF, LEER, ESC = ("Delete", 46), (" ", 32), ("Escape", 27)


@unittest.skipUnless(basis.sys.platform != "win32" and basis.CHROME and basis.shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Aufbau(unittest.TestCase):
    setUpClass = classmethod(basis.Bearbeiten.setUpClass.__func__)
    tearDownClass = classmethod(basis.Bearbeiten.tearDownClass.__func__)
    (js, warte, sende, breite, setUp, klick, taste, druecke, bei, stuecke, schnitt, frei, reiter, zug, kante, maus, verlasse_und_oeffne) = (
        getattr(basis.Bearbeiten, n) for n in ("js", "warte", "sende", "breite", "setUp", "klick", "taste", "druecke", "bei", "stuecke", "schnitt", "frei",
                                               "reiter", "zug", "kante", "maus", "verlasse_und_oeffne"))

    def mausklick(self, waehler: str) -> None:
        self.maus(tuple(self.js(f"(() => {{ const r = {waehler}.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }})()")))

    def strg(self, name: str, nummer: int, umschalt: bool = False) -> None:
        self.druecke(name, nummer, modifiers=10 if umschalt else 2)

    def kasten(self, waehler: str) -> list[float]:
        return self.js(f"(() => {{ const r = $({json.dumps(waehler)}).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }})()")

    def test_alles_ohne_rollen(self) -> None:
        fertig = {"pfad": self.pfad, "zustand": "fertig", "anteil": 1, "text": "Gespeichert als „Aussicht am Gipfel (bearbeitet 2).mp4“.", "ergebnis": "/x.mp4"}
        for breite, hoehe, buehne, spalte in ((1360, 860, (976, 519), 300), (900, 700, (560, 300), 268), (1920, 1080, (1400, 700), 300)):
            for schnitt in (None, {**fertig, "zustand": "laeuft", "anteil": 0.4}, fertig):
                with self.subTest(breite=breite, schnitt=schnitt and schnitt["zustand"]):
                    self.breite(breite, hoehe)
                    self.sende(schnitt=schnitt)
                    for name in ("bild", "text", "stueck", "ton", "ausgabe"):
                        self.reiter(name)
                        self.assertEqual(self.js("[document.documentElement.scrollHeight <= innerHeight, document.documentElement.scrollWidth <= innerWidth]"), [True, True], name)
                        tafel, speichern, wahlen = (self.kasten(w) for w in (f"#tafel-{name}", ".speichern", ".wahlen"))
                        self.assertLessEqual(tafel[3], speichern[1], name)
                        self.assertLessEqual(speichern[3], wahlen[3] + 0.5, name)
                        self.assertGreater(tafel[3] - tafel[1], 90, name)
                    b, w, z = self.kasten(".vorschaubuehne"), self.kasten(".werkzeuge"), self.kasten(".bahn")
                    self.assertGreaterEqual((b[2] - b[0], b[3] - b[1]), buehne)
                    self.assertGreaterEqual(b[3] - b[1], buehne[1])
                    self.assertEqual([wahlen[2] - wahlen[0], wahlen[1], wahlen[3]], [spalte, b[1], b[3]])
                    self.assertEqual([w[0], w[2], z[0], z[2]], [28, breite - 28] * 2)  # über die ganze Breite
                    self.assertTrue(b[3] <= w[1] and w[3] <= z[1])
                    self.assertEqual(z[3] - z[1], 120)

    def test_speichern_deckt_die_zeitleiste_ganz_ab(self) -> None:
        # Im schmalen Fenster klebt Speichern über der Zeitleiste, die an jeder Seite 12 px breiter ist als die Seite
        self.breite(800, 600)
        self.assertEqual(self.js("getComputedStyle($('.speichern')).position"), "sticky")
        oben = self.js("(() => { const b = $('.bahn').getBoundingClientRect(), s = $('.speichern').getBoundingClientRect();"
                       " scrollBy({ top: b.top + b.height / 2 - s.top - s.height / 2, behavior: 'instant' }); return [b.height, s.height]; })()")
        self.assertGreater(min(oben), 50)
        stelle = "(() => { const r = $('.rahmen').getBoundingClientRect(), s = $('.speichern').getBoundingClientRect(), y = s.top + s.height / 2;" \
                 " return [r.top < y && y < r.bottom, ...[r.left + 2, r.left + 10, r.right - 10, r.right - 2].map((x) => !!document.elementFromPoint(x, y).closest('.speichern'))," \
                 " document.documentElement.scrollWidth <= innerWidth]; })()"
        self.assertEqual(self.js(stelle), [True] * 6)

    def test_reiter(self) -> None:
        stand = "[[...document.querySelectorAll('#seite-bearbeiten [role=tab]')].filter((k) => k.getAttribute('aria-selected') === 'true' && k.tabIndex === 0).map((k) => k.textContent)," \
                " [...document.querySelectorAll('#seite-bearbeiten [role=tabpanel]')].filter((k) => k.offsetParent).map((k) => k.getAttribute('aria-labelledby')), document.activeElement.id]"
        self.assertEqual(self.js(stand)[:2], [["Bild"], ["reiter-bild"]])
        self.js("$('#reiter-bild').focus()")
        for taste, code, name, text in (("ArrowRight", 39, "text", "Text"), ("End", 35, "ausgabe", "Ausgabe"), ("ArrowRight", 39, "bild", "Bild"),
                                        ("ArrowLeft", 37, "ausgabe", "Ausgabe"), ("Home", 36, "bild", "Bild")):
            self.taste(taste, code)
            self.assertEqual(self.js(stand), [[text], [f"reiter-{name}"], f"reiter-{name}"])
        self.assertTrue(self.js("$('#tafel-stueck').contains(Editor.orte.stueck) && $('#tafel-text').contains(Editor.orte.text) && $('.werkzeuge').contains(Editor.orte.zoom)"))

    def test_zusammenfassung(self) -> None:
        satz = "[...document.querySelectorAll('.fassung span')].map((s) => s.textContent).filter(Boolean).join(' · ')"
        self.assertEqual(self.js(satz), "MP4 · 6,0 s · ohne Grenze")
        self.klick("10 MB")
        self.klick("2×")
        self.assertEqual(self.js(satz), "MP4 · 3,0 s · unter 10 MB")
        self.klick("GIF")
        self.assertEqual(self.js(satz), "GIF · 3,0 s")

    def test_wiederholen(self) -> None:
        self.assertFalse(self.frei("Wiederholen"))
        self.js("regler(0, 1)")
        self.klick("2×")
        self.bei(3)
        self.taste("t", 84)
        ganz = self.schnitt(), self.stuecke()
        for _ in range(3):
            self.klick("Rückgängig")
        self.assertFalse(self.frei("Rückgängig"))
        self.assertEqual(self.schnitt()["anfang"], 0)
        self.klick("Wiederholen")
        self.assertEqual((self.schnitt()["anfang"], "tempo" in self.schnitt()), (1, False))
        self.strg("y", 89)
        self.assertEqual(self.schnitt()["tempo"], 2)
        self.verlasse_und_oeffne()  # auch das übersteht den Seitenwechsel
        self.strg("Z", 90, umschalt=True)
        self.assertEqual((self.schnitt(), self.stuecke()), ganz)
        self.assertFalse(self.frei("Wiederholen"))
        self.strg("z", 90)
        self.assertTrue(self.frei("Wiederholen"))
        self.klick("Quadrat")  # etwas Neues: Der alte Weg ist zu Ende
        self.assertFalse(self.frei("Wiederholen"))

    def test_bild_fuer_bild(self) -> None:
        self.sende(clips=[{**self.clip, "fps": 30}])
        gezeigt = "new Promise((f) => { const v = $('video'); v.requestVideoFrameCallback((_, b) => f(Math.round(b.mediaTime * 30))); %s })"
        self.bei(2)
        for bild, tu in ((61, "knopf('Ein Bild vor').click()"), (62, "knopf('Ein Bild vor').click()"), (61, "knopf('Ein Bild zurück').click()")):
            self.assertEqual(self.js(gezeigt % tu), bild)
        for taste, code, bild in ((".", 190, 62), (",", 188, 61), (",", 188, 60), (",", 188, 59)):
            self.taste(taste, code)
            self.warte(f"!$('video').seeking && Math.abs($('video').currentTime * 30 - {bild}) < 0.01")
        self.assertEqual(self.js("$('.zeit').textContent"), "0:01,96 / 0:06,00")
        self.js("regler(0, 1)")
        self.klick("Zum Anfang")
        self.warte("!$('video').seeking && $('video').currentTime === 1")
        self.sende(clips=[self.clip])  # ohne Angabe gelten 60 Bilder
        self.klick("Ein Bild vor")
        self.warte("Math.abs($('video').currentTime - 1 - 1 / 60) < 0.001")
        self.klick("Abspielen")
        self.taste(".", 190)  # hält an
        self.assertTrue(self.js("$('video').paused"))

    def test_leertaste_nach_mausklick_spielt_ab(self) -> None:
        self.bei(3)
        self.mausklick("knopf('Teilen')")
        self.bei(4)
        self.mausklick("knopf('Entfernen')")
        self.assertEqual(self.stuecke(), ["stueck", "stueck weg hier"])
        self.assertEqual(self.js("document.activeElement.textContent"), "Zurückholen")
        self.druecke(*LEER, code="Space", text=" ")
        self.warte("!$('video').paused")
        self.druecke(*LEER, code="Space", text=" ")
        self.warte("$('video').paused")
        self.warte("[...document.querySelectorAll('#seite-bearbeiten .stueck')].map((s) => s.className).join() === 'stueck hier,stueck weg'")
        # mit Tab zum nächsten Knopf: Dort drückt sie ihn
        self.taste("Tab", 9)
        self.assertEqual(self.js("document.activeElement.textContent"), "Anfang hier")
        self.bei(2)
        self.druecke(*LEER, code="Space", text=" ")
        self.assertEqual(self.js("[wert(0), $('video').paused]"), [2, True])

    def test_tasten_gelten_ueberall_ausser_beim_tippen(self) -> None:
        self.bei(2)
        self.reiter("stueck")
        self.js("knopf('1×').focus()")
        self.taste("i", 73)
        self.bei(5)
        self.js("$('#reiter-stueck').focus()")
        self.taste("o", 79)
        self.assertEqual(self.js("[wert(0), wert(1)]"), [2, 5])
        self.bei(3)
        self.js("document.activeElement.blur()")
        self.taste("t", 84)
        self.taste(*ENTF)
        self.assertEqual(self.stuecke(), ["stueck", "stueck weg hier"])
        vorher = self.schnitt()
        for bau in ("Object.assign(document.createElement('input'), { type: 'text' })", "document.createElement('textarea')"):
            self.js(f"window.feld = Editor.orte.stueck.appendChild({bau}); feld.focus()")
            for name, code in (("t", 84), ("i", 73), ("o", 79), (",", 188), (".", 190), ENTF):
                self.druecke(name, code, **({"text": name} if len(name) == 1 else {}))
            self.druecke(*LEER, code="Space", text=" ")
            self.strg("z", 90)
            self.strg("y", 89)
            self.assertEqual(self.schnitt(), vorher)
            self.assertEqual(self.js("[$('video').paused, $('video').currentTime]"), [True, 3])
            self.js("feld.focus()")
            self.druecke("x", 88, text="x")
            self.assertIn("x", self.js("feld.value"))
            self.druecke(*ESC)  # verlässt nur das Feld
            self.assertEqual(self.js("[document.getElementById('seite-bearbeiten').hidden, document.activeElement === feld]"), [False, False])
            self.js("feld.remove()")

    def test_grenzen_auf_die_millisekunde(self) -> None:
        self.bei(1)
        self.taste("t", 84)
        self.bei(3.064)
        self.klick("Anfang hier")
        self.assertEqual(self.schnitt()["anfang"], 3.064)
        self.bei(3.8)
        self.taste("t", 84)
        self.bei(4.846)
        self.klick("Ende hier")
        self.assertEqual(self.schnitt()["ende"], 4.846)
        self.assertEqual(self.stuecke(), ["stueck", "stueck hier"])  # der Zeiger steht noch darin
        self.assertFalse(self.js("knopf('Entfernen').disabled"))
        self.bei(1)  # außerhalb: Der Grund stimmt
        self.assertEqual(self.js("[knopf('Entfernen').disabled, knopf('Entfernen').title]"), [True, "Die Abspielposition liegt außerhalb von Anfang und Ende"])

    def test_esc_bricht_das_ziehen_ab(self) -> None:
        offen = "!document.getElementById('seite-bearbeiten').hidden"
        self.klick("2×")
        self.klick("Rückgängig")
        self.bei(5)
        x, y, breite = self.kante(0)
        self.zug("mousePressed", x, y)
        self.zug("mouseMoved", x + breite / 3, y)
        self.assertEqual(self.js("wert(0)"), 2)
        self.druecke(*ESC)
        self.assertEqual(self.js(f"[{offen}, wert(0)]"), [True, 0])
        self.zug("mouseMoved", x + breite / 2, y)
        self.zug("mouseReleased", x + breite / 2, y)
        self.assertEqual(self.js("wert(0)"), 0)
        self.warte("!$('video').seeking && $('video').currentTime === 5")
        self.assertEqual([self.frei("Rückgängig"), self.frei("Wiederholen")], [False, True])
        # ebenso das Verschieben des Bildes, die Abspielposition und ein Regler
        self.klick("Quadrat")
        bx, by = self.js("(() => { const r = $('video').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
        self.zug("mousePressed", bx, by)
        self.zug("mouseMoved", bx - 60, by)
        self.assertNotEqual(self.js("Editor.wahl().lage"), 0.5)
        self.druecke(*ESC)
        self.zug("mouseMoved", bx - 90, by)
        self.zug("mouseReleased", bx - 90, by)
        self.assertEqual(self.js(f"[{offen}, Editor.wahl().lage, $('video').paused, $('.schnitt').classList.contains('zieht')]"), [True, 0.5, True, False])
        sx, sy, sb = self.kante(0)
        self.zug("mousePressed", sx + sb / 2, sy)
        self.zug("mouseMoved", sx + sb / 3, sy)
        self.druecke(*ESC)
        self.zug("mouseReleased", sx + sb / 3, sy)
        self.warte("!$('video').seeking && $('video').currentTime === 5")
        rx, ry, rb = self.js("(() => { const r = $('.lage input').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2, r.width]; })()")
        self.zug("mousePressed", rx, ry)
        self.zug("mouseMoved", rx + rb / 4, ry)
        self.assertGreater(self.js("Editor.wahl().lage"), 0.6)
        self.druecke(*ESC)
        self.zug("mouseMoved", rx + rb / 3, ry)
        self.zug("mouseReleased", rx + rb / 3, ry)
        self.assertEqual(self.js(f"[{offen}, Editor.wahl().lage, $('.lage input').value]"), [True, 0.5, "50"])
        self.js("regler(0, 1)")  # danach geht alles wie zuvor
        self.assertEqual(self.js("wert(0)"), 1)
        self.druecke(*ESC)
        self.assertFalse(self.js(offen))

    def test_meldung_verschwindet_nach_der_naechsten_aenderung(self) -> None:
        fertig = {"pfad": self.pfad, "zustand": "fertig", "anteil": 1, "text": "Gespeichert als „x“.", "ergebnis": "/x.mp4"}
        da = "$('.lauf').offsetParent !== null && $('.lauf').innerText.includes('Gespeichert als')"
        self.js("regler(0, 1)")
        for aendere in (lambda: self.klick("2×"), lambda: self.klick("Rückgängig"), lambda: self.klick("Wiederholen")):
            self.sende(schnitt={**fertig, "zustand": "laeuft"})
            self.sende(schnitt=fertig)
            self.assertTrue(self.js(da))
            self.bei(2)  # nur schauen ändert nichts
            self.reiter("ton")
            self.assertTrue(self.js(da))
            aendere()
            self.assertFalse(self.js(da))
            self.assertTrue(self.js("$('.lauf').hidden"))

    def test_nach_dem_ziehen_zurueck_zur_stelle(self) -> None:
        self.bei(3)
        for ziel, danach in ((1, 3), (4, 4)):  # noch im Ausschnitt; danach liegt die Stelle davor
            x, y, breite = self.kante(0)
            self.zug("mousePressed", x, y)
            self.zug("mouseMoved", x + (ziel - self.js("wert(0)")) / 6 * breite, y)
            self.warte(f"!$('video').seeking && $('video').currentTime === {ziel}")  # beim Ziehen ist die Grenze zu sehen
            self.zug("mouseReleased", x, y)
            time.sleep(0.05)
            self.warte(f"!$('video').seeking && $('video').currentTime === {danach}")


if __name__ == "__main__":
    unittest.main()
