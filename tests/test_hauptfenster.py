"""Das Hauptfenster unter Linux: Bleibt es lange zu, endet der Webprozess. Die echte Seite in WebKitGTK, ohne sichtbares Fenster."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, Callable, Optional
from unittest import mock

try:
    from clipping import hauptfenster
    from gi.repository import GLib, Gtk
except (ImportError, ValueError):  # ohne GTK und WebKitGTK, etwa unter Windows
    hauptfenster = None

CLIP = {"pfad": "/nirgends/Clip A.mp4", "name": "Clip A", "dauer": 10.0, "einzeln": False, "zeit": 1.0, "wann": "Heute, 10:00",
        "bytes": 1000, "adresse": "file:///nirgends/Clip%20A.mp4", "bild": None, "stern": False}
QUADRAT = "document.querySelector('#seite-bearbeiten [data-wert=quadrat]')"


if hauptfenster:
    class Unsichtbar(Gtk.OffscreenWindow):
        def present(self) -> None:
            pass  # ein Fenster außerhalb des Bildschirms stürzt dabei ab


@unittest.skipUnless(hauptfenster, "braucht GTK und WebKitGTK")
class Zeigen(unittest.TestCase):
    """Ohne Bildschirm: Fenster und Seite sind nachgebaut."""

    def test_wer_das_fenster_wieder_oeffnet_bekommt_die_liste_neu(self) -> None:
        f = hauptfenster.Hauptfenster.__new__(hauptfenster.Hauptfenster)
        nachrichten: list[str] = []
        f._uhr, f._bei_nachricht, f._lade = 0, lambda typ, daten: nachrichten.append(typ), lambda: None
        f.fenster, f.sicht = mock.Mock(), mock.Mock()
        for ruht, sichtbar, erwartet in ((True, False, []), (False, False, ["gezeigt"]), (False, True, [])):
            nachrichten.clear()
            f._ruht = ruht  # ruht sie, lädt die Seite neu und fragt selbst mit „bereit“
            f.fenster.get_visible.return_value = sichtbar
            f.zeige()
            self.assertEqual(nachrichten, erwartet, (ruht, sichtbar))


@unittest.skipUnless(hauptfenster and os.environ.get("DISPLAY"), "braucht GTK, WebKitGTK und einen X-Bildschirm")
class Ruhe(unittest.TestCase):
    def setUp(self) -> None:
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        for patch in (mock.patch.dict(os.environ, {"CLIPSEL_ORDNER": ordner.name}),
                      mock.patch.object(hauptfenster.Gtk, "Window", Unsichtbar),  # nichts erscheint auf dem Bildschirm
                      mock.patch.object(hauptfenster, "RUHE", 1, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.nachrichten: list[tuple[str, dict]] = []
        self.enden: list[Any] = []
        self.f = hauptfenster.Hauptfenster(self.nimm)
        self.f.sicht.connect("web-process-terminated", lambda _, grund: self.enden.append(grund))
        self.addCleanup(self.f.fenster.destroy)

    def nimm(self, typ: str, daten: dict) -> None:
        """Wie der Ablauf: Auf „bereit“ kommt der Stand."""
        self.nachrichten.append((typ, daten))
        if typ == "bereit":
            self.f.sende({"typ": "stand", "clips": [CLIP], "clips_offen": 0})

    def laufe(self, sekunden: float = 0.3, bis: Optional[Callable[[], Any]] = None) -> None:
        ende = time.monotonic() + (20 if bis else sekunden)
        while time.monotonic() < ende:
            GLib.MainContext.default().iteration(False)
            if bis and bis():
                return
            time.sleep(0.005)
        if bis:
            self.fail("kam nicht")

    def js(self, code: str) -> Any:
        antwort: list[Any] = []
        self.f.sicht.evaluate_javascript(f"JSON.stringify(({code}) ?? null)", -1, None, None, None,
                                         lambda s, e, _: antwort.append(json.loads(s.evaluate_javascript_finish(e).to_string())), None)
        self.laufe(bis=lambda: antwort)
        return antwort[0]

    def oeffne(self) -> None:
        davor = self.bereit()
        self.f.zeige()
        self.laufe(bis=lambda: self.bereit() > davor)
        self.laufe()

    def bereit(self) -> int:
        return sum(typ == "bereit" for typ, _ in self.nachrichten)

    def schliesse_lange(self) -> None:
        davor = len(self.enden)
        self.f._schliessen()
        self.laufe(bis=lambda: len(self.enden) > davor)
        self.laufe()

    def toast(self) -> str:
        return self.js("document.getElementById('toast').textContent")

    def test_ohne_fenster_laedt_nichts(self) -> None:
        self.f.sende({"typ": "toast", "text": "alt"})
        self.laufe()
        self.assertIsNone(self.f.sicht.get_uri())
        self.oeffne()
        self.assertEqual(self.toast(), "")

    def test_lange_zu_beendet_den_webprozess(self) -> None:
        self.oeffne()
        del self.nachrichten[:]
        self.schliesse_lange()
        # sonst bliebe die Taste gesperrt, wenn das Fenster mitten in ihrer Eingabe zuging, und das Mikrofon an
        self.assertIn(("tasten_pause", {"an": False}), self.nachrichten)
        self.assertIn(("einstellungen_offen", {"an": False}), self.nachrichten)
        self.f.sende({"typ": "toast", "text": "alt"})
        self.laufe(1.5)
        self.assertEqual(self.bereit(), 0)  # nicht gleich wieder geladen
        self.oeffne()
        self.assertEqual(self.toast(), "")

    def test_frueh_wieder_offen_bleibt_alles(self) -> None:
        self.oeffne()
        self.f._schliessen()
        self.f.zeige()
        self.laufe(1.8)
        self.assertEqual((self.enden, self.bereit()), ([], 1))

    def test_aus_dem_clip_fenster_nach_dem_neuladen(self) -> None:
        self.oeffne()
        for nachricht, probe, soll in (
                ({"typ": "bearbeite", "pfad": CLIP["pfad"]}, "document.querySelector('#seite-bearbeiten h1').textContent", "Clip A"),
                ({"typ": "oeffne", "pfad": CLIP["pfad"]}, "document.querySelector('video[src$=\"Clip%20A.mp4\"]') !== null", True),
                ({"typ": "gehe", "seite": "umwandeln"}, "document.getElementById('seite-umwandeln').hidden", False)):
            with self.subTest(nachricht["typ"]):
                self.schliesse_lange()
                self.f.zeige()  # in dieser Reihenfolge ruft es der Ablauf
                self.f.sende(nachricht)
                self.laufe(bis=lambda: not self.f._wartend and self.f._bereit)
                self.laufe()
                self.assertEqual(self.js(probe), soll)

    def test_schnitte_bleiben(self) -> None:
        self.oeffne()
        self.f.sende({"typ": "bearbeite", "pfad": CLIP["pfad"]})
        self.laufe()
        self.js(f"{QUADRAT}.click()")  # der Schnitt ist noch offen, gemerkt ist er erst beim Verlassen
        for runde in (1, 2):  # auch ein zweites Mal, mit inzwischen geändertem Schnitt
            with self.subTest(runde=runde):
                self.schliesse_lange()
                self.oeffne()
                self.f.sende({"typ": "bearbeite", "pfad": CLIP["pfad"]})
                self.laufe()
                self.assertEqual(self.js(f"{QUADRAT}.getAttribute('aria-pressed')"), "true" if runde == 1 else "false")
                if runde == 1:
                    self.js("document.querySelector('#seite-bearbeiten [data-wert=original]').click()")

    def test_absturz(self) -> None:
        self.oeffne()
        absturz = hauptfenster.WebKit2.WebProcessTerminationReason.CRASHED
        self.f._beendet(self.f.sicht, absturz)  # offen: sofort neu
        self.laufe(bis=lambda: self.bereit() == 2)
        self.f.fenster.hide()
        self.f._beendet(self.f.sicht, absturz)  # zu: erst beim Öffnen
        self.laufe(1.0)
        self.assertEqual(self.bereit(), 2)
        self.oeffne()


if __name__ == "__main__":
    unittest.main()
