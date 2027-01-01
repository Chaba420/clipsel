"""Die Seite im echten Hauptfenster: Nachrichten, Karten, Abspielen (stumm).

Die Fensterprüfungen laufen in einem eigenen Prozess auf einer gedachten Anzeige (broadwayd, niemand ist verbunden):
so ist nie etwas auf dem Bildschirm, und WebKit lädt trotzdem Videos (in einem OffscreenWindow täte es das nicht).
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, Callable
from unittest import mock

from clipping import gemeinsam
from tests.test_bibliothek import mach_video

UNSICHTBAR = os.environ.get("CLIPSEL_SEITENTEST") == "1"
try:
    from clipping import hauptfenster, sprache
    from clipping.bibliothek import Bibliothek
    from gi.repository import Gdk, GLib, Gtk
except (ImportError, ValueError):
    hauptfenster = None


def pumpe(bis: Callable[[], bool], sekunden: float = 30) -> bool:  # neben den anderen Modulen dauert es manchmal lange
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        GLib.MainContext.default().iteration(False)
        if bis():
            return True
        time.sleep(0.005)
    return False


class Seite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # broadwayd ohne Zuschauer meldet keine Auflösung; ohne diese Zeile rechnet WebKit mit unsinnigen Maßen
        Gtk.Settings.get_default().set_property("gtk-xft-dpi", 96 * 1024)
        cls.t = tempfile.TemporaryDirectory()
        ordner = Path(cls.t.name) / "clips"
        ordner.mkdir()
        mach_video(ordner / "a #1 100% <img src=x>.mp4", 8, ton=True)
        mach_video(ordner / "zwei.mp4", 2)
        cls.umgebung = mock.patch.dict(os.environ, {"CLIPSEL_ORDNER": cls.t.name})
        cls.umgebung.start()
        cls.clips = Bibliothek(Path(cls.t.name) / "vorschau").liste(ordner)
        cls.gehoert: list[tuple[str, dict]] = []
        cls.f = hauptfenster.Hauptfenster(lambda typ, daten: cls.gehoert.append((typ, daten)))
        cls.f.sende({"typ": "stand", "einstellungen": {"laenge": 30, "taste_clip": "Alt+F9"}})  # vor dem Laden
        cls.f.zeige()
        assert pumpe(lambda: ("bereit", {}) in cls.gehoert), "die Seite meldet sich nicht"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.f.fenster.destroy()
        pumpe(lambda: False, 0.2)
        cls.umgebung.stop()
        cls.t.cleanup()

    def js(self, ausdruck: str) -> Any:
        ergebnis: list[str] = []
        self.f.sicht.evaluate_javascript(f"JSON.stringify(({ausdruck}) ?? null)", -1, None, None, None,
                                         lambda s, r: ergebnis.append(s.evaluate_javascript_finish(r).to_string()))
        self.assertTrue(pumpe(lambda: bool(ergebnis)))
        return json.loads(ergebnis[0])

    def warte(self, ausdruck: str) -> None:
        self.assertTrue(pumpe(lambda: self.js(ausdruck) is True), ausdruck)

    def setUp(self) -> None:
        self.js("document.querySelector('video').muted = true")
        self.js("App.gehe('clips')")
        self.f.sende({"typ": "stand", "clips": self.clips,
                      "zustand": {"puffer": "laeuft", "text": "", "gefuellt": 30, "aufnahme_seit": None, "flaeche": None}})
        self.warte("document.querySelectorAll('.karte').length === 2")

    def test_vor_dem_laden_gesammelt(self) -> None:
        self.assertEqual(self.js("App.stand.einstellungen.laenge"), 30)

    def test_karten_bleiben_und_namen_sind_nur_text(self) -> None:
        self.js("window.erste = document.querySelector('.karte')")
        self.f.sende({"typ": "stand", "clips": self.clips})
        self.assertTrue(self.js("window.erste === document.querySelector('.karte')"))
        self.assertIn("a #1 100% <img src=x>", self.js("[...document.querySelectorAll('.name')].map(e => e.textContent)"))
        self.assertEqual(self.js("document.querySelectorAll('.karte img').length"), 2)
        self.warte("[...document.querySelectorAll('.karte img')].every(b => b.naturalWidth > 0)")

    def test_haengende_seite_kommt_wieder(self) -> None:
        """Der Webprozess steht still. Ohne Neuladen bliebe das Fenster leer, bis Clipsel endet."""
        kinder = subprocess.run(["pgrep", "-P", str(os.getpid()), "WebKitWeb"], capture_output=True, text=True).stdout.split()
        self.assertEqual(len(kinder), 1)
        self.gehoert.clear()
        with mock.patch.object(hauptfenster, "HAENGT", 1, create=True):
            os.kill(int(kinder[0]), signal.SIGSTOP)
            try:
                for art in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):  # erst daran merkt WebKit es
                    klick = Gdk.Event.new(art)
                    klick.button.window, klick.button.button = self.f.sicht.get_window(), 1
                    klick.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
                    self.f.sicht.event(klick)
                self.assertTrue(pumpe(lambda: ("bereit", {}) in self.gehoert), "die Seite bleibt stehen")
            finally:
                try:
                    os.kill(int(kinder[0]), signal.SIGCONT)
                except ProcessLookupError:
                    pass  # beendet, wie es sein soll
        self.f.sende({"typ": "stand", "einstellungen": {"laenge": 30, "taste_clip": "Alt+F9"}})

    def test_video_laeuft_und_haelt_beim_verlassen(self) -> None:
        pfad = next(c["pfad"] for c in self.clips if "#1" in c["pfad"])
        self.f.sende({"typ": "oeffne", "pfad": pfad})
        self.warte("document.querySelector('video').currentTime > 0.3")
        erst = self.js("document.querySelector('video').currentTime")
        self.f.sende({"typ": "stand", "clips": self.clips})  # ein neuer Stand bricht nichts ab
        self.warte(f"document.querySelector('video').currentTime > {erst + 0.5}")
        self.assertTrue(self.js("document.querySelector('video').muted"))
        self.js("App.gehe('einstellungen')")
        self.assertEqual(self.js("[document.querySelector('video').paused, document.querySelector('video').getAttribute('src')]"),
                         [True, None])

    def test_verwalten_beim_abspielen(self) -> None:
        """Umbenennen lässt das Video los und spielt danach weiter; der Papierkorb fragt vorher."""
        pfad = next(c["pfad"] for c in self.clips if "#1" in c["pfad"])
        self.f.sende({"typ": "oeffne", "pfad": pfad})
        self.warte("document.querySelector('video').currentTime > 0.3")
        self.js("void (window.druecke = (e, key) => e.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))) || 0")
        self.gehoert.clear()
        self.js("druecke(document.querySelector('video'), 'F2')")
        self.js("(document.querySelector('.umbenennen input').value = 'neu', druecke(document.querySelector('.umbenennen input'), 'Enter'))")
        self.assertIsNone(self.js("document.querySelector('video').getAttribute('src')"))
        self.assertTrue(pumpe(lambda: self.gehoert == [("umbenennen", {"pfad": pfad, "name": "neu"})]))
        self.f.sende({"typ": "umbenannt", "pfad": pfad, "clip": None})
        self.warte("!document.querySelector('video').paused && document.querySelector('video').currentTime > 0.3")
        self.js("druecke(document.querySelector('.umbenennen input'), 'Escape')")
        self.js("druecke(document.querySelector('video'), 'Delete')")
        self.assertTrue(self.js("document.querySelector('dialog').open"))
        self.js("document.querySelector('dialog .p').click()")
        self.assertEqual(self.js("[document.querySelector('dialog').open, document.querySelector('video').getAttribute('src')]"), [False, None])
        self.assertTrue(pumpe(lambda: self.gehoert[1:] == [("loeschen", {"pfad": pfad})]))

    def test_schliessen_versteckt_und_haelt_das_video(self) -> None:
        self.f.sende({"typ": "oeffne", "pfad": self.clips[0]["pfad"]})
        self.warte("document.querySelector('video').currentTime > 0.2")
        self.f.fenster.close()
        self.assertTrue(pumpe(lambda: not self.f.fenster.get_visible()))
        self.warte("document.querySelector('video').paused")
        self.f.zeige()
        self.assertTrue(self.f.fenster.get_visible())

    def test_oeffnen_bevor_die_liste_kommt(self) -> None:
        self.f.sende({"typ": "stand", "clips": []})
        self.f.sende({"typ": "oeffne", "pfad": self.clips[0]["pfad"]})
        self.assertIsNone(self.js("document.querySelector('video').getAttribute('src')"))
        self.f.sende({"typ": "stand", "clips": self.clips})
        self.assertEqual(self.js("document.querySelector('video').getAttribute('src')"), self.clips[0]["adresse"])

    def test_leere_liste(self) -> None:
        self.f.sende({"typ": "stand", "clips": []})
        self.assertIn("Alt + F9", self.js("document.querySelector('.leer').textContent"))

    def test_masse(self) -> None:
        self.assertEqual(self.js("[innerWidth, getComputedStyle(document.querySelector('h1')).fontSize]"), [1360, "26px"])

    def test_knoepfe_melden_sich(self) -> None:
        self.gehoert.clear()
        self.js("['#knopf-pause', '#knopf-aufnahme', '#knopf-clip', '.karte .verweis'].forEach(s => document.querySelector(s).click())")
        self.assertTrue(pumpe(lambda: len(self.gehoert) == 4))
        self.assertEqual(self.gehoert, [("pause", {"an": True}), ("aufnahme", {}), ("clip", {}),
                                        ("kopieren", {"pfad": self.clips[0]["pfad"]})])

    def test_aufnahme_mit_laufender_zeit(self) -> None:
        self.f.sende({"typ": "stand", "zustand": {"puffer": "laeuft", "text": "", "aufnahme_seit": time.time() - 83}})
        self.assertEqual(self.js("document.querySelector('#knopf-aufnahme').textContent"), "Aufnahme stoppen")
        self.warte("/^1:(2[4-9]|[3-5]\\d)$/.test(document.querySelector('.uhr').textContent)")  # auf einem vollen Rechner fehlt mal eine Sekunde

    def test_fremde_adressen_und_fenster_gesperrt(self) -> None:
        self.js("window.marke = 1")
        self.js("(window.open('zwei.html'), location.href = 'stil.css', true)")
        pumpe(lambda: False, 0.5)
        self.assertEqual(self.js("window.marke"), 1)

    def test_andere_sprache_laedt_neu(self) -> None:
        self.addCleanup(sprache.stelle, "de")
        for wahl in ("en", "de"):
            self.js("window.marke = 1")
            self.gehoert.clear()
            sprache.stelle(wahl)
            self.f.neue_sprache()
            self.f.sende({"typ": "stand", "einstellungen": {"laenge": 60, "taste_clip": "Alt+F9"}})  # geht nicht an die alte Seite verloren
            self.assertTrue(pumpe(lambda: ("bereit", {}) in self.gehoert), wahl)
            self.warte("App.stand.einstellungen.laenge === 60")
            pumpe(lambda: False, 0.3)
            self.assertEqual(self.js("[location.hash, window.marke]"), [f"#{wahl}", None])
        self.f.sende({"typ": "stand", "einstellungen": {"laenge": 30, "taste_clip": "Alt+F9"}})


@unittest.skipIf(UNSICHTBAR, "äußerer Lauf")
@unittest.skipUnless(hauptfenster and shutil.which("broadwayd"), "ohne GTK oder broadwayd")
class Unsichtbar(unittest.TestCase):
    def test_seite_im_fenster(self) -> None:
        nummer = str(100 + os.getpid() % 800)
        umgebung = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        umgebung.update(GDK_BACKEND="broadway", BROADWAY_DISPLAY=f":{nummer}", CLIPSEL_SEITENTEST="1")
        with tempfile.TemporaryDirectory() as t:
            anzeige = subprocess.Popen(["broadwayd", "--unixsocket", f"{t}/http", f":{nummer}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                ende = time.monotonic() + 30
                while not Path(t, "http").exists() and time.monotonic() < ende:
                    time.sleep(0.05)
                time.sleep(0.5)
                lauf = subprocess.run([sys.executable, "-W", "error::ResourceWarning", "-m", "unittest", "tests.test_seite.Seite"],
                                      cwd=Path(__file__).resolve().parent.parent, env=umgebung, capture_output=True,
                                      text=True, errors="replace", timeout=300)
            finally:
                anzeige.terminate()
                anzeige.wait(10)
        self.assertEqual(lauf.returncode, 0, lauf.stderr[-4000:])
        self.assertRegex(lauf.stderr, r"Ran 13 tests in [\d.]+s\s+OK\n")  # wirklich gelaufen, nichts übersprungen


class Nachrichten(unittest.TestCase):
    def test_pruefung(self) -> None:
        pruefe = gemeinsam.pruefe_nachricht
        self.assertEqual(pruefe('{"typ":"clip","zuviel":1}'), ("clip", {}))
        self.assertEqual(pruefe('{"typ":"setze","name":"laenge","wert":null}'), ("setze", {"name": "laenge", "wert": None}))
        for name in ("ordner", "ordner_gesehen", "platz_gewarnt"):  # den Clip-Ordner wählt nur der Nutzer im Ordnerdialog
            self.assertIsNone(pruefe(json.dumps({"typ": "setze", "name": name, "wert": "/etc"})), name)
        for kaputt in ("", "[]", "{}", '{"typ":7}', '{"typ":"loesche"}', '{"typ":"pause"}', '{"typ":"pause","an":1}',
                       '{"typ":"kopieren","pfad":[]}', '{"typ":"setze","name":"x"}', "[" * 100000):
            self.assertIsNone(pruefe(kaputt), kaputt[:40])


if not UNSICHTBAR:
    del Seite  # nur im eigenen Prozess, siehe Unsichtbar


if __name__ == "__main__":
    unittest.main()
