"""Einstellungen: Vorgaben, Prüfung, Laden und Speichern als JSON."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Optional

from . import pfade, tastennamen
from .aufnahme import sichere
from .sprache import SPRACHEN, Satz

VORGABEN: dict[str, Any] = {
    "sprache": "auto",  # auto | de | en; auto richtet sich nach dem System
    "laenge": 30,
    "laenge2": 120,  # für `taste_clip2`; zählt nur, solange die belegt ist, siehe `pufferlaenge`
    "quelle": "bildschirm",  # bildschirm | bildschirm:<Anschluss> | fenster | bereich
    "bereich": None,  # [x, y, breite, hoehe]
    "mitschneiden": "immer",  # immer | vollbild: dann ruht der Puffer, solange auf dem aufgenommenen Bildschirm keines im Vollbild zu sehen ist
    "aufloesung": "original",
    "fps": 60,
    "qualitaet": "mittel",
    "taste_clip": "Alt+F9",
    "taste_aufnahme": "Alt+Umschalt+F9",
    "taste_bild": "",  # leer: nicht belegt, damit keinem anderen Programm ungefragt eine Taste fehlt
    "taste_clip2": "",
    "ton": True,
    "mikrofon": False,
    "ton_laut": 100,  # Prozent
    "mikrofon_laut": 100,
    "rauschfilter": False,  # Störgeräusche im Mikrofon unterdrücken
    "mikrofon_geraet": "",  # Kennung des Systems, leer: Standardgerät
    "fenster_zeigen": True,
    "kopieren": True,
    "klein_groesse": 20,  # MB, höchstens so groß wird ein Clip mit „Klein kopieren“
    "wasserzeichen": False,  # „made with Clipsel“ in jedem Video, das neu kodiert wird; der Clip nach dem Tastendruck wird das nie
    "signalton": False,
    "name_programm": False,  # aus: der Name reist beim Teilen im Dateinamen mit, das soll niemanden überraschen
    "anzeige": True,
    "hinweis_gezeigt": False,  # Windows: der einmalige Hinweis beim ersten Schließen des Fensters
    "platz_gewarnt": False,  # vor dem jetzigen Mangel an Speicherplatz ist schon gewarnt
    "willkommen_gezeigt": True,  # nur ohne Einstellungsdatei, also beim allerersten Start, False
    "ordner_gesehen": None,  # [Clip-Ordner, Kennung seines Laufwerks]: fehlt es später, entsteht der Ordner nicht still auf einem anderen
    "ordner": str(pfade.videos() / "Clips") if sys.platform == "win32" else "~/Videos/Clips",
}
NICHT_GESPEICHERT = Satz("Die Einstellungen konnten nicht gespeichert werden. Sie gelten nur bis zum Beenden.")
_GEDULD = 3.0  # Sekunden, solange ein anderes Programm die Datei festhält
_LAENGEN = (15, 30, 60, 120, 300)
_AUSWAHL = {"sprache": ("auto", *SPRACHEN), "laenge": _LAENGEN, "laenge2": _LAENGEN, "mitschneiden": ("immer", "vollbild"),
            "aufloesung": ("original", "1080", "720"), "fps": (30, 60, 120), "qualitaet": ("klein", "mittel", "hoch"),
            "klein_groesse": (10, 20, 50),
            "ton_laut": range(0, 201, 10), "mikrofon_laut": range(0, 201, 10)}


def _text(wert: Any) -> bool:
    """Ein String, der sich speichern und an das System geben lässt (kein Nullzeichen, gültiges UTF-8)."""
    if not isinstance(wert, str) or "\0" in wert:
        return False
    try:
        wert.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def gueltig(name: str, wert: Any) -> bool:
    if not isinstance(name, str):
        return False
    if name in _AUSWAHL:
        return type(wert) is type(VORGABEN[name]) and wert in _AUSWAHL[name]
    if name == "quelle":
        return _text(wert) and (wert in ("bildschirm", "fenster", "bereich")
                                or (wert.startswith("bildschirm:") and wert != "bildschirm:"))
    if name == "bereich":
        return wert is None or (isinstance(wert, list) and len(wert) == 4 and all(type(z) is int for z in wert)
                                and wert[2] >= 160 and wert[3] >= 90)
    if name in ("taste_clip", "taste_aufnahme"):
        return isinstance(wert, str) and tastennamen.zerlege(wert) is not None
    if name in ("taste_bild", "taste_clip2"):
        return wert == "" or isinstance(wert, str) and tastennamen.zerlege(wert) is not None
    if name == "mikrofon_geraet":
        return _text(wert) and len(wert) <= 1000
    if name == "ordner_gesehen":
        return wert is None or (isinstance(wert, list) and len(wert) == 2 and all(_text(w) for w in wert))
    if name == "ordner":
        return _text(wert) and os.path.isabs(os.path.expanduser(wert))
    return name in VORGABEN and isinstance(wert, bool)


def pufferlaenge(werte: Mapping[str, Any]) -> int:
    """So viele Sekunden hält der Puffer: genug für beide Tasten, für die zweite nur, solange sie belegt ist."""
    return max(werte["laenge"], werte["laenge2"]) if werte["taste_clip2"] else werte["laenge"]


def lies_sprache(datei: Path) -> str:
    """Nur die Sprache, für Meldungen vor dem eigentlichen Laden. Lässt eine kaputte Datei liegen, die behandelt erst `Einstellungen`."""
    try:
        wert = json.loads(datei.read_text("utf-8-sig"))["sprache"]
    except (OSError, ValueError, RecursionError, LookupError, TypeError):
        return VORGABEN["sprache"]
    return wert if gueltig("sprache", wert) else VORGABEN["sprache"]


def _lies_text(datei: Path) -> str:
    """Wartet unter Windows kurz auf eine gesperrte Datei: Sonst gälten die Vorgaben, und das nächste Speichern überschriebe sie."""
    ende = time.monotonic() + _GEDULD
    while True:
        try:
            return datei.read_text("utf-8-sig")
        except PermissionError as fehler:
            # 32 und 33 heißen belegt; beim Öffnen nennt Python unter Windows aber gar keine Nummer, auch wenn die Datei belegt ist
            if getattr(fehler, "winerror", 0) not in (None, 32, 33) or not datei.is_file() or time.monotonic() >= ende:
                raise
        time.sleep(0.05)


def _schreibbar(felder: dict[str, Any]) -> dict[str, Any]:
    """Nichts, woran später das Speichern scheitern könnte, etwa ein halbes Zeichen."""
    try:
        json.dumps(felder, ensure_ascii=False, indent=2).encode("utf-8")
    except (ValueError, RecursionError):
        return {}
    return felder


class Einstellungen:
    """Hält die Werte; ungültige Einträge der Datei fallen auf die Vorgabe zurück."""

    def __init__(self, datei: Path) -> None:
        self.datei = datei
        self.werte = dict(VORGABEN)
        self.hinweis: Optional[str] = None  # ein Satz, erst beim Zeigen übersetzt
        self._fremd: dict[str, Any] = {}  # Felder einer neueren Fassung: Wer kurz zu dieser zurückkehrt, soll sie nicht verlieren
        try:
            roh = json.loads(_lies_text(datei))
        except FileNotFoundError:
            roh = {"willkommen_gezeigt": False}
        except (OSError, ValueError, RecursionError):
            roh = None
        if isinstance(roh, dict):
            self.werte.update({k: v for k, v in roh.items() if k in VORGABEN and gueltig(k, v)})
            self._fremd = _schreibbar({k: v for k, v in roh.items() if k not in VORGABEN})
        else:
            self.hinweis = Satz("Die Einstellungen waren nicht lesbar. Es gelten die Vorgaben.")
            self._weglegen()
        if self.werte["quelle"] == "bereich" and self.werte["bereich"] is None:
            self.werte["quelle"] = "bildschirm"

    def _weglegen(self) -> None:
        if not self.datei.is_file():
            return  # einen Ordner an dieser Stelle nicht verschieben
        try:
            os.replace(self.datei, self.datei.with_suffix(".defekt.json"))
        except OSError:
            pass  # dann überschreibt das nächste Speichern sie; der Hinweis steht schon

    def __getitem__(self, name: str) -> Any:
        return self.werte[name]

    def setze(self, name: str, wert: Any) -> bool:
        """False bei ungültigem Wert. Scheitert nur das Speichern, gilt der Wert trotzdem und `hinweis` sagt es."""
        if not gueltig(name, wert):
            return False
        if isinstance(wert, list):
            wert = list(wert)
        neu = {name: wert, "ordner_gesehen": None} if name == "ordner" else {name: wert}  # wer ihn neu wählt, meint ihn so, wie er jetzt ist
        self.werte = {**self.werte, **neu}  # neues Objekt: andere Threads lesen immer einen ganzen Stand
        self._speichere()
        return True

    def _speichere(self) -> None:
        teil = self.datei.with_suffix(".teil")
        try:
            self.datei.parent.mkdir(parents=True, exist_ok=True)
            teil.write_text(json.dumps({**self._fremd, **self.werte}, ensure_ascii=False, indent=2), "utf-8")
            sichere(teil)  # sonst kann nach einem Stromausfall eine leere Datei dastehen
            os.replace(teil, self.datei)
        except OSError:
            self.hinweis = NICHT_GESPEICHERT
            try:
                teil.unlink(missing_ok=True)
            except OSError:
                pass  # der halbe Rest stört nicht, das nächste Speichern überschreibt ihn
        else:
            if self.hinweis == NICHT_GESPEICHERT:
                self.hinweis = None

    def ordner(self) -> Path:
        return Path(os.path.expanduser(self.werte["ordner"]))

    def laufwerk(self, ordner: Path) -> str:
        """Kennung des Laufwerks, auf dem dieser Clip-Ordner zuletzt lag; leer: noch nie gesehen."""
        gesehen = self.werte["ordner_gesehen"]
        return gesehen[1] if gesehen and gesehen[0] == str(ordner) else ""

    def ziel(self) -> tuple[Path, str]:
        """Clip-Ordner und Kennung seines Laufwerks. Wer länger dorthin schreibt, merkt sich beides: Wählt der Nutzer inzwischen einen
        anderen Ordner, weiß `laufwerk` vom alten nichts mehr."""
        ordner = self.ordner()
        return ordner, self.laufwerk(ordner)
