"""Dateiliste zum Umwandeln, laufender Schnitt und laufendes Zusammenfügen; prüft alles, was die Seite schickt. Nur im Hauptthread benutzen."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import ebenen, speicherplatz, umwandler, verbinden, verwalten
from .sprache import Satz, t
from .umwandler import Auftrag, Umwandler

BESCHAEFTIGT = ("wartet", "laeuft")
KUERZESTER = 0.1  # Sekunden
_GENAU = 1e-6  # die Seite rechnet mit Brüchen, 0,3 - 0,2 ist dort weniger als 0,1

Gelesen = tuple[Path, Optional[dict[str, Any]]]
Eigen = tuple[float, int, Optional[tuple[float, float, float]]]  # wie in `Auftrag.eigen`


def lies_alle(pfade: Iterable[str]) -> list[Gelesen]:
    """Dauert je Datei einen Moment, deshalb im Hintergrund aufrufen."""
    dateien = [Path(os.path.abspath(p)) for p in pfade]
    return [(p, umwandler.lies(p) if p.is_file() else None) for p in dateien]


def _zahl(wert: Any) -> Optional[float]:
    # der Vergleich schließt auch NaN, Unendlich und Ganzzahlen aus, die in keine Kommazahl passen
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) or not abs(wert) <= 1e12:
        return None
    return float(wert)


def _bytes(pfad: Path) -> int:
    try:
        return pfad.stat().st_size
    except OSError:
        return 0


def _lage(daten: dict[str, Any]) -> Optional[float]:
    """Wo der Ausschnitt sitzt, 0 bis 1; ohne Angabe in der Mitte. None, wenn daran etwas nicht stimmt."""
    lage = _zahl(daten.get("lage", 0.5))
    return lage if lage is not None and 0 <= lage <= 1 else None


def _groesse_geht(groesse: Any, format: Any) -> bool:
    return groesse in umwandler.GROESSE and (not groesse or format in umwandler.MIT_GROESSE)


def _lies_eigen(roh: Any) -> Optional[Eigen]:
    """`[Tempo, Lautstärke, Zoom oder null]` eines Stücks; None, wenn etwas daran nicht stimmt."""
    if not isinstance(roh, list) or len(roh) != 3 or not (roh[2] is None or isinstance(roh[2], list)):
        return None
    tempo, laut, *zoom = map(_zahl, roh[:2] + (roh[2] or []))
    if tempo is None or laut is None or None in zoom or not umwandler.eigen_geht(tempo, laut, None if roh[2] is None else zoom):
        return None
    return tempo, round(laut), (zoom[0], zoom[1], zoom[2]) if zoom else None


def _stuecke(roh: Any, eigen: Any, anfang: float, ende: float) -> Optional[tuple[tuple[tuple[float, float], ...], tuple[Eigen, ...]]]:
    """Mehrere Stücke in zeitlicher Folge zwischen `anfang` und `ende` und dazu, was für jedes einzeln gilt (leer: nichts);
    None, wenn etwas daran nicht stimmt."""
    if not isinstance(roh, list) or not 0 < len(roh) <= umwandler.MEISTE_STUECKE:
        return None
    if eigen is not None and (not isinstance(eigen, list) or len(eigen) != len(roh)):
        return None
    stuecke: list[tuple[float, float]] = []
    dazu: list[Eigen] = []
    zuletzt = anfang
    for i, paar in enumerate(roh):
        von, bis = map(_zahl, paar) if isinstance(paar, list) and len(paar) == 2 else (None, None)
        seines = (1.0, 100, None) if eigen is None else _lies_eigen(eigen[i])
        if von is None or bis is None or von < zuletzt or bis - von < KUERZESTER - _GENAU or bis > ende or seines is None:
            return None
        if stuecke and von - zuletzt < _GENAU and dazu[-1] == seines:  # ohne Lücke gibt es nichts zu schneiden
            von, _ = stuecke.pop()[0], dazu.pop()
        stuecke.append((von, bis))
        dazu.append(seines)
        zuletzt = bis
    return tuple(stuecke), tuple(dazu) if eigen is not None else ()


class Werkbank:
    def __init__(self, arbeiter: Umwandler, clip_ordner: Callable[[], Path], sende: Callable[[dict], None],
                 toast: Callable[[str], None], schnitt_fertig: Callable[[Path, bool], None],
                 wasserzeichen: Callable[[], bool] = lambda: False) -> None:
        self._arbeiter = arbeiter
        self._clip_ordner = clip_ordner
        self._sende = sende
        self._toast = toast
        self._schnitt_fertig = schnitt_fertig  # (neuer Clip, auch kopieren)
        self._wasserzeichen = wasserzeichen  # die Einstellung in dem Augenblick, in dem ein Auftrag entsteht
        self._dateien: list[dict[str, Any]] = []
        self._schnitt: Optional[dict[str, Any]] = None
        self._verbund: Optional[dict[str, Any]] = None  # wie der Schnitt, nur mit `pfade`
        self._kopieren = False
        self._zaehler = 0
        self._ergebnisse: set[Path] = set()
        self._standbild: Optional[str] = None  # Nummer des Auftrags, solange ein Bild gespeichert wird

    # ---- Dateiliste ----

    def hinzu(self, gelesen: Iterable[Gelesen]) -> None:
        unlesbar = []
        for pfad, info in gelesen:
            if info is None:
                unlesbar.append(pfad.name)
            elif all(d["pfad"] != pfad for d in self._dateien):
                self._dateien.append({"id": self._nummer("d"), "pfad": pfad, "name": pfad.name, "art": info["art"],
                                      "dauer": info["dauer"], "bytes": _bytes(pfad), "zustand": "bereit", "anteil": 0.0, "text": "",
                                      "ergebnis": None, "auftrag": None, "ziel": None,
                                      "woanders": False})
        if len(unlesbar) == 1:
            self._toast(t("„{name}“ ist keine lesbare Video- oder Tondatei.", name=unlesbar[0]))
        elif unlesbar:
            self._toast(t("{n} Dateien sind keine lesbaren Video- oder Tondateien.", n=len(unlesbar)))
        self.sende_dateien()

    def umwandeln(self, format: str, qualitaet: str, groesse: float, ids: list[str]) -> None:
        """`ids`: die Dateien, die der Knopf der Seite meint."""
        if (format not in umwandler.VIDEO + umwandler.TON or qualitaet not in umwandler.QUALITAET
                or not _groesse_geht(groesse, format)):
            return
        zeichen = format in umwandler.VIDEO and self._wasserzeichen()
        ziel, neu, schon = (format, qualitaet, groesse, zeichen), 0, 0
        for d in self._dateien:
            if d["id"] not in ids or d["zustand"] in BESCHAEFTIGT or (d["art"] == "ton" and format in umwandler.VIDEO):
                continue
            if d["zustand"] == "fertig" and d["ziel"] == ziel and os.path.exists(d["ergebnis"]):
                schon += 1  # ein zweiter Klick soll keine Doppel anlegen
                continue
            d.update(zustand="wartet", anteil=0.0, text="", ergebnis=None, auftrag=self._nummer("a"), ziel=ziel)
            quelle: Path = d["pfad"]
            # `os.access` sagt unter Windows immer ja, und `Path.is_dir` wirft, wenn ein Netzlaufwerk inzwischen weg ist
            darf = os.path.isdir(quelle.parent) and speicherplatz.beschreibbar(quelle.parent)
            ordner = quelle.parent if darf else self._clip_ordner()
            d["woanders"] = ordner != quelle.parent  # dann nennt die Seite den Ort, auch wenn es der Clip-Ordner ist
            self._arbeiter.starte(Auftrag(id=d["auftrag"], quelle=quelle, ordner=ordner, stamm=verwalten.kuerze(ordner, quelle.stem), format=format,
                                          qualitaet=qualitaet, groesse=int(groesse), wasserzeichen=zeichen))
            neu += 1
        if not neu:
            self._toast(t("Diese Dateien sind schon umgewandelt.") if schon else t("Es gibt nichts umzuwandeln."))
        self.sende_dateien()

    def brich_ab(self, id: str) -> None:
        d = self._finde(id)
        if d and d["zustand"] in BESCHAEFTIGT:
            self._arbeiter.brich_ab(d["auftrag"])

    def entferne(self, id: str) -> None:
        d = self._finde(id)
        if d:
            self.brich_ab(id)
            self._dateien.remove(d)
            self.sende_dateien()

    # ---- Schnitt ----

    def schneide(self, daten: dict[str, Any]) -> None:
        if self._schnitt and self._schnitt["zustand"] in BESCHAEFTIGT:
            self._toast(t("Es wird noch ein Clip gespeichert."))
            return
        quelle = Path(str(daten.get("pfad")))
        anfang, ende, laut = (_zahl(daten.get(n)) for n in ("anfang", "ende", "lautstaerke"))
        format, ausschnitt, groesse = daten.get("format"), daten.get("ausschnitt"), daten.get("groesse", 0)
        tempo, lage, blende, geprueft = daten.get("tempo", 1), _lage(daten), daten.get("blende", False), None  # schickt die Seite nur, wenn benutzt
        stimmen = tuple(_zahl(daten.get(n, 100)) for n in ("computer", "mikrofon"))  # nur bei Clips mit einzelnen Tonspuren
        texte = ebenen.lies(daten.get("texte", []))
        if anfang is not None and ende is not None:
            geprueft = _stuecke(daten.get("stuecke", [[anfang, ende]]), daten.get("eigen"), anfang, ende)
        if (not self.ist_clip(quelle) or anfang is None or ende is None or laut is None or anfang < 0
                or geprueft is None or texte is None or _zahl(tempo) not in umwandler.TEMPO or not 0 <= laut <= 150
                or format not in umwandler.VIDEO + umwandler.TON or ausschnitt not in umwandler.AUSSCHNITT
                or not _groesse_geht(groesse, format) or lage is None or not isinstance(blende, bool)
                or any(s is None or not 0 <= s <= 150 for s in stimmen)):
            self._toast(t("Dieser Clip lässt sich so nicht speichern."))
            return
        stuecke, eigen = geprueft
        einzeln = (round(stimmen[0]), round(stimmen[1])) if "computer" in daten or "mikrofon" in daten else None
        self._kopieren = daten.get("kopieren") is True
        self._schnitt = {"pfad": str(quelle), "zustand": "wartet", "anteil": 0.0, "text": "", "ergebnis": None,
                         "auftrag": self._nummer("s")}
        self.sende_schnitt()
        self._arbeiter.starte(Auftrag(id=self._schnitt["auftrag"], quelle=quelle, ordner=self._clip_ordner(),
                                      stamm=verwalten.kuerze(self._clip_ordner(), quelle.stem, t(" (bearbeitet)")), format=str(format), qualitaet="beste",
                                      anfang=stuecke[0][0], ende=stuecke[-1][1], ausschnitt=str(ausschnitt), lautstaerke=round(laut),
                                      groesse=int(groesse), stuecke=stuecke if len(stuecke) > 1 or eigen else (), tempo=float(tempo), eigen=eigen,
                                      lage=lage, blende=blende, stimmen=einzeln, wasserzeichen=self._wasserzeichen(), texte=texte))

    def brich_schnitt_ab(self) -> None:
        if self._schnitt and self._schnitt["zustand"] in BESCHAEFTIGT:
            self._arbeiter.brich_ab(self._schnitt["auftrag"])

    # ---- Zusammenfügen ----

    def fuege_zusammen(self, pfade: list[Path], groesse: float) -> None:
        """Mehrere verschiedene Clips in dieser Folge zu einem neuen im Clip-Ordner."""
        if self._verbund and self._verbund["zustand"] in BESCHAEFTIGT:
            self._toast(t("Es werden noch Clips zusammengefügt."))
            return
        if not 2 <= len(pfade) <= verbinden.MEISTE or not _groesse_geht(groesse, "mp4") or not all(self.ist_clip(p) for p in pfade):
            self._toast(t("Diese Clips lassen sich so nicht zusammenfügen."))
            return
        ordner = self._clip_ordner()
        self._verbund = {"pfade": pfade, "zustand": "wartet", "anteil": 0.0, "text": "", "ergebnis": None, "auftrag": self._nummer("v")}
        self.sende_verbund()
        self._arbeiter.starte(Auftrag(id=self._verbund["auftrag"], quelle=pfade[0], ordner=ordner, format="mp4", qualitaet="beste",
                                      stamm=verwalten.kuerze(ordner, pfade[0].stem, t(" (zusammengefügt)")), groesse=int(groesse), quellen=tuple(pfade),
                                      wasserzeichen=self._wasserzeichen()))

    def brich_verbund_ab(self) -> None:
        if self._verbund and self._verbund["zustand"] in BESCHAEFTIGT:
            self._arbeiter.brich_ab(self._verbund["auftrag"])

    # ---- Standbild ----

    def halte_fest(self, daten: dict[str, Any]) -> None:
        """Speichert das gezeigte Bild im Clip-Ordner."""
        quelle, zeit, ausschnitt = Path(str(daten.get("pfad"))), _zahl(daten.get("zeit")), daten.get("ausschnitt")
        if self._standbild is not None:
            return  # ein Doppelklick soll keine zwei Bilder anlegen
        lage, eigen, texte = _lage(daten), _lies_eigen([1, 100, daten.get("zoom")]), ebenen.lies(daten.get("texte", []))
        if (not self.ist_clip(quelle) or eigen is None or texte is None or zeit is None or zeit < 0
                or ausschnitt not in umwandler.AUSSCHNITT or lage is None):
            self._toast(t("Dieses Bild lässt sich nicht speichern."))
            return
        ordner = self._clip_ordner()
        self._standbild = self._nummer("b")
        self._arbeiter.halte_fest(Auftrag(id=self._standbild, quelle=quelle, ordner=ordner, stamm=verwalten.kuerze(ordner, quelle.stem, t(" (Bild)")),
                                          format="png", anfang=zeit, ausschnitt=str(ausschnitt), lage=lage, texte=texte,
                                          eigen=(eigen,) if eigen[2] else ()))

    # ---- Meldungen des Umwandlers ----

    def ereignis(self, art: str, daten: dict[str, Any]) -> None:
        if daten["id"] == self._standbild:
            self._standbild = None
            self._toast(t("„{name}“ gespeichert", name=Path(daten["pfad"]).name) if art == "fertig" else t(daten["text"]))
            return
        e = next((x for x in self._alle() if x["auftrag"] == daten["id"]), None)
        if e is None or e["zustand"] not in BESCHAEFTIGT:
            return  # inzwischen aus der Liste entfernt
        if art == "laeuft":
            e.update(zustand="laeuft", anteil=daten["anteil"])
        elif art == "fertig":
            e.update(zustand="fertig", anteil=1.0, ergebnis=str(daten["pfad"]), text=Satz("Fertig: {name}", name=Path(daten["pfad"]).name))
            self._ergebnisse.add(Path(daten["pfad"]))
        elif art == "gescheitert":
            e.update(zustand="fehler", anteil=0.0, text=daten["text"])
        elif art == "abgebrochen":
            e.update(zustand="abgebrochen", anteil=0.0, text=Satz("Abgebrochen"))
        if art == "gescheitert" and (e is self._schnitt or e is self._verbund):
            self._toast(t(e["text"]))  # die Zeile mit dem Fortschritt sieht nur, wer gerade dort ist
        if e is self._schnitt:
            self.sende_schnitt()
            if art == "fertig":
                self._schnitt_fertig(Path(daten["pfad"]), self._kopieren)
        elif e is self._verbund:
            self.sende_verbund()
            if art == "fertig":
                self._schnitt_fertig(Path(daten["pfad"]), False)
        else:
            self.sende_dateien()

    # ---- Umbenannte und gelöschte Clips ----

    def in_arbeit(self, pfad: Path) -> bool:
        """Wartet oder läuft gerade ein Auftrag mit dieser Datei?"""
        s, v = self._schnitt, self._verbund
        return (any(d["pfad"] == pfad and d["zustand"] in BESCHAEFTIGT for d in self._dateien)
                or (s is not None and s["pfad"] == str(pfad) and s["zustand"] in BESCHAEFTIGT)
                or (v is not None and pfad in v["pfade"] and v["zustand"] in BESCHAEFTIGT))

    def umbenannt(self, alt: Path, neu: Path) -> None:
        for d in self._dateien:
            if d["pfad"] == alt:
                d.update(pfad=neu, name=neu.name)
        if self._schnitt and self._schnitt["pfad"] == str(alt):
            self._schnitt["pfad"] = str(neu)
        for e in self._mit_ergebnis(alt):
            e.update(ergebnis=str(neu), text=Satz("Fertig: {name}", name=neu.name))
        if alt in self._ergebnisse:
            self._ergebnisse.remove(alt)
            self._ergebnisse.add(neu)
        self.sende_dateien()
        self.sende_schnitt()
        self.sende_verbund()

    def geloescht(self, pfad: Path) -> None:
        self._dateien = [d for d in self._dateien if d["pfad"] != pfad]
        s = self._schnitt
        if s and s["zustand"] not in BESCHAEFTIGT and str(pfad) in (s["pfad"], s["ergebnis"]):
            self._schnitt = None
        if self._verbund and self._verbund["ergebnis"] == str(pfad):
            self._verbund = None
        for d in self._mit_ergebnis(pfad):
            d.update(zustand="bereit", anteil=0.0, text="", ergebnis=None)
        self._ergebnisse.discard(pfad)
        self.sende_dateien()
        self.sende_schnitt()
        self.sende_verbund()

    def _mit_ergebnis(self, pfad: Path) -> list[dict[str, Any]]:
        return [e for e in self._alle() if e["ergebnis"] == str(pfad)]

    def _alle(self) -> list[dict[str, Any]]:
        return self._dateien + [e for e in (self._schnitt, self._verbund) if e]

    # ---- Auskunft ----

    def laufende(self) -> list[str]:
        """Was gerade entsteht oder wartet, je ein Satz."""
        s, v = self._schnitt, self._verbund
        dateien = [d["name"] for d in self._dateien if d["zustand"] in BESCHAEFTIGT]
        saetze = []
        if s and s["zustand"] in BESCHAEFTIGT:
            saetze.append(t("Der bearbeitete Clip „{name}“ wird gespeichert.", name=Path(s["pfad"]).stem))
        if len(dateien) == 1:
            saetze.append(t("„{name}“ wird umgewandelt.", name=dateien[0]))
        elif dateien:
            saetze.append(t("{n} Dateien werden umgewandelt.", n=len(dateien)))
        if v and v["zustand"] in BESCHAEFTIGT:
            saetze.append(t("{n} Clips werden zusammengefügt.", n=len(v["pfade"])))
        return saetze

    def ist_clip(self, pfad: Path) -> bool:
        ordner = self._clip_ordner()  # `parent` ist langsam, das zählt bei Tausenden auf einmal
        return (os.path.dirname(pfad) == str(ordner) or pfad.parent == ordner) and pfad.is_file()

    def darf_kopieren(self, pfad: Path) -> bool:
        """Nur Clips und eigene Ergebnisse; die Seite darf keine beliebige Datei in die Zwischenablage legen."""
        return self.ist_clip(pfad) or (pfad in self._ergebnisse and pfad.is_file())

    def sende_dateien(self) -> None:
        felder = ("id", "name", "art", "dauer", "bytes", "zustand", "anteil", "text", "ergebnis", "woanders")
        self._sende({"typ": "stand", "dateien": [{**{f: d[f] for f in felder}, "text": t(d["text"])} for d in self._dateien]})

    def sende_schnitt(self) -> None:
        s = self._schnitt
        self._sende({"typ": "stand", "schnitt": s and {**{f: s[f] for f in ("pfad", "zustand", "anteil", "ergebnis")}, "text": t(s["text"])}})

    def sende_verbund(self) -> None:
        v = self._verbund
        self._sende({"typ": "stand", "verbund": v and {**{f: v[f] for f in ("zustand", "anteil", "ergebnis")}, "text": t(v["text"])}})

    def _finde(self, id: str) -> Optional[dict[str, Any]]:
        return next((d for d in self._dateien if d["id"] == id), None)

    def _nummer(self, vorsatz: str) -> str:
        self._zaehler += 1
        return f"{vorsatz}{self._zaehler}"
