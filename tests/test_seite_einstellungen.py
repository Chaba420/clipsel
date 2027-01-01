"""„Mit Windows starten“, Qualität und Signalton auf der Seite „Einstellungen“ in Chromium."""
import os
import tempfile
import time
import unittest
from pathlib import Path

from clipping.aufnahme import HOECHSTRATE
from clipping.einstellungen import VORGABEN
from clipping.gemeinsam import pruefe_nachricht
from tests.test_seite_umwandeln import CHROME, Browser

SCHALTER = "document.getElementById('e-autostart')"


@unittest.skipUnless(os.name == "posix" and CHROME, "ohne Chromium")
class Seite(unittest.TestCase):
    def test_autostart(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=dict(VORGABEN))
            b.js("App.gehe('einstellungen')")
            stand = f"[{SCHALTER}.parentElement.offsetHeight > 0, {SCHALTER}.getAttribute('aria-checked')]"
            self.assertEqual(b.js(stand), [False, "false"])  # ohne Auskunft
            b.sende(typ="stand", autostart=False)
            self.assertEqual(b.js(stand), [True, "false"])
            b.js(f"gehoert.length = 0; {SCHALTER}.click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "autostart", "an": True}])
            self.assertEqual(b.js(stand), [True, "false"])  # gezeigt wird nur, was Windows wirklich gespeichert hat
            b.sende(typ="stand", autostart=True)
            self.assertEqual(b.js(stand), [True, "true"])
            b.sende(typ="stand", einstellungen=dict(VORGABEN))
            self.assertEqual(b.js(stand), [True, "true"])
            if os.environ.get("CLIPSEL_FOTO"):
                b.foto(Path(os.environ["CLIPSEL_FOTO"]))
            b.sende(typ="stand", autostart=None)
            self.assertEqual(b.js(stand)[0], False)

    def test_start_unter_linux(self) -> None:
        """Dort heißt der Schalter anders, und daneben steht der fürs Anwendungsmenü."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=dict(VORGABEN))
            b.js("App.gehe('einstellungen')")
            menue = "document.getElementById('e-menue')"
            stand = f"[{menue}.parentElement.offsetHeight > 0, {menue}.getAttribute('aria-checked'), {SCHALTER}.parentElement.textContent]"
            self.assertEqual(b.js(stand)[0], False)
            b.sende(typ="stand", autostart=False, menue=False)
            self.assertEqual(b.js(stand), [True, "false", "Beim Anmelden starten"])
            b.js(f"gehoert.length = 0; {menue}.click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "menue", "an": True}])
            b.sende(typ="stand", menue=True)
            self.assertEqual(b.js(stand)[1], "true")
            b.sende(typ="stand", autostart=False, menue=None)
            self.assertEqual(b.js(stand)[::2], [False, "Mit Windows starten"])

    def test_deinstallieren(self) -> None:
        """Nur installiert; das Fenster stellt und schließt Python, und ohne Klick auf „Deinstallieren“ geschieht nichts."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=dict(VORGABEN), paket=True, update={"zustand": "bereit", "version": None})
            b.js("App.gehe('einstellungen'); window.K = document.getElementById('e-weg'); window.F = () => document.querySelector('dialog.weg[open]');"
                 "window.D = (satz) => [...F().querySelectorAll('button')].find((k) => k.textContent === satz)")
            self.assertFalse(b.js("K.getClientRects().length > 0"))
            b.sende(typ="stand", deinstallieren={"zustand": "bereit"})
            self.assertTrue(b.js("K.getClientRects().length > 0"))
            self.assertTrue(b.js("K.closest('.row') === [...K.closest('section').querySelectorAll('.row')].pop()"))  # ganz unten bei „Programm“
            b.js("gehoert.length = 0; K.focus(); K.click()")
            self.assertEqual(b.js("[gehoert, Boolean(F())]"), [[{"typ": "deinstallieren"}], False])

            frage = {"zustand": "frage", "unfertig": [], "saetze": []}
            b.sende(typ="stand", deinstallieren=frage)
            self.assertEqual(b.js("[F().querySelector('input').checked, document.activeElement.textContent, F().textContent.includes('nicht fertig')]"),
                             [False, "Abbrechen", False])
            b.js("F().querySelector('input').click()")
            b.sende(typ="stand", deinstallieren={**frage, "unfertig": ["<b>a</b> entsteht"], "saetze": ["Deine Aufnahme endet."]})
            self.assertEqual(b.js("['nicht fertig', '<b>a</b> entsteht', 'Deine Aufnahme endet.'].map((s) => F().textContent.includes(s))"), [True] * 3)
            self.assertTrue(b.js("F().querySelector('input').checked"))  # der Haken übersteht das
            b.js("gehoert.length = 0; F().dispatchEvent(new Event('cancel', { cancelable: true })); D('Abbrechen').click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "deinstallieren_nicht"}] * 2)
            b.sende(typ="stand", deinstallieren={"zustand": "bereit"})
            self.assertEqual(b.js("[Boolean(F()), document.activeElement === K]"), [False, True])

            b.sende(typ="stand", deinstallieren=frage)
            b.js("gehoert.length = 0; D('Deinstallieren').click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "deinstallieren_doch", "einstellungen": False}])  # beim nächsten Mal wieder ohne
            b.js("F().querySelector('input').click(); gehoert.length = 0; D('Deinstallieren').click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "deinstallieren_doch", "einstellungen": True}])
            b.sende(typ="stand", deinstallieren={"zustand": "laeuft"})  # jetzt fragt das System; abbrechen lässt es sich nur dort
            b.js("gehoert.length = 0; F().dispatchEvent(new Event('cancel', { cancelable: true }))")
            self.assertEqual(b.js("[gehoert, F().querySelectorAll('button').length]"), [[], 0])
            b.sende(typ="stand", deinstallieren={"zustand": "fehler", "text": "Das ging nicht.", "befehl": "sudo apt remove clipsel"})
            self.assertEqual(b.js("F().querySelector('code').textContent"), "sudo apt remove clipsel")
            b.js("D('Schließen').click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "deinstallieren_nicht"}])
            b.groesse(640, 480)
            b.sende(typ="stand", deinstallieren={**frage, "unfertig": ["x" * 90] * 4, "saetze": ["y " * 120]})
            self.assertEqual(b.js("(() => { const r = F().getBoundingClientRect(); D('Deinstallieren').scrollIntoView();"
                                  " const k = D('Deinstallieren').getBoundingClientRect();"
                                  " return [r.top >= 0 && r.bottom <= 480 && r.left >= 0 && r.right <= 640, F().scrollWidth <= F().clientWidth, k.bottom <= 480]; })()"),
                             [True] * 3)

    def test_deinstallieren_unter_windows(self) -> None:
        """Dort bleibt alles liegen, und gefragt wird danach noch einmal: kein Haken, kein Passwort, kein Terminal."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=dict(VORGABEN), deinstallieren={"zustand": "bereit"})
            b.js("App.gehe('einstellungen'); window.F = () => document.querySelector('dialog.weg[open]');"
                 "window.D = (satz) => [...F().querySelectorAll('button')].find((k) => k.textContent === satz)")
            b.sende(typ="stand", deinstallieren={"zustand": "frage", "unfertig": [], "saetze": ["Deine Aufnahme endet."], "setup": True})
            self.assertEqual(b.js("[...F().querySelectorAll('#weg-was > *')].map((e) => e.textContent)"), [
                "Deine Clips bleiben, wo sie sind. Einstellungen, Sterne und Zwischendaten bleiben auch.", "Deine Aufnahme endet.",
                "Danach öffnet sich das Deinstallationsprogramm. Brichst du dort ab, läuft Clipsel einfach weiter."])
            self.assertEqual(b.js("document.activeElement.textContent"), "Abbrechen")
            b.js("gehoert.length = 0; D('Deinstallieren').click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "deinstallieren_doch", "einstellungen": False}])
            b.sende(typ="stand", deinstallieren={"zustand": "bereit"})
            self.assertFalse(b.js("Boolean(F())"))
            b.sende(typ="stand", deinstallieren={"zustand": "fehler", "text": "Das ging nicht."})
            self.assertEqual(b.js("[F().querySelector('#weg-was').textContent, Boolean(F().querySelector('code'))]"), ["Das ging nicht.", False])

    def test_belegte_taste_fuehrt_zur_eingabe(self) -> None:
        """Ein Klick auf den Hinweis über den Clips, dann gleich die neue Taste."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=dict(VORGABEN), clips=[], tasten={})
            b.js("window.K = document.querySelector('.titelzeile .verweis')")
            self.assertFalse(b.js("K.getClientRects().length > 0"))
            b.sende(typ="stand", tasten={"taste_clip": "Belegt."})
            self.assertEqual(b.js("[K.getClientRects().length > 0, K.textContent]"), [True, "Alt + F9 ist belegt. Andere Taste wählen"])
            b.js("gehoert.length = 0; K.click()")
            self.assertEqual(b.js("[document.getElementById('seite-einstellungen').hidden, document.activeElement.id, document.activeElement.textContent]"),
                             [False, "e-taste_clip", "Taste drücken …"])
            self.assertIn({"typ": "tasten_pause", "an": True}, b.js("gehoert"))
            b.js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'F8', code: 'F8', bubbles: true }))")
            self.assertEqual(b.js("gehoert.slice(-2)"), [{"typ": "setze", "name": "taste_clip", "wert": "F8"}, {"typ": "tasten_pause", "an": False}])

    def test_waehrend_einer_aufnahme(self) -> None:
        """Bild und Tonquellen ändert der Motor erst danach. Das muss dastehen, sonst glaubt jemand, sein Mikrofon sei schon aus."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            zustand = {"puffer": "laeuft", "text": "", "gefuellt": 9, "aufnahme_seit": None, "stockt": False}
            b.sende(typ="stand", einstellungen=VORGABEN, zustand=zustand)
            b.js("App.gehe('einstellungen')")
            satz = "[...document.querySelectorAll('#seite-einstellungen [role=status]')].filter((p) => p.offsetHeight && p.textContent).map((p) => p.textContent)"
            self.assertEqual(b.js(satz), [])
            b.sende(typ="stand", zustand={**zustand, "aufnahme_seit": 5})
            self.assertEqual(len(b.js(satz)), 1)
            self.assertIn("Gerade läuft eine Aufnahme.", b.js(satz)[0])
            b.sende(typ="stand", zustand=zustand)
            self.assertEqual(b.js(satz), [])

    def test_andere_schriften(self) -> None:
        """Kyrillisch oder griechisch: Es zählt die Lage der Taste, wie in windows/tasten.py. Umlaute und AltGr-Zeichen gehen weiter nicht."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=VORGABEN)
            b.js("App.gehe('einstellungen'); window.K = document.getElementById('e-taste_clip');"
                 "window.druecke = (key, code) => { gehoert.length = 0; K.click(); K.dispatchEvent(new KeyboardEvent('keydown', { key, code, ctrlKey: true, altKey: true }));"
                 " const s = gehoert.filter((n) => n.typ === 'setze').map((n) => n.wert); K.blur(); return s; }")
            for key, code, soll in (("к", "KeyR", ["Strg+Alt+R"]), ("ρ", "KeyR", ["Strg+Alt+R"]), ("z", "KeyY", ["Strg+Alt+Z"]), ("ß", "Minus", []),
                                    ("@", "KeyQ", []), ("ы", "KeyS", ["Strg+Alt+S"]), ("б", "Comma", []), ("Dead", "KeyE", [])):
                self.assertEqual(b.js(f"druecke({key!r}, {code!r})"), soll, key)

    def test_schreibweise_der_tasten(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=VORGABEN)
            self.assertEqual(b.js("[...document.querySelectorAll('.taste')].map((k) => k.textContent)"), ["Alt + F9", "Alt + Umschalt + F9", "Nicht belegt", "Nicht belegt"])

    def test_taste_fuer_bilder_setzen_und_entfernen(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=VORGABEN)
            b.js("App.gehe('einstellungen'); window.K = document.getElementById('e-taste_bild'); window.W = K.previousElementSibling;"
                 "window.druecke = (art, key, dazu) => void K.dispatchEvent(new KeyboardEvent(art, { key, cancelable: true, ...dazu }))")
            self.assertEqual(b.js("[W.hidden, document.getElementById('e-taste_clip').previousElementSibling.tagName]"), [True, "SPAN"])
            b.js("gehoert.length = 0; K.click(); druecke('keydown', 'F9', { altKey: true })")  # gehört schon dem Clip
            self.assertIn("Clip speichern", b.js("document.getElementById('e-taste_bild-meldung').textContent"))
            b.js("druecke('keyup', 'F9', { altKey: true }); druecke('keyup', 'PrintScreen', { code: 'PrintScreen' })")  # ohne „keydown“, wie unter Windows
            self.assertEqual(b.js("gehoert"), [{"typ": "tasten_pause", "an": True}, {"typ": "setze", "name": "taste_bild", "wert": "Druck"},
                                               {"typ": "tasten_pause", "an": False}])
            b.sende(typ="stand", einstellungen={**VORGABEN, "taste_bild": "Druck"}, tasten={"taste_bild": "Belegt."})
            self.assertEqual(b.js("[K.textContent, W.hidden, W.getAttribute('aria-label')]"), ["Druck", False, "Taste für „Bild speichern“ entfernen"])
            b.js("gehoert.length = 0; W.focus(); W.click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "setze", "name": "taste_bild", "wert": ""}])
            b.sende(typ="stand", einstellungen=VORGABEN, tasten={})
            self.assertEqual(b.js("[K.textContent, W.hidden, document.activeElement === K, document.getElementById('e-taste_bild-meldung').textContent]"),
                             ["Nicht belegt", True, True, ""])

    def test_zweiter_clip(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            stand = {**VORGABEN, "qualitaet": "hoch"}
            b.sende(typ="stand", einstellungen=stand)
            b.js("App.gehe('einstellungen'); window.K = document.getElementById('e-taste_clip2'); window.W = K.previousElementSibling; window.L = document.getElementById('e-laenge2');"
                 "window.druecke = (feld, key, dazu) => void feld.dispatchEvent(new KeyboardEvent('keydown', { key, cancelable: true, ...dazu }))")
            bild = "[K.textContent, W.hidden, L.offsetHeight > 0, document.getElementById('e-laenge2-satz').textContent.includes('Puffer')]"
            platz = "document.getElementById('e-qualitaet-platz').textContent"
            self.assertEqual(b.js(bild), ["Nicht belegt", True, False, False])
            self.assertIn("ungefähr so viel Platz wie ein Clip", b.js(platz))
            # doppelt: in beide Richtungen
            b.js("gehoert.length = 0; K.click(); druecke(K, 'F9', { altKey: true })")
            self.assertEqual(b.js("document.getElementById('e-taste_clip2-meldung').textContent"), "Schon für „Clip speichern“ belegt.")
            b.js("druecke(K, 'F10', { altKey: true })")
            self.assertEqual(b.js("gehoert"), [{"typ": "tasten_pause", "an": True}, {"typ": "setze", "name": "taste_clip2", "wert": "Alt+F10"},
                                               {"typ": "tasten_pause", "an": False}])
            stand["taste_clip2"] = "Alt+F10"
            b.sende(typ="stand", einstellungen=stand, tasten={"taste_clip2": "Belegt."})
            self.assertEqual(b.js(bild), ["Alt + F10", False, True, True])
            self.assertEqual(b.js("[L.value, document.getElementById('e-taste_clip2-meldung').textContent]"), ["120", "Belegt."])
            self.assertIn("höchstens etwa 320 MB", b.js(platz))  # ein Clip der ersten Taste
            self.assertIn("bis zu etwa 1,3 GB", b.js(platz))
            b.js("window.B = document.getElementById('e-taste_bild'); B.click(); druecke(B, 'F10', { altKey: true })")
            self.assertEqual(b.js("document.getElementById('e-taste_bild-meldung').textContent"), "Schon für „Zweiter Clip“ belegt.")
            b.js("druecke(B, 'Escape'); gehoert.length = 0; L.value = '15'; L.dispatchEvent(new Event('change'))")
            self.assertEqual(b.js("[gehoert, L.value]"), [[{"typ": "setze", "name": "laenge2", "wert": 15}], "120"])  # gezeigt wird, was Python meldet
            b.sende(typ="stand", einstellungen={**stand, "laenge2": 15})
            self.assertIn("ungefähr so viel Platz wie ein Clip", b.js(platz))  # kürzer als der erste: der Puffer bleibt, wie er ist
            self.assertEqual(b.js("document.getElementById('knopf-clip').textContent"), "Letzte 30 s speichern")
            b.sende(typ="stand", einstellungen={**stand, "willkommen_gezeigt": False}, clips=[])
            gruss = b.js("document.querySelector('.willkommen').textContent")
            self.assertIn("merkt sich laufend die letzten 2 Minuten", gruss)  # so viel hält der Puffer
            self.assertIn("Speichert die letzten 30 Sekunden", gruss)
            b.js("gehoert.length = 0; W.focus(); W.click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "setze", "name": "taste_clip2", "wert": ""}])
            b.sende(typ="stand", einstellungen={**stand, "taste_clip2": ""}, tasten={})
            self.assertEqual(b.js(bild), ["Nicht belegt", True, False, False])
            self.assertTrue(b.js("document.activeElement === K"))

    def test_mitschneiden(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=VORGABEN)
            b.js("App.gehe('einstellungen'); window.F = document.getElementById('e-mitschneiden')")
            stand = "[F.value, document.getElementById(F.getAttribute('aria-describedby')).textContent.includes('auch Videos')]"
            self.assertEqual(b.js(stand), ["immer", False])
            b.js("gehoert.length = 0; F.value = 'vollbild'; F.dispatchEvent(new Event('change'))")
            self.assertEqual(b.js("gehoert"), [{"typ": "setze", "name": "mitschneiden", "wert": "vollbild"}])
            b.sende(typ="stand", einstellungen={**VORGABEN, "mitschneiden": "vollbild"},
                    zustand={"puffer": "wartet", "text": "Wartet auf Vollbild", "gefuellt": 0, "ruht": True, "aufnahme_seit": None, "stockt": False})
            self.assertEqual(b.js(stand), ["vollbild", True])
            self.assertEqual(b.js("[document.querySelector('#zustand [role=status]').textContent, document.getElementById('knopf-clip').disabled]"),
                             ["Wartet auf Vollbild", False])

    def test_angaben_fuer_eine_fehlermeldung(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            zeile = "[K.parentNode.textContent, K.disabled]"
            b.js("window.K = document.getElementById('e-angaben')")
            self.assertEqual(b.js(zeile), ["Angaben kopieren", True])
            b.sende(typ="stand", info={"version": "1.2.3", "bereit": False})
            self.assertEqual(b.js(zeile), ["Version 1.2.3Angaben kopieren", True])
            b.sende(typ="stand", info={"version": "1.2.3", "bereit": True})
            b.js("App.gehe('einstellungen'); gehoert.length = 0; K.click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "info_kopieren"}])

    def test_nach_updates_suchen(self) -> None:
        """Nur der Klick sucht. Danach steht genau ein Satz da, und die Adresse kommt nie von der Seite."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.js("window.S = document.getElementById('e-update'); window.L = document.getElementById('e-update-seite');"
                 "window.M = document.getElementById('e-update-meldung')")
            b.sende(typ="stand", einstellungen=dict(VORGABEN), info={"version": "1.2.3", "bereit": True})
            b.js("App.gehe('einstellungen')")
            # ohne Auskunft von Python: nichts davon ist zu sehen
            sichtbar = "[S, L, M, document.getElementById('e-update-satz')].map((k) => k.getClientRects().length > 0)"
            self.assertEqual(b.js(sichtbar), [False, False, False, False])
            b.sende(typ="stand", update={"zustand": "bereit", "version": None})
            self.assertEqual(b.js(sichtbar)[::3], [True, True])
            stand = "[S.textContent, S.disabled, M.textContent, L.getClientRects().length > 0]"
            self.assertEqual(b.js(stand), ["Nach Updates suchen", False, "", False])
            self.assertNotIn("update_suchen", [n["typ"] for n in b.js("gehoert")])
            b.js("gehoert.length = 0; S.focus(); S.click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "update_suchen"}])
            b.sende(typ="stand", update={"zustand": "sucht", "version": None})
            self.assertEqual(b.js(stand), ["Suche …", True, "", False])
            for zustand, satz in (("aktuell", "Clipsel ist aktuell."), ("leer", "Es ist noch keine Version veröffentlicht."),
                                  ("offline", "Keine Verbindung. Prüfe dein Internet und versuche es noch einmal."),
                                  ("stumm", "GitHub antwortet gerade nicht. Versuche es später noch einmal.")):
                b.sende(typ="stand", update={"zustand": zustand, "version": None})
                self.assertEqual(b.js(stand), ["Nach Updates suchen", False, satz, False])
            b.sende(typ="stand", update={"zustand": "woanders", "version": "1.3.0"})
            self.assertEqual(b.js(stand), ["Nach Updates suchen", False, "Version 1.3.0 gibt es noch nicht für Windows.", False])
            self.assertEqual(b.js("document.activeElement.id"), "e-update")  # der gesperrte Knopf hatte ihn verloren
            b.sende(typ="stand", update={"zustand": "neu", "version": "1.3.0"})
            self.assertEqual(b.js(stand), ["Nach Updates suchen", False, "Version 1.3.0 ist da.", True])
            b.js("gehoert.length = 0; L.click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "update_seite"}])

    def test_qualitaet_und_signalton(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            satz = "document.getElementById('e-qualitaet-platz').textContent"
            for q, laenge, menge in (("klein", 30, "100 MB"), ("mittel", 30, "200 MB"), ("hoch", 30, "320 MB"), ("hoch", 300, "3,1 GB")):
                b.sende(typ="stand", einstellungen={**VORGABEN, "qualitaet": q, "laenge": laenge})
                self.assertEqual(b.js("document.getElementById('e-qualitaet').value"), q)
                self.assertIn(f"höchstens etwa {menge},", b.js(satz))
                zahl, einheit = menge.split()
                self.assertGreaterEqual(float(zahl.replace(",", ".")) * {"MB": 1, "GB": 1000}[einheit], HOECHSTRATE[q] / 8 * laenge)
            b.js("App.gehe('einstellungen'); gehoert.length = 0; document.getElementById('e-signalton').click();"
                 "const f = document.getElementById('e-qualitaet'); f.value = 'klein'; f.dispatchEvent(new Event('change'))")
            self.assertEqual(b.js("gehoert"), [{"typ": "setze", "name": "signalton", "wert": True},
                                               {"typ": "setze", "name": "qualitaet", "wert": "klein"}])
            b.sende(typ="stand", zustand={"puffer": "laeuft", "text": "", "gefuellt": 9, "aufnahme_seit": 5, "stockt": True})
            anzeige = "[document.getElementById('zustand').dataset.art, document.querySelector('#zustand [role=status]').textContent]"
            self.assertEqual(b.js(anzeige), ["stockt", "Gerade kommt kein neues Bild an"])
            b.sende(typ="stand", zustand={"puffer": "laeuft", "text": "", "gefuellt": 9, "aufnahme_seit": 5, "stockt": False})
            self.assertEqual(b.js(anzeige), ["aufnahme", "Aufnahme"])

    def test_mehr(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            b.sende(typ="stand", einstellungen=VORGABEN, tasten={})
            b.js("App.gehe('einstellungen'); window.M = document.getElementById('e-mehr-knopf');"
                 "window.da = (n) => document.getElementById('e-' + n).checkVisibility()")
            selten = ("aufloesung", "fps", "klein_groesse", "name_programm", "wasserzeichen", "taste_clip2", "taste_bild")
            stand = f"[M.getAttribute('aria-expanded'), {list(selten)}.map(da)]"
            zu, auf = ["false", [False] * 7], ["true", [True] * 7]
            self.assertEqual(b.js(stand), zu)
            self.assertTrue(b.js("['laenge', 'mitschneiden', 'taste_clip', 'mikrofon', 'anzeige', 'sprache', 'mehr-satz'].every(da)"))
            b.js("M.click()")
            self.assertEqual(b.js(stand), auf)
            b.sende(typ="stand", einstellungen=VORGABEN)
            b.js("App.gehe('clips'); App.gehe('einstellungen')")
            self.assertEqual(b.js(stand), auf)  # bleibt, wie es war
            b.js("M.click()")
            # Eine belegte Taste zeigt sich von selbst, lässt sich aber wieder zuklappen
            b.sende(typ="stand", tasten={"taste_clip": "Belegt."})
            self.assertEqual(b.js(stand), zu)
            b.sende(typ="stand", tasten={"taste_bild": "Belegt."})
            self.assertEqual(b.js(stand), auf)
            b.js("M.click()")
            b.sende(typ="stand", einstellungen=VORGABEN)
            self.assertEqual(b.js(stand), zu)
            # Während jemand oben eine andere Taste wählt, prüft Python kurz nicht, was belegt ist
            b.sende(typ="stand", tasten={"taste_clip": None, "taste_bild": None})
            b.sende(typ="stand", tasten={"taste_clip": None, "taste_bild": "Belegt."})
            self.assertEqual(b.js(stand), zu)
            b.sende(typ="stand", tasten={"taste_clip2": "Auch belegt.", "taste_bild": "Belegt."})
            self.assertEqual(b.js(stand), auf)
            b.js("M.click()")
            b.sende(typ="stand", tasten={"taste_clip2": None, "taste_bild": "Belegt."})  # weniger ist kein neuer Grund
            self.assertEqual(b.js(stand), zu)

    def test_mehr_nach_dem_wechsel_der_sprache(self) -> None:
        """Die Seite lädt dafür neu. Was offen war, bleibt offen; bei jedem anderen Neuladen beginnt sie wie immer."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            offen = "document.getElementById('e-mehr-knopf').getAttribute('aria-expanded')"

            def lade_neu() -> None:
                b.js("window.alt = true; location.reload()")
                ende = time.monotonic() + 15
                while b.js("!window.alt && Boolean(window.App) && gehoert.some((n) => n.typ === 'bereit')") is not True:
                    self.assertLess(time.monotonic(), ende)
                    time.sleep(0.05)
                b.sende(typ="stand", einstellungen=VORGABEN, tasten={})
            wechsle = "App.gehe('einstellungen'); window.F = document.getElementById('e-sprache'); F.value = 'en'; F.dispatchEvent(new Event('change'))"
            b.sende(typ="stand", einstellungen=VORGABEN, tasten={})
            b.js("document.getElementById('e-mehr-knopf').click();" + wechsle)
            lade_neu()
            self.assertEqual(b.js(f"[{offen}, document.activeElement.id]"), ["true", "e-sprache"])
            b.js("App.gehe('clips')")
            lade_neu()
            self.assertEqual(b.js(offen), "false")
            b.js(wechsle)
            lade_neu()
            self.assertEqual(b.js(offen), "false")

    def test_stoergeraeusche(self) -> None:
        """Nur mit Mikrofon. Kann FFmpeg es nicht, steht das da."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            zustand = {"puffer": "laeuft", "text": "", "gefuellt": 9, "aufnahme_seit": 5, "stockt": False}
            b.sende(typ="stand", einstellungen={**VORGABEN, "mikrofon": True}, zustand=zustand)
            b.js("App.gehe('einstellungen'); window.S = document.getElementById('e-rauschfilter');"
                 "window.zeigt = () => [S.offsetHeight > 0, S.getAttribute('aria-checked'), document.getElementById(S.getAttribute('aria-describedby')).innerText];"
                 "window.danach = () => [...document.querySelectorAll('#seite-einstellungen [role=status]')].map((p) => p.innerText).join()")
            self.assertEqual(b.js("zeigt()[0]"), False)  # Python hat noch nicht nachgesehen
            self.assertNotIn("Störgeräusche", b.js("danach()"))
            b.sende(typ="stand", rauschfilter=True)
            self.assertEqual(b.js("zeigt()"), [True, "false", "Lüfter, Rauschen und Tastatur werden leiser, deine Stimme bleibt."])
            self.assertIn("Störgeräusche", b.js("danach()"))
            b.js("gehoert.length = 0; S.click()")
            self.assertEqual(b.js("gehoert"), [{"typ": "setze", "name": "rauschfilter", "wert": True}])
            b.sende(typ="stand", einstellungen={**VORGABEN, "mikrofon": True, "rauschfilter": True}, rauschfilter=False)
            self.assertEqual(b.js("zeigt()"), [True, "true", "Das geht auf diesem Computer gerade nicht. Dein Mikrofon wird unverändert aufgenommen."])
            b.sende(typ="stand", einstellungen={**VORGABEN, "rauschfilter": True})
            self.assertEqual(b.js("zeigt()[0]"), False)

    def test_mikrofon_und_lautstaerke(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            b = Browser(t)
            self.addCleanup(b.schliesse)
            stand = {**VORGABEN, "ton_laut": 80}
            b.sende(typ="stand", einstellungen=stand)
            b.js("gehoert.length = 0; App.gehe('einstellungen')")
            self.assertEqual(b.js("gehoert"), [{"typ": "einstellungen_offen", "an": True}, {"typ": "info"}])

            def sichtbar(name: str) -> bool:
                return b.js(f"document.getElementById('e-{name}').offsetHeight > 0")
            felder = ("ton_laut", "mikrofon_geraet", "mikrofon_laut")
            self.assertEqual([sichtbar(f) for f in felder], [True, False, False])
            stand.update(ton=False, mikrofon=True)
            b.sende(typ="stand", einstellungen=stand, mikrofone=[{"id": "a", "name": "<b>Headset</b>"}])
            self.assertEqual([sichtbar(f) for f in felder], [False, True, True])
            wahl = "document.getElementById('e-mikrofon_geraet')"
            eintraege = f"[...{wahl}.options].map((o) => [o.value, o.textContent])"
            satz = "[...document.querySelectorAll('#e-mikrofon-satz')].filter((p) => p.offsetHeight).map((p) => p.textContent)"
            self.assertEqual(b.js(eintraege), [["", "Standardgerät"], ["a", "<b>Headset</b>"]])
            self.assertEqual(b.js(satz), [])
            b.js(f"gehoert.length = 0; {wahl}.value = 'a'; {wahl}.dispatchEvent(new Event('change'))")
            self.assertEqual(b.js("gehoert"), [{"typ": "setze", "name": "mikrofon_geraet", "wert": "a"}])

            b.sende(typ="stand", einstellungen={**stand, "mikrofon_geraet": "weg"})
            self.assertEqual(b.js(f"{wahl}.selectedOptions[0].textContent"), "Nicht angeschlossen")
            self.assertIn("nicht angeschlossen", b.js(satz)[0])
            b.sende(typ="stand", mikrofone=None)
            self.assertEqual(b.js(satz), [])  # unbekannt ist nicht dasselbe wie abgezogen

            # Ziehen: viele Zwischenwerte, eine Nachricht; der alte Stand springt nicht dazwischen
            regler = "document.getElementById('e-mikrofon_laut')"
            zieh = f"for (const w of [110, 130, 150]) {{ {regler}.value = w; {regler}.dispatchEvent(new Event('input')); }}"
            b.js(f"gehoert.length = 0; {zieh}")
            b.sende(typ="stand", einstellungen=stand)
            self.assertEqual(b.js(f"[{regler}.value, {regler}.nextSibling.textContent, gehoert.length]"), ["150", "150 %", 0])
            b.js(f"{regler}.dispatchEvent(new Event('change')); {regler}.dispatchEvent(new Event('change'))")
            time.sleep(0.7)
            self.assertEqual(b.js("gehoert"), [{"typ": "setze", "name": "mikrofon_laut", "wert": 150}])

            # Gleich wieder angefasst und dort losgelassen, wo er eben stand: Der Browser meldet dann kein `change` mehr
            b.js(f"gehoert.length = 0; for (const [w, art] of [[170, 'input'], [170, 'change'], [190, 'input'], [170, 'input'], [170, 'pointerup']])"
                 f" {{ {regler}.value = w; {regler}.dispatchEvent(new Event(art)); }}")
            time.sleep(0.7)
            self.assertEqual(b.js("gehoert"), [{"typ": "setze", "name": "mikrofon_laut", "wert": 170}])

            b.sende(typ="pegel", wert=40)
            self.assertEqual(b.js("document.querySelector('[role=meter]').getAttribute('aria-valuenow')"), "40")
            b.js("gehoert.length = 0; App.gehe('clips'); App.gehe('umwandeln')")
            self.assertEqual(b.js("gehoert"), [{"typ": "einstellungen_offen", "an": False}])


class Nachricht(unittest.TestCase):
    def test_autostart(self) -> None:
        self.assertEqual(pruefe_nachricht('{"typ":"autostart","an":true}'), ("autostart", {"an": True}))
        for kaputt in ('{"typ":"autostart"}', '{"typ":"autostart","an":null}', '{"typ":"autostart","an":1}'):
            self.assertIsNone(pruefe_nachricht(kaputt), kaputt)


if __name__ == "__main__":
    unittest.main()
