"""Der Ablauf des Programms auf jedem Betriebssystem: verbindet Motor, Tasten, Fenster und Einstellungen.

Alles Sichtbare läuft im Hauptthread. Was vom Fenstersystem abhängt, ergänzen `programm.py` (Linux) und `windows/programm.py`.
"""
from __future__ import annotations

import logging
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable, Optional

from . import VERSION, info, pfade, speicherplatz, sprache, tastennamen, update, verwalten
from .aufnahme import rauschfilter_da
from .bibliothek import Bibliothek, zaehlt
from .einstellungen import Einstellungen
from .gemeinsam import kopiert_zu_gross
from .kleinkopie import Kleinkopie
from .motor import Motor
from .programmname import Namensfrage, frage_nebenher, ohne_programm
from .signalton import Signalton
from .speicherplatz import Platzwache
from .sprache import Satz, t
from .system import Bildschirm, Pegelmesser, merke_vorn, mikrofone
from .tonrechnen import balken
from .umwandler import Umwandler
from .welle import Tonwelle
from .werkbank import Gelesen, Werkbank, lies_alle

TASTEN = ("taste_clip", "taste_aufnahme", "taste_bild", "taste_clip2")  # bei doppelter Belegung behält die vordere ihre Taste
AUFNAHMEFELDER = {"laenge", "laenge2", "taste_clip2", "quelle", "bereich", "aufloesung", "fps", "qualitaet", "ton", "mikrofon", "ordner",
                  "ton_laut", "mikrofon_laut", "mikrofon_geraet", "rauschfilter"}
TAKT = 1.0  # Sekunden zwischen zwei Zwischenständen, solange noch Clips gelesen werden
HAEPPCHEN = 0.3  # so lange darf ein Schritt den Arbeiter höchstens belegen, dann kommt ein neuer Clip dran
VIELE = 20  # ab so vielen Clips dauert der Papierkorb spürbar, dann gibt es vorher eine Meldung
# Nachrichten der Seite, für die der Hauptthread selbst im Clip-Ordner nachsieht
AM_CLIPORDNER = {"kopieren", "kopieren_mehrere", "ordner_oeffnen", "zum_umwandeln", "umwandeln_mehrere", "umbenennen", "loeschen",
                 "loeschen_mehrere", "ziehen", "schneiden", "zusammenfuegen", "standbild", "klein_kopieren"}
GEDULD = 2.0  # Sekunden; so lange darf das Laufwerk der Clips das Fenster höchstens aufhalten
UMWANDLER_ENDET = 10.0  # so lange darf er beim Beenden brauchen, um seine halben Dateien wegzuräumen
FRAGE_UNGESEHEN = 5.0  # Sekunden; so lange darf die Seite laden, bis ein zweites „Beenden“ auch ohne sie gilt
MENUE_ZU = 1.0  # Sekunden; so lange wartet ein Bild aus dem Menü am Symbol, sonst wäre das Menü selbst darauf
# Nachrichten der Seite, deren `pfad` es noch geben muss. „stern“ fehlt: Das prüft der Arbeiter, er kennt auch den neuen Namen
MIT_DATEI = {"schneiden", "standbild", "kopieren", "klein_kopieren", "umbenennen", "zum_umwandeln", "loeschen"}
NICHT_MEHR = Satz("Diesen Clip gibt es nicht mehr.")
NICHT_ERREICHBAR = Satz("Dein Clip-Ordner ist gerade nicht erreichbar.")
_log = logging.getLogger(__name__)


def einmalig(pfade: list[str]) -> list[Path]:
    return [Path(p) for p in dict.fromkeys(pfade)]


class Ablauf:
    AUTOSTART_FEHLT = Satz("„Mit Windows starten“ ließ sich nicht ändern.")
    # legt `baue_fenster` an, Methoden siehe docs/SCHNITTSTELLEN.md
    ablage: Any
    fenster: Any
    clipfenster: Any
    anzeige: Any
    tasten: Any
    _aufgeraeumt: Optional[Path] = None  # in diesem Clip-Ordner liegen keine Reste mehr
    _lauf = 0  # Nummer der letzten Bitte um die Clip-Liste; ältere hören auf
    _zustand: Optional[dict[str, Any]] = None  # zuletzt gemeldet; eine neu geladene Seite braucht beides noch einmal
    _platzstand: Optional[dict[str, Any]] = None
    _frage: Optional[list[str]] = None  # die Rückfrage vor dem Beenden, solange sie steht: was noch gespeichert wird
    _gefragt_um = 0.0
    _umbenannt: Optional[tuple[Path, Path]] = None  # der letzte (alte, neue) Pfad, nur im Arbeiter
    _angaben: Optional[dict[str, Any]] = None  # für „Info zu Clipsel“, erst gesammelt, wenn der Dialog aufgeht
    _update: Optional[dict[str, Any]] = None  # die letzte Suche nach Updates; bleibt über ein Neuladen der Seite
    _am_clipfenster = False  # wird gerade ein Klick im kleinen Fenster erledigt?
    konflikte: dict[str, Optional[str]] = {}  # je Taste None oder ein Satz; wird immer als Ganzes ersetzt
    tonwelle = Tonwelle()
    _bildwunsch: list[Path] = []  # sichtbare Clips ohne Vorschaubild; wird immer als Ganzes ersetzt

    def __init__(self) -> None:
        pfade.schuetze()
        pfade.uebernimm_fruehere()
        self.einstellungen = Einstellungen(pfade.einstellungsdatei())
        sprache.stelle(self.einstellungen["sprache"])  # vor den Fenstern, sie beschriften sich gleich
        self.schirm = Bildschirm()
        self.bibliothek = Bibliothek(pfade.vorschau(), pfade.sterne())
        self.arbeiter = ThreadPoolExecutor(1, "bibliothek")
        self.bildner = ThreadPoolExecutor(1, "vorschau")  # eigener Thread: Bilder dürfen weder Liste noch neue Clips aufhalten
        self.baue_fenster()
        self.motor = Motor(self.einstellungen, lambda e, d: self.im_hauptthread(self.ereignis, e, d), pfade.puffer())
        self.umwandler = Umwandler(lambda e, d: self.im_hauptthread(self.umgewandelt, e, d))
        self.werkbank = Werkbank(self.umwandler, self.einstellungen.ordner, self.fenster.sende, self.toast, self.schnitt_fertig,
                                 lambda: bool(self.einstellungen["wasserzeichen"]))
        self.klein = Kleinkopie(self.umwandler, pfade.klein(), self.einstellungen, self.ablage, self.zeige_klein, self.toast,
                                self.zeige_hinweis)
        self.signalton = Signalton()
        self.platz = Platzwache(self.einstellungen.ordner, pfade.puffer(), lambda s, t: self.im_hauptthread(self.zeige_platz, s, t),
                                self.einstellungen["platz_gewarnt"])
        self.endet = False
        self.einstellungen_offen = False  # sieht der Nutzer gerade die Seite „Einstellungen“?
        self.pegelmesser: Optional[Pegelmesser] = None
        self.pegel = 0
        self.messung = os.environ.get("CLIPSEL_MESSUNG")  # Datei für die Zeit vom Tastendruck bis zum Clip-Fenster

    # Was jedes Betriebssystem selbst mitbringt

    def im_hauptthread(self, f: Callable[..., None], *werte: Any) -> None:
        raise NotImplementedError

    def baue_fenster(self) -> None:
        raise NotImplementedError

    def zeige_ordner(self, ordner: Path) -> bool:
        """Im Dateimanager öffnen."""
        raise NotImplementedError

    def frage_ordner(self, fertig: Callable[[Optional[Path]], None]) -> None:
        raise NotImplementedError

    def frage_dateien(self, fertig: Callable[[list[str]], None]) -> None:
        """Video- und Tondateien auswählen lassen; leer bei Abbruch."""
        raise NotImplementedError

    def frage_bereich(self, fertig: Callable[[Optional[list[int]]], None]) -> None:
        raise NotImplementedError

    def wirf_weg(self, pfad: Path) -> bool:
        """In den Papierkorb, in einem eigenen Thread; False: nach Rückfrage endgültig gelöscht. Wirft verwalten.Hindernis."""
        raise NotImplementedError

    def verlasse(self) -> None:
        """Hauptschleife beenden; der Motor ist schon zu Ende."""
        raise NotImplementedError

    def autostart(self) -> Optional[bool]:
        """Startet das Programm mit dem System? None: lässt sich hier nicht einstellen."""
        return None

    def stelle_autostart(self, an: bool) -> bool:
        return False

    def menue(self) -> Optional[bool]:
        """Steht das Programm im Anwendungsmenü? None: lässt sich hier nicht einstellen."""
        return None

    def stelle_menue(self, an: bool) -> bool:
        return False

    def starte(self, leise: bool = False) -> None:
        """`leise`: ohne Hauptfenster, etwa beim Anmelden."""
        self.belege_tasten()
        self.anzeige.zeige(self.einstellungen["anzeige"])
        self.motor.starte()
        self.platz.starte()
        self.klein.raeume()
        if not leise:
            self.fenster.zeige()
        hinweise = [t(h) for h in (self.einstellungen.hinweis, self.bibliothek.sterne.hinweis) if h]
        belegt = self.konflikte.get("taste_clip")
        if leise and belegt:  # sonst merkt es erst, wer im Spiel vergeblich drückt; im offenen Fenster steht es schon
            hinweise.append(belegt)
        if hinweise:
            (self.melde if leise else self.toast)(" ".join(hinweise))

    # Stand für die Seite

    def sende_stand(self, *namen: str) -> None:
        werte: dict[str, Any] = {}
        if "einstellungen" in namen:
            werte["einstellungen"] = self.einstellungen.werte
        if "tasten" in namen:
            werte["tasten"] = self.konflikte
        if "monitore" in namen:
            werte["monitore"] = [{"name": m.name, "haupt": m.haupt, "breite": m.flaeche.breite, "hoehe": m.flaeche.hoehe}
                                 for m in self.schirm.monitore()]
        if "autostart" in namen:
            werte["autostart"] = self.autostart()
        if "menue" in namen:
            werte["menue"] = self.menue()
        self.fenster.sende({"typ": "stand", **werte})

    def lade_clips(self) -> None:
        """Schickt sofort alles Bekannte. Was noch ungelesen ist, folgt in kleinen Schritten, damit neue Clips nicht warten."""
        self._lauf += 1
        if not self.endet:
            self.arbeiter.submit(self._lade, self._lauf, self.einstellungen.ordner())

    def _lade(self, lauf: int, ordner: Path) -> None:
        if lauf != self._lauf or self.endet:
            return
        self.bibliothek.sterne.speichere()  # zuerst, vielleicht ließ sich die Datei bisher nicht lesen
        clips, offen = self.bibliothek.uebersicht(ordner)
        self.im_hauptthread(self.fenster.sende, {"typ": "stand", "clips": clips, "clips_offen": len(offen)})
        self.bibliothek.speichere_dauern()
        if offen:
            self.arbeiter.submit(self._lies_weiter, lauf, ordner, offen, time.monotonic() + TAKT)
        elif ordner != self._aufgeraeumt:
            self._aufgeraeumt = ordner
            self.arbeiter.submit(self.bibliothek.raeume, ordner)

    def _lies_weiter(self, lauf: int, ordner: Path, offen: list[Path], bis: float) -> None:
        if lauf != self._lauf or self.endet:
            return
        self.bibliothek.lies(offen.pop(0))
        if offen and time.monotonic() < bis:
            self.arbeiter.submit(self._lies_weiter, lauf, ordner, offen, bis)
        else:
            self.arbeiter.submit(self._lade, lauf, ordner)

    def lade_wenn_da(self) -> None:
        """Liest die Liste neu. Fehlt das Laufwerk, bleibt alles stehen: Die Seite vergäße sonst jeden Schnitt."""
        ordner = self.einstellungen.ordner()
        gesehen = self.einstellungen.laufwerk(ordner)

        def arbeit() -> None:
            if not speicherplatz.fehlt(ordner, gesehen):
                self.im_hauptthread(self.lade_clips)
        if not self.endet:
            self.arbeiter.submit(arbeit)

    # Von außen gelöschte Clips

    def warum_weg(self, pfad: Path) -> Optional[Satz]:
        """None, solange es die Datei gibt, sonst der Satz dazu. Aus jedem Thread."""
        try:
            os.stat(pfad)
            return None
        except (FileNotFoundError, NotADirectoryError):
            pass
        except (OSError, ValueError):
            return None  # da ist vielleicht etwas, das sagen die übrigen Meldungen
        ordner = self.einstellungen.ordner()
        if pfad.parent == ordner and speicherplatz.fehlt(ordner, self.einstellungen.laufwerk(ordner)):
            return NICHT_ERREICHBAR
        return NICHT_MEHR

    def ist_weg(self, pfad: Path) -> bool:
        """Fehlt die Datei, steht danach der Satz dazu da, und die Liste wird neu gelesen."""
        grund = self.warum_weg(pfad)
        if grund is None:
            return False
        self.toast(t(grund))
        if grund is NICHT_MEHR:
            self.lade_clips()
        return True

    def mache_bilder(self, pfade: list[Path]) -> None:
        """Die Seite nennt jedes Mal alle gerade sichtbaren Clips ohne Bild; was sie nicht mehr nennt, fällt weg."""
        def arbeit() -> None:
            while self._bildwunsch and not self.endet:
                pfad = self._bildwunsch.pop(0)
                if not self.werkbank.ist_clip(pfad):  # erst hier: Die Seite fragt beim Rollen von selbst, und das Laufwerk kann hängen
                    continue
                self.im_hauptthread(self.fenster.sende, {"typ": "vorschau", "pfad": str(pfad), "bild": self.bibliothek.bild(pfad)})
        self._bildwunsch = [p for p in pfade if zaehlt(p)]
        if self._bildwunsch and not self.endet:
            self.bildner.submit(arbeit)

    def mache_welle(self, pfad: Path) -> None:
        """Die Tonwelle für die Zeitleiste im Editor, in einem eigenen Thread. Nur der zuletzt geöffnete Clip zählt."""
        def arbeit() -> None:
            if not (zaehlt(pfad) and self.werkbank.ist_clip(pfad)):  # erst hier, das Laufwerk kann hängen
                return
            if self.bibliothek.lies(pfad, mit_rate=True):  # aus einer früheren Fassung fehlt die Bildrate
                self.im_hauptthread(self.lade_clips)
            angaben = self.bibliothek.angaben(pfad)
            werte = [] if angaben is None or not angaben[2] else self.tonwelle.rechne(nummer, pfad, angaben[0])
            if werte is not None and not self.endet:
                self.im_hauptthread(self.fenster.sende, {"typ": "welle", "pfad": str(pfad), "werte": werte})
        nummer = self.tonwelle.brich_ab(warte=False)
        if not self.endet:
            threading.Thread(target=arbeit, name="tonwelle", daemon=True).start()

    def belege_tasten(self) -> None:
        self.konflikte = self.tasten.belege({n: self.einstellungen[n] for n in TASTEN if self.einstellungen[n]})  # leer: nicht belegt
        self.sende_stand("tasten")

    def versuche_tasten(self) -> None:
        """Eine Taste, die ein anderes Programm belegt hatte, kann inzwischen frei sein. Nachgesehen wird, wenn der Nutzer nach Clipsel sieht."""
        if any(self.konflikte.values()) and not self.endet:
            self.belege_tasten()

    # Ereignisse aus Motor und Tasten

    def taste_gedrueckt(self, name: str, zeit: float) -> None:
        """Kommt aus dem Tastenthread: Bis der Hauptthread dran ist, kann schon ein anderes Programm vorn sein."""
        e = self.einstellungen
        programm = frage_nebenher(lambda: merke_vorn(e["quelle"], e["bereich"])) if e["name_programm"] else ohne_programm
        self.im_hauptthread(self.taste, name, zeit, programm)

    def taste(self, name: str, zeit: float, programm: Namensfrage = ohne_programm) -> None:
        if name == "taste_clip":
            self.motor.clip(zeit, programm)
        elif name == "taste_clip2":
            self.motor.clip(zeit, programm, self.einstellungen["laenge2"])
        elif name == "taste_aufnahme":
            self.motor.aufnahme_umschalten(programm)
        elif name == "taste_bild":
            self.motor.foto(programm)

    def ereignis(self, art: str, daten: dict[str, Any]) -> None:
        if art == "zustand":
            self._zustand = daten
            self.platz.setze_aufnahme(daten["aufnahme_seit"] is not None)
            self.anzeige.setze(daten)
            self.fenster.sende({"typ": "stand", "zustand": daten})
        elif art == "hinweis":
            self.melde(daten["text"])
        elif art == "gescheitert":
            self.toene("fehler")
            self.melde(daten["text"])
        elif art == "gespeichert" and not self.endet and daten.get("nachgeholt"):
            self.lade_clips()  # die Meldung kommt für alle zusammen, und in der Zwischenablage liegt inzwischen vielleicht etwas anderes
            self.platz.schau()
        elif art == "nachgeholt" and not self.endet:
            self.toene("gespeichert")
            n = daten["anzahl"]
            text = t("1 Clip nachträglich gespeichert") if n == 1 else t("{n} Clips nachträglich gespeichert", n=n)
            (self.melde if self.einstellungen["fenster_zeigen"] else self.toast)(text)
        elif art == "gespeichert" and not self.endet:
            self.toene("gespeichert")  # die Datei ist fertig, der Ton kann nicht mehr hinein
            self.arbeiter.submit(self.neues_bild if daten["art"] == "bild" else self.neuer_clip, daten)
            self.platz.schau()

    def toene(self, name: str) -> None:
        if self.einstellungen["signalton"] and not self.endet:
            self.signalton.spiele(name)

    def neuer_clip(self, daten: dict[str, Any]) -> None:
        clip = self.bibliothek.eintrag(Path(daten["pfad"]))
        self.im_hauptthread(self.zeige_clip, clip, daten)

    def zeige_clip(self, clip: Optional[dict[str, Any]], daten: dict[str, Any]) -> None:
        if clip is None:
            self.melde(t("Der Clip liegt in {pfad}, lässt sich aber nicht lesen.", pfad=daten["pfad"]))
            return
        kopiert = bool(self.einstellungen["kopieren"]) and self.ablage.lege([Path(clip["pfad"])])
        satz = daten.get("text", "")  # warum es mehrere Clips sind
        if self.einstellungen["fenster_zeigen"]:
            self.clipfenster.zeige({**clip, "text": satz, "klein": self._zu_gross(clip["bytes"])}, kopiert)
        self.toast(satz or (t("Clip gespeichert und kopiert") if kopiert else t("Clip gespeichert")))
        if self.messung and daten.get("gedrueckt") is not None:
            with open(self.messung, "a", encoding="utf-8") as f:
                f.write(f"{time.monotonic() - daten['gedrueckt']:.3f}\n")
        self.lade_clips()

    def _zu_gross(self, menge: int) -> bool:
        return menge > self.einstellungen["klein_groesse"] * 1_000_000

    def neues_bild(self, daten: dict[str, Any]) -> None:
        pfad = Path(daten["pfad"])
        self.im_hauptthread(self.zeige_bild, pfad, self.ablage.lies_bild(pfad) if self.einstellungen["kopieren"] else None)

    def zeige_bild(self, pfad: Path, bild: Optional[bytes]) -> None:
        kopiert = bool(self.einstellungen["kopieren"]) and self.ablage.lege([pfad], bild)
        text = t("Bild gespeichert und kopiert") if kopiert else t("Bild gespeichert")
        (self.melde if self.einstellungen["fenster_zeigen"] else self.toast)(text)

    def melde(self, text: str) -> None:
        self.clipfenster.hinweis(text)
        self.fenster.sende({"typ": "toast", "text": text})

    def zeige_hinweis(self, text: str, pfad: Path) -> None:
        """Nur im kleinen Fenster, denn auf der Seite steht es schon. Ein Clip, der dort gerade zu sehen ist, bleibt mit seinen Knöpfen stehen."""
        gezeigt = self.clipfenster.gezeigt()
        if not self.einstellungen["fenster_zeigen"]:
            return
        if gezeigt is None:
            self.clipfenster.hinweis(text)
        else:
            self.clipfenster.notiz(text if gezeigt == str(pfad) else t("{text} („{name}“)", text=text, name=pfad.stem))

    def zeige_klein(self, nachricht: dict[str, Any]) -> None:
        self.fenster.sende(nachricht)
        self.clipfenster.klein(nachricht["klein"])

    def zeige_platz(self, stand: dict[str, Any], warnung: str) -> None:
        gewarnt, gesehen = stand.pop("gewarnt"), stand.pop("gesehen", None)
        if gesehen and gesehen[0] == str(self.einstellungen.ordner()) and gesehen != self.einstellungen["ordner_gesehen"]:
            self.einstellungen.setze("ordner_gesehen", gesehen)
        if gewarnt != self.einstellungen["platz_gewarnt"]:
            self.einstellungen.setze("platz_gewarnt", gewarnt)  # auch der nächste Start soll nicht noch einmal warnen
        self._platzstand = stand
        self.fenster.sende({"typ": "stand", "platz": stand})
        if warnung:
            self.melde(warnung)

    def clip_aktion(self, aktion: str, clip: dict[str, Any]) -> None:
        if aktion in ("ansehen", "bearbeiten"):
            self.fenster.zeige()  # zuerst zeigen, sonst spielt der Ton in einem versteckten Fenster
            if speicherplatz.antwortet(self.einstellungen.ordner(), GEDULD) and self.ist_weg(Path(clip["pfad"])):
                return  # die Seite wartete sonst für immer auf ihn
            self.fenster.sende({"typ": "oeffne" if aktion == "ansehen" else "bearbeite", "pfad": clip["pfad"]})
        elif aktion == "umwandeln":
            self.fenster.zeige()
            self.fenster.sende({"typ": "gehe", "seite": "umwandeln"})
            self.nimm_dateien([clip["pfad"]])
        elif aktion == "kopieren":
            self.ablage.lege([Path(clip["pfad"])])
        elif aktion == "klein_kopieren":
            self._am_clipfenster = True
            try:
                self.nachricht("klein_kopieren", {"pfad": clip["pfad"]})
            finally:
                self._am_clipfenster = False

    # Bearbeiten und Umwandeln

    def toast(self, text: str) -> None:
        self.fenster.sende({"typ": "toast", "text": text})
        if self._am_clipfenster:
            self.clipfenster.notiz(text)  # wer dort klickt, sieht die Seite meist nicht

    def nimm_dateien(self, pfade: list[str]) -> None:
        unlesbar: list[Gelesen] = []

        def arbeit(rest: list[str]) -> None:
            gelesen, bis = [], time.monotonic() + HAEPPCHEN
            while rest and time.monotonic() < bis:
                gelesen += lies_alle(rest[:1])
                rest = rest[1:]
            weg = [p for p, info in gelesen if info is None and self.warum_weg(p)]
            if weg:
                self.im_hauptthread(self.ist_weg, weg[0])
            unlesbar.extend(g for g in gelesen if g[1] is None and g[0] not in weg)
            # die unlesbaren zuletzt zusammen, das gibt nur eine Meldung
            self.im_hauptthread(self.werkbank.hinzu, [g for g in gelesen if g[1] is not None] + ([] if rest else unlesbar))
            if rest and not self.endet:
                self.arbeiter.submit(arbeit, rest)
        if not self.endet and pfade:
            self.arbeiter.submit(arbeit, pfade)

    def umgewandelt(self, art: str, daten: dict[str, Any]) -> None:
        if art == "gescheitert":
            daten = self._mit_grund(daten)
        self.werkbank.ereignis(art, daten)
        self.klein.ereignis(art, daten)
        if self._frage:
            self._zeige_frage(self._noch_offen() or None)  # ist alles fertig, schließt sie sich, und Clipsel läuft weiter
        if art == "fertig" and zaehlt(Path(daten["pfad"])) and self.werkbank.ist_clip(Path(daten["pfad"])):
            self.lade_clips()  # das Ergebnis liegt im Clip-Ordner und gehört in die Übersicht

    def _mit_grund(self, daten: dict[str, Any]) -> dict[str, Any]:
        """Ist ein Clip während der Arbeit verschwunden, erklärt das mehr als die Meldung von FFmpeg."""
        ordner = self.einstellungen.ordner()
        clips = [q for q in daten.get("quellen", ()) if q.parent == ordner]
        if not (clips and speicherplatz.antwortet(ordner, GEDULD)):
            return daten
        grund = next(filter(None, map(self.warum_weg, clips)), None)
        if grund is None:
            return daten
        if grund is NICHT_MEHR:
            self.lade_clips()
        return {**daten, "text": grund}

    def schnitt_fertig(self, pfad: Path, kopieren: bool) -> None:
        kopiert = kopieren and self.ablage.lege([pfad])
        self.toast((self._warnung_zu_gross(pfad) or t("„{name}“ gespeichert und kopiert", name=pfad.name)) if kopiert
                   else t("„{name}“ gespeichert", name=pfad.name))

    # Mikrofon auf der Seite „Einstellungen“

    def zeige_einstellungen(self, offen: bool) -> None:
        def arbeit() -> None:
            self.im_hauptthread(self.fenster.sende, {"typ": "stand", "mikrofone": mikrofone()})
            self.im_hauptthread(self.fenster.sende, {"typ": "stand", "rauschfilter": rauschfilter_da()})  # erst danach zeigt die Seite den Schalter
        self.einstellungen_offen = offen
        if offen:
            self.versuche_tasten()
        if offen and not self.endet:  # eigener Thread: Die Frage nach den Geräten kann dauern
            threading.Thread(target=arbeit, name="mikrofone", daemon=True).start()
            self.platz.schau()
        self.stelle_pegelmesser()

    def stelle_pegelmesser(self) -> None:
        """Hört nur mit, solange der Balken zu sehen ist; gespeichert wird davon nichts."""
        if self.pegelmesser is not None:
            self.pegelmesser.beende()
            self.pegelmesser = None
            self.zeige_pegel(0.0)
        if self.einstellungen_offen and self.einstellungen["mikrofon"] and not self.endet:
            def melde(laut: float) -> None:
                if self.pegelmesser is neu:  # eine verspätete Meldung des vorigen zählt nicht mehr
                    self.zeige_pegel(laut)
            neu = Pegelmesser(self.einstellungen["mikrofon_geraet"], lambda laut: self.im_hauptthread(melde, laut))
            self.pegelmesser = neu

    def zeige_pegel(self, laut: float) -> None:
        pegel = balken(laut, self.einstellungen["mikrofon_laut"])
        if pegel != self.pegel:
            self.pegel = pegel
            self.fenster.sende({"typ": "pegel", "wert": pegel})

    # Clips verwalten

    def hindernis(self, pfad: Path) -> Optional[str]:
        """Satz, warum dieser Clip gerade nicht umbenannt oder gelöscht werden darf."""
        if not (zaehlt(pfad) and self.werkbank.ist_clip(pfad)):
            weg = self.warum_weg(pfad)
            return t(weg) if weg else t("Dieser Clip ist nicht mehr im Clip-Ordner.")
        if self.werkbank.in_arbeit(pfad) or self.klein.in_arbeit(pfad):
            return t("Dieser Clip wird gerade umgewandelt, geschnitten oder zusammengefügt. Warte, bis das fertig ist.")
        return None

    def benenne_um(self, pfad: Path, name: str) -> None:
        def antwort(neu: Optional[Path], clip: Optional[dict[str, Any]], text: str) -> None:
            if neu:
                self.werkbank.umbenannt(pfad, neu)
                self.klein.umbenannt(pfad, neu)
            self.fenster.sende({"typ": "umbenannt", "pfad": str(pfad), "clip": clip})
            self.toast(text)
            self.lade_wenn_da()

        def arbeit() -> None:
            try:
                neu = verwalten.benenne_um(pfad, name)
            except verwalten.Hindernis as grund:
                weg = self.warum_weg(pfad)
                self.im_hauptthread(antwort, None, None, t(weg) if weg else str(grund))
                return
            self._umbenannt = pfad, neu
            self.bibliothek.umbenannt(pfad, neu)
            self.im_hauptthread(antwort, neu, self.bibliothek.eintrag(neu), t("Der Clip heißt jetzt „{name}“", name=neu.stem))
        grund = self.hindernis(pfad)
        if grund:
            antwort(None, None, grund)
        elif not self.endet:
            self.arbeiter.submit(arbeit)  # derselbe Thread wie die Liste: sonst käme eine Liste mit dem alten Namen hinterher

    def setze_stern(self, gemeint: Path, an: bool) -> None:
        def arbeit() -> None:
            pfad = gemeint
            if self._umbenannt and pfad == self._umbenannt[0] and not pfad.exists():
                pfad = self._umbenannt[1]  # geklickt, während der Clip noch umbenannt wurde
            if not (zaehlt(pfad) and self.werkbank.ist_clip(pfad)):
                satz = Satz("Dieser Clip ist nicht mehr im Clip-Ordner.")
            elif not self.bibliothek.setze_stern(pfad, an):
                satz = Satz("Der Stern ließ sich nicht speichern.")
            else:
                self.im_hauptthread(self.fenster.sende, {"typ": "stern", "pfad": str(pfad), "an": an})
                return
            grund = self.warum_weg(pfad)
            self.im_hauptthread(self.toast, t(grund or satz))
            # die Seite zeigt den Stern schon, hier kommt der wahre Stand
            if grund is NICHT_ERREICHBAR:
                self.im_hauptthread(self.fenster.sende, {"typ": "stern", "pfad": str(gemeint), "an": not an})
            else:
                self.im_hauptthread(self.lade_clips)
        if not self.endet:
            self.arbeiter.submit(arbeit)  # derselbe Thread wie die Liste: sonst käme eine mit dem alten Stern hinterher

    def loesche(self, pfade: list[Path]) -> None:
        gruende = {p: self.hindernis(p) for p in pfade}
        geblieben = [(p.stem, grund) for p, grund in gruende.items() if grund]
        dran = [p for p, grund in gruende.items() if not grund]

        def antwort(weg: list[Path], endgueltig: int) -> None:
            for pfad in weg:
                self.werkbank.geloescht(pfad)
                self.klein.geloescht(pfad)
            self.toast(verwalten.bilanz([p.stem for p in weg], endgueltig, geblieben))
            self.lade_wenn_da()

        def arbeit() -> None:
            weg, endgueltig = [], 0
            for i, pfad in enumerate(dran):
                if self.endet:
                    break
                try:
                    stand = pfad.stat()
                    endgueltig += not self.wirf_weg(pfad)
                except verwalten.Abgelehnt as grund:  # wer einmal Nein sagt, will nicht für jeden weiteren Clip gefragt werden
                    geblieben.extend((p.stem, str(grund)) for p in dran[i:])
                    break
                except (verwalten.Hindernis, OSError) as grund:
                    verschwunden = self.warum_weg(pfad)
                    satz = str(grund) if isinstance(grund, verwalten.Hindernis) else t(verwalten.WEG)
                    geblieben.append((pfad.stem, t(verschwunden) if verschwunden else satz))
                    continue
                self.bibliothek.vergiss(pfad, stand)
                self.klein.vergiss(pfad, stand)
                weg.append(pfad)
            self.im_hauptthread(antwort, weg, endgueltig)
        if not dran:
            antwort([], 0)
        elif not self.endet:  # eigener Thread: Windows kann etwas fragen, und das darf weder Fenster noch Liste anhalten
            if len(dran) >= VIELE:
                self.toast(t("{n} Clips kommen in den Papierkorb …", n=len(dran)))
            threading.Thread(target=arbeit, name="papierkorb", daemon=True).start()

    # Nachrichten der Seite

    def nachricht(self, typ: str, daten: dict[str, Any]) -> None:
        if typ in AM_CLIPORDNER and not speicherplatz.antwortet(self.einstellungen.ordner(), GEDULD):
            self.toast(t("Dein Clip-Ordner antwortet gerade nicht. Versuche es gleich noch einmal."))
            if typ == "umbenennen":  # darauf wartet die Seite
                self.fenster.sende({"typ": "umbenannt", "pfad": daten["pfad"], "clip": None})
            elif typ == "ziehen":
                self.fenster.sende({"typ": "gezogen"})
            return
        if typ in MIT_DATEI and self.ist_weg(Path(daten["pfad"])):
            if typ == "umbenennen":  # darauf wartet die Seite
                self.fenster.sende({"typ": "umbenannt", "pfad": daten["pfad"], "clip": None})
            return
        if typ in ("umbenennen", "loeschen", "loeschen_mehrere"):
            self.tonwelle.brich_ab()  # Windows sperrt die Datei, solange FFmpeg sie liest
        if typ == "bereit":
            self.tasten.pausiere(False)  # die vorige Seite kann mitten in der Eingabe einer Taste abgestürzt sein
            self.sende_stand("einstellungen", "tasten", "monitore", "autostart", "menue")
            for name, stand in (("zustand", self._zustand), ("platz", self._platzstand)):
                if stand:
                    self.fenster.sende({"typ": "stand", name: stand})
            self.werkbank.sende_dateien()
            self.werkbank.sende_schnitt()
            self.werkbank.sende_verbund()
            self.klein.sende()
            self.zeige_einstellungen(False)
            self.fenster.sende({"typ": "stand", "update": self._update or {"zustand": "bereit", "version": None}})
            if self._frage:
                self._sende_frage()
            self.lade_clips()
        elif typ == "gezeigt":  # das sagt das Fenster selbst, nie die Seite
            self.lade_wenn_da()  # wer das Fenster wieder öffnet, kann inzwischen im Dateimanager aufgeräumt haben
        elif typ == "clip":
            self.motor.clip(time.monotonic())
        elif typ == "bild":
            self.motor.foto(warten=MENUE_ZU)
        elif typ == "aufnahme":
            self.motor.aufnahme_umschalten()
        elif typ == "pause":
            self.motor.pause(bool(daten.get("an")))
        elif typ == "kopieren":
            self.kopiere(str(daten.get("pfad", "")))
        elif typ == "klein_kopieren":
            self.kopiere_klein(Path(daten["pfad"]))
        elif typ == "klein_abbrechen":
            self.klein.brich_ab()
        elif typ == "setze":
            self.setze(str(daten.get("name")), daten.get("wert"))
        elif typ == "tasten_pause":
            self.tasten.pausiere(bool(daten.get("an")))
            if not daten.get("an"):
                self.belege_tasten()  # während der Eingabe ließ sich nicht prüfen, ob die neue Taste frei ist
        elif typ == "autostart":
            if not self.stelle_autostart(daten["an"]):
                self.toast(t(self.AUTOSTART_FEHLT))
            self.sende_stand("autostart")
        elif typ == "menue":
            if not self.stelle_menue(daten["an"]):
                self.toast(t("„Im Anwendungsmenü anzeigen“ ließ sich nicht ändern."))
            self.sende_stand("menue")
        elif typ == "einstellungen_offen":
            self.zeige_einstellungen(daten["an"])
        elif typ == "info":
            self.sammle_angaben()
        elif typ == "info_kopieren":
            if self._angaben:
                self.toast(t("In die Zwischenablage kopiert") if self.ablage.lege_text(info.text(self._angaben)) else t("Kopieren ging nicht"))
        elif typ == "update_suchen":
            self.suche_update()
        elif typ == "update_seite":
            if not update.oeffne_seite():
                self.toast(t("Die Download-Seite ließ sich nicht öffnen."))
        elif typ == "ordner_oeffnen":
            self.oeffne_ordner()
        elif typ == "ordner_waehlen":
            self.waehle_ordner()
        elif typ == "bereich_waehlen":
            self.frage_bereich(self.bereich_gewaehlt)
        elif typ == "dateien_waehlen":
            self.frage_dateien(self.nimm_dateien)
        elif typ == "dateien":
            self.nimm_dateien(daten["pfade"])
        elif typ == "zum_umwandeln":
            if self.werkbank.ist_clip(Path(daten["pfad"])):
                self.nimm_dateien([daten["pfad"]])
        elif typ == "umwandeln":
            self.werkbank.umwandeln(daten["format"], daten["qualitaet"], daten["groesse"], daten["ids"])
        elif typ == "datei_abbrechen":
            self.werkbank.brich_ab(daten["id"])
        elif typ == "datei_weg":
            self.werkbank.entferne(daten["id"])
        elif typ == "umbenennen":
            self.benenne_um(Path(daten["pfad"]), daten["name"])
        elif typ == "stern":
            self.setze_stern(Path(daten["pfad"]), daten["an"])
        elif typ == "loeschen":
            self.loesche([Path(daten["pfad"])])
        elif typ == "loeschen_mehrere":
            self.loesche(einmalig(daten["pfade"]))
        elif typ == "kopieren_mehrere":
            self.kopiere_mehrere(einmalig(daten["pfade"]))
        elif typ == "ziehen":
            self.ziehe(einmalig(daten["pfade"]))
        elif typ == "umwandeln_mehrere":
            self.nimm_dateien([str(p) for p in einmalig(daten["pfade"]) if self.werkbank.ist_clip(p)])
        elif typ == "vorschau":
            self.mache_bilder(einmalig(daten["pfade"]))
        elif typ == "welle":
            self.mache_welle(Path(daten["pfad"]))
        elif typ == "schneiden":
            self.werkbank.schneide(daten)
        elif typ == "zusammenfuegen":
            self.werkbank.fuege_zusammen(einmalig(daten["pfade"]), daten["groesse"])
        elif typ == "zusammenfuegen_abbrechen":
            self.werkbank.brich_verbund_ab()
        elif typ == "standbild":
            self.werkbank.halte_fest(daten)
        elif typ == "schnitt_abbrechen":
            self.werkbank.brich_schnitt_ab()
        elif typ == "beenden":
            self.bitte_beenden()
        elif typ == "beenden_doch" and self._frage:  # ohne Frage gilt sie nicht mehr: Der Auftrag ist fertig, Clipsel läuft weiter
            self.beende()
        elif typ == "beenden_nicht":
            self._zeige_frage(None)

    def sammle_angaben(self) -> None:
        """Die Version sofort, der Rest nebenher: Die Probe der Grafikkarte dauert."""
        def sende(bereit: bool) -> None:
            self.fenster.sende({"typ": "stand", "info": {"version": VERSION, "bereit": bereit}})

        def fertig(angaben: dict[str, Any]) -> None:
            if not self.endet:
                self._angaben = angaben
                sende(True)
        sende(False)
        threading.Thread(target=lambda: self.im_hauptthread(fertig, info.angaben()), name="info", daemon=True).start()

    def suche_update(self) -> None:
        """Nur auf den Klick in den Einstellungen: Anders geht Clipsel nie ins Netz."""
        if self._update and self._update["zustand"] == "sucht":
            return

        def melde(zustand: str, version: Optional[str] = None) -> None:
            if not self.endet:
                self._update = {"zustand": zustand, "version": version}
                self.fenster.sende({"typ": "stand", "update": self._update})
        melde("sucht")
        threading.Thread(target=lambda: self.im_hauptthread(melde, *update.suche()), name="update", daemon=True).start()

    def kopiere(self, pfad: str) -> None:
        datei = Path(pfad)
        if not (self.werkbank.darf_kopieren(datei) and self.ablage.lege([datei])):
            if not self.ist_weg(datei):
                self.toast(t("Kopieren ging nicht"))
            return
        self.toast(self._warnung_zu_gross(datei) or t("In die Zwischenablage kopiert"))

    def _warnung_zu_gross(self, datei: Path) -> str:
        """Nach dem Kopieren; leer, wenn die Datei klein genug ist."""
        try:
            menge = datei.stat().st_size if zaehlt(datei) and self.werkbank.ist_clip(datei) else 0  # nur für Clips gibt es „Klein kopieren“
        except OSError:
            menge = 0
        return kopiert_zu_gross(menge) if self._zu_gross(menge) else ""

    def kopiere_klein(self, pfad: Path) -> None:
        if zaehlt(pfad) and self.werkbank.ist_clip(pfad):
            if not self.klein.kopiere(pfad) and not self.ist_weg(pfad):
                self.toast(t("Kopieren ging nicht"))
        elif not self.ist_weg(pfad):
            self.toast(t("Dieser Clip ist nicht mehr im Clip-Ordner."))

    def kopiere_mehrere(self, pfade: list[Path]) -> None:
        da = [p for p in pfade if self.werkbank.ist_clip(p)]
        if not (da and self.ablage.lege(da)):
            self.toast(t("Kopieren ging nicht"))
        elif len(da) == len(pfade):
            self.toast(t("In die Zwischenablage kopiert") if len(da) == 1 else t("{n} Clips in die Zwischenablage kopiert", n=len(da)))
        else:
            self.toast(t("{n} von {alle} Clips kopiert. Die anderen sind nicht mehr im Clip-Ordner.", n=len(da), alle=len(pfade)))

    def ziehe(self, pfade: list[Path]) -> None:
        """In ein anderes Programm: Es bekommt nur die Pfade und darf nur kopieren."""
        da = [p for p in pfade if zaehlt(p) and self.werkbank.ist_clip(p)]
        if not da:
            self.toast(t("Dieser Clip ist nicht mehr im Clip-Ordner.") if len(pfade) == 1 else t("Diese Clips sind nicht mehr im Clip-Ordner."))
            self.fenster.sende({"typ": "gezogen"})
            return
        if len(da) < len(pfade):
            self.toast(t("Du ziehst {n} von {alle} Clips. Die anderen sind nicht mehr im Clip-Ordner.", n=len(da), alle=len(pfade)))
        self.fenster.ziehe(da)

    def setze(self, name: str, wert: Any) -> None:
        if name in TASTEN and isinstance(wert, str) and wert != self.einstellungen[name] and tastennamen.gebraucht(wert):
            self.toast(t("{taste} brauchen andere Programme selbst, etwa zum Kopieren, Speichern oder Schließen. Nimm eine andere Taste.",
                         taste=tastennamen.anzeige(wert, " + ")))
        elif self.einstellungen.setze(name, wert):
            if self.einstellungen.hinweis:
                self.toast(t(self.einstellungen.hinweis))
            if name in TASTEN:
                self.belege_tasten()
            if name in AUFNAHMEFELDER:
                self.motor.neu_einstellen()
            if name in ("mikrofon", "mikrofon_geraet"):
                self.stelle_pegelmesser()
            if name == "ordner":
                self.lade_clips()
                self.platz.schau()
            if name == "anzeige":
                self.anzeige.zeige(bool(wert))
            if name == "signalton":
                self.toene("gespeichert")  # so weiß man gleich, worauf man hören muss
            if name == "sprache" and sprache.stelle(wert):
                self.neue_sprache()
        self.sende_stand("einstellungen")

    def neue_sprache(self) -> None:
        """Alles, was gerade zu sehen ist, neu beschriften. Was der Motor zu sagen hat, meldet er von selbst noch einmal."""
        self.belege_tasten()  # die Sätze zu Konflikten
        self.clipfenster.neue_sprache()
        self.anzeige.neue_sprache()
        self.fenster.neue_sprache()  # lädt die Seite neu; sie fragt danach mit „bereit“ nach allem und öffnet wieder die Einstellungen

    def bereich_gewaehlt(self, bereich: Optional[list[int]]) -> None:
        if bereich:
            self.setze("bereich", bereich)
            self.setze("quelle", "bereich")
        else:
            self.sende_stand("einstellungen")

    def oeffne_ordner(self) -> None:
        ordner = self.einstellungen.ordner()
        if speicherplatz.fehlt(ordner, self.einstellungen.laufwerk(ordner)):
            self.melde(t(NICHT_ERREICHBAR))
            return
        try:
            pfade.lege_clipordner(ordner)
            offen = self.zeige_ordner(ordner)
        except OSError:
            offen = False
        if not offen:
            self.melde(t("Der Ordner ließ sich nicht öffnen."))

    def waehle_ordner(self) -> None:
        def antwort(ordner: Optional[Path]) -> None:
            if ordner is None:
                return
            try:
                geht = speicherplatz.beschreibbar(ordner) and shutil.disk_usage(ordner).free > 0  # `os.access` sagt unter Windows immer ja
            except OSError:
                geht = False
            if geht:
                alt = self.einstellungen.ordner()
                self.setze("ordner", str(ordner))
                gewaehlt = self.einstellungen.ordner()  # gleich merken: Der Stick kann vor dem ersten Clip schon wieder weg sein
                self.einstellungen.setze("ordner_gesehen", [str(gewaehlt), speicherplatz.kennung(gewaehlt)])
                self._sage_wo_die_clips_bleiben(alt, gewaehlt)
            else:
                self.melde(t("In diesen Ordner lässt sich nicht schreiben."))
        self.frage_ordner(antwort)

    def _sage_wo_die_clips_bleiben(self, alt: Path, neu: Path) -> None:
        """Nach dem Wechsel wirkt die Übersicht leer. Verschoben wird nichts."""
        if not speicherplatz.antwortet(alt, GEDULD):
            return
        try:
            clips = not alt.samefile(neu) and any(zaehlt(p) for p in alt.iterdir())
        except OSError:
            return
        if clips:
            self.toast(t("Deine bisherigen Clips bleiben im Ordner „{name}“.", name=alt.name or str(alt)))

    def beende_umwandler(self) -> None:
        """Seine Ergebnisse liegen oft neben dem Original. Schweigt dieses Laufwerk, endet das Programm trotzdem."""
        thread = threading.Thread(target=self.umwandler.beende, name="umwandler-ende", daemon=True)
        thread.start()
        thread.join(UMWANDLER_ENDET)
        if thread.is_alive():
            _log.warning("Der Umwandler ließ sich nicht beenden")

    def bitte_beenden(self) -> None:
        """Der Nutzer will Clipsel beenden. Was dabei verloren ginge, erfährt er vorher. Signale und das Abmelden rufen `beende`."""
        if self.endet:
            return
        offen = self._noch_offen()
        # Kommt die Seite nicht mehr (WebView2 stürzt immer wieder ab), sähe die Frage niemand, und Clipsel ließe sich nicht beenden
        ungesehen = self._frage is not None and not self.fenster.seite_da() and time.monotonic() - self._gefragt_um > FRAGE_UNGESEHEN
        if not offen or ungesehen:
            self.beende()
            return
        self.fenster.zeige()
        if self._frage is None:
            self._gefragt_um = time.monotonic()
        self._frage = None  # auch eine schon gestellte Frage noch einmal schicken
        self._zeige_frage(offen)

    def _noch_offen(self) -> list[str]:
        return self.werkbank.laufende() + self.klein.laufende()

    def _zeige_frage(self, offen: Optional[list[str]]) -> None:
        if offen != self._frage:
            self._frage = offen
            self._sende_frage()

    def _sende_frage(self) -> None:
        self.fenster.sende({"typ": "stand", "beenden": self._frage})

    def beende(self, zuletzt: Optional[Callable[[], None]] = None) -> None:
        """`zuletzt` läuft, wenn nichts mehr schreibt, in einem eigenen Thread und ruft am Ende selbst `verlasse` im Hauptthread."""
        if self.endet:
            return
        self._zeige_frage(None)
        self.endet = True
        self.platz.beende()
        self.stelle_pegelmesser()
        self.tasten.beende()
        self.toast(t("Clipsel wird beendet …"))

        def schluss() -> None:
            self.motor.beende()  # zuerst, kann dauern: eine laufende Aufnahme wird noch gespeichert
            self.beende_umwandler()
            self.tonwelle.brich_ab()
            if zuletzt:  # sonst legte die Bibliothek noch an, was gleich gelöscht wird
                wait([a.submit(int) for a in (self.arbeiter, self.bildner)], UMWANDLER_ENDET)
            self.arbeiter.shutdown(wait=False, cancel_futures=True)
            self.bildner.shutdown(wait=False, cancel_futures=True)
            if zuletzt:
                zuletzt()
            else:
                self.im_hauptthread(self.verlasse)
        threading.Thread(target=schluss, name="schluss").start()
