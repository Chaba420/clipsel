"""Hauptfenster, COM-Schicht und Dialoge unter Windows.

Die meisten Prüfungen laufen gegen eine nachgebaute WebView2: Ihre Tabellen entstehen aus den Namen in WebView2.h
(CLIPSEL_WEBVIEW2_H), so fällt eine falsche Tabellennummer oder IID auf. `EchteLaufzeit` braucht die installierte Laufzeit.
"""
import base64
import ctypes
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

if sys.platform == "win32":
    from ctypes import wintypes as w

    from clipping import pfade, sprache
    from clipping.windows import dialoge, fensterlage, hauptfenster, malen, taskleiste, webview
    from clipping.windows.schleife import Schleife
    from clipping.windows.win32 import GUID, Com, co_task_mem_free, dll, funktion

    _user32 = dll("user32")
    _PeekMessageW = funktion(_user32, "PeekMessageW", w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
    _DispatchMessageW = funktion(_user32, "DispatchMessageW", ctypes.c_ssize_t, ctypes.POINTER(w.MSG))
    _TranslateMessage = funktion(_user32, "TranslateMessage", w.BOOL, ctypes.POINTER(w.MSG))
    _SendMessageW = funktion(_user32, "SendMessageW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    _PostMessageW = funktion(_user32, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    _IsWindowVisible = funktion(_user32, "IsWindowVisible", w.BOOL, w.HWND)
    _IsIconic = funktion(_user32, "IsIconic", w.BOOL, w.HWND)
    _ShowWindow = funktion(_user32, "ShowWindow", w.BOOL, w.HWND, ctypes.c_int)
    _FindWindowW = funktion(_user32, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)

    _FindWindowExW = funktion(_user32, "FindWindowExW", w.HWND, w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR)
    _GetWindowThreadProcessId = funktion(_user32, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))

KOPF = Path(os.environ.get("CLIPSEL_WEBVIEW2_H", r"WebView2.h"))
_schleife = None


def schleife():
    global _schleife
    if _schleife is None:
        _schleife = Schleife()
    return _schleife


def pumpe(bis=lambda: False, sekunden=2.0):
    ende = time.monotonic() + sekunden
    nachricht = w.MSG()
    while time.monotonic() < ende:
        while _PeekMessageW(ctypes.byref(nachricht), None, 0, 0, 1):
            _TranslateMessage(ctypes.byref(nachricht))
            _DispatchMessageW(ctypes.byref(nachricht))
        if bis():
            return True
        time.sleep(0.01)
    return False


def schnittstelle(name):
    """(IID, Methodennamen nach IUnknown) aus der Kopfdatei."""
    text = KOPF.read_text("utf-8", "replace")
    iid = re.search(r'MIDL_INTERFACE\("([0-9a-fA-F-]+)"\)\s*%s\s*:' % name, text).group(1)
    anfang, ende = text.index(f"typedef struct {name}Vtbl"), text.index(f"}} {name}Vtbl;")
    return iid.lower(), re.findall(r"\(\s*STDMETHODCALLTYPE\s*\*(\w+)\s*\)", text[anfang:ende])[3:]


def gib_text(ziel, text):
    puffer = ctypes.create_unicode_buffer(text)
    speicher = webview._CoTaskMemAlloc(ctypes.sizeof(puffer))
    ctypes.memmove(speicher, puffer, ctypes.sizeof(puffer))
    ziel[0] = speicher


class Attrappe:
    """Eine nachgebaute WebView2 samt Lader; merkt sich jeden Aufruf."""

    def __init__(self):
        self.aufrufe = []
        self.ereignisse = {}
        self.optionen = {}
        self.umgebungen = 0
        self.scheitert = []  # HRESULTs, mit denen die nächsten Umgebungen ausfallen
        self.ohne_anzeige = []  # und die nächsten Controller
        zeiger, zahl = ctypes.c_void_p, ctypes.c_int
        aus, text_aus = ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p)
        marke = ctypes.POINTER(ctypes.c_int64)

        self.umgebung = self.objekt({"ICoreWebView2Environment": {
            "CreateCoreWebView2Controller": ((w.HWND, zeiger), self._lege_controller_an)}})

        einstellungen = {}
        for name in ("ICoreWebView2Settings", "ICoreWebView2Settings3", "ICoreWebView2Settings4", "ICoreWebView2Settings5",
                     "ICoreWebView2Settings6", "ICoreWebView2Settings8"):
            einstellungen[name] = {m: ((zahl,), self.merke(m)) for m in schnittstelle(name)[1] if m.startswith("put_")
                                   and m != "put_UserAgent" and m != "put_HiddenPdfToolbarItems"}
        self.einstellungen = self.objekt(einstellungen)

        kern = {
            "get_Settings": ((aus,), lambda ziel: self._reiche(self.einstellungen, ziel)),
            "Navigate": ((w.LPCWSTR,), self.merke("Navigate")),
            "ExecuteScript": ((w.LPCWSTR, zeiger), lambda s, _: self.aufrufe.append(("ExecuteScript", s))),
        }
        for name in ("NavigationStarting", "NewWindowRequested", "PermissionRequested", "ProcessFailed", "WebMessageReceived"):
            kern["add_" + name] = ((zeiger, marke), self._anmeldung(name))
        self.kern = self.objekt({
            "ICoreWebView2": kern,
            "ICoreWebView2_4": {**kern, "add_DownloadStarting": ((zeiger, marke), self._anmeldung("DownloadStarting"))}})

        steuerung = {
            "put_IsVisible": ((w.BOOL,), self.merke("put_IsVisible")),
            "put_Bounds": ((w.RECT,), lambda r: self.aufrufe.append(("put_Bounds", (r.right, r.bottom)))),
            "MoveFocus": ((zahl,), self.merke("MoveFocus")),
            "NotifyParentWindowPositionChanged": ((), self.merke("Verschoben")),
            "Close": ((), self._schliesse),
            "get_CoreWebView2": ((aus,), lambda ziel: self._reiche(self.kern, ziel)),
        }
        farbe = ((webview._Farbe,), lambda f: self.aufrufe.append(("Farbe", (f.a, f.r, f.g, f.b))))
        self.controller = self.objekt({
            "ICoreWebView2Controller": steuerung,
            "ICoreWebView2Controller2": {**steuerung, "put_DefaultBackgroundColor": farbe},
            "ICoreWebView2Controller4": {**steuerung, "put_DefaultBackgroundColor": farbe,
                                         "put_AllowExternalDrop": ((w.BOOL,), self.merke("put_AllowExternalDrop"))}})
        self._text_aus = text_aus

    def objekt(self, schnittstellen):
        liste = []
        for name, eigene in schnittstellen.items():
            iid, methoden = schnittstelle(name)
            unbekannt = set(eigene) - set(methoden)
            assert not unbekannt, (name, unbekannt)
            liste.append((iid, [eigene.get(m, ((), self.merke(f"unerwartet {name}.{m}"))) for m in methoden]))
        return webview.ComObjekt(*liste)

    def merke(self, name):
        return lambda *werte: self.aufrufe.append((name, werte[0] if werte else None))

    def werte(self, name):
        return [wert for n, wert in self.aufrufe if n == name]

    def _reiche(self, objekt, ziel):
        Com(objekt.zeiger).rufe(1, [], ergebnis=ctypes.c_ulong)
        ziel[0] = objekt.zeiger.value

    def lader(self):
        def version(_, ziel):
            gib_text(ctypes.cast(ziel, ctypes.POINTER(ctypes.c_void_p)), "159.0.0.0")
            return 0
        return self._lege_umgebung_an, version

    def _spaeter(self, handler, objekt):
        """Wie die echte: der Rückruf kommt erst mit der nächsten Nachricht."""
        h = Com(handler)
        h.rufe(1, [], ergebnis=ctypes.c_ulong)

        def rufe():
            h.rufe(3, [ctypes.c_long, ctypes.c_void_p], 0, objekt.zeiger)
            h.rufe(2, [], ergebnis=ctypes.c_ulong)
        schleife().im_hauptthread(rufe)

    def _lege_umgebung_an(self, _, datenordner, optionen, handler):
        self.umgebungen += 1
        self.datenordner = datenordner
        o = Com(optionen)
        for schluessel, iid, nummer in (("argumente", "ICoreWebView2EnvironmentOptions", "AdditionalBrowserArguments"),
                                        ("sprache", "ICoreWebView2EnvironmentOptions", "Language"),
                                        ("version", "ICoreWebView2EnvironmentOptions", "TargetCompatibleBrowserVersion")):
            iid, methoden = schnittstelle(iid)
            teil, zeiger = o.frage(iid), ctypes.c_void_p()
            teil.rufe(3 + methoden.index("get_" + nummer), [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(zeiger))
            self.optionen[schluessel] = ctypes.wstring_at(zeiger)
            co_task_mem_free(zeiger)
            teil.frei()
        iid, methoden = schnittstelle("ICoreWebView2EnvironmentOptions3")
        teil, an = o.frage(iid), w.BOOL()
        teil.rufe(3 + methoden.index("get_IsCustomCrashReportingEnabled"), [ctypes.POINTER(w.BOOL)], ctypes.byref(an))
        self.optionen["eigene_absturzberichte"] = bool(an.value)
        teil.frei()
        if self.scheitert:
            return self.scheitert.pop(0)
        self._spaeter(handler, self.umgebung)
        return 0

    def _lege_controller_an(self, hwnd, handler):
        self.hwnd = hwnd
        if self.ohne_anzeige:
            return self.ohne_anzeige.pop(0)
        self._spaeter(handler, self.controller)

    def _anmeldung(self, name):
        def an(handler, marke):
            Com(handler).rufe(1, [], ergebnis=ctypes.c_ulong)
            self.ereignisse[name] = Com(handler)
            marke[0] = len(self.ereignisse)
        return an

    def _schliesse(self):
        self.aufrufe.append(("Close", None))
        for handler in self.ereignisse.values():
            handler.rufe(2, [], ergebnis=ctypes.c_ulong)
        self.ereignisse = {}

    def loese_aus(self, ereignis, klasse, **eigenschaften):
        """Ruft den angemeldeten Handler; `eigenschaften` sind die Methoden der Angaben als (Typen, Funktion)."""
        angaben = self.objekt({klasse: eigenschaften})
        self.ereignisse[ereignis].rufe(3, [ctypes.c_void_p, ctypes.c_void_p], self.kern.zeiger, angaben.zeiger)
        angaben.frei()

    def schicke(self, text, quelle):
        aus = ctypes.POINTER(ctypes.c_void_p)
        self.loese_aus("WebMessageReceived", "ICoreWebView2WebMessageReceivedEventArgs",
                       get_Source=((aus,), lambda z: gib_text(z, quelle)),
                       TryGetWebMessageAsString=((aus,), lambda z: gib_text(z, text)))


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class Rechnen(unittest.TestCase):
    def test_fenstermass(self):
        self.assertEqual(hauptfenster.fenstermass(96, (16, 39), (0, 0, 2560, 1400)), (592, 250, 1376, 899))
        self.assertEqual(hauptfenster.fenstermass(192, (32, 78), (0, 0, 1920, 1040)), (0, 0, 1920, 1040))
        self.assertEqual(hauptfenster.fenstermass(96, (0, 0), (-1920, 0, 0, 1040))[0], -1640)

    def test_adressen(self):
        self.assertTrue(webview.gleiche_adresse("file:///C:/A%20%C3%A4/index.html", "file:///c:/a%20%c3%a4/index.html"))
        self.assertFalse(webview.gleiche_adresse("file:///C:/a/index.html", "file:///C:/a/index.html#x"))
        self.assertFalse(webview.gleiche_adresse("https://example.org/", hauptfenster.SEITE.as_uri()))


def eigene_fenster(klasse):
    """Nur die dieses Prozesses: Vielleicht läuft daneben das Clipsel des Nutzers."""
    gefunden, hwnd, prozess = [], None, w.DWORD()
    while hwnd := _FindWindowExW(None, hwnd, klasse, None):
        _GetWindowThreadProcessId(hwnd, ctypes.byref(prozess))
        if prozess.value == os.getpid():
            gefunden.append(hwnd)
    return gefunden


@unittest.skipUnless(sys.platform == "win32" and KOPF.is_file(), "nur Windows mit WebView2.h")
class MitAttrappe(unittest.TestCase):
    def setUp(self):
        self.lebende = set(webview.ComObjekt._lebende)
        self.a = Attrappe()
        self.ordner = tempfile.mkdtemp()
        self.erhalten = []
        self.meldungen = []
        for p in (mock.patch.object(webview, "lade_loader", self.a.lader),
                  mock.patch.dict(os.environ, CLIPSEL_ORDNER=self.ordner),
                  mock.patch.object(dialoge, "meldung", lambda *werte: self.meldungen.append(werte))):
            p.start()
            self.addCleanup(p.stop)
        self.f = hauptfenster.Hauptfenster(schleife(), lambda typ, daten: self.erhalten.append((typ, daten)))
        self.addCleanup(shutil.rmtree, self.ordner, True)
        self.addCleanup(self.f.schliesse)
        self.assertTrue(pumpe(lambda: self.a.werte("Navigate")))
        self.seite = self.a.werte("Navigate")[0]

    def skripte(self):
        return self.a.werte("ExecuteScript")

    def bereit(self):
        self.a.schicke('{"typ":"bereit"}', self.seite)
        self.assertTrue(pumpe(lambda: ("bereit", {}) in self.erhalten))

    def navigiere(self, adresse):
        abgebrochen = []
        self.a.loese_aus("NavigationStarting", "ICoreWebView2NavigationStartingEventArgs",
                         get_Uri=((ctypes.POINTER(ctypes.c_void_p),), lambda z: gib_text(z, adresse)),
                         put_Cancel=((w.BOOL,), abgebrochen.append))
        return abgebrochen

    def stuerze_ab(self, art):
        def gib(ziel):
            ziel[0] = art
        self.a.loese_aus("ProcessFailed", "ICoreWebView2ProcessFailedEventArgs",
                         get_ProcessFailedKind=((ctypes.POINTER(ctypes.c_int),), gib))

    def test_einrichtung(self):
        self.assertEqual(self.seite, hauptfenster.SEITE.as_uri() + "#de")
        self.assertEqual(self.a.optionen["sprache"], "de")
        for teil in ("--autoplay-policy=no-user-gesture-required", "--disable-background-networking", "--disable-component-update",
                     "--disable-domain-reliability", "--no-pings", "msSmartScreenProtection", "MAP * ~NOTFOUND"):
            self.assertIn(teil, self.a.optionen["argumente"])
        self.assertNotIn("--no-sandbox", self.a.optionen["argumente"])
        self.assertTrue(self.a.optionen["eigene_absturzberichte"])
        self.assertEqual(Path(self.a.datenordner).name, "web")
        for name in ("AreDefaultContextMenusEnabled", "AreDevToolsEnabled", "IsStatusBarEnabled", "IsZoomControlEnabled",
                     "AreBrowserAcceleratorKeysEnabled", "IsBuiltInErrorPageEnabled", "IsReputationCheckingRequired"):
            self.assertEqual(self.a.werte("put_" + name), [0], name)
        self.assertEqual(self.a.werte("put_AllowExternalDrop"), [])  # bleibt an: Dateien hineinziehen
        self.assertEqual(self.a.werte("Farbe"), [(255, 0x17, 0x19, 0x1B)])
        self.assertEqual(self.a.werte("put_IsVisible")[-1], 0)  # noch nicht gezeigt
        self.assertEqual([n for n, _ in self.a.aufrufe if n.startswith("unerwartet")], [])

    def test_nachrichten(self):
        self.f.sende({"typ": "toast", "text": "eins"})
        self.f.sende({"typ": "toast", "text": "</script> \u2028 \udcff"})
        self.a.schicke('{"typ":"bereit"}', "file:///C:/fremd.html")
        self.a.schicke("kein JSON", self.seite)
        self.a.schicke('{"typ":"kopieren","pfad":7}', self.seite)
        pumpe(sekunden=0.2)
        self.assertEqual((self.erhalten, self.skripte()), ([], []))
        self.bereit()
        self.assertTrue(all(s.isascii() for s in self.skripte()))
        texte = [json.loads(s.removeprefix("App.empfange(").removesuffix(")")) for s in self.skripte()]
        self.assertEqual([n["text"] for n in texte], ["eins", "</script> \u2028 \udcff"])
        self.f.sende({"typ": "toast", "text": "drei"})
        self.assertEqual(len(self.skripte()), 3)

    def test_strg_w_schliesst_wie_der_rahmen(self):
        spur = []
        self.f.bei_verstecken = lambda: spur.append("zu")
        self.bereit()
        self.f.zeige()
        self.a.schicke('{"typ":"fenster","was":"close"}', self.seite)
        self.assertTrue(pumpe(lambda: spur == ["zu"]))
        self.assertFalse(_IsWindowVisible(self.f.hwnd))

    def test_nur_die_eigene_seite(self):
        self.bereit()
        vorher = self.skripte()
        self.assertEqual(self.navigiere("https://example.org/"), [1])
        self.assertEqual(self.navigiere("file:///C:/fremd.html"), [1])
        self.assertEqual(self.navigiere(self.seite), [])
        self.f.sende({"typ": "toast", "text": "nach dem Neuladen"})
        self.assertEqual(self.skripte(), vorher)  # wartet wieder auf „bereit“

    def test_andere_sprache(self):
        self.bereit()
        vorher = self.skripte()
        self.addCleanup(sprache.stelle, "de")
        sprache.stelle("en")
        self.f.neue_sprache()
        laden = self.skripte()[-1]
        self.assertEqual(self.skripte(), [*vorher, laden])
        self.assertIn('index.html#en"); location.reload()', laden)
        self.f.sende({"typ": "toast", "text": "danach"})
        self.assertEqual(self.skripte(), [*vorher, laden])
        seite = self.seite.replace("#de", "#en")
        self.assertEqual(self.navigiere(seite), [])
        self.assertEqual(self.navigiere(self.seite.replace("#de", "#fr")), [1])
        self.a.schicke('{"typ":"bereit"}', seite)
        self.assertTrue(pumpe(lambda: '"danach"' in self.skripte()[-1]))
        self.assertEqual(self.skripte()[:-1], [*vorher, laden])
        self.stuerze_ab(0)  # auch ein neuer Aufbau lädt sie in der gewählten Sprache; der Browser selbst behält seine bis zum Neustart
        self.assertTrue(pumpe(lambda: len(self.a.werte("Navigate")) == 2))
        self.assertEqual((self.a.werte("Navigate")[1], self.a.optionen["sprache"]), (seite, "de"))

    def test_voriger_browser_laeuft_noch_in_der_anderen_sprache(self):
        belegt = ctypes.c_long(0x8007139F).value
        self.f.schliesse()
        self.a.scheitert = [belegt]
        self.f = hauptfenster.Hauptfenster(schleife(), lambda *_: None)
        self.addCleanup(self.f.schliesse)
        self.assertTrue(pumpe(lambda: len(self.a.werte("Navigate")) == 2))
        self.assertEqual((self.a.werte("Navigate")[1], self.a.optionen["sprache"], self.a.umgebungen), (self.seite, "en", 3))
        self.f.schliesse()
        self.a.scheitert = [belegt, belegt]  # hilft auch das nicht, wird es gemeldet statt endlos versucht
        self.f = hauptfenster.Hauptfenster(schleife(), lambda *_: None)
        self.addCleanup(self.f.schliesse)
        self.f.zeige()
        self.assertTrue(pumpe(lambda: self.meldungen))
        self.assertEqual(self.a.umgebungen, 5)

    def test_fenster_berechtigungen_downloads(self):
        gesetzt = []

        def setzt(name):
            return ((ctypes.c_int,), lambda wert: gesetzt.append((name, wert)))
        self.a.loese_aus("NewWindowRequested", "ICoreWebView2NewWindowRequestedEventArgs", put_Handled=setzt("fenster"))
        self.a.loese_aus("PermissionRequested", "ICoreWebView2PermissionRequestedEventArgs", put_State=setzt("recht"))
        self.a.loese_aus("DownloadStarting", "ICoreWebView2DownloadStartingEventArgs",
                         put_Cancel=setzt("abbruch"), put_Handled=setzt("ohne Fenster"))
        self.assertEqual(gesetzt, [("fenster", 1), ("recht", 2), ("abbruch", 1), ("ohne Fenster", 1)])

    def test_zeigen_und_verstecken(self):
        spur = []
        self.f.bei_aktiv, self.f.bei_verstecken = lambda: spur.append("aktiv"), lambda: spur.append("zu")
        self.bereit()
        self.f.zeige()
        self.assertEqual(spur, ["aktiv"])
        self.assertTrue(_IsWindowVisible(self.f.hwnd))
        self.assertEqual(self.a.werte("put_IsVisible")[-1], 1)
        self.assertGreater(self.a.werte("put_Bounds")[-1][0], 800)
        _SendMessageW(self.f.hwnd, 0x0010, 0, 0)  # WM_CLOSE
        self.assertFalse(_IsWindowVisible(self.f.hwnd))
        self.assertEqual(spur, ["aktiv", "zu"])
        self.assertIn("pause()", self.skripte()[-1])
        self.assertEqual(self.a.werte("put_IsVisible")[-1], 0)
        self.f.zeige()
        _ShowWindow(self.f.hwnd, 6)  # minimieren
        pumpe(sekunden=0.3)
        self.assertEqual(self.a.werte("put_IsVisible")[-1], 0)
        self.f.zeige()
        pumpe(sekunden=0.3)
        self.assertFalse(_IsIconic(self.f.hwnd))
        self.assertEqual(self.a.werte("put_IsVisible")[-1], 1)

    def mass(self, f=None):
        r = w.RECT()
        hauptfenster._GetWindowRect((f or self.f).hwnd, ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def neu(self):
        """Schließt das Fenster und öffnet es wie beim nächsten Start."""
        self.f.schliesse()
        self.f = hauptfenster.Hauptfenster(schleife(), lambda *_: None)
        self.addCleanup(self.f.schliesse)
        self.f.zeige()
        pumpe(sekunden=0.2)

    def test_lage_wird_gemerkt(self):
        self.assertFalse(pfade.fensterlage().exists())
        self.f.zeige()
        self.f._stelle(60, 30, 900, 650)
        self.neu()
        self.assertEqual(self.mass(), (60, 30, 900, 650))
        _SendMessageW(self.f.hwnd, 0x0010, 0, 0)  # WM_CLOSE versteckt nur
        self.f.zeige()
        self.assertEqual(self.mass(), (60, 30, 900, 650))
        hauptfenster._SetWindowPos(self.f.hwnd, None, 90, 60, 860, 600, 0x0014)  # wie mit der Maus: ohne Schließen gespeichert
        self.assertTrue(pumpe(lambda: fensterlage.lies(pfade.fensterlage())[:4] == (90, 60, 860, 600), 4))
        _ShowWindow(self.f.hwnd, 6)  # minimiert zählt nicht
        pumpe(sekunden=1.3)
        self.neu()
        self.assertEqual(self.mass(), (90, 60, 860, 600))
        self.assertFalse(_IsIconic(self.f.hwnd))

    def test_mindestgroesse(self):
        """Kleiner als 640×480 fürs Auge lässt Windows das Fenster nicht ziehen, auf kleinen Schirmen höchstens die halbe Breite."""
        self.f.zeige()
        info = (w.POINT * 5)()
        _SendMessageW(self.f.hwnd, 0x0024, 0, ctypes.addressof(info))  # WM_GETMINMAXINFO
        faktor = (hauptfenster._GetDpiForWindow(self.f.hwnd) or 96) / 96
        breite, hoehe = next(s for s in malen.schirme() if s.haupt).arbeit[2:]
        r = w.RECT()
        hauptfenster._GetWindowRect(self.f.hwnd, ctypes.byref(r))
        rand = self.f._rand(r)  # unsichtbar, kommt zum Sichtbaren dazu; Wine kennt ihn nicht
        self.assertEqual((info[3].x - rand[0] - rand[2], info[3].y - rand[1] - rand[3]), (min(int(640 * faktor), breite // 2), min(int(480 * faktor), hoehe)))

    def test_lage_angedockt(self):
        """Der unsichtbare Rahmen ragt über den Bildschirmrand. Wine kennt ihn nicht, deshalb nachgestellt."""
        def sichtbar(hwnd, _was, ziel, _groesse):
            r = ctypes.cast(ziel, ctypes.POINTER(w.RECT))[0]
            hauptfenster._GetWindowRect(hwnd, ctypes.byref(r))
            r.left, r.right, r.bottom = r.left + 7, r.right - 7, r.bottom - 7
            return 0
        self.f.zeige()
        x, y, _, hoehe = next(s for s in malen.schirme() if s.haupt).arbeit
        with mock.patch.object(hauptfenster, "_DwmGetWindowAttribute", side_effect=sichtbar):
            self.f._stelle(x - 7, y, 974, hoehe + 7)
            self.neu()
            self.assertEqual(self.mass(), (x - 7, y, 974, hoehe + 7))

    def test_lage_maximiert(self):
        self.f.zeige()
        self.f._stelle(60, 30, 900, 650)
        self.f._merke_lage()
        _ShowWindow(self.f.hwnd, 3)
        self.neu()
        self.assertTrue(hauptfenster._IsZoomed(self.f.hwnd))
        breite = next(s for s in malen.schirme() if s.haupt).arbeit[2]
        self.assertGreater(self.a.werte("put_Bounds")[-1][0], max(breite - 40, 900))
        _SendMessageW(self.f.hwnd, 0x0010, 0, 0)
        self.f.zeige()
        self.assertTrue(hauptfenster._IsZoomed(self.f.hwnd))
        _ShowWindow(self.f.hwnd, 9)  # danach nicht pumpen: Ohne Fensterverwaltung meldet Wine es sonst manchmal wieder als maximiert
        self.assertEqual(self.mass(), (60, 30, 900, 650))
        self.neu()
        self.assertFalse(hauptfenster._IsZoomed(self.f.hwnd))

    def test_lage_immer_auf_einem_bildschirm(self):
        vorgabe = self.mass()
        arbeit = next(s for s in malen.schirme() if s.haupt).arbeit
        for text, soll in (('{"x": 9000, "y": -4000, "breite": 1000, "hoehe": 700, "dpi": 96, "maximiert": false}',
                            (arbeit[0] + (arbeit[2] - 1000) // 2, arbeit[1] + (arbeit[3] - 700) // 2, 1000, 700)),
                           ('{"x": 0, "y": 0, "breite": 9000, "hoehe": 9000, "dpi": 96, "maximiert": false}', arbeit), ("defekt", vorgabe)):
            self.f.schliesse()
            pfade.fensterlage().write_text(text, "utf-8")
            self.neu()
            self.assertEqual(self.mass(), soll, text)

    def test_maximiert_auf_abgestecktem_bildschirm(self):
        """Ein maximiertes Fenster ragt mit seinem Rahmen ein paar Punkte auf den Nachbarn: Das heißt nicht, dass es dort zu sehen ist."""
        self.f.zeige()
        self.f._stelle(60, 30, 900, 650)
        self.f._merke_lage()
        _ShowWindow(self.f.hwnd, 3)
        _SendMessageW(self.f.hwnd, 0x0010, 0, 0)
        schirme = malen.schirme()
        x, y, breite, hoehe = next(s for s in schirme if s.haupt).ganz
        rechts = max(s.ganz[0] + s.ganz[2] for s in schirme)
        self.f._stelle(rechts - 8, y - 8, breite + 16, hoehe + 16)  # war rechts neben allen maximiert
        self.assertTrue(hauptfenster._IsZoomed(self.f.hwnd))
        self.f.zeige()
        self.assertTrue(hauptfenster._IsZoomed(self.f.hwnd))
        self.assertLess(self.mass()[0], x + 100)

    def test_symbol_bleibt_scharf(self):
        """Das Symbol der Titelleiste ist für eine Vergrößerung geladen; auf einem anderen Bildschirm streckte Windows es sonst."""
        kanten, dpi = [], [144]
        echt = hauptfenster._LoadImageW

        def lade(*werte):
            kanten.append(werte[3])
            return echt(*werte)
        symbol = hauptfenster.SEITE.with_name("clipsel.ico")
        r = w.RECT(60, 30, 1060, 770)  # bei 150 Prozent nicht unter der Mindestgröße
        with mock.patch.object(hauptfenster, "_LoadImageW", lade), mock.patch.object(hauptfenster, "_GetDpiForWindow", lambda _: dpi[0]):
            self.f._setze_symbol(symbol)
            _SendMessageW(self.f.hwnd, 0x02E0, 144 | 144 << 16, ctypes.addressof(r))
            self.assertEqual(self.mass(), (60, 30, 1000, 740))
            dpi[0] = 96
            _SendMessageW(self.f.hwnd, 0x02E0, 96 | 96 << 16, ctypes.addressof(r))
        self.assertEqual(kanten[:2], [24, 48])
        self.assertEqual(kanten[-2:], [16, 32])

    def test_abstuerze(self):
        self.bereit()
        self.stuerze_ab(1)  # Seitenprozess: neu laden
        self.assertTrue(pumpe(lambda: len(self.a.werte("Navigate")) == 2))
        for nummer in range(2, 5):  # Browser: neu aufbauen
            self.stuerze_ab(0)
            self.assertTrue(pumpe(lambda: self.a.umgebungen == nummer and len(self.a.werte("Navigate")) == nummer + 1))
        self.f.zeige()
        self.stuerze_ab(0)  # das vierte Mal in einer Minute: aufgeben und melden
        self.assertTrue(pumpe(lambda: self.meldungen))
        self.assertEqual(self.a.umgebungen, 4)

    def test_anlegen_scheitert_voruebergehend(self):
        """Etwa beim Anmelden oder während sich die Laufzeit aktualisiert: mit neuer Umgebung noch einmal, aber nicht endlos."""
        self.f.schliesse()
        fehler = ctypes.c_long(0x80004005).value
        self.a.ohne_anzeige = [fehler, fehler]
        self.f = hauptfenster.Hauptfenster(schleife(), lambda *_: None)
        self.addCleanup(self.f.schliesse)
        self.f.zeige()
        self.assertTrue(pumpe(lambda: len(self.a.werte("Navigate")) == 2))
        self.assertEqual((self.a.umgebungen, self.meldungen), (4, []))
        self.f.schliesse()
        self.a.ohne_anzeige = [fehler] * 9
        self.f = hauptfenster.Hauptfenster(schleife(), lambda *_: None)
        self.addCleanup(self.f.schliesse)
        self.f.zeige()
        self.assertTrue(pumpe(lambda: self.meldungen))
        self.assertIn("0x80004005", self.meldungen[0][0])
        self.assertEqual(self.a.umgebungen, 8)  # einmal und drei neue Versuche
        self.f = hauptfenster.Hauptfenster(schleife(), lambda *_: None)
        umgebungen = self.a.umgebungen
        self.f._webview._spaeter(self.f._webview._starte_wieder)
        self.f.schliesse()  # inzwischen zu: nichts mehr aufbauen
        pumpe(sekunden=0.3)
        self.assertEqual(self.a.umgebungen, umgebungen)

    def test_alles_wird_freigegeben(self):
        self.f.schliesse()
        self.assertEqual(self.f.hwnd, 0)
        self.assertEqual(self.a.werte("Close"), [None])
        eigene = (self.a.umgebung, self.a.einstellungen, self.a.kern, self.a.controller)
        self.assertEqual([o.zaehler for o in eigene], [1, 1, 1, 1])
        for o in eigene:
            o.frei()
        self.assertEqual(set(webview.ComObjekt._lebende) - self.lebende, set())


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class Taskleiste(unittest.TestCase):
    def test_angaben_am_fenster(self):
        """Wine merkt sich am Fenster nichts; deshalb mit einem Speicher, der es tut."""
        lege_an = funktion(dll("propsys"), "PSCreateMemoryPropertyStore", ctypes.c_long, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
        zeiger = ctypes.c_void_p()
        self.assertEqual(lege_an(ctypes.byref(GUID(taskleiste._IPROPERTYSTORE)), ctypes.byref(zeiger)), 0)
        speicher = Com(zeiger)
        self.addCleanup(speicher.frei)

        def gib(_hwnd, _iid, ziel):
            speicher.rufe(1, [], ergebnis=ctypes.c_ulong)
            ctypes.cast(ziel, ctypes.POINTER(ctypes.c_void_p))[0] = speicher.zeiger.value
            return 0

        def lies():
            texte = {}
            for nummer in range(2, 6):
                wert = taskleiste._Wert()
                speicher.rufe(5, [ctypes.c_void_p, ctypes.c_void_p], ctypes.byref(taskleiste._Schluessel(GUID(taskleiste._APPUSERMODEL), nummer)), ctypes.byref(wert))
                texte[nummer] = wert.text if wert.art else None
            return texte
        symbol = hauptfenster.SEITE.with_name("clipsel.ico")
        with mock.patch.object(taskleiste, "_SHGetPropertyStoreForWindow", gib):
            taskleiste.beschreibe(1, symbol)
            self.assertEqual(lies(), {2: None, 3: None, 4: None, 5: "Clipsel.Programm"})  # aus dem Quelltext: kein Befehl zum Anheften
            with mock.patch.object(taskleiste.autostart, "PYTHON", Path(sys.executable)):
                taskleiste.beschreibe(1, symbol)
            self.assertEqual(lies(), {2: f'"{sys.executable}" -m clipping', 3: f"{symbol},0", 4: "Clipsel", 5: "Clipsel.Programm"})
            taskleiste.vergiss(1)
            self.assertEqual(lies(), {2: None, 3: None, 4: None, 5: None})
        with mock.patch.object(taskleiste, "_SHGetPropertyStoreForWindow", return_value=-2147467259):
            taskleiste.beschreibe(1, symbol)  # E_FAIL: geht ohne weiter


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class OhneLaufzeit(unittest.TestCase):
    def test_lader_fehlt(self):
        schleife()
        with mock.patch.dict(os.environ, CLIPSEL_WEBVIEW2_LOADER=r"C:\gibt\es\nicht.dll"):
            with self.assertRaises(webview.WebView2Fehlt):
                hauptfenster.Hauptfenster(schleife(), lambda *_: None)
        self.assertFalse(eigene_fenster(hauptfenster.Hauptfenster.KLASSE))

    @unittest.skipUnless(os.path.isfile(os.environ.get("CLIPSEL_WEBVIEW2_LOADER", "")), "kein Lader angegeben")
    def test_echter_lader_ohne_laufzeit(self):
        with mock.patch.dict(os.environ, WEBVIEW2_BROWSER_EXECUTABLE_FOLDER=r"C:\gibt\es\nicht"):
            with self.assertRaises(webview.WebView2Fehlt):
                webview.laufzeit_version(webview.lade_loader()[1])


@unittest.skipUnless(sys.platform == "win32", "nur Windows")
class Dialoge(unittest.TestCase):
    def schliesse_bald(self, titel, msg, wparam=0):
        gefunden = []

        def suche():
            hwnd = _FindWindowW("#32770", titel)
            if hwnd:
                gefunden.append(hwnd)
                _PostMessageW(hwnd, msg, wparam, 0)
            else:
                schleife().nach(0.2, suche)
        schleife().nach(0.5, suche)
        return gefunden

    def test_meldung(self):
        gefunden = self.schliesse_bald("Prüfmeldung", 0x0010)  # WM_CLOSE; die Nummer des einzigen Knopfs ist unter echtem Windows nicht IDOK
        dialoge.meldung("Text mit Umlauten: äöü", "Prüfmeldung")
        self.assertTrue(gefunden)

    def test_ordner_waehlen_abgebrochen(self):
        gefunden = self.schliesse_bald("Prüfordner", 0x0111, 2)  # IDCANCEL
        self.assertIsNone(dialoge.waehle_ordner(None, "Prüfordner", tempfile.gettempdir()))
        self.assertTrue(gefunden)

    def test_nur_ordner_oeffnen(self):
        with tempfile.NamedTemporaryFile(suffix=".bat", delete=False) as datei:
            pass
        self.addCleanup(os.unlink, datei.name)
        with mock.patch.object(dialoge, "_ShellExecuteW", return_value=42) as start:
            self.assertFalse(dialoge.oeffne_ordner(datei.name))
            self.assertFalse(dialoge.oeffne_ordner(r"C:\gibt\es\nicht"))
            start.assert_not_called()
            self.assertTrue(dialoge.oeffne_ordner(tempfile.gettempdir()))
            self.assertEqual(start.call_args[0][1], "explore")
            # ein Programm, das damit erst startet, hielte sonst den Ordner von Clipsel fest
            self.assertEqual(start.call_args[0][4], os.environ["SystemRoot"])


def _laufzeit_da():
    try:
        webview.laufzeit_version(webview.lade_loader()[1])
    except webview.WebView2Fehlt:
        return False
    return True


@unittest.skipUnless(sys.platform == "win32" and _laufzeit_da(), "keine WebView2-Laufzeit")
class EchteLaufzeit(unittest.TestCase):
    """Die Seite aus einem Ordner mit Leerzeichen, Umlauten, # und %: Skripte, Stile und Bilder unter der CSP."""

    def test_seite(self):
        wurzel = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, wurzel, True)
        ordner = wurzel / "Mein Ordner äöü #1 100% %41"
        shutil.copytree(hauptfenster.SEITE.parent, ordner / "ui")
        bild = ordner / "Bild #1.png"
        bild.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="))
        erhalten, antworten = [], []
        with mock.patch.object(hauptfenster, "SEITE", ordner / "ui" / "index.html"), \
                mock.patch.dict(os.environ, CLIPSEL_ORDNER=str(wurzel / "daten")):
            f = hauptfenster.Hauptfenster(schleife(), lambda typ, daten: erhalten.append(typ))
        self.addCleanup(f.schliesse)
        f.sende({"typ": "stand", "clips": [{"pfad": "x", "name": "a", "dauer": 1, "wann": "Heute", "adresse": bild.as_uri(),
                                            "bild": bild.as_uri()}]})
        self.assertTrue(pumpe(lambda: "bereit" in erhalten, 30), "die Seite hat sich nicht gemeldet")
        f.zeige()  # im versteckten Fenster lädt die Seite keine Vorschaubilder
        pumpe(sekunden=2)
        f._webview.fuehre("[getComputedStyle(document.body).backgroundColor,"
                          " document.querySelector('.karte img').naturalWidth]", lambda hr, r: antworten.append(json.loads(r)))
        self.assertTrue(pumpe(lambda: antworten, 10))
        self.assertEqual(antworten[0], ["rgb(23, 25, 27)", 1])


if __name__ == "__main__":
    unittest.main()
