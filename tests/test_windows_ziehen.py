"""Clips hinausziehen: das Datenobjekt für sich und ein ganzer Zug mit künstlicher Maus zwischen zwei eigenen Fenstern."""
import ctypes
import faulthandler
import gc
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from weakref import ref

if sys.platform == "win32":
    from ctypes import wintypes as w

    from clipping.windows import hauptfenster, webview, ziehen
    from clipping.windows.schleife import Fenster, Schleife
    from clipping.windows.webview import ComObjekt
    from clipping.windows.win32 import GUID, HRESULT, Com, ComFehler, dll, funktion
    from clipping.windows.ziehen import FORMATETC, IID_DATEN, IID_NEBENHER, IID_QUELLE, STGMEDIUM

    user32, ole32, kernel32, shell32 = dll("user32"), dll("ole32"), dll("kernel32"), dll("shell32")
    gib_frei = funktion(ole32, "ReleaseStgMedium", None, ctypes.POINTER(STGMEDIUM))
    ole_an = funktion(ole32, "OleInitialize", HRESULT, ctypes.c_void_p)
    melde_an = funktion(ole32, "RegisterDragDrop", HRESULT, w.HWND, ctypes.c_void_p)
    melde_ab = funktion(ole32, "RevokeDragDrop", HRESULT, w.HWND)
    frage = funktion(shell32, "DragQueryFileW", w.UINT, w.HANDLE, w.UINT, w.LPWSTR, w.UINT)
    sperre = funktion(kernel32, "GlobalLock", ctypes.c_void_p, w.HGLOBAL)
    entsperre = funktion(kernel32, "GlobalUnlock", w.BOOL, w.HGLOBAL)
    format_nummer = funktion(user32, "RegisterClipboardFormatW", w.UINT, w.LPCWSTR)
    stelle_maus = funktion(user32, "SetCursorPos", w.BOOL, ctypes.c_int, ctypes.c_int)
    maus = funktion(user32, "mouse_event", None, w.DWORD, w.DWORD, w.DWORD, w.DWORD, ctypes.c_size_t)
    taste = funktion(user32, "keybd_event", None, w.BYTE, w.BYTE, w.DWORD, ctypes.c_size_t)
    hole = funktion(user32, "PeekMessageW", w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
    ecke_von = funktion(user32, "ClientToScreen", w.BOOL, w.HWND, ctypes.POINTER(w.POINT))
    verteile = funktion(user32, "DispatchMessageW", ctypes.c_ssize_t, ctypes.POINTER(w.MSG))
    lass_maus_los = funktion(user32, "ReleaseCapture", w.BOOL)
    zeige = funktion(user32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
    BEWEGT, RUNTER, HOCH, RECHTS_RUNTER, RECHTS_HOCH = 1, 2, 4, 8, 16
    FORM, MEDIUM, ZAHL, ZEIGER = ctypes.POINTER(FORMATETC), ctypes.POINTER(STGMEDIUM), ctypes.POINTER(w.DWORD), ctypes.POINTER(ctypes.c_void_p)


def laufzeit_da():
    try:
        webview.laufzeit_version(webview.lade_loader()[1])
    except webview.WebView2Fehlt:
        return False
    return True


def form(nummer, aspekt=1, tymed=1):
    return FORMATETC(nummer, None, aspekt, -1, tymed)


def lies(daten, nummer):
    """(HRESULT, Bytes, Pfade) wie ein Empfänger; gibt den Speicher wieder frei."""
    medium, f = STGMEDIUM(), form(nummer)
    hr = daten.rufe(3, [FORM, MEDIUM], ctypes.byref(f), ctypes.byref(medium))
    if hr < 0:
        return hr, b"", []
    try:
        namen = []
        if nummer == 15:
            for i in range(frage(medium.griff, 0xFFFFFFFF, None, 0)):
                puffer = ctypes.create_unicode_buffer(frage(medium.griff, i, None, 0) + 1)
                frage(medium.griff, i, puffer, len(puffer))
                namen.append(puffer.value)
        inhalt = ctypes.string_at(sperre(medium.griff), 4)
        entsperre(medium.griff)
        return hr, inhalt, namen
    finally:
        gib_frei(ctypes.byref(medium))


# Ein anderer Thread hält das Datenobjekt über COM noch fest, während das Programm schon endet
ENDE_MIT_EMPFAENGER = """
import ctypes, sys, threading, time
from ctypes import wintypes as w
from pathlib import Path
from clipping.windows import ziehen
from clipping.windows.win32 import GUID, HRESULT, dll, funktion
ole = dll("ole32")
an = funktion(ole, "OleInitialize", HRESULT, ctypes.c_void_p)
hin = funktion(ole, "CoMarshalInterThreadInterfaceInStream", HRESULT, ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
her = funktion(ole, "CoGetInterfaceAndReleaseStream", HRESULT, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
an(None)
daten, strom, iid, hat = ziehen.datenobjekt([Path("a.mp4")]), ctypes.c_void_p(), GUID(ziehen.IID_DATEN), threading.Event()
assert hin(iid, daten.zeiger, strom) == 0
def halte():
    an(None)
    ziel = ctypes.c_void_p()
    if her(strom, iid, ziel) == 0:
        hat.set()
    time.sleep(60)
threading.Thread(target=halte, daemon=True).start()
nachricht = w.MSG()
while not hat.wait(0.01):
    while ctypes.windll.user32.PeekMessageW(ctypes.byref(nachricht), None, 0, 0, 1):
        ctypes.windll.user32.DispatchMessageW(ctypes.byref(nachricht))
daten.frei()
assert daten.zaehler > 0
print("Ende", flush=True)
"""


class MitLebenden(unittest.TestCase):
    def setUp(self):
        self.lebende = set(ComObjekt._lebende)
        self.addCleanup(lambda: self.assertEqual(set(ComObjekt._lebende) - self.lebende, set()))  # nichts bleibt zurück
        self.pfade = [Path(r"C:\Clips\Clip Übung äöß.mp4"), Path(r"C:\Clips\Zwei 🎮 Emoji.mp4")]


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class Datenobjekt(MitLebenden):
    def setUp(self):
        super().setUp()
        self.objekt = ziehen.datenobjekt(self.pfade)
        self.d = Com(self.objekt.zeiger.value)

    def tearDown(self):
        self.assertEqual(self.objekt.zaehler, 1)
        self.objekt.frei()

    def test_schnittstellen_und_zaehler(self):
        eins = self.d.frage("00000000-0000-0000-c000-000000000046")
        nebenher = self.d.frage(IID_NEBENHER)
        zwei = nebenher.frage("00000000-0000-0000-c000-000000000046")
        self.assertEqual(eins.zeiger.value, zwei.zeiger.value)  # IUnknown ist immer derselbe Zeiger, daran erkennt COM ein Objekt
        zurueck = nebenher.frage(IID_DATEN)
        self.assertEqual(zurueck.zeiger.value, self.d.zeiger.value)
        self.assertEqual(self.objekt.zaehler, 5)
        with self.assertRaises(ComFehler):
            self.d.frage(IID_QUELLE)
        ziel = ctypes.c_void_p(1)
        hr = self.d.rufe(0, [ctypes.POINTER(GUID), ZEIGER], ctypes.byref(GUID(IID_QUELLE)), ctypes.byref(ziel))
        self.assertEqual((hr, ziel.value), (ctypes.c_long(0x80004002).value, None))
        for o in (eins, nebenher, zwei, zurueck):
            o.frei()

    def test_daten(self):
        wirkung = format_nummer("Preferred DropEffect")
        for _ in range(2):  # ein Empfänger fragt oft mehrmals, jedes Mal bekommt er eigenen Speicher
            hr, _, namen = lies(self.d, 15)
            self.assertEqual((hr, namen), (0, [str(p) for p in self.pfade]))
            self.assertEqual(lies(self.d, wirkung)[:2], (0, struct.pack("<I", 1)))  # nur kopieren
        self.assertEqual(lies(self.d, 13)[0], ziehen.DV_E_FORMATETC)
        for f, erwartet in ((form(15), 0), (form(15, tymed=5), 0), (form(wirkung), 0), (form(13), ziehen.DV_E_FORMATETC),
                            (form(15, aspekt=4), ziehen.DV_E_DVASPECT), (form(15, tymed=4), ziehen.DV_E_TYMED)):
            self.assertEqual(self.d.rufe(5, [FORM], ctypes.byref(f)), erwartet)
            medium = STGMEDIUM(9, 9, 9)
            self.assertEqual(self.d.rufe(3, [FORM, MEDIUM], ctypes.byref(f), ctypes.byref(medium)), erwartet)
            if erwartet:
                self.assertEqual((medium.tymed, medium.griff, medium.pUnkForRelease), (0, None, None))
            gib_frei(ctypes.byref(medium))
        with mock.patch.object(ziehen, "speicher", return_value=None):
            self.assertEqual(lies(self.d, 15)[0], ziehen.E_OUTOFMEMORY)

    def test_formate(self):
        neu = ctypes.c_void_p()
        self.assertEqual(self.d.rufe(8, [w.DWORD, ZEIGER], 1, ctypes.byref(neu)), 0)
        liste, gefunden = Com(neu), []
        f, anzahl = FORMATETC(), w.DWORD()
        while liste.rufe(3, [w.ULONG, FORM, ZAHL], 1, ctypes.byref(f), ctypes.byref(anzahl)) == 0:
            gefunden.append((f.cfFormat, f.dwAspect, f.lindex, f.tymed))
            self.assertEqual(self.d.rufe(5, [FORM], ctypes.byref(f)), 0)
        liste.frei()
        self.assertEqual(gefunden, [(15, 1, -1, 1), (format_nummer("Preferred DropEffect"), 1, -1, 1)])
        self.assertEqual(self.d.rufe(8, [w.DWORD, ZEIGER], 2, ctypes.byref(neu)), ziehen.E_NOTIMPL)  # hineinlegen lässt sich nichts
        self.assertFalse(neu)

    def test_was_es_nicht_gibt(self):
        f, medium, zahl, zeiger = form(15), STGMEDIUM(), w.DWORD(), ctypes.c_void_p()
        aus = FORMATETC(1, 1, 1, 1, 1)
        self.assertEqual(self.d.rufe(4, [FORM, MEDIUM], ctypes.byref(f), ctypes.byref(medium)), ziehen.E_NOTIMPL)
        self.assertEqual(self.d.rufe(6, [FORM, FORM], ctypes.byref(f), ctypes.byref(aus)), ziehen.E_NOTIMPL)
        self.assertIsNone(aus.ptd)
        self.assertEqual(self.d.rufe(7, [FORM, MEDIUM, w.BOOL], ctypes.byref(f), ctypes.byref(medium), 0), ziehen.E_NOTIMPL)
        for nummer, typen, werte in ((9, [FORM, w.DWORD, ctypes.c_void_p, ZAHL], (ctypes.byref(f), 0, None, ctypes.byref(zahl))),
                                     (10, [w.DWORD], (1,)), (11, [ZEIGER], (ctypes.byref(zeiger),))):
            self.assertEqual(self.d.rufe(nummer, typen, *werte), ziehen.OLE_E_ADVISENOTSUPPORTED)

    def test_nebenher(self):
        """Der Explorer kopiert nur dann in einem eigenen Thread, wenn das Datenobjekt es anbietet."""
        n, an = self.d.frage(IID_NEBENHER), w.BOOL()
        stand = []
        for schritt in (None, (5, [ctypes.c_void_p], None), (7, [HRESULT, ctypes.c_void_p, w.DWORD], 0, None, 1), (3, [w.BOOL], 0)):
            if schritt:
                self.assertEqual(n.rufe(schritt[0], schritt[1], *schritt[2:]), 0)
            for nummer in (4, 6):  # GetAsyncMode, InOperation
                self.assertEqual(n.rufe(nummer, [ctypes.POINTER(w.BOOL)], ctypes.byref(an)), 0)
                stand.append(an.value)
        self.assertEqual(stand, [1, 0, 1, 1, 1, 0, 0, 0])
        n.frei()

    def test_programm_endet_und_der_empfaenger_haelt_es_noch(self):
        lauf = subprocess.run([sys.executable, "-c", ENDE_MIT_EMPFAENGER], capture_output=True, text=True, timeout=60, cwd=Path(__file__).parents[1])
        self.assertEqual((lauf.returncode, lauf.stdout.strip()), (0, "Ende"), lauf.stderr)


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class Zugquelle(MitLebenden):
    def test_weiter_oder_ende(self):
        zeit, unten, esc, zu = [0.0], [True], [0], [False]
        with mock.patch.object(ziehen, "_gedrueckt", lambda: unten[0]), mock.patch.object(ziehen, "_GetAsyncKeyState", lambda _: esc[0]), \
                mock.patch.object(ziehen.time, "monotonic", lambda: zeit[0]):
            objekt = ziehen.zugquelle(lambda: zu[0])
            q = Com(objekt.zeiger.value)

            def frage_quelle(escape=0, tasten=1):
                return q.rufe(3, [w.BOOL, w.DWORD], escape, tasten)
            self.assertEqual(frage_quelle(), 0)
            self.assertEqual(frage_quelle(tasten=0), 0)  # OLE weiß vom Druck noch nichts
            unten[0] = False
            self.assertEqual(frage_quelle(tasten=0), ziehen.DROP)
            self.assertEqual(frage_quelle(tasten=8), ziehen.DROP)  # nur Strg
            unten[0] = True
            self.assertEqual(frage_quelle(escape=1), ziehen.CANCEL)
            self.assertEqual(frage_quelle(escape=1, tasten=0), ziehen.CANCEL)
            for esc[0] in (1, -32768):  # OLE selbst hat es nicht mitbekommen
                self.assertEqual(frage_quelle(), ziehen.CANCEL)
            esc[0] = 0
            unten[0] = False  # losgelassen, aber OLE erfährt es nie
            self.assertEqual(frage_quelle(), 0)
            zeit[0] = 0.2
            self.assertEqual(frage_quelle(), 0)
            zeit[0] = 0.4
            self.assertEqual(frage_quelle(), ziehen.CANCEL)
            unten[0] = zu[0] = True
            self.assertEqual(frage_quelle(), ziehen.CANCEL)  # das Fenster ist inzwischen geschlossen
            self.assertEqual(q.rufe(4, [w.DWORD], 1), ziehen.USEDEFAULTCURSORS)
            objekt.frei()

    def test_lange_nach_dem_loslassen(self):
        """Ein Dialog hielt OLE auf, und jetzt erst erfährt es vom Loslassen: Abgelegt würde, wo die Maus inzwischen ist."""
        for spaet, erwartet in ((False, ziehen.DROP), (True, ziehen.CANCEL)):
            objekt = ziehen.zugquelle(zu_spaet=lambda: spaet)
            with mock.patch.object(ziehen, "_gedrueckt", lambda: False), mock.patch.object(ziehen, "_esc", lambda: False):
                self.assertEqual(Com(objekt.zeiger).rufe(3, [w.BOOL, w.DWORD], 0, 0), erwartet)
            objekt.frei()

    def test_vertauschte_maustasten(self):
        gefragt = []
        for vertauscht, erwartet in ((0, 1), (1, 2)):
            with mock.patch.object(ziehen, "_GetSystemMetrics", return_value=vertauscht), \
                    mock.patch.object(ziehen, "_GetAsyncKeyState", lambda taste_: gefragt.append(taste_) or -32768):
                self.assertTrue(ziehen._gedrueckt())
            self.assertEqual(gefragt.pop(), erwartet)


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class Wache(unittest.TestCase):
    def test_kurzer_druck_auf_esc(self):
        """Schon wieder oben, wenn die Wache nachsieht. Fragte sie nur, ob es unten ist, wäre der Druck damit vergessen, und der Clip fiele doch."""
        for antwort, bricht_ab in ((1, True), (-32768, True), (0, False)):
            geschickt = []
            with mock.patch.object(ziehen, "_gedrueckt", lambda: True), mock.patch.object(ziehen, "_GetAsyncKeyState", lambda _: antwort), \
                    mock.patch.object(ziehen, "_PostMessageW", lambda *was: geschickt.append(was[1:3])):
                ziehen._Wache(lambda: False)._sieh_nach()
            self.assertEqual(geschickt, [(0x0100, 0x1B)] if bricht_ab else [])

    def test_ohne_zweiten_thread_bleibt_keine_uhr(self):
        """Startet er nicht, beginnt kein Zug, und niemand hielte die Uhr noch an."""
        uhren = set()
        with mock.patch.object(ziehen, "_SetTimer", lambda *_: uhren.add(7) or 7), mock.patch.object(ziehen, "_KillTimer", lambda _, u: uhren.discard(u)), \
                mock.patch.object(ziehen.threading.Thread, "start", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            with ziehen._Wache(lambda: False):
                self.fail("ohne Wache darf kein Zug beginnen")
        self.assertEqual(uhren, set())

    def test_uhr_meldet_sich_nach_dem_ende(self):
        """`KillTimer` lässt ein schon wartendes WM_TIMER in der Schlange. Der Rückruf darin muss dann noch leben und schweigen."""
        rueckrufe, geschickt = [], []
        with mock.patch.object(ziehen, "_SetTimer", lambda *was: rueckrufe.append(ref(was[3])) or 7), mock.patch.object(ziehen, "_KillTimer"), \
                mock.patch.object(ziehen, "_PostMessageW", lambda *was: geschickt.append(was)):
            with ziehen._Wache(lambda: True):
                rueckrufe[0]()(None, 0x0113, 7, 0)
            self.assertEqual(len(geschickt), 1)
            gc.collect()
            self.assertIsNotNone(rueckrufe[0](), "Windows riefe in freigegebenen Speicher")
            rueckrufe[0]()(None, 0x0113, 7, 0)
        self.assertEqual(len(geschickt), 1)


class MitEmpfaenger(MitLebenden):
    """Links liegt das Fenster, aus dem gezogen wird, rechts der Empfänger; beide gehören uns."""

    def setUp(self):
        super().setUp()
        faulthandler.dump_traceback_later(60, exit=True)  # hängt OLE, hilft sonst nur die Zeitgrenze für die ganze Datei
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        self.assertGreaterEqual(ole_an(None), 0)
        self.schleife = Schleife()
        self.addCleanup(self.schleife.zerstoere)
        self.von = Fenster("von", 0x90000000, 8, 100, 100, 300, 300)  # WS_POPUP | WS_VISIBLE, WS_EX_TOPMOST
        self.nach = Fenster("nach", 0x90000000, 8, 500, 100, 300, 300)
        self.addCleanup(self.von.zerstoere)
        self.addCleanup(self.nach.zerstoere)
        self.spur = []
        self.nimmt = 1
        self.beim_ablegen = lambda: None
        punkt = w.POINT

        def biete(erlaubt, wirkung):
            self.erlaubt = erlaubt
            wirkung[0] = self.nimmt & erlaubt

        def betritt(daten, _tasten, _ort, wirkung):
            self.spur.append("hinein")
            biete(wirkung[0], wirkung)

        def lege_ab(daten, _tasten, _ort, wirkung):
            self.spur.append(lies(Com(daten), 15)[2])
            self.beim_ablegen()
            biete(wirkung[0], wirkung)
        zeiger = ctypes.c_void_p
        self.ziel = ComObjekt(("00000122-0000-0000-c000-000000000046", [
            ((zeiger, w.DWORD, punkt, ZAHL), betritt), ((w.DWORD, punkt, ZAHL), lambda _t, _o, wirkung: biete(wirkung[0], wirkung)),
            ((), lambda: self.spur.append("hinaus")), ((zeiger, w.DWORD, punkt, ZAHL), lege_ab)]))
        self.assertEqual(melde_an(self.nach.hwnd, self.ziel.zeiger), 0)
        self.addCleanup(maus, HOCH, 0, 0, 0, 0)
        self.addCleanup(self.ziel.frei)
        self.addCleanup(melde_ab, self.nach.hwnd)

    def bewege(self, x, y):
        stelle_maus(x, y)
        maus(BEWEGT, 0, 0, 0, 0)


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class GanzerZug(MitEmpfaenger):
    def beginne(self):
        """Maus über das linke Fenster; Bewegungen aus der vorigen Prüfung dürfen nicht mehr in der Schlange stehen."""
        self.bewege(200, 200)
        self.schleife.nach(0.2, self.schleife.beende)
        self.schleife.laufe()

    def zug(self, *schritte, abgebrochen=lambda: False, gelesen=True):
        """`gelesen`: Unser Thread kennt den Druck schon. In echt bekommt ihn WebView2.

        Drückt über dem linken Fenster und führt dann alle 0,15 Sekunden einen Schritt aus, während `ziehe` läuft."""
        self.beginne()
        maus(RUNTER, 0, 0, 0, 0)
        ende = time.monotonic() + 2
        while not ziehen._gedrueckt():
            if time.monotonic() > ende:
                self.skipTest("die künstliche Maus geht hier nicht")
            time.sleep(0.01)
        nachricht = w.MSG()
        while gelesen and hole(ctypes.byref(nachricht), None, 0x0200, 0x020E, 1):  # nur die Maus
            pass
        for i, schritt in enumerate(schritte):
            self.schleife.nach(0.15 * (i + 1), schritt)
        haengt = [False]

        def notbremse():
            haengt[0] = True
        self.schleife.nach(10, notbremse)
        ziehen.ziehe(self.pfade, lambda: haengt[0] or abgebrochen())
        self.assertFalse(haengt[0], "der Zug endete nicht")

    def test_ablegen(self):
        gelaufen = []
        self.zug(lambda: self.bewege(400, 200), lambda: self.bewege(600, 200),
                 lambda: self.schleife.im_hauptthread(gelaufen.append, "Auftrag"),  # so kommen Motor und Tasten an
                 lambda: self.bewege(610, 210), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual(self.spur, ["hinein", [str(p) for p in self.pfade]])
        self.assertEqual(self.erlaubt, 1)  # Verschieben steht nie zur Wahl
        self.assertEqual(gelaufen, ["Auftrag"])

    def test_druck_kam_nur_bei_der_seite_an(self):
        self.zug(lambda: self.bewege(600, 200), lambda: self.bewege(610, 210), lambda: maus(HOCH, 0, 0, 0, 0), gelesen=False)
        self.assertEqual(self.spur, ["hinein", [str(p) for p in self.pfade]])

    def test_empfaenger_will_verschieben(self):
        self.nimmt = 2
        self.zug(lambda: self.bewege(600, 200), lambda: self.bewege(610, 210), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual(self.spur, ["hinein", "hinaus"])

    def test_esc(self):
        self.zug(lambda: self.bewege(600, 200), lambda: (taste(0x1B, 0, 0, 0), taste(0x1B, 0, 2, 0)), lambda: self.bewege(610, 210))
        self.assertEqual(self.spur, ["hinein", "hinaus"])

    def test_daneben_und_gleich_noch_einmal(self):
        self.zug(lambda: self.bewege(210, 210), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual(self.spur, [])
        self.zug(lambda: self.bewege(600, 200), lambda: self.bewege(610, 210), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual(self.spur, ["hinein", [str(p) for p in self.pfade]])

    def test_fenster_schliesst_waehrenddessen(self):
        zu = [False]

        def schliesse():
            zu[0] = True
        self.zug(lambda: self.bewege(600, 200), schliesse, lambda: self.bewege(610, 210), abgebrochen=lambda: zu[0])
        self.assertEqual(self.spur, ["hinein", "hinaus"])

    def test_schon_losgelassen(self):
        maus(HOCH, 0, 0, 0, 0)
        time.sleep(0.1)
        beginn = time.monotonic()
        with mock.patch.object(ziehen, "_DoDragDrop") as ole:
            ziehen.ziehe(self.pfade)
        ole.assert_not_called()
        self.assertLess(time.monotonic() - beginn, 1)

    def test_losgelassen_im_letzten_augenblick(self):
        """Zwischen unserem Blick auf die Taste und OLE: Der Zug darf dann nicht an der Maus kleben bleiben."""
        self.beginne()
        blicke = iter([True])
        self.schleife.nach(5, lambda: self.fail("der Zug klebt an der Maus"))
        beginn = time.monotonic()
        with mock.patch.object(ziehen, "_gedrueckt", lambda: next(blicke, False)):
            ziehen.ziehe(self.pfade)
        self.assertLess(time.monotonic() - beginn, 3)
        self.assertEqual(self.spur, [])

    def test_programm_endet_waehrenddessen(self):
        """`verlasse` läuft hier in der Schleife von OLE. Die äußere muss das Ende trotzdem erfahren, sonst bliebe das Programm unsichtbar da."""
        self.zug(lambda: self.bewege(600, 200), lambda: (self.von.zerstoere(), self.schleife.beende()), lambda: self.bewege(610, 210),
                 abgebrochen=lambda: not self.von.hwnd)
        beginn = time.monotonic()
        self.schleife.nach(3, self.schleife.beende)
        self.schleife.laufe()
        self.assertLess(time.monotonic() - beginn, 2, "die äußere Schleife lief weiter")
        self.assertNotIn([str(p) for p in self.pfade], self.spur)

    def test_fenster_versteckt_sich_waehrenddessen(self):
        self.zug(lambda: self.bewege(600, 200), lambda: zeige(self.von.hwnd, 0), lambda: self.bewege(610, 210), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual(self.spur, ["hinein", [str(p) for p in self.pfade]])

    def test_rechte_maustaste_waehrenddessen(self):
        self.zug(lambda: self.bewege(600, 200), lambda: maus(RECHTS_RUNTER, 0, 0, 0, 0), lambda: self.bewege(605, 205),
                 lambda: maus(RECHTS_HOCH, 0, 0, 0, 0), lambda: self.bewege(610, 210), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual(self.spur, ["hinein", [str(p) for p in self.pfade]])

    def test_windows_nimmt_die_maus_weg(self):
        """Wie beim Sperren des Bildschirms: OLE verliert die Maus, und die Taste gilt als losgelassen."""
        unten = [True]

        def sperre_schirm():
            unten[0] = False
            lass_maus_los()
        with mock.patch.object(ziehen, "_gedrueckt", lambda: unten[0]):
            self.zug(lambda: self.bewege(600, 200), sperre_schirm)
        self.assertEqual(self.spur, ["hinein", "hinaus"])

    def test_meldung_waehrenddessen(self):
        """Ein Dialog hält OLE an, und darin geht die Taste hoch. Danach darf der Clip nicht dort landen, wo die Maus inzwischen ist."""
        def dialog():
            self.schleife.nach(0.1, lambda: maus(HOCH, 0, 0, 0, 0))
            self.schleife.nach(1, lambda: (self.schleife.beende(), self.bewege(600, 200)))
            self.schleife.laufe()
        self.zug(lambda: self.bewege(210, 200), dialog)
        self.assertNotIn([str(p) for p in self.pfade], self.spur)

    def test_nach_dem_ablegen_schweigt_die_wache(self):
        """Der Empfänger braucht nach dem Loslassen noch lange. Ein künstliches Esc träfe jetzt andere, etwa den nächsten Zug."""
        tasten = []

        def arbeite():
            ende, n = time.monotonic() + 0.8, w.MSG()
            while time.monotonic() < ende:
                while hole(ctypes.byref(n), None, 0, 0, 1):
                    if n.message == 0x0100:
                        tasten.append(n.wParam)
                    verteile(ctypes.byref(n))
                time.sleep(0.01)
        self.beim_ablegen = arbeite
        self.zug(lambda: self.bewege(600, 200), lambda: self.bewege(610, 210), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual((self.spur, tasten), (["hinein", [str(p) for p in self.pfade]], []))

    def test_verspaetete_bewegung(self):
        """Der Hilfsthread schickt seine Bewegung noch, wenn der Zug schon vorbei ist, und gleich danach beginnt der nächste."""
        fenster = []
        self.zug(lambda: fenster.append(ziehen._GetCapture()), lambda: maus(HOCH, 0, 0, 0, 0))
        self.beginne()
        maus(RUNTER, 0, 0, 0, 0)
        time.sleep(0.1)
        for hwnd in (fenster[0], None):
            ziehen._PostMessageW(hwnd, 0x0200, 1, 0)
        for i, schritt in enumerate((lambda: self.bewege(600, 200), lambda: self.bewege(610, 210), lambda: maus(HOCH, 0, 0, 0, 0))):
            self.schleife.nach(0.15 * (i + 1), schritt)
        ziehen.ziehe(self.pfade)
        self.assertEqual(self.spur, ["hinein", [str(p) for p in self.pfade]])

    def test_traeger_empfaenger_in_fremdem_thread(self):
        """Er antwortet erst eine Sekunde nach dem Loslassen. Dann kopiert er nebenher wie der Explorer und liest noch, wenn der Zug längst vorbei ist."""
        spur, bereit, gehalten, fremd = [], threading.Event(), [], []
        zeiger, punkt = ctypes.c_void_p, w.POINT

        def nimm(wirkung):
            wirkung[0] = 1

        def darueber(_tasten, _ort, wirkung):
            nimm(wirkung)
            if len(spur) == 1:
                spur.append("träge")
                maus(HOCH, 0, 0, 0, 0)
                time.sleep(1)

        def lege_ab(daten, _tasten, _ort, wirkung):
            d = Com(daten)
            d.rufe(1, [], ergebnis=ctypes.c_ulong)
            spur.append(lies(d, 15)[2])
            nebenher = d.frage(IID_NEBENHER)
            spur.append(nebenher.rufe(5, [zeiger], None))  # StartOperation: Ohne das trennt OLE das Datenobjekt am Ende des Zugs ab
            gehalten.extend((d, nebenher))
            nimm(wirkung)

        def empfaenger():
            ole_an(None)
            schleife = Schleife()
            f = Fenster("fremd", 0x90000000, 8, 500, 420, 300, 200)
            ziel = ComObjekt(("00000122-0000-0000-c000-000000000046", [
                ((zeiger, w.DWORD, punkt, ZAHL), lambda _d, _t, _o, wirkung: spur.append("hinein") or nimm(wirkung)), ((w.DWORD, punkt, ZAHL), darueber),
                ((), lambda: spur.append("hinaus")), ((zeiger, w.DWORD, punkt, ZAHL), lege_ab)]))
            melde_an(f.hwnd, ziel.zeiger)
            fremd.append(schleife)
            bereit.set()
            schleife.laufe()
            for d in gehalten[:1]:
                hr, _, namen = lies(d, 15)
                spur.append(namen or hex(hr & 0xFFFFFFFF))
                spur.append(gehalten[1].rufe(7, [HRESULT, zeiger, w.DWORD], 0, None, 1))  # EndOperation
            for d in gehalten:
                d.frei()
            melde_ab(f.hwnd)
            ziel.frei()
            f.zerstoere()
            schleife.zerstoere()
        faden = threading.Thread(target=empfaenger)
        faden.start()
        self.assertTrue(bereit.wait(10))
        try:
            self.zug(lambda: self.bewege(600, 500), lambda: self.bewege(605, 505), lambda: self.bewege(610, 510))
        finally:
            fremd[0].im_hauptthread(fremd[0].beende)
            ende = time.monotonic() + 10
            while faden.is_alive() and time.monotonic() < ende:  # sein Lesen und Freigeben kommen in unserem Thread an
                self.schleife.nach(0.05, self.schleife.beende)
                self.schleife.laufe()
        self.assertEqual(spur, ["hinein", "träge", [str(p) for p in self.pfade], 0, [str(p) for p in self.pfade], 0])


@unittest.skipUnless(sys.platform == "win32" and laufzeit_da(), "keine WebView2-Laufzeit")
class AusEchterSeite(MitEmpfaenger):
    """Den Druck auf die Maus bekommt hier der Prozess von WebView2, den Zug führt unserer."""

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: setattr(self, "lebende", set(ComObjekt._lebende)))  # wann WebView2 seine Rückrufe loslässt, ist seine Sache
        self.von.zerstoere()
        ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(ordner.cleanup)
        umgebung = mock.patch.dict(os.environ, CLIPSEL_ORDNER=ordner.name)
        umgebung.start()
        self.addCleanup(umgebung.stop)
        self.erhalten = []
        self.f = hauptfenster.Hauptfenster(self.schleife, self.nachricht)
        self.addCleanup(self.f.schliesse)
        self.f.sende({"typ": "stand", "clips_offen": 0, "clips": [
            {"pfad": f"C:\\Clips\\{i}.mp4", "name": f"Clip {i}", "dauer": 9, "zeit": 9 - i, "wann": "Heute", "bytes": 9, "adresse": "", "bild": ""} for i in range(3)]})
        self.assertTrue(self.warte(lambda: "bereit" in self.erhalten, 30), "die Seite hat sich nicht gemeldet")
        self.f.zeige()
        self.f._stelle(0, 0, 1000, 740)  # auf großen Bildschirmen läge es sonst in der Mitte, unter dem Empfänger
        self.lasse(1.5)
        x, y, vergroesserung = self.js("(() => { const r = document.querySelector('.karte .vorschau').getBoundingClientRect();"
                                       " window.klicks = window.bewegt = 0; document.addEventListener('click', () => klicks++, true);"
                                       " document.addEventListener('pointermove', () => bewegt++, true);"
                                       " return [r.left + r.width / 2, r.top + r.height / 2, devicePixelRatio]; })()")
        ecke = w.POINT()
        ecke_von(self.f.hwnd, ctypes.byref(ecke))
        self.x, self.y = ecke.x + round(x * vergroesserung), ecke.y + round(y * vergroesserung)
        self.assertLess(self.x, 480, "das Vorschaubild liegt unter dem Empfänger")
        ende = time.monotonic() + 15
        while not self.js("bewegt"):  # beim ersten Fenster nach dem Hochfahren ist Edge schon da, hört aber noch nicht auf die Maus
            self.assertLess(time.monotonic(), ende, "die Seite bemerkt die Maus nicht")
            self.bewege(self.x - 30, self.y + 5)
            self.lasse(0.1)
            self.bewege(self.x - 20, self.y)
            self.lasse(0.1)

    def nachricht(self, typ, _daten):
        self.erhalten.append(typ)
        if typ == "ziehen":
            self.f.ziehe(self.pfade)

    def lasse(self, sekunden):
        self.schleife.nach(sekunden, self.schleife.beende)
        self.schleife.laufe()

    def warte(self, bis, sekunden):
        ende = time.monotonic() + sekunden
        while not bis() and time.monotonic() < ende:
            self.lasse(0.05)
        return bis()

    def js(self, skript):
        antworten = []
        self.f._webview.fuehre(skript, lambda _hr, r: antworten.append(json.loads(r)))
        self.assertTrue(self.warte(lambda: antworten, 10), "die Seite antwortet nicht")
        return antworten[0]

    def mache(self, *schritte):
        """Alle 0,2 Sekunden ein Schritt; die Schleife läuft, auch während OLE die Maus hat."""
        for i, schritt in enumerate(schritte):
            self.schleife.nach(0.2 * (i + 1), schritt)
        self.lasse(0.2 * len(schritte) + 1.5)
        self.assertFalse(self.f._zieht, f"der Zug endete nicht: {self.erhalten} {self.spur}")

    def anfang(self):
        return (lambda: self.bewege(self.x, self.y), lambda: maus(RUNTER, 0, 0, 0, 0), lambda: self.bewege(self.x + 3, self.y),
                lambda: self.bewege(self.x + 12, self.y + 2))

    def klick_geht(self):
        self.assertEqual(self.js("klicks"), 0)
        self.mache(lambda: self.bewege(self.x, self.y), lambda: maus(RUNTER, 0, 0, 0, 0), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual(self.js("klicks"), 1)

    def test_ablegen(self):
        self.mache(*self.anfang(), lambda: self.bewege(560, 200), lambda: self.bewege(600, 210), lambda: self.bewege(610, 215), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual((self.erhalten.count("ziehen"), self.spur), (1, ["hinein", [str(p) for p in self.pfade]]))
        self.klick_geht()

    def test_esc(self):
        self.mache(*self.anfang(), lambda: self.bewege(600, 210), lambda: (taste(0x1B, 0, 0, 0), taste(0x1B, 0, 2, 0)), lambda: self.bewege(610, 215),
                   lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual((self.erhalten.count("ziehen"), self.spur), (1, ["hinein", "hinaus"]))
        self.klick_geht()

    def test_gleich_wieder_losgelassen(self):
        self.mache(*self.anfang()[:3], lambda: (self.bewege(self.x + 12, self.y + 2), maus(HOCH, 0, 0, 0, 0)))
        self.assertEqual(self.spur, [])
        self.js("klicks = 0")  # ob es ein Klick war, entscheidet der Browser
        self.klick_geht()

    def offen(self):
        return self.js("!document.querySelector('#seite-clips video').parentNode.hidden")

    def test_zurueck_auf_die_karte(self):
        """Hinaus, wieder zurück und dort losgelassen: Das ist kein Klick, der Clip öffnet sich nicht."""
        self.mache(*self.anfang(), lambda: self.bewege(600, 210), lambda: self.bewege(self.x + 5, self.y + 5), lambda: self.bewege(self.x, self.y),
                   lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual((self.erhalten.count("ziehen"), self.spur, self.offen()), (1, ["hinein", "hinaus"], False))

    def test_esc_und_zurueck_auf_die_karte(self):
        """Esc bricht ab, die Maustaste ist noch unten und geht erst über der Karte hoch."""
        self.mache(*self.anfang(), lambda: self.bewege(600, 210), lambda: (taste(0x1B, 0, 0, 0), taste(0x1B, 0, 2, 0)), lambda: None,
                   lambda: self.bewege(self.x + 5, self.y + 5), lambda: self.bewege(self.x, self.y), lambda: maus(HOCH, 0, 0, 0, 0))
        self.assertEqual((self.erhalten.count("ziehen"), self.spur, self.offen()), (1, ["hinein", "hinaus"], False))


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class AusDemHauptfenster(unittest.TestCase):
    def fenster(self):
        f = hauptfenster.Hauptfenster.__new__(hauptfenster.Hauptfenster)
        f.hwnd, f._zieht, self.gesendet = 1, False, []
        f.sende = self.gesendet.append
        return f

    def test_nur_einer_zur_selben_zeit(self):
        f, laeufe = self.fenster(), []

        def ziehe(pfade, abgebrochen):
            laeufe.append(pfade)
            f.ziehe([Path("b")])  # kommt über die Schleife von OLE herein
            self.assertFalse(abgebrochen())
            self.assertEqual(self.gesendet, [])
            return True
        with mock.patch.object(ziehen, "ziehe", ziehe):
            f.ziehe([Path("a")])
            self.assertEqual(self.gesendet.pop(), {"typ": "gezogen"})
            f.ziehe([Path("c")])
        self.assertEqual(laeufe, [[Path("a")], [Path("c")]])
        self.assertEqual(self.gesendet, [{"typ": "gezogen"}])

    def test_ende_kommt_immer(self):
        f = self.fenster()
        with mock.patch.object(ziehen, "ziehe", side_effect=OSError), self.assertRaises(OSError):
            f.ziehe([Path("a")])
        self.assertEqual((f._zieht, self.gesendet), (False, [{"typ": "gezogen"}]))

        def schliesst(_pfade, abgebrochen):
            f.hwnd = 0
            self.assertTrue(abgebrochen())
        self.gesendet.clear()
        with mock.patch.object(ziehen, "ziehe", schliesst):
            f.ziehe([Path("a")])
        self.assertEqual(self.gesendet, [])


# MitLebenden ist nur Grundlage
del MitLebenden


if __name__ == "__main__":
    unittest.main()
