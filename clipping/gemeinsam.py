"""Was die Fenster beider Systeme gleich brauchen, ohne Fenstersystem: Maße, Rechenteile und der Austausch mit der Seite samt Prüfung."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from .sprache import SPRACHEN, Satz, aktuell, t, zahl

SEITE = Path(__file__).resolve().parent / "ui" / "index.html"
VIDEO_ANHALTEN = "document.querySelectorAll('video').forEach(v => v.pause())"
FENSTER_B, FENSTER_H = 1360, 860  # Hauptfenster beim ersten Öffnen, bei 100 Prozent
FENSTER_MIN_B, FENSTER_MIN_H = 640, 480  # sichtbar, bei 100 Prozent; darunter passt die Oberfläche nicht mehr

Rechteck = tuple[int, int, int, int]
ZAHL = (int, float)  # Zahlenfeld einer Nachricht: endlich und kein bool
PFADE = list[str]  # Liste einer Nachricht: nicht leer, höchstens MEISTE Einträge
MEISTE = 5000
STUECKE = list[tuple[float, float]]  # nicht leer; wie viele und welche gehen, prüft die Werkbank

def mindestmass(flaechen: Sequence[tuple[int, int]], faktor: float = 1.0, schatten_b: int = 0, schatten_h: int = 0) -> tuple[int, int]:
    """Kleinstes Maß des sichtbaren Hauptfensters bei diesen Arbeitsbereichen (Breite, Höhe). Mehr als die halbe Breite wird
    nie verlangt, sonst ließe sich auf einem kleinen Bildschirm nicht mehr halbieren. `schatten_b`, `schatten_h`: so viel
    zählt der Fensterverwalter dabei zum Fenster dazu."""
    return (min([int(FENSTER_MIN_B * faktor), *(b // 2 - schatten_b for b, _ in flaechen)]),
            min([int(FENSTER_MIN_H * faktor), *(h - schatten_h for _, h in flaechen)]))


GRUND = "#17191b"  # Grund des Hauptfensters, `--grund` in ui/stil.css

# Clip-Fenster, Maße bei 100 Prozent
CLIP_BREITE = 372
BILD_B, BILD_H = 342, 192
RAND = 24  # Abstand vom Bildschirmrand
KLEIN = Satz("Klein kopieren")
DAUER = 8.0  # so lange bleibt es stehen
CLIP_TAKT = 0.25  # so oft sieht es nach, ob die Maus darüber ist

# Marke mit dem Zustand, Maße bei 100 Prozent
MARKE_HOEHE = 28
MARKE_PUNKT = 16  # Breite und Höhe, wenn sie keinen Text zeigt
MARKE_ABSTAND = 8  # vom Bildschirmrand
MARKE_ANFANG: dict[str, Any] = {"puffer": "startet", "gefuellt": 0, "aufnahme_seit": None, "flaeche": None}

# Bereichswahl
MIN_B, MIN_H = 160, 90  # kleinster Aufnahmebereich
ANLEITUNG = Satz("Bereich mit der Maus aufziehen. Esc oder Rechtsklick bricht ab.")
HOECHSTENS = 60  # Sekunden; danach schließt sich die Bereichswahl von selbst, damit niemand in ihrem Vollbild festhängt
VERSUCHE = 20  # so oft holt sich die Bereichswahl Maus und Tastatur, alle 0,1 s

MIKROFON_FEHLT = Satz("Das Mikrofon ist gerade nicht erreichbar. Clipsel nimmt so lange ohne es auf und versucht es von selbst wieder.")

# Nachrichten der Seite: je Typ die erwarteten Felder mit ihrer Art
_FELDER: dict[str, dict[str, Any]] = {
    "bereit": {}, "clip": {}, "aufnahme": {}, "ordner_oeffnen": {}, "ordner_waehlen": {}, "bereich_waehlen": {}, "beenden": {},
    "beenden_doch": {}, "beenden_nicht": {}, "info": {}, "info_kopieren": {}, "update_suchen": {}, "update_seite": {},
    "deinstallieren": {}, "deinstallieren_doch": {"einstellungen": bool}, "deinstallieren_nicht": {},
    "pause": {"an": bool}, "kopieren": {"pfad": str}, "klein_kopieren": {"pfad": str}, "klein_abbrechen": {},
    "setze": {"name": str, "wert": object}, "tasten_pause": {"an": bool},
    "autostart": {"an": bool}, "menue": {"an": bool}, "einstellungen_offen": {"an": bool},
    "fenster": {"was": str}, "dateien_waehlen": {}, "zum_umwandeln": {"pfad": str}, "umwandeln": {"format": str, "qualitaet": str, "groesse": ZAHL, "ids": PFADE},
    "datei_abbrechen": {"id": str}, "datei_weg": {"id": str}, "schnitt_abbrechen": {},
    "umbenennen": {"pfad": str, "name": str}, "loeschen": {"pfad": str},
    "loeschen_mehrere": {"pfade": PFADE}, "kopieren_mehrere": {"pfade": PFADE}, "umwandeln_mehrere": {"pfade": PFADE},
    "ziehen": {"pfade": PFADE}, "vorschau": {"pfade": PFADE}, "stern": {"pfad": str, "an": bool}, "welle": {"pfad": str},
    "zusammenfuegen": {"pfade": PFADE, "groesse": ZAHL}, "zusammenfuegen_abbrechen": {},
    "schneiden": {"pfad": str, "anfang": ZAHL, "ende": ZAHL, "ausschnitt": str, "lautstaerke": ZAHL, "format": str,
                  "groesse": ZAHL, "kopieren": bool},
    "standbild": {"pfad": str, "zeit": ZAHL, "ausschnitt": str},
}
# Felder, die fehlen dürfen
_DAZU: dict[str, dict[str, Any]] = {"schneiden": {"stuecke": STUECKE, "tempo": ZAHL, "lage": ZAHL, "blende": bool,
                                                  "computer": ZAHL, "mikrofon": ZAHL, "eigen": list, "texte": list},
                                    "standbild": {"lage": ZAHL, "zoom": list, "texte": list}}


# Einstellungen, die nur das Programm selbst setzt. Der Clip-Ordner kommt aus dem Ordnerdialog: Was darin liegt, darf die Seite löschen
NUR_PROGRAMM = ("ordner", "ordner_gesehen", "hinweis_gezeigt", "platz_gewarnt")


def mit_sprache(seite: str) -> str:
    """Die Adresse der Seite; sie liest ihre Sprache aus dem Anhang."""
    return f"{seite}#{aktuell()}"


def ist_seite(adresse: str, seite: str, gleich: Callable[[str, str], bool] = str.__eq__) -> bool:
    """Die eigene Seite in einer unserer Sprachen, sonst nichts; `gleich` vergleicht die Adressen ohne Anhang."""
    ohne, _, anhang = adresse.partition("#")
    return anhang in ("", *SPRACHEN) and gleich(ohne, seite)


def in_neuer_sprache(seite: str) -> str:
    """Skript, das die Seite in der gewählten Sprache neu lädt. Eine Adresse, in der nur der Anhang anders ist, lüde nichts neu."""
    return f"location.replace({json.dumps(mit_sprache(seite))}); location.reload()"


def reihe_ein(wartend: list[dict[str, Any]], nachricht: dict[str, Any]) -> None:
    """Hebt eine Nachricht auf, bis die Seite bereit ist. Von gleichartigen Ständen zählt nur der neueste: Kommt die Seite nie
    (WebView2 stürzt immer wieder ab), nähme das Programm im Hintergrund sonst tagelang weiter auf und sammelte ganze Clip-Listen."""
    if nachricht.get("typ") == "stand":
        wartend[:] = [n for n in wartend if n.keys() != nachricht.keys()]
    wartend.append(nachricht)


class Seitenpost:
    """Der Teil des Hauptfensters, der mit der Seite spricht. Wie ein Skript zu ihr kommt (`_fuehre`), weiß das Fenster."""

    _bereit: bool
    _wartend: list[dict[str, Any]]
    _bei_nachricht: Callable[[str, dict], None]

    def _fuehre(self, skript: str) -> None:
        raise NotImplementedError

    def seite_da(self) -> bool:
        return self._bereit

    def sende(self, nachricht: dict) -> None:
        if not self._bereit:
            reihe_ein(self._wartend, nachricht)
            return
        # json.dumps schreibt alles außer ASCII als \u…, also auch U+2028 und einzelne Ersatzzeichen aus Dateinamen
        self._fuehre(f"App.empfange({json.dumps(nachricht)})")

    def _nimm(self, text: str) -> None:
        """Eine Nachricht der Seite, noch ungeprüft."""
        nachricht = pruefe_nachricht(text)
        if nachricht is None:
            return
        if nachricht[0] == "fenster":  # geht nur das Fenster an, nicht den Ablauf
            self._am_fenster(nachricht[1]["was"])
            return
        if nachricht[0] == "bereit":
            self._bereit = True
            wartend, self._wartend = self._wartend, []
            for n in wartend:
                self.sende(n)
        self._bei_nachricht(*nachricht)

    def _am_fenster(self, was: str) -> None:
        """`close`: Strg+W auf der Seite. Alles andere stellt der Rahmen des Systems."""


def dauer_text(sekunden: float) -> str:
    s = max(0, int(round(sekunden)))
    stunden, rest = divmod(s, 3600)
    minuten, s = divmod(rest, 60)
    return f"{stunden}:{minuten:02d}:{s:02d}" if stunden else f"{minuten}:{s:02d}"


def lesezeit(text: str) -> float:
    """Sekunden, die eine Meldung ohne Clip stehen bleibt: je länger, desto mehr, gerechnet wie bei den Meldungen der Seite."""
    return max(DAUER / 2, len(text) * 0.055)


def kopiert_zu_gross(menge: int) -> str:
    """Ohne diesen Satz fügt jemand den Clip in einen Chat ein, und der lehnt ihn ab. Gerechnet wie auf den Karten der Seite."""
    groesse = f"{zahl(menge / 1024 ** 3)} GB" if menge >= 1024 ** 3 else f"{menge / 1024 ** 2:.0f} MB"
    return t("Kopiert, {groesse} groß. Zum Verschicken nimm „Klein kopieren“.", groesse=groesse)


def clip_notiz(clip: dict[str, Any], kopiert: bool) -> str:
    """Die zweite Zeile im Clip-Fenster; `text` ist ein Satz des Motors dazu, der mehr sagt. Die Dauer steht auch auf dem Vorschaubild."""
    if clip.get("text"):
        return clip["text"]
    if kopiert and clip.get("klein"):
        return kopiert_zu_gross(clip["bytes"])
    return t("Schon in der Zwischenablage") if kopiert else t("{dauer} lang", dauer=dauer_text(clip.get("dauer") or 0))


def klein_knopf(stand: Optional[dict[str, Any]], clip: Optional[dict[str, Any]]) -> tuple[str, Optional[float]]:
    """(Beschriftung, Fortschritt) für „Klein kopieren“ im Clip-Fenster; None: Es wird gerade nicht verkleinert, der Knopf geht.
    `stand` ist `klein` aus dem Stand für die Seite."""
    if stand and clip and stand["pfad"] == clip.get("pfad") and stand["zustand"] in ("wartet", "laeuft"):
        if stand["zustand"] == "wartet":
            return t("Wartet …"), 0.0
        return t("{n} %", n=round(stand["anteil"] * 100)), stand["anteil"]
    return t(KLEIN), None


def ecke_unten_rechts(flaeche: tuple[int, int, int, int], breite: int, hoehe: int) -> tuple[int, int]:
    x, y, b, h = flaeche
    return max(x, x + b - breite - RAND), max(y, y + h - hoehe - RAND)


class Ablauf:
    """Zählt die Zeit bis zum Schließen; solange die Maus darüber ist, beginnt sie von vorn."""

    def __init__(self, dauer: float = DAUER) -> None:
        self.dauer = dauer
        self.rest = dauer

    def neu(self) -> None:
        self.rest = self.dauer

    def takt(self, vergangen: float, maus_darueber: bool) -> bool:
        """True, wenn jetzt geschlossen werden soll."""
        if maus_darueber:
            self.neu()
            return False
        self.rest -= vergangen
        return self.rest <= 0


def beschriftung(zustand: dict, jetzt: float) -> tuple[str, str]:
    """(Farbe, Text) zu den Daten des Ereignisses `zustand`; `jetzt` ist Unix-Zeit."""
    seit = zustand.get("aufnahme_seit")
    if zustand.get("stockt"):
        return "gelb", t("Puffer stockt") if seit is None else t("Aufnahme stockt")
    if seit is not None:
        return "rot", t("Aufnahme {dauer}", dauer=dauer_text(max(0, int(jetzt - seit))))
    puffer = zustand.get("puffer")
    if puffer == "laeuft":
        return "gruen", t("Puffer {n} s", n=int(zustand.get("gefuellt") or 0))
    if puffer == "pausiert":
        return "grau", t("Pausiert")
    if puffer == "fehler":
        return "gelb", t("Fehler")
    if puffer == "wartet":
        return "grau", t("Wartet auf Vollbild") if zustand.get("ruht") else t("Wartet")
    return "grau", t("Startet")


def _ueberlappt(a: Rechteck, b: Rechteck) -> bool:
    return (min(a[0] + a[2], b[0] + b[2]) > max(a[0], b[0])) and (min(a[1] + a[3], b[1] + b[3]) > max(a[1], b[1]))


def platz(monitore: Sequence[Rechteck], haupt: int, flaeche: Optional[Sequence[int]]) -> tuple[int, bool]:
    """(Monitor, nur Punkt): lieber ein nicht aufgenommener Bildschirm, sonst nur der Punkt."""
    reihe = [i for i in range(len(monitore)) if i != haupt] + [haupt]
    if flaeche is None:
        return reihe[0], False
    aufnahme = (flaeche[0], flaeche[1], flaeche[2], flaeche[3])
    for i in reihe:
        if not _ueberlappt(monitore[i], aufnahme):
            return i, False
    return (haupt if _ueberlappt(monitore[haupt], aufnahme) else reihe[0]), True


def verdeckt(marke: Rechteck, fenster: Optional[Rechteck], vorn: bool) -> bool:
    """Weicht die Marke dem eigenen Fenster? Dort zeigt die Kopfleiste denselben Zustand. `fenster` ist None, wenn es nicht zu
    sehen ist; `vorn`: Fenster, Dialog oder Menü von Clipsel hat den Fokus."""
    return vorn and fenster is not None and _ueberlappt(marke, fenster)


def rechteck(x0: float, y0: float, x1: float, y1: float, breite: int, hoehe: int) -> list[int]:
    """[x, y, breite, hoehe] zwischen zwei Punkten, auf die Gesamtfläche begrenzt."""
    links, rechts = sorted((min(max(int(x0), 0), breite), min(max(int(x1), 0), breite)))
    oben, unten = sorted((min(max(int(y0), 0), hoehe), min(max(int(y1), 0), hoehe)))
    return [links, oben, rechts - links, unten - oben]


def gross_genug(r: Sequence[int]) -> bool:
    return r[2] >= MIN_B and r[3] >= MIN_H


def mass_text(auswahl: Sequence[int]) -> str:
    b, h = auswahl[2:]
    return f"{b} × {h}" if gross_genug(auswahl) else t("{b} × {h}, mindestens {mind_b} × {mind_h}", b=b, h=h, mind_b=MIN_B, mind_h=MIN_H)


def _passt(wert: Any, art: Any) -> bool:
    if art is ZAHL:  # der Vergleich schließt NaN, unendlich und riesige Ganzzahlen aus
        return isinstance(wert, ZAHL) and not isinstance(wert, bool) and -1e12 <= wert <= 1e12
    if art is PFADE:
        return isinstance(wert, list) and 0 < len(wert) <= MEISTE and all(isinstance(p, str) for p in wert)
    if art is STUECKE:
        return isinstance(wert, list) and 0 < len(wert) <= MEISTE and all(
            isinstance(s, list) and len(s) == 2 and all(_passt(z, ZAHL) for z in s) for s in wert)
    return isinstance(wert, art)


def pruefe_nachricht(text: str) -> Optional[tuple[str, dict[str, Any]]]:
    """(typ, Daten) einer Nachricht der Seite; None, wenn sie nicht zum Vertrag passt."""
    try:
        n = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(n, dict) or not isinstance(n.get("typ"), str):
        return None
    felder = _FELDER.get(n["typ"])
    if felder is None or any(name not in n or not _passt(n[name], art) for name, art in felder.items()):
        return None
    dazu = {name: art for name, art in _DAZU.get(n["typ"], {}).items() if name in n}
    if not all(_passt(n[name], art) for name, art in dazu.items()):
        return None
    if n["typ"] == "setze" and n["name"] in NUR_PROGRAMM:
        return None
    return n["typ"], {name: n[name] for name in [*felder, *dazu]}
