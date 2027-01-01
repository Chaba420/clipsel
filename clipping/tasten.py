"""Globale Tasten über XGrabKey in eigenem Thread, mit Prüfung auf Konflikte (auch mit GNOME-Kürzeln)."""
from __future__ import annotations

import logging
import os
import queue
import re
import select
import threading
import time
from typing import Any, Callable, Iterable, Optional

from Xlib import X, XK, display, error

from . import tastennamen
from .sprache import Satz, t

log = logging.getLogger(__name__)

Kombination = tuple[tuple[str, ...], str]  # (Zusatztasten in Reihenfolge, Keysym klein geschrieben)

MASKEN = {"Strg": X.ControlMask, "Alt": X.Mod1Mask, "Umschalt": X.ShiftMask, "Super": X.Mod4Mask}
RELEVANT = X.ControlMask | X.Mod1Mask | X.ShiftMask | X.Mod4Mask

GNOME_SCHEMATA = ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings",
                  "org.gnome.settings-daemon.plugins.media-keys", "org.gnome.mutter.keybindings")
EIGENE_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
_ZUSATZ = {"control": "Strg", "ctrl": "Strg", "primary": "Strg", "alt": "Alt", "shift": "Umschalt", "super": "Super"}
# Aktion -> Wortlaut im Satz; ohne Artikel kommt der Name in Anführungszeichen
_DEUTSCH = {
    "toggle-maximized": Satz("„Fenster maximieren“"), "maximize": Satz("„Fenster maximieren“"),
    "unmaximize": Satz("„Fenster wiederherstellen“"), "minimize": Satz("„Fenster minimieren“"),
    "close": Satz("„Fenster schließen“"), "begin-move": Satz("„Fenster verschieben“"),
    "begin-resize": Satz("„Fenstergröße ändern“"), "activate-window-menu": Satz("das Fenstermenü"),
    "panel-run-dialog": Satz("„Befehl ausführen“"), "panel-main-menu": Satz("die Aktivitäten-Übersicht"),
    "cycle-windows": Satz("den Fensterwechsel"), "cycle-windows-backward": Satz("den Fensterwechsel"),
    "cycle-group": Satz("den Fensterwechsel"), "cycle-group-backward": Satz("den Fensterwechsel"),
    "switch-applications": Satz("den Anwendungswechsel"), "switch-applications-backward": Satz("den Anwendungswechsel"),
    "show-screenshot-ui": Satz("Bildschirmfotos"), "screenshot": Satz("ein Bildschirmfoto"),
    "screenshot-window": Satz("ein Fensterfoto"), "show-screen-recording-ui": Satz("die Bildschirmaufnahme"),
    "screensaver": Satz("den Sperrbildschirm"), "logout": Satz("das Abmelden"), "toggle-message-tray": Satz("die Mitteilungen"),
    "toggle-application-view": Satz("die Anwendungsübersicht"), "switch-monitor": Satz("den Bildschirmwechsel"),
    "toggle-tiled-left": Satz("„Fenster links anordnen“"), "toggle-tiled-right": Satz("„Fenster rechts anordnen“"),
}
_DEUTSCH_ANFANG = {
    "switch-to-workspace": Satz("den Arbeitsflächenwechsel"), "move-to-workspace": Satz("das Verschieben auf Arbeitsflächen"),
    "move-to-monitor": Satz("das Verschieben auf Bildschirme"), "switch-to-application": Satz("den Anwendungsstart"),
    "open-new-window-application": Satz("den Anwendungsstart"), "switch-panels": Satz("den Leistenwechsel"),
    "cycle-panels": Satz("den Leistenwechsel"), "switch-input-source": Satz("die Eingabequelle"),
    "volume": Satz("die Lautstärke"), "magnifier": Satz("die Bildschirmlupe"),
}


def kombination(text: str) -> Optional[Kombination]:
    """Unsere Schreibweise („Strg+Alt+F9“) als vergleichbare Kombination."""
    zerlegt = tastennamen.zerlege(text)
    return None if zerlegt is None else (zerlegt[0], zerlegt[1].lower())


def gnome_kombination(text: str) -> Optional[Kombination]:
    """GNOME-Schreibweise („<Control><Alt>F9“) als vergleichbare Kombination."""
    treffer = re.fullmatch(r"((?:<[A-Za-z0-9]+>)*)([A-Za-z0-9_]+)", text)
    if not treffer:
        return None
    zusatz = set()
    for name in re.findall(r"<([A-Za-z0-9]+)>", treffer.group(1)):
        if name.lower() not in _ZUSATZ:
            return None
        zusatz.add(_ZUSATZ[name.lower()])
    return tuple(z for z in tastennamen.REIHE if z in zusatz), treffer.group(2).lower()


def deutscher_name(aktion: str) -> Satz:
    """Erst im Satz zum Konflikt übersetzt."""
    if aktion in _DEUTSCH:
        return _DEUTSCH[aktion]
    for anfang, name in _DEUTSCH_ANFANG.items():
        if aktion.startswith(anfang):
            return name
    return Satz("„{name}“", name=aktion)


def sammle_kuerzel(eintraege: Iterable[tuple[str, Iterable[str]]]) -> dict[Kombination, str]:
    """(deutscher Name, GNOME-Kürzel) zu einer Nachschlagetabelle; der erste Treffer gewinnt."""
    tabelle: dict[Kombination, str] = {}
    for name, bindungen in eintraege:
        for bindung in bindungen:
            k = gnome_kombination(bindung)
            if k is not None:
                tabelle.setdefault(k, name)
    return tabelle


def gnome_kuerzel() -> dict[Kombination, str]:
    """Liest die GNOME-Kürzel (nur lesen). Ohne GNOME ist die Tabelle leer."""
    from gi.repository import Gio

    quelle = Gio.SettingsSchemaSource.get_default()
    if quelle is None:
        return {}
    eintraege: list[tuple[str, list[str]]] = []
    for schema in GNOME_SCHEMATA:
        if quelle.lookup(schema, True) is None:
            continue
        werte = Gio.Settings.new(schema)
        for schluessel in werte.props.settings_schema.list_keys():
            wert = werte.get_value(schluessel)
            typ = wert.get_type_string()
            if schluessel == "custom-keybindings":
                if quelle.lookup(EIGENE_SCHEMA, True) is None:
                    continue
                for pfad in wert.unpack():
                    eigen = Gio.Settings.new_with_path(EIGENE_SCHEMA, pfad)
                    name = eigen.get_string("name")
                    eintraege.append((Satz("„{name}“", name=name) if name else Satz("ein eigenes Kürzel"), [eigen.get_string("binding")]))
            elif typ in ("as", "s"):
                liste = wert.unpack()
                eintraege.append((deutscher_name(schluessel.removesuffix("-static")),
                                  [liste] if typ == "s" else liste))
    return sammle_kuerzel(eintraege)


class Halten:
    """Lässt eine gehaltene Taste nur einmal zählen (Auto-Wiederholung: Loslassen und Drücken zur selben Zeit)."""

    def __init__(self) -> None:
        self._unten: dict[int, Optional[int]] = {}  # Tastencode -> Zeit des letzten Loslassens

    def gedrueckt(self, code: int, zeit: int) -> bool:
        neu = code not in self._unten or self._unten[code] not in (None, zeit)
        self._unten[code] = None
        return neu

    def losgelassen(self, code: int, zeit: int) -> None:
        if code in self._unten:
            self._unten[code] = zeit

    def vergiss(self) -> None:
        self._unten.clear()


class Belegung:
    """Die belegten Tasten einer X-Verbindung; nur von einem Thread benutzen."""

    def __init__(self, verbindung: Any, kuerzel: Callable[[], dict[Kombination, str]]) -> None:
        self._d = verbindung
        self._wurzel = verbindung.screen().root
        self._kuerzel = kuerzel
        self._wunsch: dict[str, str] = {}
        self._aktiv: dict[tuple[int, int], str] = {}  # (Tastencode, Maske) -> Name der Einstellung
        self._pause = False
        self._lage: Any = None  # Tastencodes und Sperrtasten, mit denen zuletzt belegt wurde
        self._gegriffen: list[tuple[int, int]] = []  # genau diese Griffe sind wieder zu lösen
        self.halten = Halten()

    def _schloesser(self) -> list[int]:
        """Alle Zustände von Feststell- und Num-Taste, mit denen eine Taste ankommen kann."""
        num = 0
        code = self._d.keysym_to_keycode(XK.string_to_keysym("Num_Lock"))
        if code:
            for stelle, codes in enumerate(self._d.get_modifier_mapping()):
                if code in codes:
                    num = 1 << stelle
        return sorted({0, X.LockMask, num, X.LockMask | num})

    def _lies_lage(self) -> Any:
        codes = []
        for text in self._wunsch.values():
            teile = tastennamen.zerlege(text)
            codes.append(self._d.keysym_to_keycode(XK.string_to_keysym(teile[1])) if teile else 0)
        return self._schloesser(), codes

    def _greife(self, code: int, maske: int) -> bool:
        gegriffen = []
        for schloss in self._schloesser():
            fang = error.CatchError(error.BadAccess)
            self._wurzel.grab_key(code, maske | schloss, False, X.GrabModeAsync, X.GrabModeAsync, onerror=fang)
            self._d.sync()
            if fang.get_error() is not None:
                for alt in gegriffen:
                    self._wurzel.ungrab_key(code, alt)
                self._d.sync()
                return False
            gegriffen.append(maske | schloss)
        self._gegriffen += [(code, m) for m in gegriffen]
        return True

    def loese(self) -> None:
        for code, maske in self._gegriffen:
            self._wurzel.ungrab_key(code, maske)
        self._d.sync()
        self._gegriffen.clear()
        self._aktiv.clear()
        self.halten.vergiss()

    def belege(self, wunsch: dict[str, str]) -> dict[str, Optional[str]]:
        """Je Name None oder ein Satz zum Konflikt. Während der Pause wird nur geprüft, was ohne X11 geht."""
        self.loese()
        self._wunsch = dict(wunsch)
        self._lage = self._lies_lage()
        try:
            gnome = self._kuerzel()
        except Exception:  # Gio-Fehler dürfen die Tasten nicht lahmlegen
            log.warning("GNOME-Kürzel nicht lesbar", exc_info=True)
            gnome = {}
        ergebnis: dict[str, Optional[str]] = {}
        vergeben: set[Kombination] = set()
        for name, text in wunsch.items():
            k, taste = kombination(text), tastennamen.anzeige(text)
            if k is None:
                ergebnis[name] = t("„{taste}“ ist keine gültige Taste.", taste=taste)
                continue
            if k in vergeben:
                ergebnis[name] = t("{taste} ist schon für eine andere Funktion eingestellt.", taste=taste)
                continue
            vergeben.add(k)
            ergebnis[name] = None
            if k in gnome:  # GNOME behält Vorrang; die Taste wird nicht belegt
                ergebnis[name] = t("GNOME benutzt {taste} schon für {aktion}. Bitte eine andere Taste wählen.", taste=taste, aktion=gnome[k])
                continue
            if self._pause:
                continue
            keysym = tastennamen.zerlege(text)[1]  # type: ignore[index]  # k ist nicht None
            code = self._d.keysym_to_keycode(XK.string_to_keysym(keysym))
            if not code:
                ergebnis[name] = t("Die Taste {taste} gibt es auf dieser Tastatur nicht.", taste=taste)
                continue
            maske = 0
            for zusatz in k[0]:
                maske |= MASKEN[zusatz]
            if self._greife(code, maske):
                self._aktiv[(code, maske)] = name
            else:
                ergebnis[name] = t("{taste} ist schon von einem anderen Programm belegt. Bitte eine andere Taste wählen.", taste=taste)
        return ergebnis

    def pausiere(self, an: bool) -> None:
        if an == self._pause:
            return
        self._pause = an
        if an:
            self.loese()
        else:
            self.belege(self._wunsch)

    def ereignis(self, e: Any) -> Optional[str]:
        """Name der Einstellung, wenn das Ereignis ein neuer Tastendruck ist."""
        if e.type == X.MappingNotify:
            self._d.refresh_keyboard_mapping(e)
            # X meldet das auch bei jedem Wechsel zwischen zwei Tastaturen. Neu belegen nur, wenn sich wirklich etwas
            # geändert hat: Dazwischen wären die Tasten kurz frei und ein Druck ginge verloren.
            if e.request != X.MappingPointer and not self._pause and self._lies_lage() != self._lage:
                self.belege(self._wunsch)
        elif e.type == X.KeyRelease:
            self.halten.losgelassen(e.detail, e.time)
        elif e.type == X.KeyPress:
            name = self._aktiv.get((e.detail, e.state & RELEVANT))
            if name is not None and self.halten.gedrueckt(e.detail, e.time):
                return name
        return None


class Tasten:
    def __init__(self, bei_druck: Callable[[str, float], None]) -> None:
        """`bei_druck(Name der Einstellung, time.monotonic())` kommt aus dem Tastenthread."""
        self._bei_druck = bei_druck
        self._auftraege: queue.Queue[tuple[Callable[[Belegung], Any], queue.Queue[Any]]] = queue.Queue()
        self._ende = False
        self._tor = threading.Lock()  # damit nach dem Ende kein Auftrag mehr wartet
        self._lesen, self._wecken = os.pipe()
        self._d: Any = None
        try:
            self._d = display.Display()
        except (error.DisplayError, OSError):
            log.warning("Keine X11-Verbindung für die Tasten", exc_info=True)
        self._thread = threading.Thread(target=self._lauf, name="tasten", daemon=True)
        self._thread.start()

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
            os.write(self._wecken, b"x")
        self._thread.join(timeout=5)
        if not self._thread.is_alive():
            os.close(self._lesen)
            os.close(self._wecken)

    def _frage(self, auftrag: Callable[[Belegung], Any]) -> Any:
        antwort: queue.Queue[Any] = queue.Queue()
        with self._tor:
            if self._ende or self._d is None or not self._thread.is_alive():
                return None
            self._auftraege.put((auftrag, antwort))
            os.write(self._wecken, b"x")
        try:
            return antwort.get(timeout=5)
        except queue.Empty:
            return None

    def _lauf(self) -> None:
        if self._d is None:
            return
        belegung = Belegung(self._d, gnome_kuerzel)
        try:
            while not self._ende:
                # pending_events zuerst: sync() kann Ereignisse schon in den Puffer gelesen haben
                while self._d.pending_events():
                    name = belegung.ereignis(self._d.next_event())
                    if name is not None:
                        self._melde(name, time.monotonic())
                bereit = select.select([self._d.fileno(), self._lesen], [], [])[0]
                if self._lesen in bereit:
                    os.read(self._lesen, 100)
                    while not self._auftraege.empty():
                        auftrag, antwort = self._auftraege.get()
                        antwort.put(auftrag(belegung))
        except (error.ConnectionClosedError, OSError):
            log.warning("Tastenthread beendet", exc_info=True)
        finally:
            try:
                belegung.loese()
                self._d.close()
            except (error.ConnectionClosedError, OSError):
                pass  # ohne Verbindung sind die Tasten ohnehin frei

    def _melde(self, name: str, zeit: float) -> None:
        try:
            self._bei_druck(name, zeit)
        except Exception:  # ein Fehler des Empfängers darf den Thread nicht beenden
            log.exception("Fehler beim Tastendruck")
