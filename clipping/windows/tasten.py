"""Globale Tasten über RegisterHotKey in eigenem Thread mit eigener Nachrichtenschleife."""
from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
from ctypes import wintypes as w
from typing import Any, Callable, Optional

from .. import tastennamen
from ..sprache import t
from .win32 import dll, funktion

_log = logging.getLogger(__name__)
_user32, _kernel32 = dll("user32"), dll("kernel32")

_RegisterHotKey = funktion(_user32, "RegisterHotKey", w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT)
_UnregisterHotKey = funktion(_user32, "UnregisterHotKey", w.BOOL, w.HWND, ctypes.c_int)
_GetMessageW = funktion(_user32, "GetMessageW", ctypes.c_int, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
_PeekMessageW = funktion(_user32, "PeekMessageW", w.BOOL, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
_PostThreadMessageW = funktion(_user32, "PostThreadMessageW", w.BOOL, w.DWORD, w.UINT, w.WPARAM, w.LPARAM)
_GetKeyboardLayout = funktion(_user32, "GetKeyboardLayout", w.HKL, w.DWORD)
_VkKeyScanExW = funktion(_user32, "VkKeyScanExW", ctypes.c_short, w.WCHAR, w.HKL)
_GetCurrentThreadId = funktion(_kernel32, "GetCurrentThreadId", w.DWORD)

WM_HOTKEY, WM_APP = 0x0312, 0x8000
MOD_NOREPEAT = 0x4000
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
MODS = {"Alt": 0x0001, "Strg": 0x0002, "Umschalt": 0x0004, "Super": 0x0008}
VK_CANCEL, VK_F12 = 0x03, 0x7B
# Keysym aus `tastennamen` -> virtuelle Taste
VKS = {"Print": 0x2C, "Pause": 0x13, "Scroll_Lock": 0x91, "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23,
       "Prior": 0x21, "Next": 0x22, **{f"F{i}": 0x6F + i for i in range(1, 25)}}

Kombination = tuple[int, int]  # (MOD_-Bits, virtuelle Taste)


def virtuelle_taste(keysym: str, zusatz: tuple[str, ...]) -> int:
    if keysym == "Pause" and "Strg" in zusatz:
        return VK_CANCEL  # Windows macht aus Strg+Pause „Abbruch“
    if keysym in VKS:
        return VKS[keysym]
    if keysym.isalpha():
        # über die Belegung, damit Y und Z stimmen; Schriften ohne lateinische Buchstaben behalten die US-Lage
        lage = _VkKeyScanExW(keysym, _GetKeyboardLayout(0))
        if lage != -1 and not lage >> 8:
            return lage & 0xFF
    return ord(keysym.upper())


class _Belegung:
    """Die angemeldeten Tasten; nur im Tastenthread benutzen, denn Windows bindet sie an ihn."""

    def __init__(self) -> None:
        self._wunsch: dict[str, str] = {}
        self._aktiv: dict[Kombination, tuple[int, str]] = {}  # -> (Nummer, Name der Einstellung)
        self._pause = False

    def name(self, nummer: int) -> Optional[str]:
        return next((name for n, name in self._aktiv.values() if n == nummer), None)

    def loese(self, behalte: Any = ()) -> None:
        for k in [k for k in self._aktiv if k not in behalte]:
            _UnregisterHotKey(None, self._aktiv.pop(k)[0])

    def belege(self, wunsch: dict[str, str]) -> dict[str, Optional[str]]:
        """Je Name None oder ein Satz zum Konflikt. Während der Pause wird nicht angemeldet."""
        self._wunsch = dict(wunsch)
        ergebnis: dict[str, Optional[str]] = {}
        neu: dict[Kombination, tuple[str, str]] = {}  # -> (Name, Anzeige)
        for name, text in wunsch.items():
            zerlegt = tastennamen.zerlege(text)
            anzeige = tastennamen.anzeige(text)
            ergebnis[name] = None
            if zerlegt is None:
                ergebnis[name] = t("„{taste}“ ist keine gültige Taste.", taste=anzeige)
                continue
            zusatz, keysym = zerlegt
            vk = virtuelle_taste(keysym, zusatz)
            k = (sum(MODS[z] for z in zusatz), vk)
            if vk == VK_F12:
                ergebnis[name] = t("Windows hält F12 für Programmierwerkzeuge frei, {taste} geht deshalb nicht. Bitte eine andere Taste wählen.",
                                   taste=anzeige)
            elif k in neu:
                ergebnis[name] = t("{taste} ist schon für eine andere Funktion eingestellt.", taste=anzeige)
            else:
                neu[k] = (name, anzeige)
        if self._pause:
            return ergebnis
        # was bleibt, wird nicht neu angemeldet: dazwischen ginge ein Druck verloren
        self.loese(neu)
        for k, (name, anzeige) in neu.items():
            if k in self._aktiv:
                self._aktiv[k] = (self._aktiv[k][0], name)
                continue
            belegt = {n for n, _ in self._aktiv.values()}
            nummer = next(n for n in range(1, len(belegt) + 2) if n not in belegt)
            if _RegisterHotKey(None, nummer, k[0] | MOD_NOREPEAT, k[1]):
                self._aktiv[k] = (nummer, name)
                continue
            fehler = ctypes.get_last_error()
            if fehler == ERROR_HOTKEY_ALREADY_REGISTERED:
                ergebnis[name] = t("{taste} ist schon von einem anderen Programm oder von Windows belegt. Bitte eine andere Taste wählen.", taste=anzeige)
            else:
                ergebnis[name] = t("{taste} ließ sich nicht belegen (Windows-Fehler {fehler}).", taste=anzeige, fehler=fehler)
        return ergebnis

    def pausiere(self, an: bool) -> None:
        if an == self._pause:
            return
        self._pause = an
        if an:
            self.loese()
        else:
            self.belege(self._wunsch)


class Tasten:
    def __init__(self, bei_druck: Callable[[str, float], None]) -> None:
        """`bei_druck(Name der Einstellung, time.monotonic())` kommt aus dem Tastenthread."""
        self._bei_druck = bei_druck
        self._auftraege: queue.Queue[tuple[Callable[[_Belegung], Any], queue.Queue[Any]]] = queue.Queue()
        self._ende = False
        self._tor = threading.Lock()  # damit nach dem Ende kein Auftrag mehr wartet
        self._nummer = 0
        bereit = threading.Event()
        self._thread = threading.Thread(target=self._lauf, args=(bereit,), name="tasten", daemon=True)
        self._thread.start()
        bereit.wait(timeout=5)

    def belege(self, tasten: dict[str, str]) -> dict[str, Optional[str]]:
        antwort = self._frage(lambda b: b.belege(tasten))
        return antwort if antwort is not None else {n: t("Globale Tasten sind gerade nicht verfügbar.") for n in tasten}

    def pausiere(self, an: bool) -> None:
        self._frage(lambda b: b.pausiere(an))

    def beende(self) -> None:
        with self._tor:
            if self._ende:
                return
            self._ende = True
            _PostThreadMessageW(self._nummer, WM_APP, 0, 0)
        self._thread.join(timeout=5)

    def _frage(self, auftrag: Callable[[_Belegung], Any]) -> Any:
        antwort: queue.Queue[Any] = queue.Queue()
        with self._tor:
            if self._ende or not self._thread.is_alive():
                return None
            self._auftraege.put((auftrag, antwort))
            _PostThreadMessageW(self._nummer, WM_APP, 0, 0)
        try:
            return antwort.get(timeout=5)
        except queue.Empty:
            return None

    def _lauf(self, bereit: threading.Event) -> None:
        nachricht = w.MSG()
        _PeekMessageW(ctypes.byref(nachricht), None, 0, 0, 0)  # legt die Warteschlange an, sonst gingen Aufträge verloren
        self._nummer = _GetCurrentThreadId()
        bereit.set()
        belegung = _Belegung()
        try:
            while _GetMessageW(ctypes.byref(nachricht), None, 0, 0) > 0:
                if nachricht.message == WM_HOTKEY:
                    zeit = time.monotonic()
                    name = belegung.name(nachricht.wParam)
                    if name is not None:
                        self._melde(name, zeit)
                elif nachricht.message == WM_APP:
                    while not self._auftraege.empty():
                        auftrag, antwort = self._auftraege.get()
                        try:
                            antwort.put(auftrag(belegung))
                        except Exception:  # der Thread hält die Tasten und muss weiterlaufen
                            _log.exception("Fehler beim Belegen der Tasten")
                            antwort.put(None)
                    if self._ende:
                        break
        finally:
            belegung.loese()

    def _melde(self, name: str, zeit: float) -> None:
        try:
            self._bei_druck(name, zeit)
        except Exception:  # ein Fehler des Empfängers darf den Thread nicht beenden
            _log.exception("Fehler beim Tastendruck")
