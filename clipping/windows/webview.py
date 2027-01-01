"""WebView2 über COM und ctypes: Rückrufobjekte, Lader, Einstellungen und Ereignisse einer Seite in einem Fenster."""
from __future__ import annotations

# Für den WebView2 Loader und die Laufzeit von Visual C++ gilt eine zusätzliche Erlaubnis nach GPL 3, § 7. Sie steht in README.md.
import ctypes
import logging
import os
import time
from ctypes import wintypes as w
from pathlib import Path
from typing import Any, Callable, Optional, Sequence
from urllib.parse import unquote

from ..gemeinsam import ist_seite, mit_sprache
from ..sprache import Satz, aktuell
from .win32 import GUID, HRESULT, S_OK, Com, ComFehler, co_task_mem_free, com_start, dll, funktion, pruefe

_log = logging.getLogger(__name__)
_user32, _ole32 = dll("user32"), dll("ole32")
_GetClientRect = funktion(_user32, "GetClientRect", w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
_IsWindow = funktion(_user32, "IsWindow", w.BOOL, w.HWND)
_IsWindowVisible = funktion(_user32, "IsWindowVisible", w.BOOL, w.HWND)
_IsIconic = funktion(_user32, "IsIconic", w.BOOL, w.HWND)
_CoTaskMemAlloc = funktion(_ole32, "CoTaskMemAlloc", ctypes.c_void_p, ctypes.c_size_t)

# Der Browser soll nichts ins Netz schicken: Hintergrunddienste aus, und kein Name lässt sich auflösen (auch nicht über einen Proxy).
ARGUMENTE = " ".join((
    "--autoplay-policy=no-user-gesture-required",
    "--disable-background-networking", "--disable-component-update", "--disable-domain-reliability", "--disable-sync",
    "--disable-breakpad", "--no-pings", "--no-first-run", "--no-proxy-server",
    '--host-resolver-rules="MAP * ~NOTFOUND"',
    "--disable-features=msSmartScreenProtection,OptimizationHints,MediaRouter,Translate,AutofillServerCommunication",
))
_MINDESTVERSION = "109.0.1518.46"  # erste mit allem, was hier benutzt wird
_ANDERE_OPTIONEN = 0x8007139F  # ERROR_INVALID_STATE: Der Browser dieses Datenordners läuft noch mit anderen Optionen
_NEUAUFBAUTEN = 3  # je Minute; danach ist etwas grundsätzlich kaputt

_IID_UNKNOWN = "00000000-0000-0000-c000-000000000046"
_E_NOINTERFACE, _E_FAIL = -2147467262, -2147467259


class WebView2Fehlt(RuntimeError):
    """Die WebView2-Laufzeit oder ihr Lader ist nicht da."""


# COM-Objekte aus Python

Methode = tuple[Sequence[Any], Callable[..., Optional[int]]]  # (Argumenttypen ohne `this`, Funktion)


class _Kopf(ctypes.Structure):
    _fields_ = [("tabelle", ctypes.c_void_p)]


class ComObjekt:
    """Ein COM-Objekt mit einer oder mehreren Schnittstellen (IUnknown inbegriffen).

    Es lebt, solange sein Zähler über 0 steht; wer es erzeugt, hält einen Verweis und gibt ihn mit `frei` ab.
    """

    _lebende: dict[int, "ComObjekt"] = {}  # Adresse jeder Schnittstelle -> Objekt
    _tabellen: dict[str, tuple[Any, list[Any]]] = {}  # je IID einmal; die Rückrufe dürfen nie verschwinden

    def __init__(self, *schnittstellen: tuple[str, Sequence[Methode]]) -> None:
        self.zaehler = 1
        self._koepfe: dict[str, _Kopf] = {}
        self._funktionen: dict[int, list[Callable[..., Optional[int]]]] = {}
        for iid, methoden in schnittstellen:
            tabelle = self._tabelle(iid, [typen for typen, _ in methoden])
            kopf = _Kopf(ctypes.addressof(tabelle))
            adresse = ctypes.addressof(kopf)
            self._koepfe[iid.lower()] = kopf
            self._funktionen[adresse] = [f for _, f in methoden]
            ComObjekt._lebende[adresse] = self
        self.zeiger = ctypes.c_void_p(ctypes.addressof(self._koepfe[schnittstellen[0][0].lower()]))

    def frei(self) -> None:
        _release(self.zeiger.value)

    @classmethod
    def _tabelle(cls, iid: str, typen: list[Sequence[Any]]) -> Any:
        if iid not in cls._tabellen:
            rueckrufe = [_QUERY, _ADDREF, _RELEASE]
            for nummer, argumente in enumerate(typen):
                rueckrufe.append(ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, *argumente)(_weiter(nummer)))
            felder = (ctypes.c_void_p * len(rueckrufe))(*[ctypes.cast(r, ctypes.c_void_p) for r in rueckrufe])
            cls._tabellen[iid] = (felder, rueckrufe)
        return cls._tabellen[iid][0]


def _weiter(nummer: int) -> Callable[..., int]:
    def rueckruf(this: int, *werte: Any) -> int:
        try:
            ergebnis = ComObjekt._lebende[this]._funktionen[this][nummer](*werte)
        except Exception:  # eine Ausnahme darf nicht durch COM hindurch
            _log.exception("Fehler in einem COM-Rückruf")
            return _E_FAIL
        return S_OK if ergebnis is None else ergebnis
    return rueckruf


def _query(this: int, iid: Any, ziel: Any) -> int:
    objekt = ComObjekt._lebende[this]
    gesucht = bytes(iid.contents.bytes)
    for eigene, kopf in objekt._koepfe.items():
        if gesucht == bytes(GUID(eigene).bytes) or gesucht == bytes(GUID(_IID_UNKNOWN).bytes):
            ziel[0] = ctypes.addressof(kopf)
            objekt.zaehler += 1
            return S_OK
    ziel[0] = None
    return _E_NOINTERFACE


def _addref(this: int) -> int:
    objekt = ComObjekt._lebende[this]
    objekt.zaehler += 1
    return objekt.zaehler


def _release(this: int) -> int:
    objekt = ComObjekt._lebende[this]
    objekt.zaehler -= 1
    if objekt.zaehler == 0:
        for adresse in objekt._funktionen:
            del ComObjekt._lebende[adresse]
    return objekt.zaehler


_QUERY = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(_query)
_ADDREF = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(_addref)
_RELEASE = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(_release)


def _handler(iid: str, typen: Sequence[Any], f: Callable[..., Optional[int]]) -> ComObjekt:
    return ComObjekt((iid, [(typen, f)]))


def _ereignis(iid: str, f: Callable[[Com], None]) -> ComObjekt:
    """Für Ereignisse der Seite: `f` bekommt nur die Angaben dazu."""
    return _handler(iid, (ctypes.c_void_p, ctypes.c_void_p), lambda _, angaben: f(Com(angaben)))


def _lies(objekt: Com, nummer: int) -> str:
    """Eine Zeichenkette, die WebView2 uns überlässt (wir geben sie frei)."""
    zeiger = ctypes.c_void_p()
    pruefe(objekt.rufe(nummer, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(zeiger)), "Text lesen")
    try:
        return ctypes.wstring_at(zeiger) if zeiger else ""
    finally:
        co_task_mem_free(zeiger)


def _hole(objekt: Com, nummer: int, was: str) -> Com:
    neu = ctypes.c_void_p()
    pruefe(objekt.rufe(nummer, [ctypes.POINTER(ctypes.c_void_p)], ctypes.byref(neu)), was)
    return Com(neu)


def _setze(objekt: Com, nummer: int, wert: int) -> None:
    pruefe(objekt.rufe(nummer, [ctypes.c_int], wert), f"Einstellung {nummer}")


def _dateipfade(angaben: Com) -> list[str]:
    """Die Pfade der File-Objekte, die eine Nachricht mit postMessageWithAdditionalObjects mitbringt."""
    pfade: list[str] = []
    try:
        angaben2 = angaben.frage("06fc7ab7-c90c-4297-9389-33ca01cf6d5e")  # …WebMessageReceivedEventArgs2
    except ComFehler:  # ältere Laufzeit
        return pfade
    try:
        liste = _hole(angaben2, 6, "get_AdditionalObjects")
        if not liste:  # eine gewöhnliche Nachricht
            return pfade
        try:
            anzahl = ctypes.c_uint32()
            pruefe(liste.rufe(3, [ctypes.POINTER(ctypes.c_uint32)], ctypes.byref(anzahl)), "get_Count")
            for i in range(anzahl.value):
                eintrag = ctypes.c_void_p()
                pruefe(liste.rufe(4, [ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)], i, ctypes.byref(eintrag)),
                       "GetValueAtIndex")
                if not eintrag:
                    continue
                objekt = Com(eintrag)
                try:
                    datei = objekt.frage("f2c19559-6bc1-4583-a757-90021be9afec")  # ICoreWebView2File
                    try:
                        pfad = _lies(datei, 3)
                    finally:
                        datei.frei()
                    if pfad:
                        pfade.append(pfad)
                except ComFehler:
                    _log.info("Hineingezogenes ohne Pfad übergangen")
                finally:
                    objekt.frei()
        finally:
            liste.frei()
    finally:
        angaben2.frei()
    return pfade


# Optionen für die Umgebung

def _optionen(argumente: str, sprache: str) -> ComObjekt:
    zeichen, zahl = ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(w.BOOL)

    def text(wert: str) -> Methode:
        def gib(ziel: Any) -> None:
            puffer = ctypes.create_unicode_buffer(wert)
            speicher = _CoTaskMemAlloc(ctypes.sizeof(puffer))  # der Aufrufer gibt ihn frei
            ctypes.memmove(speicher, puffer, ctypes.sizeof(puffer))
            ziel[0] = speicher
        return (zeichen,), gib

    def schalter(wert: bool) -> Methode:
        def gib(ziel: Any) -> None:
            ziel[0] = wert
        return (zahl,), gib

    egal_text: Methode = ((w.LPCWSTR,), lambda _: None)
    egal_zahl: Methode = ((w.BOOL,), lambda _: None)
    return ComObjekt(
        ("2fde08a8-1e9a-4766-8c05-95a9ceb9d1c5", [text(argumente), egal_text, text(sprache), egal_text,
                                                  text(_MINDESTVERSION), egal_text, schalter(False), egal_zahl]),
        # eigene Absturzbehandlung: sonst dürfen Absturzberichte an Microsoft gehen
        ("4a5c436e-a9e3-4a2e-89c3-910d3513f5cc", [schalter(True), egal_zahl]),
        ("0ae35d64-c47f-4464-814e-259c345d1501", [schalter(False), egal_zahl]))  # Listen für Tracking-Schutz braucht es nicht


def _hex(hr: int) -> str:
    return f"0x{hr & 0xFFFFFFFF:08X}"


# Lader

def lade_loader() -> tuple[Any, Any]:
    """(Umgebung anlegen, Laufzeitversion erfragen) aus der WebView2Loader.dll."""
    pfad = os.environ.get("CLIPSEL_WEBVIEW2_LOADER") or str(Path(__file__).resolve().parent / "WebView2Loader.dll")
    try:
        loader = dll(pfad)
        anlegen = funktion(loader, "CreateCoreWebView2EnvironmentWithOptions", HRESULT,
                           w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p)
        version = funktion(loader, "GetAvailableCoreWebView2BrowserVersionString", HRESULT,
                           w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p))
    except (OSError, AttributeError) as fehler:
        raise WebView2Fehlt(Satz("WebView2Loader.dll lässt sich nicht laden: {pfad}", pfad=pfad)) from fehler
    return anlegen, version


def _eigene_laufzeit() -> Optional[str]:
    """Eine mitgebrachte Laufzeit statt der installierten; die Variable gehört zu WebView2, der Lader wertet sie nicht immer selbst aus."""
    return os.environ.get("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER") or None


def laufzeit_version(version: Any) -> str:
    zeiger = ctypes.c_void_p()
    hr = version(_eigene_laufzeit(), ctypes.byref(zeiger))
    if hr < 0 or not zeiger:
        raise WebView2Fehlt(Satz("Die WebView2-Laufzeit fehlt ({code}).", code=_hex(hr)))
    try:
        return ctypes.wstring_at(zeiger)
    finally:
        co_task_mem_free(zeiger)


class _Farbe(ctypes.Structure):
    _fields_ = [("a", ctypes.c_ubyte), ("r", ctypes.c_ubyte), ("g", ctypes.c_ubyte), ("b", ctypes.c_ubyte)]


def gleiche_adresse(a: str, b: str) -> bool:
    """Chromium schreibt Adressen etwas anders als `Path.as_uri` (Laufwerksbuchstabe, Prozentzeichen)."""
    return unquote(a).casefold() == unquote(b).casefold()


class WebView:
    """Zeigt genau eine lokale Seite im Fenster `hwnd`. Alles läuft im Hauptthread; die Erzeugung dauert einige Nachrichtenrunden.

    `seite` ist die Adresse ohne Anhang. Was `bei_fehler` bekommt, ist noch nicht übersetzt.
    """

    def __init__(self, hwnd: int, datenordner: Path, seite: str, farbe: tuple[int, int, int], *,
                 bei_nachricht: Callable[[str], None], bei_laden: Callable[[], None], bei_fehler: Callable[[str], None],
                 spaeter: Callable[[Callable[[], None]], None],
                 bei_dateien: Callable[[list[str]], None] = lambda _: None) -> None:
        com_start()
        self._anlegen, version = lade_loader()
        self.version = laufzeit_version(version)
        self.hwnd, self.datenordner, self.seite, self.farbe = hwnd, datenordner, seite, farbe
        self._bei_nachricht, self._bei_laden, self._bei_fehler, self._spaeter = bei_nachricht, bei_laden, bei_fehler, spaeter
        self._bei_dateien = bei_dateien
        self.controller: Optional[Com] = None
        self.kern: Optional[Com] = None
        self._lauf = 0  # macht Antworten eines verworfenen Aufbaus ungültig
        self._aufbauten: list[float] = []
        self._zunge = aktuell()  # Sprache des Browsers, etwa im Menü des Videos; sie gilt bis zum nächsten Programmstart
        self._gewechselt = False

    def starte(self) -> None:
        self._lauf += 1
        lauf = self._lauf
        self.datenordner.mkdir(parents=True, exist_ok=True)
        optionen = _optionen(ARGUMENTE, self._zunge)
        fertig = _handler("4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d", (HRESULT, ctypes.c_void_p),
                          lambda hr, umgebung: self._umgebung_da(lauf, hr, umgebung))
        try:
            hr = self._anlegen(_eigene_laufzeit(), str(self.datenordner), optionen.zeiger, fertig.zeiger)
        finally:
            optionen.frei()
            fertig.frei()
        if hr < 0 and not self._mit_anderer_zunge(hr):
            raise WebView2Fehlt(Satz("WebView2 startet nicht ({code}).", code=_hex(hr)))

    def _mit_anderer_zunge(self, hr: int) -> bool:
        """Kurz nach einem Neustart in einer anderen Sprache kann der vorige Browser noch laufen; dann zählt dessen Sprache."""
        if hr & 0xFFFFFFFF != _ANDERE_OPTIONEN or self._gewechselt:
            return False
        self._gewechselt, self._zunge = True, "en" if self._zunge == "de" else "de"
        self._spaeter(self._starte_wieder)
        return True

    def _noch_einmal(self, hr: int) -> bool:
        """Beim Anmelden unter Last oder während sich die Laufzeit aktualisiert, kann das Anlegen scheitern. Microsoft rät dann zu einer
        ganz neuen Umgebung, denn die alte gehört vielleicht zu einer schon entfernten Fassung."""
        if self._mit_anderer_zunge(hr):
            return True
        if hr & 0xFFFFFFFF == _ANDERE_OPTIONEN or self._zu_oft():
            return False
        _log.warning("WebView2 ließ sich nicht anlegen (%s), neuer Versuch", _hex(hr))
        self._spaeter(self._starte_wieder)
        return True

    def _zu_oft(self) -> bool:
        """Zählt jeden neuen Aufbau."""
        jetzt = time.monotonic()
        self._aufbauten = [t for t in self._aufbauten if jetzt - t < 60] + [jetzt]
        return len(self._aufbauten) > _NEUAUFBAUTEN

    def _umgebung_da(self, lauf: int, hr: int, umgebung: int) -> None:
        if lauf != self._lauf:
            return
        if hr < 0:
            if not self._noch_einmal(hr):
                self._bei_fehler(Satz("WebView2 startet nicht ({code}).", code=_hex(hr)))
            return
        fertig = _handler("6c4819f3-c9b7-4260-8127-c9f5bde7f68c", (HRESULT, ctypes.c_void_p),
                          lambda hr, controller: self._controller_da(lauf, hr, controller))
        try:
            hr = Com(umgebung).rufe(3, [w.HWND, ctypes.c_void_p], self.hwnd, fertig.zeiger)
        finally:
            fertig.frei()
        if hr < 0 and not self._noch_einmal(hr):
            self._bei_fehler(Satz("Die Anzeige lässt sich nicht anlegen ({code}).", code=_hex(hr)))

    def _controller_da(self, lauf: int, hr: int, zeiger: int) -> None:
        if lauf != self._lauf:
            return
        if hr < 0 or not zeiger:
            if not self._noch_einmal(hr):
                self._bei_fehler(Satz("Die Anzeige lässt sich nicht anlegen ({code}).", code=_hex(hr)))
            return
        try:
            controller = Com(zeiger)
            controller.rufe(1, [], ergebnis=ctypes.c_ulong)  # der Zeiger ist nur geliehen
            self.controller = controller
            self.kern = _hole(controller, 25, "get_CoreWebView2")
            self._richte_ein()
            self.groesse()
            self.sichtbar(bool(_IsWindowVisible(self.hwnd)) and not _IsIconic(self.hwnd))
            self._lade()
        except ComFehler as fehler:
            _log.exception("WebView2 ließ sich nicht einrichten")
            self._bei_fehler(Satz("Die Anzeige lässt sich nicht einrichten ({fehler}).", fehler=fehler))

    def _richte_ein(self) -> None:
        assert self.controller and self.kern
        r, g, b = self.farbe
        controller2 = self.controller.frage("c979903e-d4ca-4228-92eb-47ee3fa96eab")
        controller2.rufe(27, [_Farbe], _Farbe(255, r, g, b))
        controller2.frei()

        einstellungen = _hole(self.kern, 3, "get_Settings")
        # Dialoge der Seite, Statusleiste, Entwicklerwerkzeuge, Kontextmenü, Objekte aus Python, Zoom, Fehlerseiten
        for nummer in (8, 10, 12, 14, 16, 18, 20):
            _setze(einstellungen, nummer, 0)
        self._wenn_da(einstellungen, "fdb5ab74-af33-4854-84f0-0a631deb5eba", 24)  # Tastenkürzel des Browsers
        self._wenn_da(einstellungen, "cb56846c-4168-4d53-b04f-03b6d6796ff2", 26, 28)  # Passwörter, Autoausfüllen
        self._wenn_da(einstellungen, "183e7052-1d03-43a0-ab99-98e043b66b39", 30)  # Zoom mit zwei Fingern
        self._wenn_da(einstellungen, "11cb3acd-9bc8-43b8-83bf-f40753714f87", 32)  # Wischen zum Blättern
        self._wenn_da(einstellungen, "9e6b0e8f-86ad-4e81-8147-a9b5edb68650", 36)  # SmartScreen
        einstellungen.frei()

        self._melde_an(self.kern, 7, "9adbe429-f36d-432b-9ddc-f8881fbd76e3", self._navigiert)
        self._melde_an(self.kern, 44, "d4c185fe-c81c-4989-97af-2d3fa7ab5651", lambda a: _setze(a, 6, 1))  # Handled
        self._melde_an(self.kern, 23, "15e1c6a3-c72a-4df3-91d7-d097fbec6bfd", lambda a: _setze(a, 7, 2))  # DENY
        self._melde_an(self.kern, 25, "79e0aea4-990b-42d9-aa1d-0fcc2e5bc7f1", self._abgestuerzt)
        self._melde_an(self.kern, 34, "57213f19-00e6-49fa-8e07-898ea01ecbd2", self._nachricht)
        try:
            kern4 = self.kern.frage("20d02d59-6df2-42dc-bd06-f98a694b1302")
        except ComFehler:
            return
        self._melde_an(kern4, 75, "efedc989-c396-41ca-83f7-07f845a55724", self._kein_download)
        kern4.frei()

    @staticmethod
    def _wenn_da(objekt: Com, iid: str, *nummern: int) -> None:
        """Schaltet in einer neueren Schnittstelle ab, was ältere Laufzeiten noch nicht kennen."""
        try:
            neu = objekt.frage(iid)
        except ComFehler:
            _log.info("WebView2 kennt %s nicht", iid)
            return
        for nummer in nummern:
            _setze(neu, nummer, 0)
        neu.frei()

    @staticmethod
    def _melde_an(objekt: Com, nummer: int, iid: str, f: Callable[[Com], None]) -> None:
        handler, marke = _ereignis(iid, f), ctypes.c_int64()
        try:
            pruefe(objekt.rufe(nummer, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int64)], handler.zeiger, ctypes.byref(marke)),
                   f"Ereignis {nummer}")
        finally:
            handler.frei()  # WebView2 hält seinen eigenen Verweis bis zum Schließen

    # Ereignisse

    def _navigiert(self, angaben: Com) -> None:
        if ist_seite(_lies(angaben, 3), self.seite, gleiche_adresse):
            self._bei_laden()
        else:
            _setze(angaben, 8, 1)  # Cancel

    def _nachricht(self, angaben: Com) -> None:
        if not ist_seite(_lies(angaben, 3), self.seite, gleiche_adresse):
            return
        pfade = _dateipfade(angaben)
        if pfade:  # Hineingezogenes: die Pfade kennt nur WebView2, nicht die Seite
            self._spaeter(lambda: self._bei_dateien(pfade))
            return
        try:
            text = _lies(angaben, 5)
        except ComFehler:  # die Seite hat etwas anderes als Text geschickt
            return
        # nicht im Rückruf: ein Dialog würde sonst mit seiner Schleife mitten in WebView2 stehen
        self._spaeter(lambda: self._bei_nachricht(text))

    def _kein_download(self, angaben: Com) -> None:
        _setze(angaben, 5, 1)  # Cancel
        _setze(angaben, 9, 1)  # Handled: auch kein Fenster dazu

    def _abgestuerzt(self, angaben: Com) -> None:
        art = ctypes.c_int()
        angaben.rufe(3, [ctypes.POINTER(ctypes.c_int)], ctypes.byref(art))
        _log.error("WebView2-Prozess ausgefallen, Art %d", art.value)
        if art.value == 0:  # der Browser selbst: alles neu
            self._spaeter(self._baue_neu)
        elif art.value in (1, 2):  # die Seite ist weg oder hängt
            self._spaeter(self._lade)

    def _baue_neu(self) -> None:
        self.schliesse()
        if self._zu_oft():
            self._bei_fehler(Satz("Die Anzeige stürzt immer wieder ab."))
            return
        self._bei_laden()
        self._starte_wieder()

    def _starte_wieder(self) -> None:
        if not _IsWindow(self.hwnd):  # inzwischen geschlossen
            return
        try:
            self.starte()
        except WebView2Fehlt as fehler:
            self._bei_fehler(fehler.args[0])
        except OSError as fehler:
            self._bei_fehler(str(fehler))

    # Bedienung

    def _lade(self) -> None:
        if self.kern:
            pruefe(self.kern.rufe(5, [w.LPCWSTR], mit_sprache(self.seite)), "Navigate")

    def fuehre(self, skript: str, fertig: Optional[Callable[[int, str], None]] = None) -> None:
        """Führt JavaScript aus; `fertig` bekommt (HRESULT, Ergebnis als JSON)."""
        if not self.kern:
            return
        handler = None
        if fertig:
            handler = _handler("49511172-cc67-4bca-9923-137112f4c4cc", (HRESULT, w.LPCWSTR), fertig)
        self.kern.rufe(29, [w.LPCWSTR, ctypes.c_void_p], skript, handler.zeiger if handler else None)
        if handler:
            handler.frei()

    def groesse(self) -> None:
        if self.controller:
            r = w.RECT()
            _GetClientRect(self.hwnd, ctypes.byref(r))
            self.controller.rufe(6, [w.RECT], r)

    def sichtbar(self, an: bool) -> None:
        if self.controller:
            self.controller.rufe(4, [w.BOOL], an)

    def fokus(self) -> None:
        if self.controller:
            self.controller.rufe(12, [ctypes.c_int], 0)

    def verschoben(self) -> None:
        if self.controller:
            self.controller.rufe(23, [])

    def schliesse(self) -> None:
        self._lauf += 1
        kern, self.kern = self.kern, None
        controller, self.controller = self.controller, None
        if controller:
            controller.rufe(24, [])
        for objekt in (kern, controller):
            if objekt:
                objekt.frei()
