"""Clips zusammenfügen in Chromium: der Weg dorthin auch bei wenigen Clips, die Reihenfolge und der Fortschritt."""
import shutil
import sys
import unittest
from typing import Any

from tests import test_seite_bearbeiten as basis
from tests import test_seite_ordnung as ordnung

VERBUND = {"zustand": "laeuft", "anteil": 0.42, "text": "", "ergebnis": None}


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Verbinden(unittest.TestCase):
    js, warte, sende, breite, taste, klick, _setUp = (getattr(ordnung.Ordnung, n) for n in ("js", "warte", "sende", "breite", "taste", "klick", "setUp"))
    setUpClass, tearDownClass = (classmethod(getattr(ordnung.Ordnung, n).__func__) for n in ("setUpClass", "tearDownClass"))

    def setUp(self) -> None:
        self._setUp()
        self.sende(clips=self.clips[:4])  # der erste ist der neueste
        self.js("Object.defineProperty(window, 'D', { get: () => document.querySelector('.verbinden') || { open: false, querySelectorAll: () => [] } });"
                "window.folge = () => [...D.querySelectorAll('.folgezeile .name')].map((e) => e.textContent);"
                "window.imDialog = (t) => [...D.querySelectorAll('button')].find((k) => k.textContent === t);"
                "window.auf = document.querySelector('.titelzeile .b:not([hidden])')")

    def oeffne(self, *welche: int) -> None:
        for i in welche:
            self.klick(i, ordnung.STRG)
        self.js("(knopf('Zusammenfügen').focus(), knopf('Zusammenfügen').click())")
        self.assertTrue(self.js("D.open"))

    def enter(self) -> None:
        self.c.rufe("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13, text="\r")
        self.c.rufe("Input.dispatchKeyEvent", type="keyUp", key="Enter", code="Enter", windowsVirtualKeyCode=13)

    def pfade(self, *welche: int) -> list[str]:
        return [self.clips[i]["pfad"] for i in welche]

    def test_auch_mit_wenigen_clips_zu_finden(self) -> None:
        self.assertEqual(self.js("[auf.textContent, da('.titelzeile .b:not([hidden])'), da('.clipleiste')]"), ["Auswählen", True, False])
        self.js("(auf.focus(), auf.click())")
        self.assertEqual(self.js("[auf.textContent, da('.wahlleiste'), knopf('Zusammenfügen').disabled]"), ["Auswahl beenden", True, True])
        self.klick(0)
        self.assertTrue(self.js("knopf('Zusammenfügen').disabled"))
        self.klick(2)
        self.assertFalse(self.js("knopf('Zusammenfügen').disabled"))
        self.js("(knopf('Fertig').focus(), knopf('Fertig').click())")
        self.assertTrue(self.js("document.activeElement === auf"))
        self.sende(clips=self.clips)  # mit vielen steht derselbe Knopf in der Leiste und behält den Fokus
        self.assertEqual(self.js("[document.querySelector('.clipleiste').contains(auf), document.activeElement === auf, da('.clipleiste')]"), [True, True, True])
        self.sende(clips=self.clips[:1])
        self.assertFalse(self.js("auf.checkVisibility()"))
        self.sende(clips=[])
        self.assertFalse(self.js("auf.checkVisibility()"))

    def test_reihenfolge_mit_tasten(self) -> None:
        self.oeffne(0, 1, 3)
        namen = [ordnung.NAMEN[i] for i in (3, 1, 0)]  # nach Aufnahmezeit, nicht wie angeklickt
        self.assertEqual(self.js("folge()"), namen)
        self.assertEqual(self.js("document.activeElement.textContent"), "Zusammenfügen")
        self.assertEqual(self.js("[...D.querySelectorAll('.pfeil')].map((k) => k.disabled)"), [True, False, False, False, False, True])
        self.js("D.querySelectorAll('.pfeil')[1].focus()")
        self.enter()
        self.assertEqual(self.js("folge()"), [namen[1], namen[0], namen[2]])
        self.assertEqual(self.js("[document.activeElement.getAttribute('aria-label'), D.querySelector('[role=status]').textContent]"),
                         [f"{namen[0]} weiter nach hinten", f"{namen[0]} ist jetzt Nummer 2"])
        self.enter()
        self.assertEqual(self.js("folge()"), [namen[1], namen[2], namen[0]])
        self.assertEqual(self.js("document.activeElement.getAttribute('aria-label')"), f"{namen[0]} weiter nach vorn")  # der andere ist jetzt gesperrt
        self.js("imDialog('20 MB').click()")
        self.assertEqual(self.js("[...D.querySelectorAll('.wahl [aria-pressed=true]')].map((k) => k.textContent)"), ["20 MB"])
        self.js("imDialog('Zusammenfügen').click()")
        self.assertEqual(self.js("[__gesendet, D.open, da('.wahlleiste')]"),
                         [[{"typ": "zusammenfuegen", "pfade": self.pfade(1, 0, 3), "groesse": 20}], False, False])

    def test_reihenfolge_mit_der_maus(self) -> None:
        self.oeffne(0, 1, 2, 3)

        def maus(art: str, x: float, y: float) -> None:
            self.c.rufe("Input.dispatchMouseEvent", type=art, x=x, y=y, button="left", buttons=int(art != "mouseReleased"), clickCount=1)

        def mitte(i: int) -> list[float]:
            return self.js(f"(() => {{ const r = D.querySelectorAll('.folgezeile')[{i}].getBoundingClientRect(); return [r.x + 200, r.y + r.height / 2]; }})()")
        x, y = mitte(0)
        maus("mousePressed", x, y)
        maus("mouseMoved", x, mitte(2)[1] + 10)
        self.warte("folge()[2] === " + repr(ordnung.NAMEN[3]))
        self.assertTrue(self.js("D.querySelectorAll('.folgezeile')[2].classList.contains('gezogen')"))
        maus("mouseMoved", x, mitte(3)[1] + 10)
        self.warte("folge()[3] === " + repr(ordnung.NAMEN[3]))
        maus("mouseMoved", 5, 5)  # neben dem Dialog losgelassen: Er bleibt offen
        self.warte("folge()[0] === " + repr(ordnung.NAMEN[3]))
        maus("mouseReleased", 5, 5)
        self.assertEqual(self.js("[D.open, D.querySelectorAll('.gezogen').length, folge()]"), [True, 0, [ordnung.NAMEN[i] for i in (3, 2, 1, 0)]])
        for art in ("mousePressed", "mouseReleased"):
            maus(art, 5, 5)
        self.assertEqual(self.js("[D.open, __gesendet]"), [False, []])

    def test_schliessen_und_verschwundene(self) -> None:
        self.oeffne(0, 1, 2)
        for name, umschalt in (("Delete", 0), ("a", ordnung.STRG)):  # die Tasten der Übersicht ruhen
            self.taste(name, umschalt)
        self.assertEqual(self.js("[document.querySelectorAll('.frage:not(.verbinden)[open]').length, sicht('.gewaehlt').length]"), [0, 3])
        self.taste("Escape")
        self.assertEqual(self.js("[D.open, da('.wahlleiste'), document.activeElement.textContent, folge()]"), [False, True, "Zusammenfügen", []])
        self.js("knopf('Zusammenfügen').click()")
        self.sende(clips=self.clips[1:4])
        self.assertEqual(self.js("[D.open, folge()]"), [True, [ordnung.NAMEN[2], ordnung.NAMEN[1]]])
        self.sende(clips=self.clips[2:4])
        self.assertEqual(self.js("[D.open, document.getElementById('toast').textContent]"), [False, "Diese Clips sind nicht mehr da."])

    def test_hoechstens(self) -> None:
        self.sende(clips=[ordnung.clip(i, f"Clip {i}") for i in range(101)])
        self.taste("a", ordnung.STRG)
        self.js("knopf('Zusammenfügen').click()")
        self.assertEqual(self.js("[D.open, document.getElementById('toast').textContent]"), [False, "Höchstens 100 Clips lassen sich zusammenfügen."])

    def stand(self, **werte: Any) -> list[Any]:
        self.sende(verbund={**VERBUND, **werte})
        return self.js("[da('.verbund'), document.querySelector('.verbund .meldung').textContent,"
                       " [...document.querySelectorAll('.verbund button')].filter((k) => k.checkVisibility()).map((k) => k.textContent)]")

    def test_fortschritt(self) -> None:
        self.assertEqual(self.stand(zustand="fertig", text="Fertig: alt.mp4")[0], False)  # vom vorigen Laden der Seite
        self.oeffne(0, 1)
        self.js("(imDialog('10 MB').click(), imDialog('Zusammenfügen').click(), window.__gesendet = [])")
        self.assertEqual(self.stand(zustand="wartet", anteil=0), [True, "Wartet …", ["Abbrechen"]])
        self.assertEqual(self.stand(), [True, "Clips werden zusammengefügt … 42 %", ["Abbrechen"]])
        self.assertEqual(self.js("document.querySelector('.verbund + [role=status]').textContent"), "Clips werden zusammengefügt …")
        self.assertEqual(self.js("document.querySelector('.verbund [role=progressbar]').getAttribute('aria-valuenow')"), "42")
        self.klick(2, ordnung.STRG)
        self.klick(3, ordnung.STRG)
        self.js("knopf('Zusammenfügen').click()")  # einer nach dem anderen
        self.assertEqual(self.js("[D.open, document.getElementById('toast').textContent]"), [False, "Es werden noch Clips zusammengefügt."])
        self.js("(App.gehe('einstellungen'), App.gehe('clips'), window.__gesendet = [])")
        self.js("(() => { const k = document.querySelectorAll('.verbund button')[2]; k.focus(); k.click(); })()")
        self.assertEqual(self.js("[da('.verbund'), __gesendet]"), [True, [{"typ": "zusammenfuegen_abbrechen"}]])
        self.assertEqual(self.stand(zustand="abgebrochen", text="Abgebrochen"), [True, "Abgebrochen", ["Noch einmal versuchen", "Ausblenden"]])
        self.assertEqual(self.js("document.activeElement.textContent"), "Ausblenden")
        self.js("document.querySelectorAll('.verbund button')[1].click()")  # mit derselben Folge und Größe
        self.assertEqual(self.js("[folge(), D.querySelector('.wahl [aria-pressed=true]').textContent]"), [[ordnung.NAMEN[1], ordnung.NAMEN[0]], "10 MB"])
        self.js("(window.__gesendet = [], imDialog('Zusammenfügen').click())")
        self.stand()
        self.assertEqual(self.stand(zustand="fertig", anteil=1, text="Fertig: neu.mp4", ergebnis="/c/neu.mp4"), [True, "Fertig: neu.mp4", ["Kopieren", "Ausblenden"]])
        self.js("(window.__gesendet = [], document.querySelectorAll('.verbund button')[0].click())")
        self.assertEqual(self.js("__gesendet"), [{"typ": "kopieren", "pfad": "/c/neu.mp4"}])
        self.js("App.gehe('umwandeln'); App.gehe('clips')")
        self.assertFalse(self.js("da('.verbund')"))

    def test_fehler_bleibt_bis_zum_ausblenden(self) -> None:
        self.stand(zustand="wartet", anteil=0)
        self.stand(zustand="fehler", text="Der Datenträger ist voll.")
        self.js("(App.gehe('einstellungen'), App.gehe('clips'))")
        self.assertEqual(self.js("[da('.verbund'), document.querySelector('.verbund .meldung').textContent]"), [True, "Der Datenträger ist voll."])
        self.js("[...document.querySelectorAll('.verbund button')].find((k) => k.textContent === 'Ausblenden').click()")
        self.js("(App.gehe('einstellungen'), App.gehe('clips'))")
        self.assertFalse(self.js("da('.verbund')"))

    def test_passt_ins_fenster(self) -> None:
        self.sende(clips=[ordnung.clip(i, f"Ein ziemlich langer Name für einen Clip, der nicht in die Zeile passt {i}") for i in range(30)])
        for breite, hoehe in ((1360, 860), (900, 560), (420, 640)):
            self.breite(breite, hoehe)
            self.taste("a", ordnung.STRG)
            self.js("knopf('Zusammenfügen').click()")
            masse = self.js("(() => { const r = D.getBoundingClientRect(), k = imDialog('Zusammenfügen').getBoundingClientRect(), l = D.querySelector('.folge');"
                            " return [r.top, r.bottom, k.bottom, l.scrollHeight > l.clientHeight, l.scrollWidth - l.clientWidth, D.scrollWidth - D.clientWidth]; })()")
            self.assertGreaterEqual(masse[0], 0)
            self.assertLessEqual(masse[1], hoehe)
            self.assertLessEqual(masse[2], hoehe, "der Knopf ist ohne Rollen zu sehen")
            self.assertEqual(masse[3:], [True, 0, 0], breite)
            self.taste("Escape")
            self.taste("Escape")


if __name__ == "__main__":
    unittest.main()
