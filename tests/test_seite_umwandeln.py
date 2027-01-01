"""Die Seite „Umwandeln“ in Chromium, die neuen Nachrichten und das Hineinziehen (GTK und WebView2)."""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from clipping.gemeinsam import pruefe_nachricht

try:
    from clipping import hauptfenster as gtk_fenster
except (ImportError, ValueError):
    gtk_fenster = None

SEITE = Path(__file__).resolve().parent.parent / "clipping" / "ui" / "index.html"
CHROME = next(filter(None, map(shutil.which, (os.environ.get("CHROME", ""), "google-chrome", "chromium", "chromium-browser"))), None)
# stellt die Brücke von WebView2 nach und schreibt mit, was die Seite schickt
BRUECKE = """window.gehoert = []; window.gezogen = [];
window.chrome = window.chrome || {};
window.chrome.webview = {
  postMessage: (t) => window.gehoert.push(JSON.parse(t)),
  postMessageWithAdditionalObjects: (t, dateien) => window.gezogen.push([JSON.parse(t), [...dateien].map((d) => d.name)]),
};"""


class Browser:
    """Chromium ohne Fenster, gesteuert über das DevTools-Protokoll auf zwei Pipes (Deskriptoren 3 und 4)."""

    def __init__(self, ordner: str) -> None:
        import fcntl
        lies_kind, schreib = os.pipe()
        lies, schreib_kind = os.pipe()
        hoch = [fcntl.fcntl(fd, fcntl.F_DUPFD, 10) for fd in (lies_kind, schreib_kind)]
        os.close(lies_kind)
        os.close(schreib_kind)

        def verlege() -> None:
            os.dup2(hoch[0], 3)
            os.dup2(hoch[1], 4)

        args = [CHROME, "--headless=new", "--remote-debugging-pipe", f"--user-data-dir={ordner}", "--no-first-run",
                "--disable-gpu", "--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND", "about:blank"]
        if os.geteuid() == 0:
            args.insert(1, "--no-sandbox")
        self.prozess = subprocess.Popen(args, preexec_fn=verlege, close_fds=False,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for fd in hoch:
            os.close(fd)
        self.lies, self.schreib, self.rest, self.nummer, self.sitzung = lies, schreib, b"", 0, None
        ziel = self.rufe("Target.createTarget", url="about:blank")["targetId"]
        self.sitzung = self.rufe("Target.attachToTarget", targetId=ziel, flatten=True)["sessionId"]
        self.rufe("Page.enable")
        self.rufe("Page.addScriptToEvaluateOnNewDocument", source=BRUECKE)
        self.groesse(1360, 860)
        self.rufe("Page.navigate", url=SEITE.as_uri())
        ende = time.monotonic() + 15
        while self.js("window.App && gehoert.some((n) => n.typ === 'bereit')") is not True:
            assert time.monotonic() < ende, "die Seite meldet sich nicht"
            time.sleep(0.05)

    def rufe(self, methode: str, **werte):
        self.nummer += 1
        befehl = {"id": self.nummer, "method": methode, "params": werte}
        if self.sitzung:
            befehl["sessionId"] = self.sitzung
        os.write(self.schreib, json.dumps(befehl).encode() + b"\0")
        while True:
            while b"\0" not in self.rest:
                stueck = os.read(self.lies, 65536)
                assert stueck, "Chromium ist weg"
                self.rest += stueck
            text, self.rest = self.rest.split(b"\0", 1)
            antwort = json.loads(text)
            if antwort.get("id") == self.nummer:
                assert "error" not in antwort, antwort["error"]
                return antwort["result"]

    def js(self, ausdruck: str):
        r = self.rufe("Runtime.evaluate", expression=ausdruck, returnByValue=True)
        assert "exceptionDetails" not in r, r["exceptionDetails"]
        return r["result"].get("value")

    def sende(self, **nachricht) -> None:
        self.js(f"App.empfange({json.dumps(nachricht)})")

    def groesse(self, breite: int, hoehe: int) -> None:
        self.rufe("Emulation.setDeviceMetricsOverride", width=breite, height=hoehe, deviceScaleFactor=1, mobile=False)

    def foto(self, ziel: Path) -> None:
        daten = self.rufe("Page.captureScreenshot", captureBeyondViewport=True)["data"]
        ziel.write_bytes(base64.b64decode(daten))

    def ziehe(self, art: str, dateien: list[str]) -> None:
        self.rufe("Input.dispatchDragEvent", type=art, x=300, y=200,
                  data={"items": [], "files": dateien, "dragOperationsMask": 1})

    def schliesse(self) -> None:
        self.prozess.terminate()
        self.prozess.wait(10)
        os.close(self.lies)
        os.close(self.schreib)


def datei(id: str, name: str, zustand: str = "bereit", art: str = "video", **weiteres) -> dict:
    return {"id": id, "name": name, "art": art, "dauer": 83.0, "zustand": zustand, "anteil": 0.0, "text": "",
            "ergebnis": None, **weiteres}


ZEILE = "document.querySelectorAll('.um-zeile')"
LOS = "document.querySelector('.um-los')"


def knopf(wert: str) -> str:
    return f"document.querySelector('#seite-umwandeln [data-wert={wert}]')"


@unittest.skipUnless(os.name == "posix" and CHROME, "ohne Chromium")
class Seite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.b = Browser(cls.t.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.b.schliesse()
        cls.t.cleanup()

    def setUp(self) -> None:
        self.b.js(f"App.gehe('umwandeln'); {knopf('mp4')}.click(); {knopf('mittel')}.click()")
        self.stand()
        self.b.js("gehoert.length = 0; gezogen.length = 0")

    def stand(self, *dateien: dict) -> None:
        self.b.sende(typ="stand", dateien=list(dateien))

    def gehoert(self) -> list:
        return self.b.js("gehoert")

    def test_nachrichten(self) -> None:
        self.stand(datei("d1", "a.mp4", "laeuft", anteil=0.4), datei("d2", "b.mp4", "fertig", ergebnis="/x/b.webm"),
                   datei("d3", "c.mp4"))
        self.b.js("document.querySelector('.um-ablage').click()")
        self.b.js(f"{knopf('opus')}.click(); {knopf('klein')}.click(); {LOS}.click()")
        self.b.js("[...document.querySelectorAll('.um-knoepfe button:not([hidden])')].forEach((k) => k.click())")
        erwartet = [{"typ": "dateien_waehlen"}, {"typ": "umwandeln", "format": "opus", "qualitaet": "klein", "groesse": 0, "ids": ["d3"]},
                    {"typ": "datei_abbrechen", "id": "d1"}, {"typ": "kopieren", "pfad": "/x/b.webm"},
                    {"typ": "datei_weg", "id": "d2"}, {"typ": "datei_weg", "id": "d3"}]
        self.assertEqual(self.gehoert(), erwartet)
        for n in erwartet:  # Seite und Prüfung in Python passen zusammen
            self.assertIsNotNone(pruefe_nachricht(json.dumps(n)), n)

    def test_ohne_fuelltexte(self) -> None:
        """Unter der Gruppe, aus der nichts gewählt ist, steht nichts, ohne Dateien auch nicht in der Liste."""
        saetze = "['.um-video', '.um-ton'].map((g) => document.querySelector(g + ' .um-satz').textContent)"
        self.assertEqual(self.b.js(saetze), ["MP4 läuft fast überall.", ""])
        self.b.js(f"{knopf('mp3')}.click()")
        self.assertEqual(self.b.js(saetze), ["", "MP3 spielt fast jedes Gerät."])
        self.assertNotIn("Noch keine Datei", self.b.js("document.getElementById('seite-umwandeln').textContent"))

    def test_liste_bleibt_stehen(self) -> None:
        self.stand(datei("d1", "<img src=x>.mp4", "laeuft", anteil=0.25), datei("d2", "b.mp4"))
        self.assertEqual(self.b.js("document.querySelector('.um-name').textContent"), "<img src=x>.mp4")
        self.assertEqual(self.b.js(f"{ZEILE}[0].querySelector('.um-notiz').textContent"), "1:23 · Wird umgewandelt, 25 %")
        self.b.js(f"window.erste = {ZEILE}[0]; erste.querySelectorAll('button')[1].focus();"
                  "window.aenderungen = new MutationObserver(() => {});"
                  "aenderungen.observe(document.getElementById('seite-umwandeln'), "
                  "{subtree: true, childList: true, characterData: true, attributes: true})")
        self.stand(datei("d1", "<img src=x>.mp4", "laeuft", anteil=0.25), datei("d2", "b.mp4"))
        self.assertEqual(self.b.js("aenderungen.takeRecords().filter((a) => a.type === 'childList').length"), 0)
        self.stand(datei("d1", "<img src=x>.mp4", "laeuft", anteil=0.5), datei("d2", "b.mp4"))
        self.assertEqual(self.b.js(f"[erste === {ZEILE}[0], document.activeElement.textContent]"), [True, "Abbrechen"])
        # fertig: Abbrechen verschwindet, der Fokus bleibt in der Zeile, beim nächsten Schritt
        self.stand(datei("d1", "a.mp4", "fertig", text="Fertig: a (2).mp4", ergebnis="/x/a (2).mp4"), datei("d2", "b.mp4"))
        self.assertEqual(self.b.js(f"[{ZEILE}[0].contains(document.activeElement), document.activeElement.textContent]"),
                         [True, "Kopieren"])
        self.stand(datei("d2", "b.mp4"))  # entfernt: weiter in der Nachbarzeile
        self.assertEqual(self.b.js(f"[{ZEILE}.length, {ZEILE}[0].contains(document.activeElement)]"), [1, True])
        self.stand()
        self.assertEqual(self.b.js("document.activeElement.className"), "um-ablage")

    def test_sperren(self) -> None:
        gesperrt = f"{LOS}.disabled"
        self.assertTrue(self.b.js(gesperrt))  # keine Datei
        self.stand(datei("d1", "ton.wav", art="ton"))
        self.assertTrue(self.b.js(gesperrt))
        self.assertIn("Nur Ton, bitte ein Tonformat wählen", self.b.js(f"{ZEILE}[0].textContent"))
        self.b.js(f"{knopf('flac')}.click()")
        self.assertEqual(self.b.js(f"[{gesperrt}, {LOS}.textContent, {knopf('klein')}.disabled, {knopf('beste')}.disabled]"),
                         [False, "1 Datei in FLAC umwandeln", True, True])
        self.assertIn("ohne Verlust", self.b.js("document.querySelector('.um-guete .um-satz').textContent"))
        self.b.js(f"{knopf('wav')}.click()")
        self.assertTrue(self.b.js(f"{knopf('mittel')}.disabled"))
        self.b.js(f"{knopf('mp3')}.click()")
        self.assertFalse(self.b.js(f"{knopf('mittel')}.disabled"))
        self.stand(datei("d1", "a.mp4", "wartet"), datei("d2", "b.mp4", "laeuft"))
        self.assertTrue(self.b.js(gesperrt))

    def test_fertiges_nicht_noch_einmal(self) -> None:
        self.stand(datei("f1", "a.mov"))
        self.b.js(f"{LOS}.click()")
        self.stand(datei("f1", "a.mov", "fertig", text="Fertig: a.mp4", ergebnis="/x/a.mp4"))
        self.assertTrue(self.b.js(f"{LOS}.disabled"))
        self.b.js(f"{knopf('beste')}.click()")
        self.assertFalse(self.b.js(f"{LOS}.disabled"))

    def test_fertiges_bleibt_solange_anderes_wartet(self) -> None:
        text = f"{LOS}.textContent"
        fertig = datei("f1", "a.mov", "fertig", text="Fertig: a.mp4", ergebnis="/x/a.mp4")
        self.b.js(f"{knopf('gif')}.click()")
        self.stand(fertig, datei("f2", "b.mov"), datei("f3", "c.mov", "fehler", text="Ging nicht."), datei("f4", "d.wav", art="ton"))
        self.assertEqual(self.b.js(text), "2 Dateien in GIF umwandeln")
        self.b.js(f"{LOS}.click()")
        self.assertEqual(self.gehoert()[-1]["ids"], ["f2", "f3"])
        self.stand(fertig, datei("f2", "b.mov", "laeuft"))  # noch nicht fertig: das Fertige bleibt außen vor
        self.assertEqual(self.b.js(f"[{LOS}.disabled, {text}]"), [True, "In GIF umwandeln"])
        self.stand(fertig, datei("f5", "e.mov", "fertig", text="Fertig: e.mp4", ergebnis="/x/e.mp4"), datei("f4", "d.wav", art="ton"))
        self.assertEqual(self.b.js(text), "2 Dateien in GIF umwandeln")  # alle passenden fertig: alle ins neue Ziel
        self.b.js(f"{LOS}.click()")
        self.assertEqual(self.gehoert()[-1]["ids"], ["f1", "f5"])
        self.assertIsNotNone(pruefe_nachricht(json.dumps(self.gehoert()[-1])))

    def test_wasserzeichen_ist_ein_anderes_ziel(self) -> None:
        self.addCleanup(self.b.sende, typ="stand", einstellungen={})
        fertig = datei("w1", "a.mov", "fertig", text="Fertig: a.mp4", ergebnis="/x/a.mp4")
        for format, gesperrt in (("mp4", False), ("mp3", True)):  # reiner Ton hat keines
            self.b.sende(typ="stand", einstellungen={"wasserzeichen": False})
            self.b.js(f"{knopf(format)}.click()")
            self.stand(datei("w1", "a.mov"))
            self.b.js(f"{LOS}.click()")
            self.stand(fertig)
            self.assertTrue(self.b.js(f"{LOS}.disabled"))
            self.b.sende(typ="stand", einstellungen={"wasserzeichen": True})
            self.assertEqual(self.b.js(f"{LOS}.disabled"), gesperrt, format)

    def test_ansage(self) -> None:
        ansage = "document.querySelector('#seite-umwandeln [role=status]').textContent"
        self.stand(datei("a", "a.mp4", "fertig", text="Fertig: a.webm"), datei("b", "b.mp4", "laeuft"))
        self.assertEqual(self.b.js(ansage), "")  # war schon vorher fertig
        self.stand(datei("a", "a.mp4", "fertig", text="Fertig: a.webm"), datei("b", "b.mp4", "fehler", text="Ging nicht."))
        self.assertEqual(self.b.js(ansage), "b.mp4: Ging nicht.")

    def test_fokus_nach_dem_start(self) -> None:
        """Gesperrt verlor der Knopf den Fokus an nichts. Wer mit der Tastatur arbeitet, hat am Ende „Kopieren“ unter dem Finger."""
        wo = "document.activeElement.getAttribute('aria-label')"
        self.stand(datei("f1", "a.mov"), datei("f2", "b.mov"))
        self.b.js(f"{LOS}.focus(); {LOS}.click()")
        self.stand(datei("f1", "a.mov", "laeuft"), datei("f2", "b.mov", "wartet"))
        self.assertEqual(self.b.js(wo), "a.mov abbrechen")
        self.stand(datei("f1", "a.mov", "fertig", text="Fertig: a.mp4", ergebnis="/x/a.mp4"), datei("f2", "b.mov", "laeuft"))
        self.assertEqual(self.b.js(wo), "a.mov Ergebnis kopieren")
        self.stand(datei("f1", "a.mov", "laeuft"), datei("f2", "b.mov", "wartet"))
        self.b.js("document.querySelector('.um-ablage').focus()")
        self.stand(datei("f1", "a.mov", "fertig", text="Fertig: a.mp4", ergebnis="/x/a.mp4"), datei("f2", "b.mov", "laeuft"))
        self.assertEqual(self.b.js("document.activeElement.className"), "um-ablage")

    def test_groesse(self) -> None:
        self.stand(datei("g1", "a.mov"), datei("g2", "b.mov", dauer=900.0))
        satz = "document.querySelector('.um-groesse .um-satz').textContent"
        zehn = "document.querySelector('.um-groesse [data-wert=\"10\"]')"
        self.assertIn("Für Discord ohne Nitro nimm 20 MB.", self.b.js(satz))
        self.b.js(f"{zehn}.click()")
        self.assertIn("Höchstens 13 Minuten", self.b.js(satz))  # die längste Datei zählt
        self.stand(datei("g1", "a.mov"))
        self.assertIn("sichtbar unschärfer", self.b.js(satz))
        self.stand(datei("g1", "a.mov"), datei("g3", "c.mov", dauer=900.0, bytes=5_000_000))
        self.assertIn("sichtbar unschärfer", self.b.js(satz))  # die längste passt schon, die andere nicht
        self.stand(datei("g1", "a.mov", bytes=5_000_000))
        self.assertEqual(self.b.js(satz), "Das Ergebnis bleibt unter 10 MB.")
        self.b.js(f"{LOS}.click()")
        self.stand(datei("g1", "a.mov", "fertig", text="Fertig: a.mp4", ergebnis="/x/a.mp4"))
        self.assertTrue(self.b.js(f"{LOS}.disabled"))
        self.b.js(f"{zehn}.previousElementSibling.click()")  # andere Größe: wieder etwas zu tun
        self.assertFalse(self.b.js(f"{LOS}.disabled"))
        self.b.js(f"{zehn}.click(); {knopf('avi')}.click()")
        self.assertTrue(self.b.js(f"{zehn}.disabled"))
        self.assertIn("nur für MP4, MKV, WebM und MOV", self.b.js(satz))
        self.b.js(f"{LOS}.click()")
        self.assertEqual([(n["format"], n["groesse"]) for n in self.gehoert()], [("mp4", 10), ("avi", 0)])
        self.b.js(f"{knopf('mp4')}.click(); {zehn}.previousElementSibling.click()")

    def test_hineinziehen(self) -> None:
        pfade = [str(Path(self.t.name) / n) for n in ("eins.mp4", "zwei #2.wav")]
        for p in pfade:
            Path(p).write_bytes(b"x")
        self.b.js("App.gehe('clips')")
        self.b.ziehe("dragEnter", pfade)
        self.b.ziehe("dragOver", pfade)
        self.assertTrue(self.b.js("document.querySelector('.um-ablage').classList.contains('um-darueber')"))
        self.b.ziehe("drop", pfade)
        self.assertEqual(self.b.js("gezogen"), [[{"typ": "abgelegt"}, ["eins.mp4", "zwei #2.wav"]]])
        self.assertEqual(self.b.js("[location.href, document.getElementById('seite-umwandeln').hidden, "
                                   "document.querySelector('.um-ablage').classList.contains('um-darueber')]"),
                         [SEITE.as_uri(), False, False])
        self.assertNotIn("dateien", [n["typ"] for n in self.gehoert()])

    def test_schmal_ohne_querlauf(self) -> None:
        self.stand(datei("d1", "x" * 200 + ".mp4", "fertig", text="Fertig: " + "y" * 200, ergebnis="/x/y"))
        for breite in (1360, 800):
            self.b.groesse(breite, 860)
            self.assertLessEqual(self.b.js("document.documentElement.scrollWidth"), breite)
        self.b.groesse(1360, 860)


class Nachrichten(unittest.TestCase):
    def test_neue_typen(self) -> None:
        schnitt = {"typ": "schneiden", "pfad": "/a.mp4", "anfang": 0, "ende": 2.5, "ausschnitt": "original",
                   "lautstaerke": 100, "format": "mp4", "groesse": 10, "kopieren": False}
        self.assertEqual(pruefe_nachricht(json.dumps(schnitt))[1]["ende"], 2.5)
        for feld in ("anfang", "ende", "lautstaerke", "groesse"):
            for wert in ("true", "NaN", "Infinity", "-Infinity", '"1"', "null", "1" + "0" * 400, "1e999"):
                text = json.dumps({**schnitt, feld: "§"}).replace('"§"', wert)
                self.assertIsNone(pruefe_nachricht(text), (feld, wert[:20]))
        # Stücke und Tempo dürfen fehlen, aber nicht falsch sein
        self.assertEqual(pruefe_nachricht(json.dumps(schnitt))[1], {k: w for k, w in schnitt.items() if k != "typ"})
        dazu = {"stuecke": [[0, 1], [2, 2.5]], "tempo": 0.5, "lage": 0.25, "blende": True, "computer": 50, "mikrofon": 0}
        self.assertEqual(pruefe_nachricht(json.dumps({**schnitt, **dazu, "fremd": 1}))[1], {k: w for k, w in {**schnitt, **dazu}.items() if k != "typ"})
        for falsch in ({"computer": "0"}, {"mikrofon": None}, {"mikrofon": True}, {"lage": "0"}, {"lage": None}, {"lage": True}, {"blende": 1}, {"blende": None}, {"blende": "true"}, {"tempo": "2"}, {"tempo": None}, {"tempo": True}, {"stuecke": None}, {"stuecke": []}, {"stuecke": [1, 2]}, {"stuecke": [[1]]},
                       {"stuecke": [[1, 2, 3]]}, {"stuecke": [[1, "2"]]}, {"stuecke": [[1, True]]}, {"stuecke": {"0": [1, 2]}}, {"stuecke": [[0, 1]] * 5001}):
            self.assertIsNone(pruefe_nachricht(json.dumps({**schnitt, **falsch})), str(falsch)[:60])
        bild = {"typ": "standbild", "pfad": "/a.mp4", "zeit": 1.5, "ausschnitt": "original"}
        self.assertIsNotNone(pruefe_nachricht(json.dumps(bild)))
        self.assertIsNone(pruefe_nachricht(json.dumps({**bild, "zeit": "1"})))
        self.assertEqual(pruefe_nachricht(json.dumps({**bild, "lage": 1}))[1]["lage"], 1)
        self.assertIsNone(pruefe_nachricht(json.dumps({**bild, "lage": False})))
        verbund = {"typ": "zusammenfuegen", "pfade": ["/a.mp4", "/b.mp4"], "groesse": 10}
        self.assertIsNotNone(pruefe_nachricht(json.dumps(verbund)))
        for falsch in ({"pfade": []}, {"pfade": "/a.mp4"}, {"pfade": ["/a.mp4", 1]}, {"groesse": "10"}, {"groesse": True}, {"groesse": None}):
            self.assertIsNone(pruefe_nachricht(json.dumps({**verbund, **falsch})), falsch)
        for gut in ('{"typ":"zusammenfuegen_abbrechen"}', '{"typ":"dateien_waehlen"}', '{"typ":"schnitt_abbrechen"}', '{"typ":"zum_umwandeln","pfad":"/a"}',
                    '{"typ":"datei_weg","id":"d1"}', '{"typ":"datei_abbrechen","id":"d1"}'):
            self.assertIsNotNone(pruefe_nachricht(gut), gut)
        for kaputt in ('{"typ":"dateien","pfade":["/etc/passwd"]}', '{"typ":"abgelegt"}', '{"typ":"datei_weg","id":1}',
                       '{"typ":"umwandeln","format":"mp4"}', '{"typ":"umwandeln","format":"mp4","qualitaet":"klein"}'):
            self.assertIsNone(pruefe_nachricht(kaputt), kaputt)


@unittest.skipUnless(gtk_fenster, "ohne GTK")
class HineinziehenGtk(unittest.TestCase):
    """Die Handler direkt: ohne sichtbares Fenster gibt es keinen echten Zug."""

    def setUp(self) -> None:
        self.f = gtk_fenster.Hauptfenster.__new__(gtk_fenster.Hauptfenster)
        self.gehoert: list = []
        self.skripte: list[str] = []
        self.f._bei_nachricht = lambda typ, daten: self.gehoert.append((typ, daten))
        self.f._fuehre = self.skripte.append
        self.f._bereit, self.f._schwebt, self.f._abgelegt, self.f._wartend, self.f._gezogen = True, False, False, [], ()
        self.f._ruht = False
        self.sicht = self.f.sicht = mock.Mock()
        self.kontext = mock.Mock()
        self.kontext.list_targets.return_value = [gtk_fenster.Gdk.Atom.intern("text/uri-list", False)]
        for ziel in (mock.patch.object(gtk_fenster.Gdk, "drag_status"), mock.patch.object(gtk_fenster.Gtk, "drag_finish")):
            ziel.start()
            self.addCleanup(ziel.stop)

    def lege_ab(self, adressen: list[str]) -> None:
        self.assertTrue(self.f._legt_ab(self.sicht, self.kontext, 1, 1, 0))
        daten = mock.Mock()
        daten.get_uris.return_value = adressen
        self.f._empfange_adressen(self.sicht, self.kontext, 1, 1, daten, 0, 0)

    def test_nur_lokale_adressen(self) -> None:
        self.assertEqual(gtk_fenster.lokale_pfade([
            "file:///a/b%20c%23%3F.mp4", "file://localhost/d", "file://server/e", "https://example.org/f", "smb://g/h",
            "file:relativ", "file:///nul%00", "file://[kaputt", "/ohne/schema"]), ["/a/b c#?.mp4", "/d"])
        self.assertEqual(os.fsencode(gtk_fenster.lokale_pfade(["file:///%ff"])[0]), b"/\xff")

    def test_ziehen_und_ablegen(self) -> None:
        for _ in range(3):
            self.assertTrue(self.f._zieht(self.sicht, self.kontext, 1, 1, 0))
        self.f._verlaesst(self.sicht, self.kontext, 0)
        self.assertEqual(self.skripte, ["App.ziehen(true)", "App.ziehen(false)"])
        self.lege_ab(["file:///a.mp4", "https://example.org/b"])
        self.assertEqual(self.gehoert, [("dateien", {"pfade": ["/a.mp4"]})])
        self.assertIn('"umwandeln"', self.skripte[-1])
        gtk_fenster.Gtk.drag_finish.assert_called_with(self.kontext, True, False, 0)
        self.sicht.stop_emission_by_name.assert_any_call("drag-data-received")

    def test_fremdes_meldet_nichts(self) -> None:
        self.lege_ab(["https://example.org/a.mp4"])
        self.assertEqual(self.gehoert, [])
        self.assertIn("Nur Dateien von diesem Computer", self.skripte[-1])
        self.kontext.list_targets.return_value = [gtk_fenster.Gdk.Atom.intern("text/plain", False)]
        self.assertFalse(self.f._zieht(self.sicht, self.kontext, 1, 1, 0))
        self.assertFalse(self.f._legt_ab(self.sicht, self.kontext, 1, 1, 0))

    def test_eigene_clips_hinausziehen(self) -> None:
        maus, gedrueckt = object(), gtk_fenster.Gdk.ModifierType.BUTTON1_MASK
        self.f.fenster, kontext = mock.Mock(), mock.Mock()
        self.f.fenster.drag_begin_with_coordinates.return_value = kontext
        lage = self.f.fenster.get_window.return_value.get_device_position
        lage.return_value = (None, 1, 1, gedrueckt)
        beginnt = self.f.fenster.drag_begin_with_coordinates
        ende = [gtk_fenster.json.dumps({"typ": "gezogen"})]

        def gesendet() -> list[str]:
            return [s.removeprefix("App.empfange(").removesuffix(")") for s in self.skripte]
        with mock.patch.object(gtk_fenster.Gtk, "drag_set_icon_name"):
            self.f._druck = None
            self.f.ziehe([Path("/a")])  # ohne Mausdruck kein Zug
            self.assertEqual((beginnt.called, gesendet()), (False, ende))
            for knopf_nummer in (1, 3):
                druck = mock.Mock(get_button=lambda n=knopf_nummer: (True, n))
                druck.copy.return_value = mock.Mock(get_device=lambda: maus)
                self.assertFalse(self.f._merke_druck(self.sicht, druck))  # WebKit bekommt ihn trotzdem
            self.assertIs(self.f._druck.get_device(), maus)
            lage.return_value = (None, 1, 1, gtk_fenster.Gdk.ModifierType(0))
            self.f.ziehe([Path("/a")])  # schon losgelassen
            self.assertEqual((beginnt.called, gesendet()), (False, ende * 2))
            lage.return_value = (None, 1, 1, gedrueckt)
            self.f.ziehe([Path("/a b.mp4"), Path("/ü.mp4")])
            self.f.ziehe([Path("/c")])  # nur einer zur selben Zeit
        beginnt.assert_called_once()
        (los,), _ = self.sicht.event.call_args  # WebKit erfährt vom Loslassen sonst nie und überhört den nächsten Druck
        self.assertEqual((los.type, los.button.x), (gtk_fenster.Gdk.EventType.BUTTON_RELEASE, -1))
        self.assertEqual(beginnt.call_args[0][1], gtk_fenster.Gdk.DragAction.COPY)
        daten = mock.Mock()
        self.f._liefere(self.f.fenster, kontext, daten, 0, 0)
        self.assertEqual(daten.set.call_args[0][2], b"file:///a%20b.mp4\r\nfile:///%C3%BC.mp4\r\n")
        self.assertTrue(self.f._zieht(self.sicht, self.kontext, 1, 1, 0))  # über Clipsel selbst: nein
        gtk_fenster.Gdk.drag_status.assert_called_with(self.kontext, gtk_fenster.Gdk.DragAction(0), 0)
        self.assertTrue(self.f._legt_ab(self.sicht, self.kontext, 1, 1, 0))
        gtk_fenster.Gtk.drag_finish.assert_called_with(self.kontext, False, False, 0)
        self.assertEqual((self.gehoert, gesendet()), ([], ende * 2))
        self.f._zug_endet(self.f.fenster, kontext)
        self.assertEqual(gesendet(), ende * 3)
        self.assertTrue(self.f._zieht(self.sicht, self.kontext, 1, 1, 0))
        gtk_fenster.Gdk.drag_status.assert_called_with(self.kontext, gtk_fenster.Gdk.DragAction.COPY, 0)


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class HineinziehenWindows(unittest.TestCase):
    def test_pfade_aus_webview2(self) -> None:
        import ctypes

        from tests import test_windows_hauptfenster as h
        if not h.KOPF.is_file():
            self.skipTest("ohne WebView2.h")
        a, gehoert = h.Attrappe(), []
        aus = ctypes.POINTER(ctypes.c_void_p)
        namen = [r"C:\Videos\a ä #1.mp4", "", r"D:\b.wav"]  # leer: ein File ohne Datei dahinter
        dateien = [a.objekt({"ICoreWebView2File": {"get_Path": ((aus,), lambda z, n=n: h.gib_text(z, n))}}) for n in namen]

        def anzahl(ziel) -> None:
            ziel[0] = len(dateien)
        liste = a.objekt({"ICoreWebView2ObjectCollectionView": {
            "get_Count": ((ctypes.POINTER(ctypes.c_uint32),), anzahl),
            "GetValueAtIndex": ((ctypes.c_uint32, aus), lambda i, z: a._reiche(dateien[i], z))}})
        ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ordner, True)
        with mock.patch.object(h.webview, "lade_loader", a.lader), mock.patch.dict(os.environ, CLIPSEL_ORDNER=ordner):
            f = h.hauptfenster.Hauptfenster(h.schleife(), lambda typ, daten: gehoert.append((typ, daten)))
            self.addCleanup(f.schliesse)
            self.assertTrue(h.pumpe(lambda: a.werte("Navigate")))
        angaben = {"get_Source": ((aus,), lambda z: h.gib_text(z, a.werte("Navigate")[0])),
                   "TryGetWebMessageAsString": ((aus,), lambda z: h.gib_text(z, '{"typ":"abgelegt"}'))}
        a.loese_aus("WebMessageReceived", "ICoreWebView2WebMessageReceivedEventArgs2", **angaben,
                    get_AdditionalObjects=((aus,), lambda z: a._reiche(liste, z)))
        self.assertTrue(h.pumpe(lambda: gehoert))
        self.assertEqual(gehoert, [("dateien", {"pfade": [namen[0], namen[2]]})])
        self.assertEqual([o.zaehler for o in (liste, *dateien)], [1, 1, 1, 1])  # alles wieder freigegeben

    def test_dateidialog_abgebrochen(self) -> None:
        from tests import test_windows_hauptfenster as h
        gefunden = h.Dialoge.schliesse_bald(None, "Prüfdateien", 0x0111, 2)  # IDCANCEL
        self.assertEqual(h.dialoge.waehle_dateien(None, "Prüfdateien"), [])
        self.assertTrue(gefunden)


if __name__ == "__main__":
    unittest.main()
