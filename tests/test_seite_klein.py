"""„Klein kopieren“ in Chromium: der Knopf in Menü und Ansicht und die schwebende Zeile mit dem Fortschritt."""
import shutil
import sys
import unittest
from typing import Any

from tests import test_seite_bearbeiten as basis
from tests import test_seite_ordnung as ordnung

KLEIN = {"pfad": "/c/1.mp4", "name": "uebung zwei", "zustand": "laeuft", "anteil": 0.42, "text": ""}
HINWEIS = "Macht den Clip höchstens {} MB groß und kopiert ihn"


@unittest.skipUnless(sys.platform != "win32" and basis.CHROME and shutil.which("ffmpeg"), "braucht Chromium und FFmpeg")
class Klein(unittest.TestCase):
    js, warte, sende, breite, taste, klick, setUp = (getattr(ordnung.Ordnung, n) for n in ("js", "warte", "sende", "breite", "taste", "klick", "setUp"))
    setUpClass, tearDownClass = (classmethod(getattr(ordnung.Ordnung, n).__func__) for n in ("setUpClass", "tearDownClass"))

    def stand(self, **werte: Any) -> list[Any]:
        self.sende(klein={**KLEIN, **werte})
        return self.js("[da('#klein'), document.querySelector('#klein .meldung').textContent,"
                       " [...document.querySelectorAll('#klein button')].filter((k) => k.checkVisibility()).map((k) => k.textContent)]")

    def test_im_menue_und_in_der_ansicht(self) -> None:
        self.klick(1, ziel=".punkte")
        self.assertEqual(self.js("[document.activeElement.textContent, document.activeElement.title]"), ["Klein kopieren", HINWEIS.format(20)])
        self.js("document.activeElement.click()")
        self.assertEqual(self.js("[__gesendet, document.activeElement.className]"), [[{"typ": "klein_kopieren", "pfad": "/c/1.mp4"}], "b q punkte"])
        self.sende(einstellungen={"laenge": 30, "taste_clip": "Alt+F9", "klein_groesse": 10})
        self.js("(window.__gesendet = [], App.empfange({ typ: 'oeffne', pfad: '/c/2.mp4' }),"
                " window.K = [...document.querySelectorAll('#seite-clips .knopfreihe button')].find((k) => k.textContent === 'Klein kopieren'), K.click())")
        self.assertEqual(self.js("[__gesendet, K.title]"), [[{"typ": "klein_kopieren", "pfad": "/c/2.mp4"}], HINWEIS.format(10)])

    def test_zeile(self) -> None:
        self.assertFalse(self.js("da('#klein')"))
        self.assertEqual(self.stand(zustand="wartet", anteil=0), [True, "Wartet …", ["Abbrechen"]])
        self.assertEqual(self.stand(), [True, "„uebung zwei“ wird verkleinert …", ["Abbrechen"]])
        self.assertEqual(self.js("[document.querySelector('#klein [role=progressbar]').getAttribute('aria-valuenow'), document.querySelector('.kleinzeile .leise').textContent]"),
                         ["42", "42 %"])
        for seite in ("umwandeln", "einstellungen", "bearbeiten", "clips"):  # sie bleibt, wohin man auch geht
            self.js(f"App.gehe('{seite}')")
            self.assertTrue(self.js("da('#klein')"), seite)
        self.js("(window.__gesendet = [], window.L = (t) => [...document.querySelectorAll('#klein button')].find((k) => k.textContent === t), L('Abbrechen').focus(), L('Abbrechen').click())")
        self.assertEqual(self.js("__gesendet"), [{"typ": "klein_abbrechen"}])
        self.assertEqual(self.stand(zustand="fehler", text="Voll."), [True, "Voll.", ["Noch einmal versuchen", "Ausblenden"]])
        self.assertEqual(self.js("document.activeElement.textContent"), "Ausblenden")  # nichts, was von selbst etwas täte
        self.assertEqual(self.stand(zustand="fertig", anteil=1, text="Fertig."), [True, "Fertig.", ["Kopieren", "Ausblenden"]])
        self.js("(window.__gesendet = [], L('Kopieren').click())")
        self.assertEqual(self.js("__gesendet"), [{"typ": "klein_kopieren", "pfad": "/c/1.mp4"}])
        self.sende(klein=None)
        self.assertEqual(self.js("[da('#klein'), document.activeElement.id]"), [False, "seite-clips"])

    def test_verdeckt_nichts(self) -> None:
        for breite, hoehe in ((1360, 860), (900, 700), (420, 700)):
            self.breite(breite, hoehe)
            self.sende(klein=None)
            self.stand(zustand="fertig", anteil=1, text="„Ein ziemlich langer Name für einen Clip“ ist jetzt klein genug. Du hast inzwischen etwas anderes kopiert.")
            self.klick(0, ordnung.STRG)
            self.warte("document.getElementById('klein').getBoundingClientRect().bottom <= document.querySelector('.wahlleiste').getBoundingClientRect().top")  # gemessen wird nach dem Zeichnen
            self.assertLessEqual(self.js("document.documentElement.scrollWidth"), breite)
            self.taste("Escape")
            for bild in ("[...document.querySelectorAll('.karte')].pop()", "(App.empfange({ typ: 'oeffne', pfad: '/c/1.mp4' }), document.querySelector('#seite-clips .knopfreihe'))"):
                unten = self.js(f"(() => {{ const e = {bild}; window.scrollTo(0, 1e6); return e.getBoundingClientRect().bottom - document.getElementById('klein').getBoundingClientRect().top; }})()")
                self.assertLessEqual(unten, 0, f"{breite} {bild}")
            self.js("App.gehe('einstellungen'); App.gehe('clips')")


if __name__ == "__main__":
    unittest.main()
