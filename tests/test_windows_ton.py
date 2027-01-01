"""Zeitachse, Gerätewechsel mit Attrappen, Pipe und (wenn es eines gibt) das echte Gerät."""
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from array import array
from pathlib import Path
from unittest import mock


class Welt:
    """Nachgestellte Geräte: `da` sind die angeschlossenen, das erste ist der Standard."""

    def __init__(self, *da: str) -> None:
        self.da, self.kaputt, self.spur, self.offen = list(da), set(), [], 0
        self.wert = 1000

    def finde(self, wunsch: str) -> str:
        from clipping.windows.win32 import ComFehler

        if not self.da:
            raise ComFehler("GetDefaultAudioEndpoint: 0x80070490")
        return wunsch if wunsch in self.da else self.da[0]

    def oeffne(self, _art: int, wunsch: str) -> "Geraet":
        from clipping.windows.win32 import ComFehler

        name = self.finde(wunsch)
        if name in self.kaputt:
            raise ComFehler("Initialize: 0x8889000A")
        self.spur.append(name)
        self.offen += 1
        return Geraet(self, name)


class Geraet:
    def __init__(self, welt: Welt, name: str) -> None:
        from clipping.windows.ton import uhr

        self.welt, self.name, self.uhr, self.zuletzt = welt, name, uhr, uhr()

    def ist_noch_richtig(self, _art: int, wunsch: str) -> bool:
        return self.welt.finde(wunsch) == self.name

    def pakete(self) -> list[tuple[float, bytes]]:
        """Konstanter Ton ohne Lücke bis jetzt."""
        from clipping.windows.win32 import ComFehler

        if self.name not in self.welt.da:
            raise ComFehler("GetNextPacketSize: 0x88890004")  # AUDCLNT_E_DEVICE_INVALIDATED
        n = int((self.uhr() - self.zuletzt) * 48000)
        zeit, self.zuletzt = self.zuletzt, self.zuletzt + n / 48000
        return [(zeit, array("h", [self.welt.wert] * n * 2).tobytes())] if n else []

    def schliesse(self) -> None:
        self.welt.offen -= 1


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class GeraetewahlTest(unittest.TestCase):
    def test_standard_wechselt(self) -> None:
        from clipping.windows.ton import COMPUTER, Geraetewahl

        welt = Welt("lautsprecher")
        g = Geraetewahl(COMPUTER, "", welt.oeffne)
        g.hole(0.0)
        welt.da.insert(0, "kopfhoerer")
        g.hole(0.5)
        self.assertEqual(welt.spur, ["lautsprecher"])  # gefragt wird nur einmal je Sekunde
        g.hole(1.0)
        self.assertEqual(welt.spur, ["lautsprecher", "kopfhoerer"])
        with self.assertLogs("clipping.windows.ton", "WARNING"):
            welt.da.clear()  # alles abgezogen, während es lief
            self.assertEqual(g.hole(2.5), [])
        self.assertEqual(welt.offen, 0)
        welt.da.append("neu")
        g.hole(4.0)
        self.assertEqual((welt.spur[-1], welt.offen), ("neu", 1))
        g.schliesse()
        self.assertEqual(welt.offen, 0)

    def test_nach_dem_abziehen_sofort_weiter(self) -> None:
        from clipping.windows.ton import MIKROFON, Geraetewahl

        welt = Welt("eingebaut", "headset")
        g = Geraetewahl(MIKROFON, "headset", welt.oeffne)
        g.hole(0.0)
        for jetzt in (1.0, 2.0):
            g.hole(jetzt)
        welt.da.remove("headset")
        with self.assertLogs("clipping.windows.ton", "WARNING"):
            g.hole(2.1)
        g.hole(2.11)  # nicht erst nach einer Sekunde
        self.assertEqual(welt.spur, ["headset", "eingebaut"])
        welt.da.append("headset")
        g.hole(3.2)
        self.assertEqual(welt.spur, ["headset", "eingebaut", "headset"])  # wieder da, wieder benutzt
        g.wunsch = ""
        g.hole(4.3)
        self.assertEqual(welt.spur[-1], "eingebaut")

    def test_gewaehltes_laesst_sich_nicht_oeffnen(self) -> None:
        from clipping.windows.ton import MIKROFON, SPERRE, Geraetewahl

        welt = Welt("eingebaut", "belegt")
        welt.kaputt.add("belegt")
        g = Geraetewahl(MIKROFON, "belegt", welt.oeffne)
        with self.assertLogs("clipping.windows.ton", "WARNING"):
            g.hole(0.0)
        for jetzt in range(1, int(SPERRE)):
            g.hole(float(jetzt))
        self.assertEqual(welt.spur, ["eingebaut"])  # kein Auf und Zu in jeder Sekunde
        welt.kaputt.clear()
        g.hole(SPERRE + 1)
        self.assertEqual(welt.spur, ["eingebaut", "belegt"])

    def test_seit_wann_keines_da_ist(self) -> None:
        from clipping.windows.ton import MIKROFON, Geraetewahl

        welt = Welt()
        g = Geraetewahl(MIKROFON, "", welt.oeffne)
        self.assertIsNone(g.fehlt_seit)
        with self.assertLogs("clipping.windows.ton", "WARNING"):
            for jetzt in (1.0, 1.5, 2.0, 3.0):  # dazwischen liegen Runden, in denen es gar nicht nachsieht
                g.hole(jetzt)
                self.assertEqual(g.fehlt_seit, 1.0)
            welt.da.append("headset")
            g.hole(4.0)
            self.assertIsNone(g.fehlt_seit)
            welt.da.clear()
            g.hole(4.5)
        self.assertEqual(g.fehlt_seit, 4.5)

    def test_unglaubwuerdige_stempel(self) -> None:
        from clipping.windows.ton import _glaubhaft

        self.assertEqual([_glaubhaft(z, 1000.0) for z in (999.9, 995.0, 1000.1, 0.0, 5000.0)], [True, True, True, False, False])

    def test_mehrere_pakete_ohne_brauchbaren_stempel(self) -> None:
        """Hat sich nach einem Stocken etwas angestaut, schließt das letzte Paket an jetzt an, nicht jedes."""
        import ctypes

        from clipping.windows import ton

        def lauf(schalter: "list[int]", anzahl: int = 480) -> "list[tuple[float, bytes]]":
            wartend = list(schalter)
            daten = ctypes.create_string_buffer(b"\1" * anzahl * ton.RAHMEN)

            def rufe(nummer: int, _typen: object, *werte: "ctypes._Pointer") -> int:
                if nummer == 5:  # GetNextPacketSize
                    werte[0]._obj.value = anzahl if wartend else 0
                elif nummer == 3:  # GetBuffer
                    werte[0]._obj.value = ctypes.addressof(daten)
                    werte[1]._obj.value, werte[2]._obj.value = anzahl, wartend.pop(0)
                    werte[4]._obj.value = round((JETZT - 0.05) * 1e7)
                return 0
            geraet = ton._Geraet.__new__(ton._Geraet)
            geraet._holer = mock.Mock(rufe=rufe)
            with mock.patch.object(ton, "uhr", return_value=JETZT):
                return geraet.pakete()
        JETZT = 1000.0
        for zeit, soll in zip([z for z, _ in lauf([4] * 10)], range(10)):  # AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR
            self.assertAlmostEqual(zeit, JETZT - 0.1 + soll * 0.01, places=6)
        for zeit, soll in zip([z for z, _ in lauf([4, 0, 4])], (JETZT - 0.06, JETZT - 0.05, JETZT - 0.01)):
            self.assertAlmostEqual(zeit, soll, places=6)
        achse = ton.Zeitachse(JETZT - 0.1)
        self.assertEqual(b"".join(achse.paket(z, d) for z, d in lauf([4] * 10)), b"\1" * 4800 * ton.RAHMEN)
        self.assertEqual([d for _, d in lauf([2])], [bytes(480 * ton.RAHMEN)])  # AUDCLNT_BUFFERFLAGS_SILENT: Der Inhalt zählt nicht

    def test_mikrofonliste(self) -> None:
        """Auch ohne ein einziges Gerät eine Liste; Kennungen sind eindeutig und Namen nie leer."""
        from concurrent.futures import ThreadPoolExecutor

        from clipping.windows.ton import mikrofone

        with ThreadPoolExecutor(1) as arbeiter:
            liste = arbeiter.submit(mikrofone).result(30)
        self.assertIsNotNone(liste)
        self.assertEqual(len({m["id"] for m in liste}), len(liste))
        self.assertTrue(all(m["id"] and m["name"] for m in liste))

    def test_mikrofon_ohne_namen(self) -> None:
        """Nennt der Treiber keinen Namen, steht dort eine Nummer, und die Liste bleibt nicht leer."""
        from clipping.windows import ton

        def rufe(nummer: int, _typen: list, *werte: object) -> int:
            if nummer == 3 and len(werte) == 1:  # GetCount
                werte[0]._obj.value = 1
            return 0
        com = mock.Mock(rufe=rufe)
        with mock.patch.object(ton, "_aufzaehler", return_value=com), mock.patch.object(ton, "Com", return_value=com), \
                mock.patch.object(ton, "_lies_kennung", return_value="k"), mock.patch.object(ton, "_lies_namen", return_value=""):
            self.assertEqual(ton._lies_mikrofone(), [{"id": "k", "name": "Mikrofon 1"}])

    def test_pegelmesser(self) -> None:
        from clipping.windows.ton import Pegelmesser

        welt, gehoert = Welt("eingebaut"), []
        welt.wert = -16384
        m = Pegelmesser("", gehoert.append, welt.oeffne)
        time.sleep(1.0)
        m.beende()
        m._thread.join(3)
        self.assertLessEqual(len(gehoert), 10)
        self.assertAlmostEqual(max(gehoert), 0.5, delta=0.001)
        self.assertEqual(welt.offen, 0)


@unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
class TonTest(unittest.TestCase):
    def test_zeitachse(self) -> None:
        from clipping.windows.ton import RAHMEN, SPRUNG, Zeitachse

        z = Zeitachse(100.0)
        eins = b"\1\0\1\0"
        aus = z.paket(100.1, eins * 480)  # 100 ms Vorlauf werden Stille
        self.assertEqual(aus, bytes(4800 * RAHMEN) + eins * 480)
        self.assertEqual(len(z.paket(100.11, eins * 480)), 480 * RAHMEN)
        self.assertEqual(len(z.paket(100.12 + 0.003, eins * 480)), 481 * RAHMEN)  # Uhren laufen auseinander: unhörbar nachführen
        self.assertEqual(len(z.paket(100.13 - 0.003, eins * 480)), 479 * RAHMEN)
        self.assertEqual(z.position, 4800 + 4 * 480)
        self.assertEqual(z.stille_bis(100.0), b"")
        self.assertEqual(len(z.stille_bis(101.0)), (48000 - 4800 - 4 * 480) * RAHMEN)
        zu_spaet = z.paket(100.97, eins * 2000)  # Stille ist schon ausgegeben: nur der Rest kommt noch
        self.assertEqual(len(zu_spaet), (2000 - 1440) * RAHMEN)
        self.assertGreater(1440, SPRUNG)

    def test_zeitachse_ueber_einen_tag(self) -> None:
        """Die Soundkarte geht 100 ppm falsch (8,6 s am Tag), und die Computeruhr wird dazu langsam um eine halbe Sekunde nachgestellt."""
        from clipping.windows.ton import RATE, Zeitachse

        for ppm in (100, -100):
            z, echt = Zeitachse(100.0), 1 + ppm / 1e6
            daten = bytes(4800 * 4)
            groesste = 0.0
            for i in range(864_000):  # Zehntelsekunden
                zeit = i * 0.1 / echt
                z.versatz = zeit / 86400 / 2
                z.paket(100.0 + zeit, daten)
                groesste = max(groesste, abs(z.position / RATE - (i + 1) * 0.1 / echt - z.versatz))
            self.assertLess(groesste, 0.004)

    def _nimm_auf(self, quelle, dauer: float) -> bytes:
        with tempfile.TemporaryDirectory() as t:
            ziel = Path(t) / "ton.raw"
            befehl = ["ffmpeg", "-v", "error", "-nostdin", "-f", "s16le", "-ar", "48000", "-ch_layout", "stereo", "-probesize", "32",
                      "-i", quelle.name, "-t", str(dauer), "-f", "s16le", "-y", str(ziel)]
            subprocess.run(befehl, check=True, timeout=30, stdin=subprocess.DEVNULL)
            quelle.beende()
            self.assertFalse(any(t.is_alive() for t in quelle._threads))
            return ziel.read_bytes()

    def test_lange_luecke_stueckweise_und_ganz(self) -> None:
        """Nie Stunden an Stille auf einmal, aber auch keine Sekunde zu wenig."""
        from clipping.windows.ton import HAPPEN, RAHMEN, RATE, Zeitachse

        z = Zeitachse(100.0)
        while stille := z.stille_bis(28900.0):
            self.assertLessEqual(len(stille), HAPPEN * RATE * RAHMEN)
        self.assertEqual(z.position, 28800 * RATE)

    def test_ohne_geraet_kommt_stille_im_takt(self) -> None:
        from clipping.windows import ton
        from clipping.windows.win32 import ComFehler

        def keines(_art: int, _wunsch: str):
            raise ComFehler("kein Gerät")
        beginn = time.monotonic()
        with self.assertLogs("clipping.windows.ton", "WARNING"):
            daten = self._nimm_auf(ton.Tonquelle(ton.COMPUTER, ton.uhr(), oeffne=keines), 1.0)
        self.assertGreater(time.monotonic() - beginn, 0.9)
        self.assertEqual(daten, bytes(48000 * 4))

    def test_wechsel_und_lautstaerke_im_laufenden_strom(self) -> None:
        """Das Gerät verschwindet, das nächste öffnet träge: Der Strom bleibt im Takt, dazwischen ist Stille."""
        from clipping.windows import ton

        welt = Welt("erstes")
        beginn = ton.uhr()

        def oeffne(art: int, wunsch: str) -> Geraet:
            if welt.spur:
                time.sleep(0.6)  # so träge kann Bluetooth sein
            return welt.oeffne(art, wunsch)

        def drehbuch() -> None:
            time.sleep(1.5 - (ton.uhr() - beginn))
            welt.wert = 3000
            welt.da[:] = ["zweites"]
            time.sleep(2.7 - (ton.uhr() - beginn))
            q.stelle("", 200)
        q = ton.Tonquelle(ton.COMPUTER, beginn, oeffne=oeffne)
        faden = threading.Thread(target=drehbuch)
        faden.start()
        with self.assertLogs("clipping.windows.ton", "WARNING"):
            daten = self._nimm_auf(q, 3.5)
        faden.join()
        links = memoryview(daten).cast("h")[::2]
        self.assertEqual(welt.spur, ["erstes", "zweites"])

        def bei(sekunde: float) -> int:
            return links[int(sekunde * 48000)]
        self.assertEqual([bei(s) for s in (1.2, 1.75, 2.5, 3.2)], [1000, 0, 3000, 6000])
        wieder = next(i for i in range(int(1.7 * 48000), len(links)) if links[i]) / 48000
        self.assertAlmostEqual(wieder, 2.15, delta=0.25)

    def test_stockendes_zuhoeren_verliert_keinen_ton(self) -> None:
        """Unter Last antwortet Windows träge: Der Ton kommt dann später, darf aber nicht durch Stille ersetzt werden."""
        from unittest import mock

        from clipping.windows import ton

        def traege(geraet: Geraet, _art: int, _wunsch: str) -> bool:
            time.sleep(0.2)
            return True
        with mock.patch.object(Geraet, "ist_noch_richtig", traege):
            daten = self._nimm_auf(ton.Tonquelle(ton.COMPUTER, ton.uhr(), oeffne=Welt("eins").oeffne), 3.5)
        links = memoryview(daten).cast("h")[::2]
        beginn = next(i for i, wert in enumerate(links) if wert)
        self.assertLess(beginn, 0.5 * 48000)
        self.assertNotIn(0, links[beginn:].tolist())

    def test_nur_das_eigene_konto_hoert_mit(self) -> None:
        """Ohne Angabe von Rechten gibt Windows jedem Konto Leserecht an einer Pipe."""
        import ctypes
        from ctypes import wintypes as w

        from clipping.windows import ton
        from clipping.windows.win32 import dll, funktion

        advapi = dll("advapi32")
        lies = funktion(advapi, "GetSecurityInfo", w.DWORD, w.HANDLE, ctypes.c_int, w.DWORD, *[ctypes.c_void_p] * 5)
        als_text = funktion(advapi, "ConvertSecurityDescriptorToStringSecurityDescriptorW", w.BOOL, ctypes.c_void_p, w.DWORD, w.DWORD,
                            ctypes.POINTER(w.LPWSTR), ctypes.c_void_p)
        # solange ein Thread auf FFmpeg wartet, hält Windows jede andere Frage nach derselben Pipe an
        with mock.patch.object(ton.Tonquelle, "_schreibe", lambda quelle: quelle._ende.wait()):
            q = ton.Tonquelle(ton.COMPUTER, ton.uhr(), oeffne=Welt("eins").oeffne)
        try:
            beschreibung, text = ctypes.c_void_p(), w.LPWSTR()
            self.assertEqual(lies(q._pipe, 6, 4, None, None, None, None, ctypes.byref(beschreibung)), 0)  # SE_KERNEL_OBJECT, DACL
            self.assertTrue(als_text(beschreibung, 1, 4, ctypes.byref(text), None))
            self.assertRegex(text.value or "", r"^D:P\(A;;\w+;;;OW\)$")
        finally:
            q.beende()

    def test_nie_verbunden_endet_trotzdem(self) -> None:
        from clipping.windows import ton

        q = ton.Tonquelle(ton.MIKROFON, ton.uhr(), oeffne=Welt("eins").oeffne)
        q.beende()
        self.assertFalse(any(t.is_alive() for t in q._threads))

    def test_mikrofon(self) -> None:
        """Öffnet das echte Mikrofon über seine Kennung; der Inhalt spielt keine Rolle und bleibt im Speicher."""
        from clipping.windows import ton
        from clipping.windows.win32 import com_start

        com_start(mehrere_threads=True)
        liste = ton._lies_mikrofone()
        if not liste:
            self.skipTest("kein Mikrofon")
        geraet = ton._Geraet(ton.MIKROFON, liste[-1]["id"])
        try:
            self.assertEqual(geraet.kennung, liste[-1]["id"])
            self.assertTrue(geraet.ist_noch_richtig(ton.MIKROFON, liste[-1]["id"]))
            ende, pakete = time.monotonic() + 5, []
            while not pakete and time.monotonic() < ende:
                time.sleep(0.05)
                pakete = geraet.pakete()
            self.assertTrue(pakete)
        finally:
            geraet.schliesse()
        standard = ton._Geraet(ton.MIKROFON, "{0.0.1.00000000}.{gibt-es-nicht}")
        self.assertIn(standard.kennung, [m["id"] for m in liste])
        standard.schliesse()

    def test_computerton(self) -> None:
        """Spielt einen leisen Ton ab und findet ihn in der Aufnahme wieder."""
        from clipping.windows import ton
        from clipping.windows.win32 import ComFehler, com_start

        com_start()
        try:
            ton._Geraet(ton.COMPUTER).schliesse()
        except ComFehler as fehler:
            self.skipTest(f"kein Ausgabegerät: {fehler}")
        spieler = subprocess.Popen([sys.executable, "-c", "import winsound; winsound.PlaySound('ton.wav', winsound.SND_FILENAME)"],
                                   cwd=self._wav(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        q = ton.Tonquelle(ton.COMPUTER, ton.uhr())
        daten = self._nimm_auf(q, 3.0)
        spieler.wait(20)
        self.assertTrue(q.gehoert)
        werte = memoryview(daten).cast("h")
        self.assertGreater(max(werte), 200)  # die Spitze in ton.wav ist 290

    def _wav(self) -> str:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "sine=f=440:d=2,volume=-20dB", "-ac", "2",
                        str(Path(t.name) / "ton.wav")], check=True, stdin=subprocess.DEVNULL, timeout=20)
        return t.name


if __name__ == "__main__":
    unittest.main()
