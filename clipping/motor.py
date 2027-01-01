"""Der Aufnahme-Motor: ein Arbeits-Thread, dem der FFmpeg-Prozess und der Puffer gehören."""
from __future__ import annotations

import errno
import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from . import aufnahme, speicherplatz
from .abschnitte import (TONTEIL, Abschnitt, aufnahmename, clipname, gruppiere, nummeriere, ohne_doppel, vollstaendig, warum_geteilt,
                         zeitstempel)
from .flaeche import Flaeche
from .system import Bildschirm, Strom, vollbild_vorn
from .einstellungen import Einstellungen, pufferlaenge
from .pfade import lege_clipordner
from .programmname import Namensfrage, mit_programm, ohne_programm, saeubere
from .sprache import Satz, t

MARKE = "aufnahme.json"  # kennzeichnet einen Ordner, dessen Stücke noch gespeichert werden müssen
VORMERK = "clip-"  # so beginnt die Marke eines eben gedrückten Clips; sie liegt neben den Stücken, die noch allen gehören
ZETTEL = "gespeichert-"  # so beginnt eine Liste von Ordnern, die zusammen schon gespeichert sind
VORSAETZE = ("lauf-", "sichern-", "aufnahme-")  # nur solche Unterordner räumt der Motor weg
CLIP_WARTEN = 0.15
STABIL = 2.0
MINDEST_FREI = 2 * 1024 ** 3
NACHHOLEN = 10.0  # so oft wird nachgesehen, ob sich etwas Ungespeichertes jetzt speichern lässt
LUFT = 100 * 1024 ** 2  # so viel muss dann daneben frei bleiben
SCHWEIGT = 5.0  # antwortet das Laufwerk der Clips so lange nicht, wartet niemand mehr darauf, auch nicht das Beenden
SCHREIBT_NICHT = 20.0  # dasselbe für eine Datei, die dort beim Beenden entstehen soll; neben einem großen Clip dauert das länger
WARTEN_HOECHSTENS = 10 * 1024 ** 3  # so viel darf an Clips auf den Clip-Ordner warten, das sind bei 30 Sekunden mindestens 50
NEUSTARTS = 3
NEUSTART_PAUSE = 0.5  # nach dem ersten Fehlschlag, danach je viermal so lang
SPAETER = 30.0
GESUND_NACH = 10.0  # so lange muss FFmpeg laufen, bis die Neustarts wieder von vorn zählen
# Der Wächter zählt Stücke, nicht Bytes: Ohne Bild wächst das letzte Stück durch den Ton trotzdem weiter.
HAENGT_NACH = 15.0  # über den 11 s, die FFmpeg nach dem Ende einer Tonquelle von selbst stockt
ANLAUF = 25.0  # bis zum ersten fertigen Stück; nach dem Anmelden ist der Rechner oft noch beschäftigt
STOCKT_NACH = 4.0  # ab dann sagt es die Oberfläche
HOECHSTENS_JE_RUNDE = 2.0  # hält etwas den Motor selbst auf, zählt diese Zeit nicht gegen FFmpeg
PLATTE_LANGSAM = 1.0
AUFSCHUB = 3  # so oft darf eine langsame Platte den Neustart verschieben
GESCHLAFEN = 10.0
UHRSPRUNG = 0.2  # Sekunden; das Nachstellen in kleinen Schritten macht FFmpeg mit, eine umgestellte Uhr nicht
AUFHOLBAR = 100_000  # Bilder; eine längere Lücke füllt FFmpeg nicht mehr und verwirft dann jedes weitere Bild (108 000)
TON_PAUSE = 1.0  # Sekunden bis zum neuen Anlauf nach einem Abbruch des Tons; meist startet der Tonserver nur neu
EINGEBLENDET = 0.3  # so lange muss das Vollbild stehen, bis der Puffer wieder läuft: Vorher ist hinter der Einblendung noch der Desktop zu sehen
BLICK_HOECHSTENS = 1.0  # liegt der letzte Blick länger zurück, war dazwischen vielleicht der Desktop vorn, ohne dass es jemand sah
KURZ_WEG = 30.0  # nach einem kürzeren Wechsel zum Desktop geht der Puffer weiter, nach einem längeren beginnt er leer
MERKT_STUECKE = 400  # so viele der neuesten kennt der Motor, ohne nachzusehen; mehr als der längste Puffer (300 s)
FORTSCHRITT_AB = 1.0  # erst wenn das Speichern einer Aufnahme so lange dauert, ist der Fortschritt zu sehen
OHNE_FFMPEG = Satz("FFmpeg fehlt, deshalb nimmt Clipsel nichts auf. Installiere das Paket „ffmpeg“ über die Paketverwaltung "
                   "deines Systems, dann beginnt die Aufnahme von selbst.")
KEIN_VOLLBILD = Satz("Clipsel wartet auf ein Programm im Vollbild. Es gibt gerade keinen Clip zum Speichern.")
# Damit sagt FFmpeg nur, dass etwas scheiterte. Was es war, steht in den Zeilen davor
FOLGEN = ("Failed to configure output pad", "Error configuring filter graph", "Error requesting a frame from the filtergraph", "Error while filtering",
          "Task finished with error", "Terminating thread with")  # dahinter kürzte FFmpeg 9.1 den Wortlaut
_ZU = 10 ** 12  # als `_puffer_ab`: Kein Stück dieses Ordners kommt noch in einen Clip
_ARTFELDER = ("fps", "aufloesung", "qualitaet", "quelle", "bereich", "rauschfilter")
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Vorlauf:
    """Was im Puffer war, als FFmpeg endete. Es zählt noch, solange es zu den letzten Sekunden gehört."""
    ordner: Path
    ab: int  # Stücke davor gehören nicht zum Puffer
    sorte: str
    art: tuple[Any, ...]  # die Aufnahme-Einstellungen dazu
    flaeche: Optional[Flaeche]
    ende: float  # auf `Motor._spielzeit`


@dataclass(frozen=True)
class Wartend:
    """Etwas Ungespeichertes, dessen Stücke mit einer Marke im Pufferordner liegen."""
    art: str
    ordner: list[Path]
    versuche: Callable[[], None]
    voll: bool = False  # es fehlte der Platz, den vielleicht auch eine laufende Aufnahme braucht


def _uhr() -> float:
    """Zählt gleichmäßig und auch im Ruhezustand weiter; `time.monotonic` steht unter Linux solange still."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) if hasattr(time, "CLOCK_BOOTTIME") else time.monotonic()


def _ursache(zeilen: list[str]) -> str:
    """Die Zeilen aus FFmpegs Meldungen, die sagen, woran es lag."""
    bis = next((i for i, zeile in enumerate(zeilen) if any(f in zeile for f in FOLGEN)), len(zeilen))
    return " / ".join(zeilen[max(0, bis - 2):bis] or zeilen[:2])


def _versetze(von: Path, nach: Path) -> None:
    """In einem Zug. Unter Windows sieht sich eine eben geschriebene Datei vielleicht gerade noch der Virenschutz an."""
    for _ in range(20):
        try:
            os.replace(von, nach)
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(von, nach)


def _loesche(ordner: Path) -> None:
    """Unter Windows hält manchmal noch jemand eine Datei kurz offen (Virenschutz, das eben beendete FFmpeg)."""
    for _ in range(20):
        shutil.rmtree(ordner, ignore_errors=True)
        if not ordner.exists():
            return
        time.sleep(0.05)
    _log.warning("Bleibt bis zum nächsten Start liegen: %s", ordner)


class Motor:
    """Alle Aufrufe legen nur einen Auftrag in die Schlange; den Zustand ändert allein der Arbeits-Thread."""

    def __init__(self, einstellungen: Einstellungen, melde: Callable[[str, dict], None], puffer: Path,
                 bild: Optional[Sequence[str]] = None) -> None:
        self._e = einstellungen
        self._melde = melde
        self._puffer = Path(puffer)
        self._bild = list(bild) if bild else None
        self._strom = Strom(self._bild)
        self._auftraege: "queue.Queue[tuple[str, Any]]" = queue.Queue()
        self._thread = threading.Thread(target=self._lauf, name="motor", daemon=True)
        self._speicher: dict[threading.Thread, Path] = {}  # je Thread der Clip-Ordner, in den er schreibt
        self._fertig: set[Path] = set()  # was dieser Motor gespeichert hat
        self._offen: list[Wartend] = []  # wartet auf den Clip-Ordner oder auf Platz darin; die Speicher-Threads legen hier ab
        self._nachsehen_um = 0.0
        self._nachgeholt: list[Path] = []  # spät gespeichert und noch nicht gemeldet
        self._rettung_gesagt: set[object] = set()  # für alles, was ein früherer Lauf nicht speichern konnte, je Grund (voll?) nur ein Hinweis
        self._fortschritt: dict[int, tuple[float, int, int]] = {}  # je Thread, der eine Aufnahme speichert: (Beginn, Bytes, davon getan)
        self._beendet = False
        self._zaehler = 0
        # ab hier nur im Arbeits-Thread
        self._schirm: Optional[Bildschirm] = None
        self._prozess: Optional["subprocess.Popen[bytes]"] = None
        self._ordner: Optional[Path] = None
        self._flaeche: Optional[Flaeche] = None
        self._art: tuple[Any, ...] = ()
        self._gestartet = 0.0
        self._stand = 0  # Nummer des neuesten Stücks
        self._liste: list[Path] = []  # die neuesten Stücke des laufenden Ordners, siehe `_neueste`
        self._ohne = 0.0  # so lange kam kein neues, obwohl eines kommen müsste
        self._still = 0.0  # so lange kam keines, weil sich nichts bewegt
        self._geprueft = 0.0
        self._uhrenabstand: Optional[float] = None  # Computeruhr minus `_uhr`: ändert sich nur, wenn jemand die Uhr umstellt
        self._aufgeschoben = 0
        self._gesperrt = False
        self._versucht: Optional[Flaeche] = None  # wofür FFmpeg zuletzt gestartet wurde
        self._knapp = False  # Hinweis auf den zu kleinen Puffer schon gegeben
        self._anwaerter: tuple[Optional[Flaeche], float] = (None, 0.0)
        self._pausiert = False
        self._puffer_ab = 0
        self._vorher: list[Vorlauf] = []  # das älteste zuerst
        self._nur_vollbild = False  # der Puffer läuft nur, solange ein Programm im Vollbild zu sehen ist
        self._ruht_seit: Optional[float] = None  # auf `_uhr`: Gerade ist keines vorn
        self._geruht = 0.0  # Sekunden früherer Ruhezeiten, siehe `_spielzeit`
        self._voll_seit: Optional[float] = None  # seit wann während der Ruhe wieder eines vorn ist
        self._sicher = 0  # das neueste Stück beim letzten Blick mit Vollbild: Fertige davor zeigen nichts anderes
        self._geblickt = 0.0  # auf `_uhr`: wann zuletzt nachgesehen wurde, ob eines vorn ist
        self._blind = False  # der Blick scheiterte, das Protokoll weiß es schon
        self._aufnahme: Optional[float] = None  # Unix-Zeit des Beginns; gilt auch, während sie unterbrochen ist
        self._ab: Optional[int] = None  # erstes Stück der Aufnahme im laufenden Ordner, None: unterbrochen
        self._ablage: Optional[Path] = None  # der eigene Ordner der Aufnahme, siehe `_lagere_aus`; es gibt ihn erst, wenn etwas darin liegt
        self._naechstes = 0  # dieses Stück zieht als nächstes dorthin um
        self._abschnitte: list[Abschnitt] = []  # vor einer Unterbrechung aufgenommen
        self._quelle_aufnahme: tuple[Any, Any] = ("", None)  # (quelle, bereich), auch wenn die Einstellung inzwischen anders ist
        self._fenster: Optional[Flaeche] = None  # das Fenster einer unterbrochenen Aufnahme
        self._unterbrochen = False  # bis nach einer Unterbrechung wieder Bilder kommen
        self._sorte = ""
        self._clips: list[tuple[float, Optional[float], float, Namensfrage, int]] = []  # (fällig, gedrückt, Unix-Zeit, Programm, Länge)
        self._fotos: list[tuple[float, float, Namensfrage]] = []  # (fällig, Unix-Zeit, Programm)
        self._programm: Namensfrage = ohne_programm  # vorn, als die Aufnahme begann
        self._fehlstarts = 0
        self._verziehen = False  # eine zweite Umschaltung gleich nach der ersten zählte schon nicht
        self._gescheitert = False
        self._fruehestens = 0.0
        self._ohne_ffmpeg = False  # nur Linux; unter Windows liegt es dem Programm bei
        self._gemeldet: Optional[dict[str, Any]] = None
        self._gemeldet_um = 0.0

    # ---- Aufrufe von außen ----

    def starte(self) -> None:
        self._thread.start()

    def clip(self, gedrueckt: Optional[float] = None, programm: Namensfrage = ohne_programm, laenge: int = 0) -> None:
        """`laenge` in Sekunden, 0: die eingestellte Clip-Länge. Hält der Puffer noch nicht so viel, wird der Clip kürzer."""
        self._auftraege.put(("clip", (gedrueckt, time.time(), programm, laenge)))

    def foto(self, programm: Namensfrage = ohne_programm, warten: float = CLIP_WARTEN) -> None:
        """Speichert das Bild, das in `warten` Sekunden das neueste im Puffer ist, als PNG."""
        self._auftraege.put(("foto", (time.monotonic() + warten, time.time(), programm)))

    def aufnahme_umschalten(self, programm: Namensfrage = ohne_programm) -> None:
        self._auftraege.put(("umschalten", programm))

    def pause(self, an: bool) -> None:
        self._auftraege.put(("pause", bool(an)))

    def neu_einstellen(self) -> None:
        self._auftraege.put(("neu", None))

    def beende(self) -> None:
        if self._beendet:
            return
        self._beendet = True
        self._auftraege.put(("ende", None))
        if self._thread.ident is not None:
            self._thread.join()
        for thread, ordner in list(self._speicher.items()):
            thread.join(1.0)
            while thread.is_alive():  # eine lange Aufnahme darf dauern, ein Laufwerk ohne Antwort hält das Ende nicht auf
                # auch schreiben: Eine sterbende Platte nennt aus dem Gedächtnis noch ihren Platz, während jede neue Datei hängt
                if not (speicherplatz.antwortet(ordner, SCHWEIGT) and speicherplatz.antwortet(ordner, SCHREIBT_NICHT, schreibend=True)):
                    _log.warning("Das Laufwerk der Clips antwortet nicht. Den Rest holt der nächste Start nach.")
                    break
                self._berichte()  # der Arbeits-Thread ist zu Ende, das Fenster zeigt den Fortschritt weiter
                thread.join(1.0)

    # ---- Arbeits-Thread ----

    def _lauf(self) -> None:
        try:
            self._beginne()
        except Exception:  # auch an einer unsinnigen Marke darf das Aufnehmen nicht scheitern
            _log.exception("Alte Pufferordner konnten nicht aufgeräumt werden")
        naechste_runde = 0.0
        while True:
            jetzt = time.monotonic()
            if self._prozess is None and jetzt < self._fruehestens < naechste_runde:
                naechste_runde = self._fruehestens  # sonst fehlte bis zu einer Sekunde mehr als nötig
            warten = min([0.2 if self._voll_seit is None else 0.1, max(0.0, naechste_runde - jetzt)] + [max(0.0, c[0] - jetzt) for c in (*self._clips, *self._fotos)])
            vorher = _uhr()
            try:
                auftrag: Optional[tuple[str, Any]] = self._auftraege.get(timeout=warten)
            except queue.Empty:
                auftrag = None
            beginn, jetzt_uhr, zeit = time.monotonic(), _uhr(), time.time()
            geschlafen, vergleichbar = jetzt_uhr - vorher, time.monotonic() - beginn < UHRSPRUNG / 4  # sonst war der Thread dazwischen aufgehalten
            try:
                if geschlafen > GESCHLAFEN:  # so lange wartet hier niemand freiwillig
                    self._aufgewacht(geschlafen)
                if vergleichbar:
                    self._pruefe_uhr(zeit - jetzt_uhr)
                if auftrag and auftrag[0] == "ende":
                    break
                if auftrag:
                    self._bearbeite(*auftrag)
                gewechselt = self._pruefe_vollbild()  # vor allem, was Stücke aus dem Puffer nimmt
                self._pruefe_prozess()
                frei = self._gesperrt and self._prozess is None and not self._strom.gesperrt()  # gleich weiter, nicht erst mit der nächsten Runde
                jetzt = time.monotonic()
                self._faellige_clips(jetzt)
                if jetzt >= naechste_runde or gewechselt or frei or (auftrag and auftrag[0] != "clip"):
                    naechste_runde = jetzt + 1.0
                    self._runde()
                self._berichte()
            except Exception:  # der Motor darf an keinem einzelnen Fehler sterben
                _log.exception("Fehler im Motor")
        self._schluss()

    def _beginne(self) -> None:
        """Liegen gebliebene Aufnahmen retten, sonstige Reste entfernen."""
        self._puffer.mkdir(parents=True, exist_ok=True)
        try:
            self._puffer.chmod(0o700)  # der Bildschirm der letzten Minuten geht andere Konten dieses Computers nichts an
        except OSError:
            _log.warning("Der Pufferordner ließ sich nicht für andere Konten sperren")  # manche Dateisysteme kennen keine Rechte
        zettel = self._lies_zettel()
        erledigt = {o.name for zusammen in zettel.values() for o in zusammen}
        reste: list[Path] = []
        gerettet: dict[tuple[float, str], list[tuple[int, Abschnitt]]] = {}
        programme: dict[tuple[float, str], str] = {}

        def ordner() -> list[Path]:
            return [o for o in sorted(self._puffer.iterdir())
                    if o.name.startswith(VORSAETZE) and o.name not in erledigt and not o.is_symlink() and o.is_dir()]
        geblieben = [o for o in ordner() if not self._halte_vorgemerkte_fest(o)]
        ablagen = {alt: ablage for alt in ordner() for ablage in [self._ablage_zu(alt)] if ablage is not None}
        for alt in ordner():
            if alt in ablagen.values():
                continue  # kommt mit dem Ordner dran, dessen Marke sie nennt
            marke = alt / MARKE
            if not marke.exists():
                if alt not in geblieben:
                    reste.append(alt)
                continue
            try:
                daten = json.loads(marke.read_text("utf-8"))
                ab, zeit = int(daten["ab"]), float(daten["zeit"])
                nummer, sorte = int(daten.get("nummer", 0)), str(daten.get("sorte", ""))
                teil, von = int(daten.get("teil", 0)), int(daten.get("teile", 0))
                art, programm = "clip" if daten.get("art") == "clip" else "aufnahme", saeubere(str(daten.get("programm", "")))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                ab, zeit, nummer, sorte, art, programm, teil, von = 0, marke.stat().st_mtime, 0, "", "aufnahme", "", 0, 0
            ablage = ablagen.get(alt, alt if alt.name.startswith("aufnahme-") else None)
            teile = self._teile(alt, ab) if ablage != alt else []
            if teile or ablage is not None and any(s.stat().st_size for s in aufnahme.stuecke(ablage)):
                programme[zeit, art] = programm
                bisher = gerettet.setdefault((zeit, art), [])
                if not sorte or any(n == nummer for n, _ in bisher):
                    sorte = alt.name  # ältere Marke oder zweimal derselbe Abschnitt: mit nichts anderem verbinden
                bisher.append((nummer, Abschnitt(alt, teile, sorte, teil, von, ablage)))
            else:
                reste += {alt, ablage or alt}
        weg: list[tuple[Optional[Path], list[Path]]] = [*zettel.items(), *((None, [o]) for o in reste)]
        gross = [g for g in weg if sum(len(aufnahme.stuecke(o)) for o in g[1]) > MERKT_STUECKE]
        # Gleich, denn neben dem Speichern ginge es unter Windows nicht: Es liest dieselben Stücke über einen anderen Link
        self._raeume_weg([g for g in weg if g not in gross])
        if gross:  # Zehntausende Stücke einer langen Aufnahme aber nebenher, der Puffer soll gleich laufen
            self._starte_speichern("reste", lambda: self._raeume_weg(gross), self._puffer)
        for (zeit, art), abschnitte in sorted(gerettet.items()):
            name = programme[zeit, art]
            self._speichere_abschnitte(art, zeit, [a for _, a in sorted(abschnitte, key=lambda n: n[0])], lambda name=name: name, gerettet=True)

    def _ablage_zu(self, alt: Path) -> Optional[Path]:
        """Wohin die Stücke der Aufnahme schon umgezogen sind, deren Marke in `alt` liegt."""
        try:
            name = json.loads((alt / MARKE).read_text("utf-8"))["ablage"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if not isinstance(name, str) or not name.startswith(VORSAETZE) or name != Path(name).name or name == alt.name:
            return None
        ablage = self._puffer / name
        return ablage if ablage.is_dir() and not ablage.is_symlink() else None

    def _halte_vorgemerkte_fest(self, alt: Path) -> bool:
        """Holt nach, wozu `_faellige_clips` nicht mehr kam: Jeder vorgemerkte Clip bekommt seinen Ordner mit eigener Marke."""
        for vormerkung in sorted(alt.glob(VORMERK + "*.json")):
            try:
                daten = json.loads(vormerkung.read_text("utf-8"))
                ab, bis = int(daten["ab"]), int(daten["bis"])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            ziel = self._neuer_ordner("sichern-")
            try:
                teile = [s for s in self._teile(alt, ab) if aufnahme.nummer(s) <= bis]
                if teile:
                    aufnahme.festhalten(teile, ziel)
                    _versetze(vormerkung, ziel / MARKE)
            except OSError:
                _log.exception("Vorgemerkter Clip nicht festzuhalten, der nächste Start versucht es wieder")
                shutil.rmtree(ziel, ignore_errors=True)
                return False
        return True

    def _notiere(self, ordner: list[Path]) -> Optional[Path]:
        """Mehrere Ordner lassen sich nicht auf einmal löschen. Endet das Programm dazwischen, hielte der nächste Start den Rest für
        etwas Ungespeichertes, deshalb steht vorher auf einem Zettel, was zusammen erledigt ist."""
        zettel = self._puffer / f"{ZETTEL}{ordner[0].name}.json"
        try:
            zettel.write_text(json.dumps([o.name for o in ordner]), "utf-8")
        except OSError:
            _log.warning("Nicht zu notieren, was gespeichert ist", exc_info=True)
            return None
        return zettel

    def _lies_zettel(self) -> dict[Path, list[Path]]:
        """Je Zettel, was ein früherer Lauf schon gespeichert hatte und noch da ist. Das darf niemand retten."""
        erledigt = {}
        for zettel in self._puffer.glob(ZETTEL + "*.json"):
            try:
                namen = json.loads(zettel.read_text("utf-8"))
            except (OSError, ValueError):
                namen = []  # nicht fertig geschrieben: Dann ist auch noch nichts gelöscht
            ordner = [self._puffer / n for n in namen if isinstance(n, str) and n.startswith(VORSAETZE) and n == Path(n).name] if isinstance(namen, list) else []
            erledigt[zettel] = [o for o in ordner if o.exists()]
        return erledigt

    @staticmethod
    def _raeume_weg(gruppen: list[tuple[Optional[Path], list[Path]]]) -> None:
        """Je Gruppe: ein Zettel oder None, dazu die Ordner. Der Zettel verschwindet zuletzt."""
        for zettel, ordner in gruppen:
            for o in ordner:
                _loesche(o)
            if zettel is not None and not any(o.exists() for o in ordner):
                try:
                    zettel.unlink(missing_ok=True)
                except OSError:
                    _log.warning("Bleibt bis zum nächsten Start liegen: %s", zettel)

    def _schluss(self) -> None:
        try:
            self._stoppe_prozess()  # erst anhalten, dann ist auch das letzte Stück vollständig
            self._beende_aufnahme()
        finally:
            self._halte_an()
            if self._schirm is not None:
                self._schirm.schliesse()
            try:
                self._berichte()
            except OSError:
                _log.exception("Letzter Zustand nicht meldbar")

    def _bearbeite(self, name: str, wert: Any) -> None:
        if name == "clip":
            gedrueckt, zeit, programm, laenge = wert
            if self._pausiert:
                self._fehlschlag("clip", t("Der Puffer ist pausiert, deshalb gibt es keinen Clip. Klicke in Clipsel auf „Puffer fortsetzen“."))
            elif self._ohne_ffmpeg and not self._letzte_sekunden(laenge):
                self._fehlschlag("clip", t(OHNE_FFMPEG))
            elif self._ruht_seit is not None and not self._letzte_sekunden(laenge):
                self._fehlschlag("clip", t(KEIN_VOLLBILD))
            elif self._prozess is None and not self._letzte_sekunden(laenge):
                self._fehlschlag("clip", t("Der Puffer ist leer, gerade wird nichts aufgenommen."))
            else:
                self._clips.append((time.monotonic() + CLIP_WARTEN, gedrueckt, zeit, programm, laenge))
                self._merke_vor(zeit, laenge)
        elif name == "foto":
            if self._prozess is None:
                self._fehlschlag("bild", t("Der Puffer ist pausiert. Es gibt kein Bild zum Speichern.") if self._pausiert
                                 else t("Clipsel wartet auf ein Programm im Vollbild. Es gibt gerade kein Bild zum Speichern.") if self._ruht_seit is not None
                                 else t("Gerade wird nichts aufgenommen. Es gibt kein Bild zum Speichern."))
            elif self._ohne >= STOCKT_NACH:  # sonst käme ein altes Bild heraus, und niemand merkte es
                self._fehlschlag("bild", t("Gerade kommt kein neues Bild an. Versuche es gleich noch einmal."))
            else:
                self._fotos.append(wert)
        elif name == "umschalten":
            if self._aufnahme is not None:
                self._beende_aufnahme()
                self._halte_an_ohne_aufnahme()
            else:
                self._programm = wert
                self._beginne_aufnahme()
        elif name == "pause":
            if wert == self._pausiert:
                return
            self._pausiert = wert
            if wert:
                self._pruefe_ende()
                self._faellige_clips(float("inf"))  # vor der Pause gedrückte Clips noch sichern
                self._vergiss_vorher()
                if self._aufnahme is None:
                    self._halte_an()
            elif self._ordner is not None:  # lief für eine Aufnahme weiter: die Pausenzeit gehört nicht in Clips
                teile = aufnahme.stuecke(self._ordner)
                self._puffer_ab = aufnahme.nummer(teile[-1]) if teile else 0
        elif name == "neu":
            self._sofort()
            self._knapp = False
            self._nachsehen_um = 0.0  # vielleicht ist es jetzt ein anderer Clip-Ordner
            self._strom.von_vorn()
            self._strom.stelle_ton(self._e.werte)  # was ohne Neustart geht, auch mitten in einer Aufnahme

    # ---- Quelle und Prozess ----

    def _quelle(self) -> Optional[Flaeche]:
        if self._bild:
            return Flaeche(0, 0, 320, 180)
        try:
            if self._schirm is None:
                self._schirm = Bildschirm()  # erst hier: unter Linux gehört die X-Verbindung diesem Thread
            if self._aufnahme is None:
                return self._schirm.quelle(self._e["quelle"], self._e["bereich"])
            if self._fenster is not None:  # nie auf ein anderes Fenster wechseln, nur weil das jetzt vorn ist
                return self._schirm.wieder(self._fenster)
            return self._schirm.quelle(*self._quelle_aufnahme)
        except Exception:  # python-xlib wirft bei verlorener Verbindung ganz verschiedene Typen
            _log.exception("Quelle nicht bestimmbar")
            self._schirm = None
            return None

    def _einstellung_art(self, werte: Optional[dict[str, Any]] = None) -> tuple[Any, ...]:
        werte = werte or self._e.werte
        return tuple(tuple(w) if isinstance(w, list) else w for w in (werte[n] for n in _ARTFELDER)) + self._strom.tonart(werte)

    def _runde(self) -> None:
        jetzt = time.monotonic()
        if self._aufnahme is not None and self._frei() < MINDEST_FREI:
            self._fehlschlag("aufnahme", t("Weniger als 2 GB frei. Die Aufnahme wurde beendet."))
            self._beende_aufnahme()  # danach, denn wenn auch das Speichern nicht geht, ist das die wichtigere Meldung
            self._halte_an_ohne_aufnahme()
        self._hole_nach(jetzt)
        self._strom.kuerze_meldungen()
        self._strom.halte_gleichlauf()
        self._melde_ausfall()
        self._raeume_vorher()
        self._lagere_aus()
        # Ist vor einer Aufnahme alles weg, gibt es bis zu ihrem Ende nichts mehr aufzuräumen
        if self._ordner is not None and (self._ab is None or self._ab > 0 and (self._ordner / aufnahme.stueckname(self._ab - 1)).exists()):
            weg = aufnahme.aufraeumen(self._ordner, pufferlaenge(self._e.werte), self._ab, self._grenze())
            if weg:
                self._liste = []
            if weg and self._ab is None:
                self._pruefe_laenge()
        gesperrt, self._gesperrt = self._gesperrt, self._strom.gesperrt()
        if self._gesperrt and not gesperrt and self._prozess is None and self._fehlstarts:
            _log.info("Jetzt zeigt Windows den gesperrten Bildschirm oder eine Sicherheitsabfrage, die Aufnahme wartet")
        if gesperrt and not self._gesperrt:
            if self._prozess is None and not self._pausiert and self._ruht_seit is None:
                _log.info("Der Bildschirm ist wieder frei, die Aufnahme geht weiter")
            self._sofort()
        self._wache(jetzt)
        if self._prozess is not None and jetzt - self._gestartet > GESUND_NACH and self._ohne < STOCKT_NACH:
            self._fehlstarts, self._gescheitert, self._verziehen = 0, False, False
        if self._aufnahme is not None:
            if self._prozess is not None:
                return  # während einer Aufnahme kein Neustart
            if self._beende_ohne_fenster():
                return
        elif self._pausiert or self._ruht_seit is not None:
            return
        if self._prozess is not None and self._art != self._einstellung_art():
            self._halte_an()  # neue Einstellungen gelten sofort, auch ohne Quelle
        ruhig = self._prozess is not None and not self._clips and not self._gesperrt and self._ohne < STOCKT_NACH
        if ruhig and jetzt - self._gestartet > GESUND_NACH and self._strom.nimm_besseren():
            self._halte_an(behalte=True)  # ein Clip von jetzt würde geteilt, dafür kodiert ab gleich wieder die bessere Karte
        if self._gesperrt or self._pruefe_ffmpeg():
            return  # vorn liegt nur der Sperrbildschirm; ein laufendes FFmpeg macht danach weiter, ein neues käme nicht heran
        quelle = self._quelle()
        if self._prozess is None:
            if quelle is not None and quelle != self._versucht:
                self._sofort()  # andere Auflösung oder anderes Fenster: Die alten Fehlschläge gelten dafür nicht
            if quelle is None:
                self._flaeche = None
            elif jetzt >= self._fruehestens:
                self._starte_ffmpeg(quelle)
        elif quelle == self._flaeche:
            self._flaeche = quelle  # ein verschobenes Fenster bleibt dieselbe Quelle, seine Lage ändert sich
            self._anwaerter = (quelle, jetzt)
        elif quelle != self._anwaerter[0]:
            self._anwaerter = (quelle, jetzt)
        elif jetzt - self._anwaerter[1] >= STABIL:
            self._halte_an(behalte=True)
            if quelle is not None:
                self._starte_ffmpeg(quelle)

    def _pruefe_ffmpeg(self) -> bool:
        """Fehlt FFmpeg? Ohne es gibt es nichts zu starten, und der Nutzer erfährt gleich, woran es liegt."""
        fehlt = sys.platform != "win32" and self._prozess is None and shutil.which("ffmpeg") is None
        if fehlt and not self._ohne_ffmpeg:
            _log.error("FFmpeg ist nicht zu finden")
            self._sende("hinweis", {"text": t(OHNE_FFMPEG)})
        self._ohne_ffmpeg = fehlt
        return fehlt

    def _neuer_ordner(self, vorsatz: str) -> Path:
        self._zaehler += 1
        return self._puffer / f"{vorsatz}{os.getpid()}-{time.time_ns()}-{self._zaehler}"

    def _starte_ffmpeg(self, flaeche: Flaeche) -> bool:
        if not all(self._dieselbe_quelle(v.flaeche, flaeche) for v in self._vorher):
            self._vergiss_vorher()
        ordner = self._neuer_ordner("lauf-")
        werte = self._e.werte  # ein Stand für alles: Das Prüfen der Bildwege dauert, und der Nutzer kann währenddessen etwas ändern
        self._flaeche, self._art = flaeche, self._einstellung_art(werte)
        self._anwaerter = (flaeche, time.monotonic())
        self._versucht = flaeche
        self._puffer_ab = self._sicher = 0
        try:
            ordner.mkdir(parents=True)
            self._prozess = self._strom.starte(werte, flaeche, ordner)
        except OSError:
            _log.exception("FFmpeg ließ sich nicht starten")
            shutil.rmtree(ordner, ignore_errors=True)
            self._fehlstart()
            return False
        self._ordner, self._gestartet = ordner, time.monotonic()
        self._stand, self._ohne, self._geprueft, self._aufgeschoben = 0, 0.0, self._gestartet, 0
        self._geblickt = _uhr()  # die Wege zu prüfen dauert, aber davon kam nichts auf die Platte
        self._still = 0.0
        self._melde_ausfall()
        ton = self._strom.hoerbar(werte)
        self._sorte = TONTEIL.join(" ".join(map(str, teil)) for teil in (
            (flaeche.breite, flaeche.hoehe, *(werte[n] for n in ("aufloesung", "fps", "qualitaet")), self._strom.sorte()),
            (ton["ton"] or ton["mikrofon"], aufnahme.einzelspuren(ton))))
        if self._aufnahme is not None:
            try:
                self._markiere(ordner, 0, self._aufnahme)
            except OSError:  # nur die Rettung nach einem Absturz fehlt dann; aufgenommen wird trotzdem
                _log.exception("Die fortgesetzte Aufnahme ist nicht vorgemerkt")
            self._ab = 0
        return True

    def _melde_ausfall(self) -> None:
        """Linux weiß es gleich nach dem Start, Windows erst nach ein paar Sekunden, auch mitten im Betrieb."""
        ausfall = self._strom.neuer_ausfall()
        if ausfall:
            self._unterbrochen = False  # „läuft wieder“ käme gleich danach und verdrängte diesen Satz
            self._sende("hinweis", {"text": ausfall})

    def _sofort(self) -> None:
        """Vergisst frühere Fehlschläge: Der nächste Start wartet nicht."""
        self._gescheitert, self._fehlstarts, self._fruehestens, self._verziehen = False, 0, 0.0, False

    def _fehlstart(self, umgeschaltet: bool = False) -> None:
        if umgeschaltet and self._fehlstarts == 1 and not self._verziehen:
            self._verziehen = True  # geht der Bildschirm an, schaltet Windows oft zweimal kurz nacheinander um: Die Pause bleibt kurz
        else:
            self._fehlstarts += 1
        if self._fehlstarts > NEUSTARTS:
            if self._aufnahme is not None and not self._gescheitert:
                self._fehlschlag("aufnahme", t("Die Aufnahme geht gerade nicht weiter. Das bisher Aufgenommene ist sicher, "
                                               "und alle 30 Sekunden folgt ein neuer Versuch."))
            self._gescheitert = True
            self._fruehestens = time.monotonic() + SPAETER
        else:
            self._fruehestens = time.monotonic() + NEUSTART_PAUSE * 4 ** (self._fehlstarts - 1)

    def _pruefe_prozess(self) -> None:
        if self._prozess is None or self._prozess.poll() is None:
            return
        code = self._prozess.returncode
        zeilen, lief = self._meldungen(), time.monotonic() - self._gestartet
        self._gesperrt, umgeschaltet = self._strom.gesperrt(), self._strom.umgeschaltet("\n".join(zeilen))
        grund = f"(Code {code} nach {lief:.0f} s): {_ursache(zeilen)}"
        if self._gesperrt:
            _log.log(logging.INFO if umgeschaltet else logging.WARNING, "Windows zeigt den gesperrten Bildschirm oder eine Sicherheitsabfrage, FFmpeg endete %s", grund)
        elif umgeschaltet:
            _log.warning("Windows hat den Bildschirm umgeschaltet oder die Grafikkarte zurückgesetzt, FFmpeg endete und beginnt neu %s", grund)
        else:
            _log.error("FFmpeg endete unerwartet %s", grund)
        self._brich_ab(t("Die Aufnahme wurde unterbrochen. Sie geht von selbst weiter, und alles bis hierhin ist sicher."))
        if self._gesperrt:
            return  # Windows hat den Bildschirm weggenommen, dafür kann der Aufnahmeweg nichts
        self._werte_aus(lief, code, zeilen, umgeschaltet)

    def _werte_aus(self, lief: float, code: Optional[int], zeilen: list[str], umgeschaltet: bool = False) -> None:
        satz = self._strom.gescheitert(lief, code, "\n".join(zeilen))
        if satz:
            self._sende("hinweis", {"text": satz})
        self._fehlstart(umgeschaltet)

    def _meldungen(self) -> list[str]:
        assert self._ordner is not None
        try:
            return (self._ordner / "ffmpeg.log").read_text("utf-8", "replace").strip().splitlines()[-20:]
        except OSError:
            return []

    def _wache(self, jetzt: float) -> None:
        """Startet FFmpeg neu, wenn es zwar lebt, aber nichts mehr liefert."""
        vergangen = min(jetzt - self._geprueft, HOECHSTENS_JE_RUNDE)
        self._geprueft = jetzt
        if self._prozess is None or self._ordner is None:
            return
        if self._strom.ton_weg():
            _log.warning("Der Ton brach ab, die Aufnahme beginnt neu")
            self._stoppe_prozess(2.0)
            self._brich_ab(t("Der Ton war kurz weg. Die Aufnahme geht von selbst weiter, und alles bis hierhin ist sicher."))
            self._sofort()
            self._fruehestens = time.monotonic() + TON_PAUSE
            return
        teile = self._neueste(1)
        stand = aufnahme.nummer(teile[-1]) if teile else 0
        if teile and self._unterbrochen:
            self._unterbrochen = False
            self._sende("hinweis", {"text": t("Die Aufnahme läuft wieder.")})
        if stand > self._stand:
            self._stand, self._ohne, self._still, self._aufgeschoben = stand, 0.0, 0.0, 0
            return
        if self._gesperrt:
            self._ohne = 0.0
            self._still += vergangen
            return
        if self._strom.bild_ruht(self._flaeche, bool(teile)):
            self._still += vergangen
            return
        if self._still * self._e["fps"] > AUFHOLBAR:
            _log.info("Das Bild stand sehr lange still, die Aufnahme beginnt neu")
            self._stoppe_prozess(2.0)
            self._brich_ab(t("Das Bild stand sehr lange still. Die Aufnahme geht von selbst weiter, und alles bis hierhin ist sicher."))
            self._sofort()
            return
        self._ohne += vergangen
        if self._ohne < (HAENGT_NACH if self._stand else ANLAUF):
            return
        if self._aufgeschoben < AUFSCHUB and not self._platte_antwortet():
            self._aufgeschoben += 1
            self._ohne = STOCKT_NACH  # weiter warten, die Oberfläche sagt es weiterhin
            _log.warning("Das Laufwerk des Puffers antwortet nur langsam")
            return
        zeilen = self._meldungen()
        lief = max(0.0, jetzt - self._gestartet - self._ohne) if teile else 0.0
        _log.error("FFmpeg läuft, liefert aber nichts mehr, und wird neu gestartet: %s", _ursache(zeilen))
        self._stoppe_prozess(2.0)
        self._brich_ab(t("Die Aufnahme kam ins Stocken. Sie geht von selbst weiter, und alles bis hierhin ist sicher."))
        self._werte_aus(lief, None, zeilen)

    def _neueste(self, hoechstens: int) -> list[Path]:
        """Wie `aufnahme.stuecke`, fragt aber meist nur nach dem nächsten, statt den Ordner mehrmals je Sekunde ganz zu lesen."""
        if self._ordner is None:
            return []
        liste = self._liste
        if not liste or liste[-1].parent != self._ordner or not liste[-1].exists():
            liste = self._liste = aufnahme.stuecke(self._ordner, MERKT_STUECKE)
        while liste and (naechstes := self._ordner / aufnahme.stueckname(aufnahme.nummer(liste[-1]) + 1)).exists():
            liste.append(naechstes)
        del liste[:-MERKT_STUECKE]
        return liste[-hoechstens:]

    def _platte_antwortet(self) -> bool:
        """Wartet FFmpeg nur auf ein langsames Laufwerk, hilft ein Neustart nicht."""
        assert self._ordner is not None
        beginn = time.monotonic()
        try:
            with open(self._ordner / "probe", "wb") as f:
                f.write(bytes(65536))
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            return False
        return time.monotonic() - beginn < PLATTE_LANGSAM

    def _aufgewacht(self, geschlafen: float) -> None:
        """Nach dem Ruhezustand füllte FFmpeg die ganze Pause mit einem Standbild oder verwürfe ab da jedes Bild."""
        if self._prozess is not None:
            _log.info("Der Computer hat %.0f s geschlafen, die Aufnahme beginnt neu", geschlafen)
            self._stoppe_prozess(0.0)  # sofort: Jede Zehntelsekunde hängte noch Minuten davon an
            self._brich_ab(t("Der Computer war im Ruhezustand. Die Aufnahme geht von selbst weiter, und alles bis hierhin ist sicher."), geschlafen)
        self._sofort()

    def _pruefe_uhr(self, abstand: float) -> None:
        """Stempelt FFmpeg die Bilder mit der Computeruhr, füllt es beim Vorstellen die ganze Lücke mit einem Standbild, so schnell es kann.
        Beim Zurückstellen verwirft es jedes Bild, bis die alte Zeit wieder erreicht ist, und der Ton passt nicht mehr dazu."""
        sprung, self._uhrenabstand = abstand - (abstand if self._uhrenabstand is None else self._uhrenabstand), abstand
        if abs(sprung) < UHRSPRUNG or self._prozess is None or not self._strom.nach_computeruhr(self._stand > 0):
            return
        _log.info("Die Uhr des Computers wurde um %.1f s umgestellt, die Aufnahme beginnt neu", sprung)
        self._stoppe_prozess(0.0)  # sofort: Jede Zehntelsekunde hängte noch Sekunden Standbild an
        self._brich_ab(t("Die Uhr des Computers wurde umgestellt. Die Aufnahme geht von selbst weiter, und alles bis hierhin ist sicher."))
        self._sofort()

    def _brich_ab(self, satz: str, geschlafen: float = 0.0) -> None:
        """FFmpeg ist weg: Puffer und laufende Aufnahme gehen mit dem nächsten FFmpeg weiter.

        `satz` sagt das dem, der gerade aufnimmt. `geschlafen`: So viele Sekunden ist das letzte Bild älter, als es scheint.
        """
        self._stoppe_prozess()
        bisher = len(self._vorher)
        self._pruefe_ende()
        self._faellige_clips(float("inf"))
        self._vorher[bisher:] = [replace(v, ende=v.ende - geschlafen) for v in self._vorher[bisher:]]  # für den offenen Clip war es noch neu
        self._merke_vorlauf(geschlafen)
        if self._aufnahme is not None and self._ab is not None and self._ordner is not None:
            if self._quelle_aufnahme[0] == "fenster":
                self._fenster = self._flaeche
            teile, ablage = self._teile(self._ordner, self._ab), self._nimm_ablage()
            if teile or ablage:
                self._abschnitte.append(Abschnitt(self._ordner, teile, self._sorte, ablage=ablage))  # bleibt mit seiner Marke liegen
                self._ordner = None
            else:
                (self._ordner / MARKE).unlink(missing_ok=True)
            self._ab = None
            if not self._beende_ohne_fenster() and not self._unterbrochen:
                self._unterbrochen = True
                self._sende("hinweis", {"text": satz})
        self._halte_an(behalte=True)

    def _beende_ohne_fenster(self) -> bool:
        """Ist das aufgenommene Fenster zu, endet die Aufnahme, statt mit einem anderen weiterzugehen."""
        if self._fenster is None or self._schirm is None or self._schirm.gibt_es(self._fenster):
            return False
        self._beende_aufnahme()
        self._fehlschlag("aufnahme", t("Das aufgenommene Fenster ist geschlossen. Die Aufnahme endet und wird gespeichert."))
        return True

    def _halte_an(self, behalte: bool = False) -> None:
        """Beendet FFmpeg, sichert noch offene Clips und verwirft den Puffer. Mit `behalte` zählt er für die nächsten Clips noch mit."""
        self._stoppe_prozess()
        self._pruefe_ende()
        self._faellige_clips(float("inf"))
        if behalte:
            self._merke_vorlauf()
        else:
            self._vergiss_vorher()
        ordner, self._ordner, self._flaeche = self._ordner, None, None
        if ordner is not None and all(v.ordner != ordner for v in self._vorher):
            self._verwirf(ordner)

    def _halte_an_ohne_aufnahme(self) -> None:
        """Lief FFmpeg nur noch für die eben beendete Aufnahme?"""
        if self._pausiert or self._ruht_seit is not None:
            self._halte_an(behalte=not self._pausiert)

    def _verwirf(self, ordner: Path) -> None:
        if not self._braucht_aufnahme(ordner):
            _loesche(ordner)

    def _braucht_aufnahme(self, ordner: Path) -> bool:
        """Auch ohne Marke: Beim Fortsetzen ließ sie sich vielleicht nicht schreiben."""
        return (ordner / MARKE).exists() or any(a.ordner == ordner for a in self._abschnitte)

    # ---- Der Puffer über einen Neustart von FFmpeg hinweg ----

    def _merke_vorlauf(self, geschlafen: float = 0.0) -> None:
        """Wechselt etwa ein Spiel die Auflösung, soll ein Clip kurz danach trotzdem die Sekunden davor enthalten."""
        if self._ordner is None or self._pausiert or self._ruht_seit is not None or any(v.ordner == self._ordner for v in self._vorher):
            return
        if self._teile(self._ordner, self._puffer_ab, 2):
            ende = self._spielzeit() - geschlafen - self._ohne - self._still
            self._vorher.append(Vorlauf(self._ordner, self._puffer_ab, self._sorte, self._art, self._flaeche, ende))

    def _pruefe_ende(self) -> None:
        """Vor allem, was den Puffer bis zum letzten Bild nimmt: Endete FFmpeg gerade, weil der Desktop kam?"""
        if not self._nur_vollbild or self._ruht_seit is not None or self._ordner is None or self._puffer_ab == _ZU:
            return
        if all(v.ordner != self._ordner for v in self._vorher) and not self._durchgehend_vollbild():
            self._merke_sichere()

    def _merke_sichere(self) -> None:
        """Wie `_merke_vorlauf`, nur mit den Stücken, die sicher nichts vom Desktop zeigen: Sie bekommen einen eigenen Ordner, der alte verschwindet.

        Ein Stück vor `_sicher` war beim letzten Blick mit Vollbild schon fertig. Eines davon bleibt zusätzlich weg, denn die Umschaltung
        mit Alt+Tab ist schon zu sehen, bevor ein anderes Fenster vorn ist."""
        if self._ordner is None:
            return
        bis = self._sicher - 1  # von da rückwärts und nicht vom neuesten: Seit dem Blick können viele dazugekommen sein
        ab = max(self._puffer_ab, bis - pufferlaenge(self._e.werte) - aufnahme.RESERVE_STUECKE)
        moeglich = [self._ordner / aufnahme.stueckname(n) for n in range(ab, bis)]
        teile = aufnahme.lueckenlos([s for s in moeglich if s.exists() and s.stat().st_size])
        self._puffer_ab = _ZU
        if not teile:
            return
        ziel = self._neuer_ordner("lauf-")
        try:
            aufnahme.festhalten(teile, ziel)
        except OSError:
            _log.warning("Die Sekunden vor dem Wechsel zum Desktop sind verloren", exc_info=True)
            shutil.rmtree(ziel, ignore_errors=True)
            return
        self._vorher.append(Vorlauf(ziel, 0, self._sorte, self._art, self._flaeche, self._spielzeit()))

    # ---- Nur im Vollbild mitschneiden ----

    def _spielzeit(self) -> float:
        """Wie `_uhr`, steht aber still, solange der Puffer ruht: Sonst wären die Sekunden vor einem Alt+Tab danach zu alt für einen Clip."""
        return (_uhr() if self._ruht_seit is None else self._ruht_seit) - self._geruht

    def _vollbild(self) -> bool:
        """Ist jetzt auf dem aufgenommenen Bildschirm ein Programm im Vollbild zu sehen, und zeigt FFmpeg es auch? Im Zweifel nicht."""
        art, bereich = (self._e["quelle"], self._e["bereich"]) if self._aufnahme is None else self._quelle_aufnahme
        fenster = (self._flaeche or self._fenster) if art == "fenster" else None  # daran hält sich eine Aufnahme, egal was jetzt vorn ist
        try:
            if self._schirm is None:
                self._schirm = Bildschirm()
            voll, self._blind = vollbild_vorn(self._schirm, art, bereich, fenster), False
            return voll
        except Exception:  # wie bei `_quelle`
            if not self._blind:
                _log.exception("Nicht festzustellen, ob ein Programm im Vollbild zu sehen ist")
            self._schirm, self._blind = None, True
            return False

    def _durchgehend_vollbild(self) -> bool:
        """Auch seit dem letzten Blick? War der Motor aufgehalten, kann der Desktop dazwischen gekommen und wieder verschwunden sein."""
        vorher, self._geblickt = self._geblickt, _uhr()
        return self._vollbild() and self._geblickt - vorher <= BLICK_HOECHSTENS

    def _pruefe_vollbild(self) -> bool:
        """Fünfmal je Sekunde: Darf der Puffer laufen? True, wenn sich das geändert hat.

        FFmpeg wird dafür beendet und nicht nur überhört, damit vom Desktop höchstens die Zeit bis zum nächsten Blick auf die Platte kommt."""
        nur = self._e["mitschneiden"] == "vollbild" and not self._pausiert
        if nur != self._nur_vollbild:
            self._nur_vollbild = nur
            if nur:  # was bisher mitlief, zeigt vielleicht den Desktop
                self._faellige_clips(float("inf"))
                self._vergiss_vorher()
                self._sicher = 0
                self._ruhe()
            else:
                self._wache_auf()
            return True
        if not nur:
            return False
        neueste = self._neueste(1)  # vor dem Blick, sonst wäre dazwischen vielleicht noch eines fertig geworden
        if not (self._durchgehend_vollbild() if self._ruht_seit is None else self._vollbild()):
            self._voll_seit = None
            if self._ruht_seit is None:
                self._ruhe()
                return True
            if self._vorher and _uhr() - self._ruht_seit > KURZ_WEG:
                self._faellige_clips(float("inf"))
                self._vergiss_vorher()
        elif self._ruht_seit is None:
            self._sicher = aufnahme.nummer(neueste[-1]) if neueste else 0
        elif self._voll_seit is None:
            self._voll_seit = _uhr()
        elif _uhr() - self._voll_seit >= EINGEBLENDET:
            self._wache_auf()
            return True
        return False

    def _ruhe(self) -> None:
        """Ab jetzt kommt nichts mehr in den Puffer. Eine laufende Aufnahme geht weiter."""
        if self._aufnahme is None:
            self._stoppe_prozess(2.0)
        self._ruht_seit, self._voll_seit = _uhr(), None
        self._merke_sichere()
        self._faellige_clips(float("inf"))
        if self._aufnahme is None:
            self._halte_an(behalte=True)

    def _wache_auf(self) -> None:
        if self._ruht_seit is None:
            return
        self._geruht += _uhr() - self._ruht_seit
        self._ruht_seit = self._voll_seit = None
        self._sofort()
        self._geblickt = _uhr()
        if self._prozess is None:
            return
        # Lief FFmpeg für eine Aufnahme weiter, kann das nächste Stück noch mit einem Bild vom Desktop beginnen, das im Encoder steckt.
        # Es kann auch noch gar kein Stück haben oder weit zurückliegen: `gfxcapture` füllt ein stehendes Bild erst mit der nächsten
        # Änderung auf. Deshalb zählt auch die Laufzeit, denn mehr Stücke als Sekunden gibt es nicht.
        neueste = self._neueste(1)
        self._puffer_ab = max(aufnahme.nummer(neueste[-1]) if neueste else 0, int(time.monotonic() - self._gestartet)) + 2

    def _dieselbe_quelle(self, alt: Optional[Flaeche], neu: Flaeche) -> bool:
        """Nur in anderer Größe. Bei „Aktives Fenster“ beginnt der Puffer mit einem anderen Fenster wirklich neu."""
        if alt == neu or (self._e["quelle"] if self._aufnahme is None else self._quelle_aufnahme[0]) != "fenster":
            return True
        hwnd = getattr(neu, "hwnd", 0)  # unter Linux ist nur die Stelle auf dem Bildschirm bekannt
        return bool(hwnd) and getattr(alt, "hwnd", 0) == hwnd

    def _vergiss_vorher(self) -> None:
        vorher, self._vorher = self._vorher, []
        for v in vorher:
            if v.ordner != self._ordner:
                self._verwirf(v.ordner)

    def _noch(self, v: Vorlauf, sekunden: int) -> int:
        """So viele Stücke davon reichen in die letzten `sekunden` hinein."""
        return sekunden + 1 - max(0, int(self._spielzeit() - v.ende))

    def _raeume_vorher(self) -> None:
        """Der Vorlauf schrumpft so schnell, wie der neue Puffer wächst: Zusammen brauchen sie nicht mehr Platz als sonst einer."""
        if not self._vorher:
            return
        art = self._art if self._prozess is not None else self._einstellung_art()
        # etwa das Mikrofon abgeschaltet, während gerade kein FFmpeg lief; oder der Datenträger ist voll, dann käme sonst kein neues hoch
        if any(v.art != art for v in self._vorher) or self._frei() < LUFT:
            self._faellige_clips(float("inf"))
            self._vergiss_vorher()
            return
        grenze = self._grenze() - aufnahme.belegt(self._ordner)
        bleibt = []
        for v in reversed(self._vorher):
            noch = self._noch(v, pufferlaenge(self._e.werte))
            if noch > 0 and not self._braucht_aufnahme(v.ordner):
                aufnahme.aufraeumen(v.ordner, noch - 1 - aufnahme.RESERVE_STUECKE, None, grenze)
                grenze -= aufnahme.belegt(v.ordner)
            if noch > 0 and aufnahme.stuecke(v.ordner, 1):
                bleibt.append(v)
            else:
                self._verwirf(v.ordner)
        self._vorher = bleibt[::-1]

    def _letzte_sekunden(self, laenge: int) -> list[Abschnitt]:
        """Die Stücke für einen Clip von `laenge` Sekunden (0: wie eingestellt), auch von vor einem Neustart."""
        sekunden = laenge or self._e["laenge"]
        quellen = [(v.ordner, v.ab, v.sorte, self._noch(v, sekunden)) for v in self._vorher]
        if self._ordner is not None and self._ruht_seit is None:
            quellen.append((self._ordner, self._puffer_ab, self._sorte, sekunden + 1))
        abschnitte = []
        for ordner, ab, sorte, hoechstens in quellen:
            if hoechstens <= 0:
                continue
            nah = hoechstens + 2  # das neueste kann noch leer sein; weiter zurück muss niemand sehen: Neben einer Aufnahme wären das Tausende
            alle = aufnahme.lueckenlos(aufnahme.stuecke(ordner, nah))
            teile = self._teile(ordner, max(ab, aufnahme.nummer(alle[0])), nah)[-hoechstens:] if alle else []
            if teile:
                abschnitte.append(Abschnitt(ordner, teile, sorte))
        # Nur ein angefangenes Stück ergäbe eine eigene Datei von weniger als einer Sekunde
        gruppen = [g for g in gruppiere(abschnitte) if sum(len(a.teile) for a in g) > 1]
        return [a for g in gruppen for a in g] or abschnitte

    def _stoppe_prozess(self, geduld: float = 5.0) -> None:
        prozess, self._prozess = self._prozess, None
        if prozess is not None:
            self._strom.stoppe(prozess, geduld)

    # ---- Clip und Aufnahme ----

    @staticmethod
    def _teile(ordner: Path, ab: int, hoechstens: int = 0) -> list[Path]:
        """`hoechstens`: nur so viele der neuesten ansehen; eine Aufnahme hat nach einer Stunde 3600 Stücke."""
        return [s for s in aufnahme.stuecke(ordner, hoechstens) if aufnahme.nummer(s) >= ab and s.stat().st_size > 0]

    def _faellige_fotos(self, jetzt: float) -> None:
        for foto in [f for f in self._fotos if f[0] <= jetzt]:
            self._fotos.remove(foto)
            _, zeit, programm = foto
            try:
                # auch aus der Zeit vor `_puffer_ab`: Läuft in der Pause eine Aufnahme, ist das neueste Bild trotzdem von jetzt
                ordner = self._ordner
                if self._puffer_ab == _ZU and self._aufnahme is None:  # eben kam der Desktop: lieber eine Sekunde älter
                    ordner = next((v.ordner for v in self._vorher[-1:] if self._spielzeit() - v.ende < 0.1), None)  # nur von eben, nichts Altes
                daten = aufnahme.bis_zum_neuesten_bild(self._teile(ordner, 0, 2)) if ordner else None
            except OSError:
                _log.exception("Neuestes Stück nicht lesbar")
                daten = None
            if daten is None:
                self._fehlschlag("bild", t("Gerade kommt kein neues Bild an. Versuche es gleich noch einmal."))
            else:
                self._speichere_foto(*daten, t("Bild {zeit}", zeit=zeitstempel(zeit)), programm)

    def _speichere_foto(self, daten: bytes, bilder: int, stamm: str, programm: Namensfrage) -> None:
        ordner, gesehen = self._e.ziel()

        def arbeit() -> None:
            def lege(name: str) -> Path:
                speicherplatz.verlange(ordner, gesehen, SCHWEIGT)  # vor jedem Anlauf, denn er legt den Ordner an
                return aufnahme.lege_png_ab(png, ordner, name)
            try:
                png = aufnahme.als_png(daten, bilder)
                pfad = self._benannt(lege, stamm, programm)
            except (OSError, RuntimeError, subprocess.SubprocessError) as fehler:
                _log.error("Bild nicht gespeichert: %s", fehler)
                self._fehlschlag("bild", t("Der Datenträger ist voll.") if aufnahme.ist_voll(fehler) else t("Das Bild ließ sich nicht speichern."))
                return
            self._sende("gespeichert", {"art": "bild", "pfad": str(pfad), "gedrueckt": None, "text": "", "nachgeholt": False})
        self._starte_speichern("bild", arbeit, ordner)

    def _merke_vor(self, zeit: float, laenge: int) -> None:
        """Stirbt das Programm, bevor die Stücke festgehalten sind, holt der nächste Start das nach (`_halte_vorgemerkte_fest`)."""
        try:
            abschnitte = self._letzte_sekunden(laenge)
            if sum(len(a.teile) for a in abschnitte) < 2:
                return  # aus einem einzigen, angefangenen Stück würde vielleicht nichts
            for nummer, a in enumerate(nummeriere(abschnitte)):
                self._schreibe_marke(a.ordner, aufnahme.nummer(a.teile[0]), zeit, nummer, a.sorte, self._vormerkung(zeit), art="clip", programm="",
                                     teil=a.teil, teile=a.von, bis=aufnahme.nummer(a.teile[-1]) + 1)  # so weit kommt FFmpeg in `CLIP_WARTEN` noch
        except OSError:
            _log.warning("Clip nicht gleich vorgemerkt", exc_info=True)

    @staticmethod
    def _vormerkung(zeit: float) -> str:
        return f"{VORMERK}{zeit!r}.json"

    def _loese_vormerkung(self, zeit: float, ziele: Optional[dict[Path, Path]] = None) -> None:
        """Jede Marke zieht in einem Zug zu den festgehaltenen Stücken um, sonst gäbe es nach einem Absturz zwei Clips oder keinen.
        Ohne Ziel verschwindet sie."""
        for ordner in [v.ordner for v in self._vorher] + ([self._ordner] if self._ordner is not None else []):
            vormerkung = ordner / self._vormerkung(zeit)
            try:
                if ziele and ordner in ziele:
                    _versetze(vormerkung, ziele[ordner] / MARKE)
                elif vormerkung.exists():
                    _versetze(vormerkung, ordner / "erledigt")  # Umbenennen und Löschen scheitern an denselben Dingen, `_versetze` wartet
            except FileNotFoundError:
                pass  # sie ließ sich nicht schreiben
            except OSError:
                _log.exception("Die Vormerkung bleibt liegen: %s", vormerkung)

    def _faellige_clips(self, jetzt: float) -> None:
        """Die Clips und Bilder, deren Zeit gekommen ist; mit „unendlich“ alle, bevor der Puffer verschwindet."""
        self._faellige_fotos(jetzt)
        while self._clips and self._clips[0][0] <= jetzt:
            _, gedrueckt, zeit, programm, laenge = self._clips.pop(0)
            fest: list[Abschnitt] = []
            ziele: dict[Path, Path] = {}
            try:
                abschnitte = self._letzte_sekunden(laenge)
                grund = "" if abschnitte else t("Der Puffer ist noch leer.") if self._ruht_seit is None else t(KEIN_VOLLBILD)
                if abschnitte and self._zu_viel_wartet():
                    grund = t("Dieser Clip wurde nicht gespeichert: Es warten schon zu viele auf deinen Clip-Ordner. "
                              "Schließe das Laufwerk wieder an oder wähle einen anderen Clip-Ordner.")
                if not grund:
                    ziele = {a.ordner: self._neuer_ordner("sichern-") for a in abschnitte}
                    fest = [replace(a, ordner=ziele[a.ordner], teile=aufnahme.festhalten(a.teile, ziele[a.ordner])) for a in nummeriere(abschnitte)]
            except OSError as fehler:
                for ziel in ziele.values():
                    shutil.rmtree(ziel, ignore_errors=True)
                grund = t("Der Clip konnte nicht gesichert werden: {fehler}", fehler=fehler.strerror)
            if grund:
                self._loese_vormerkung(zeit)
                self._fehlschlag("clip", grund)
                continue
            self._loese_vormerkung(zeit, ziele)
            for nummer, a in enumerate(fest):
                try:  # die Marke lässt den nächsten Start es erneut versuchen, auch wenn das Programm mitten im Speichern endet
                    self._schreibe_marke(a.ordner, 0, zeit, nummer, a.sorte, art="clip", programm=programm(), teil=a.teil, teile=a.von)
                except OSError:
                    _log.exception("Clip nicht zum Nachholen vorgemerkt")
            self._speichere_abschnitte("clip", zeit, fest, programm, gedrueckt=gedrueckt)

    def _zu_viel_wartet(self) -> bool:
        """Solange der Clip-Ordner fehlt, verschwindet aus dem Puffer nichts. Irgendwann muss deshalb Schluss sein.

        Es zählt jeder ungespeicherte Clip, auch einer, der hängt oder aus einem anderen Grund scheiterte."""
        groessen = {}
        for stueck in (s for o in self._puffer.glob("sichern-*") for s in aufnahme.stuecke(o)):
            try:
                stand = os.stat(stueck)
            except OSError:
                continue  # eben doch gespeichert
            groessen[stand.st_dev, stand.st_ino] = stand.st_size  # mehrere Clips teilen sich dasselbe Stück
        return sum(groessen.values()) >= WARTEN_HOECHSTENS or (
            any(w.art == "clip" for w in list(self._offen)) and self._frei() < MINDEST_FREI)

    def _frei(self) -> int:
        return shutil.disk_usage(self._puffer).free

    def _grenze(self) -> int:
        """Lange Clips in hoher Qualität brauchen mehr als 2 GB; das bekommt der Puffer nur, wenn genug Platz frei bleibt."""
        soll = aufnahme.puffergrenze(pufferlaenge(self._e.werte), self._e["qualitaet"])
        if soll <= aufnahme.GRENZE_BYTES:
            return aufnahme.GRENZE_BYTES
        return max(aufnahme.GRENZE_BYTES, min(soll, aufnahme.belegt(self._ordner) + self._frei() - MINDEST_FREI))

    def _pruefe_laenge(self) -> None:
        """Sagt einmal Bescheid, wenn der Platz nicht für die eingestellte Länge reicht."""
        assert self._ordner is not None
        sekunden = len(aufnahme.stuecke(self._ordner)) - 1
        if self._knapp or sekunden >= pufferlaenge(self._e.werte):
            return
        self._knapp = True
        self._sende("hinweis", {"text": t("Wenig Speicherplatz: Der Puffer reicht gerade nur für etwa {sekunden} Sekunden.", sekunden=sekunden)})

    def _beginne_aufnahme(self) -> None:
        if self._frei() < MINDEST_FREI:
            self._fehlschlag("aufnahme", t("Für eine Aufnahme müssen auf dem Datenträger des Puffers mindestens 2 GB frei sein. Mach dort Platz und versuche es noch einmal."))
            return
        if self._pruefe_ffmpeg():
            self._fehlschlag("aufnahme", t(OHNE_FFMPEG))
            return
        if self._prozess is None:
            quelle = None if self._strom.gesperrt() else self._quelle()
            if quelle is None or not self._starte_ffmpeg(quelle):
                self._fehlschlag("aufnahme", t("Gerade gibt es nichts aufzunehmen."))
                return
        assert self._ordner is not None
        teile = aufnahme.stuecke(self._ordner)
        ab, zeit = aufnahme.nummer(teile[-1]) if teile else 0, time.time()
        try:
            self._markiere(self._ordner, ab, zeit)
        except OSError as fehler:
            self._fehlschlag("aufnahme", t("Die Aufnahme konnte nicht beginnen: {fehler}", fehler=fehler.strerror))
            return
        self._aufnahme, self._ab = zeit, ab
        self._quelle_aufnahme = self._e["quelle"], self._e["bereich"]

    def _markiere(self, ordner: Path, ab: int, zeit: float) -> None:
        """Nach einem Absturz findet der nächste Start damit alle Abschnitte einer Aufnahme und ihre Reihenfolge."""
        self._ablage, self._naechstes = self._neuer_ordner("aufnahme-"), ab
        self._schreibe_marke(ordner, ab, zeit, len(self._abschnitte), self._sorte, ablage=self._ablage.name)

    def _lagere_aus(self) -> None:
        """Was der Puffer nicht mehr braucht, zieht schon während der Aufnahme in deren eigenen Ordner um, jede Sekunde ein Stück.

        Am Ende alle auf einmal festzuhalten und zu löschen, hielt den Motor nach acht Stunden sekundenlang an. Umbenannt wird in einem
        Zug: Auch nach einem Absturz liegt jedes Stück an genau einem Ort, und die Marke im Puffer nennt den anderen."""
        neueste = self._neueste(1)
        if self._aufnahme is None or self._ab is None or self._ordner is None or self._ablage is None or not neueste:
            return
        bis = min(aufnahme.nummer(neueste[-1]) - pufferlaenge(self._e.werte) - aufnahme.RESERVE_STUECKE, self._naechstes + aufnahme.JE_RUNDE)
        if bis <= self._naechstes:
            return
        try:
            if not (self._ablage / MARKE).exists():  # eine eigene, falls die andere fehlt oder unlesbar ist
                self._ablage.mkdir(exist_ok=True)
                self._schreibe_marke(self._ablage, self._ab, self._aufnahme, len(self._abschnitte), self._sorte)
        except OSError:
            _log.warning("Kein eigener Ordner für die Aufnahme, ihre Stücke bleiben im Puffer", exc_info=True)
            self._ablage = None
            return
        for nummer in range(self._naechstes, bis):
            name = aufnahme.stueckname(nummer)
            try:
                os.replace(self._ordner / name, self._ablage / name)
            except OSError:
                pass  # unter Windows sieht es gerade jemand an: Dann bleibt es bis zum Ende der Aufnahme liegen und zählt trotzdem mit
        self._naechstes = bis
        self._liste = [s for s in self._liste if aufnahme.nummer(s) >= bis]  # sonst zählte die Anzeige sie nach einer längeren Clip-Länge mit

    def _nimm_ablage(self) -> Optional[Path]:
        """Der Ordner, in dem schon Stücke des Abschnitts liegen, der gerade endet."""
        ablage, self._ablage = self._ablage, None
        return ablage if ablage is not None and ablage.is_dir() else None

    @staticmethod
    def _schreibe_marke(ordner: Path, ab: int, zeit: float, nummer: int, sorte: str, name: str = MARKE, **mehr: Any) -> None:
        """Erst daneben: Bricht das Schreiben ab, steht dort sonst eine leere, und aus dem Clip würde eine Aufnahme mit dem ganzen Puffer."""
        neu = ordner / "marke.neu"
        neu.write_text(json.dumps({"ab": ab, "zeit": zeit, "nummer": nummer, "sorte": sorte, **mehr}), "utf-8")
        _versetze(neu, ordner / name)

    def _beende_aufnahme(self) -> None:
        """Speichert alles, was seit dem Beginn aufgenommen wurde, auch vor Unterbrechungen."""
        if self._aufnahme is None:
            return
        zeit, ab, ordner = self._aufnahme, self._ab, self._ordner
        if ab is not None and ordner is not None:
            teile, ablage = self._teile(ordner, ab), self._nimm_ablage()  # im Puffer liegen nur noch die letzten
            ziel = ablage or self._neuer_ordner("aufnahme-")
            try:
                if teile or ablage:
                    fest = aufnahme.festhalten(teile, ziel)
                    self._nimm_marke(ordner, ziel, ab, zeit)
                    self._abschnitte.append(Abschnitt(ziel, fest, self._sorte, ablage=ablage))
                else:
                    (ordner / MARKE).unlink(missing_ok=True)
            except OSError:
                _log.exception("Stücke nicht festzuhalten, der Puffer beginnt neu")
                if ablage is None:  # sonst liegt darin die Aufnahme; was schon festgehalten war, zählt nicht doppelt (`vollstaendig`)
                    shutil.rmtree(ziel, ignore_errors=True)
                self._faellige_clips(float("inf"))
                self._stoppe_prozess()
                teile = self._teile(ordner, ab)
                if teile or ablage:
                    self._abschnitte.append(Abschnitt(ordner, teile, self._sorte, ablage=ablage))  # samt Marke, wie bei einer Unterbrechung
                    self._ordner = None
                self._halte_an()
        abschnitte, self._abschnitte = [self._trenne(a) for a in self._abschnitte], []
        self._aufnahme, self._ab, self._fenster, self._unterbrochen = None, None, None, False
        if abschnitte:
            self._speichere_abschnitte("aufnahme", zeit, abschnitte, self._programm)
        else:
            self._fehlschlag("aufnahme", t("Die Aufnahme ist leer und wurde nicht gespeichert."))

    def _nimm_marke(self, ordner: Path, ziel: Path, ab: int, zeit: float) -> None:
        """In einem Zug: Mit zweien wäre dasselbe nach einem Absturz doppelt da, ohne eine verloren."""
        try:
            _versetze(ordner / MARKE, ziel / MARKE)
        except FileNotFoundError:  # sie ließ sich beim Fortsetzen nicht schreiben
            self._schreibe_marke(ziel, ab, zeit, len(self._abschnitte), self._sorte)

    def _trenne(self, a: Abschnitt) -> Abschnitt:
        """Gehört ein Abschnitt der Aufnahme auch zu den letzten Sekunden, braucht ihn der nächste Clip noch.

        Das Speichern löscht seinen Ordner in einem anderen Thread, deshalb bekommt es einen eigenen."""
        if all(v.ordner != a.ordner for v in self._vorher):
            return a
        ziel = a.ablage or self._neuer_ordner("aufnahme-")
        try:
            fest = aufnahme.festhalten(a.teile, ziel)
            _versetze(a.ordner / MARKE, ziel / MARKE)
        except OSError:
            _log.warning("Der nächste Clip beginnt erst nach der Unterbrechung", exc_info=True)
            if a.ablage is None:
                shutil.rmtree(ziel, ignore_errors=True)
            self._vorher = [v for v in self._vorher if v.ordner != a.ordner]
            return a
        return Abschnitt(ziel, fest, a.sorte, ablage=a.ablage)

    def _speichere_abschnitte(self, art: str, zeit: float, abschnitte: list[Abschnitt], programm: Namensfrage,
                              gerettet: bool = False, gedrueckt: Optional[float] = None) -> None:
        """Ein Clip, solange die Abschnitte zusammenpassen, sonst mehrere mit Nummern."""
        gruppen = gruppiere(abschnitte)
        for nummer, gruppe in enumerate(gruppen, 1):
            anzahl = gruppe[0].von or len(gruppen)  # ein geretteter Clip, von dem ein Teil schon gespeichert ist, zählt weiter wie vorher
            teile: list[Path] = []
            naehte = []
            for a in gruppe:
                naehte.append(len(teile))
                teile += a.teile
            teil, satz = (gruppe[0].teil or nummer) if anzahl > 1 else 0, ""
            if teil:
                satz = warum_geteilt(gruppen, teil, anzahl)
            stamm = clipname(zeitstempel(zeit), teil) if art == "clip" else aufnahmename(zeitstempel(zeit), teil, gerettet)
            quellen = list(dict.fromkeys(o for a in gruppe for o in (a.ablage, a.ordner) if o is not None))
            self._speichere(art, teile, quellen, stamm, gedrueckt, programm, naehte[1:], satz, gerettet,
                            zeitstempel(zeit), [a.ablage for a in gruppe])

    @staticmethod
    def _benannt(speichere: Callable[[str], Path], stamm: str, programm: Namensfrage) -> Path:
        """Mit dem Programmnamen, wenn er schon bekannt ist. Daran darf das Speichern nicht scheitern."""
        name = programm()
        if name:
            try:
                return speichere(mit_programm(name, stamm))
            except (OSError, RuntimeError) as fehler:
                if aufnahme.ist_voll(fehler) or aufnahme.ist_zu_gross(fehler):
                    raise
                _log.warning("Speichern mit Programmname gescheitert, jetzt ohne", exc_info=True)
        return speichere(stamm)

    def _speichere(self, art: str, teile: list[Path], quellen: list[Path], stamm: str, gedrueckt: Optional[float],
                   programm: Namensfrage = ohne_programm, naehte: Sequence[int] = (), satz: str = "", gerettet: bool = False,
                   stempel: str = "", ablagen: Sequence[Optional[Path]] = ()) -> None:
        """Fügt in einem eigenen Thread zusammen; nur nach Erfolg verschwinden die Stücke. Fehlt Platz oder Ordner, wartet es in `_offen`.

        Jeder Ordner in `quellen` hat eine Marke: Auch nach einem Absturz geht nichts verloren. `satz` geht mit der Meldung mit.
        `ablagen`: siehe `vollstaendig`."""
        (ordner, gesehen), neu = self._e.ziel(), True
        gesagt = gescheitert_vorher = False
        gesagt_fuer: Optional[Path] = None  # in einem anderen Clip-Ordner ist es ein anderes Hindernis, und davon weiß der Nutzer noch nichts
        zu_gross_fuer: Optional[Path] = None  # dieser Clip-Ordner nimmt keine so große Datei; dort alle zehn Sekunden 4 GB zu schreiben, hilft nicht

        def starte() -> None:
            nonlocal ordner, gesehen
            ordner, gesehen = self._e.ziel()  # seit dem Tastendruck kann es ein anderer sein
            self._starte_speichern(art, arbeit, ordner)

        def noch_einmal() -> None:
            nonlocal neu
            neu = False
            starte()

        def arbeit() -> None:
            menge = anlaeufe = 0
            alle, stellen, ich, beginn = teile, naehte, threading.get_ident(), time.monotonic()

            def melde(getan: int) -> None:
                if art == "aufnahme":
                    self._fortschritt[ich] = beginn, menge, getan

            def fuege(name: str) -> Path:
                nonlocal anlaeufe
                anlaeufe += 1
                if anlaeufe > 1:  # Verschwand das Laufwerk eben mitten im Schreiben, legte dieser Anlauf den Ordner woanders neu an
                    speicherplatz.verlange(ordner, gesehen, SCHWEIGT)
                return aufnahme.zusammenfuegen(alle, ordner, name, stellen, melde)
            try:
                alle, stellen = vollstaendig(teile, naehte, ablagen)
                menge = sum(s.stat().st_size for s in alle)
                if ordner == zu_gross_fuer:
                    raise OSError(errno.EFBIG, os.strerror(errno.EFBIG))
                speicherplatz.verlange(ordner, gesehen, SCHWEIGT)
                if not neu and not speicherplatz.beschreibbar(ordner):
                    raise OSError(errno.ENODEV, os.strerror(errno.ENODEV))  # immer noch: FFmpeg gar nicht erst bemühen
                platz = speicherplatz.lies(ordner)
                if platz is not None and platz.frei < menge + (0 if neu else LUFT):
                    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))  # gar nicht erst anfangen: Der Rest reicht noch dem Puffer
                melde(0)
                pfad = self._benannt(fuege, stamm, programm)
                if gerettet or not neu or anlaeufe > 1:
                    pfad = ohne_doppel(pfad, stempel, self._fertig)
            except (OSError, RuntimeError) as fehler:
                gescheitert(fehler, menge)
                return
            finally:
                self._fortschritt.pop(ich, None)
            zettel = self._notiere(quellen) if len(quellen) > 1 else None
            for quelle in quellen:
                try:
                    (quelle / MARKE).unlink(missing_ok=True)  # ab hier gilt sie als gespeichert, auch wenn das Löschen hängt
                except OSError:  # unter Windows hält sie gerade jemand fest; gleich verschwindet sie mit dem Ordner
                    _log.warning("Die Marke bleibt vorerst liegen: %s", quelle)
            self._fertig.add(pfad)
            nachgeholt = gerettet or gesagt  # wer nichts vom Warten weiß, bekommt den Clip wie immer
            if nachgeholt:
                self._nachgeholt.append(pfad)
            self._sende("gespeichert", {"art": art, "pfad": str(pfad), "gedrueckt": gedrueckt, "text": satz, "nachgeholt": nachgeholt})
            for quelle in quellen:
                _loesche(quelle)
            if zettel is not None and not any(q.exists() for q in quellen):
                zettel.unlink(missing_ok=True)
            self._nachsehen_um = 0.0  # es geht wieder: Was sonst noch wartet, kommt gleich dran

        def gescheitert(fehler: Exception, menge: int) -> None:
            nonlocal gesagt, gesagt_fuer, gescheitert_vorher, zu_gross_fuer
            if aufnahme.ist_zu_gross(fehler):
                if ordner != zu_gross_fuer:
                    zu_gross_fuer, gesagt_fuer, gesagt = ordner, ordner, True
                    _log.error("Zu groß für das Dateisystem des Clip-Ordners: %s wartet in %s", art, ", ".join(map(str, quellen)))
                    self._fehlschlag(art, t(
                        "Die Aufnahme ist zu groß für das Laufwerk deines Clip-Ordners. Manche USB-Sticks nehmen höchstens 4 GB je Datei. "
                        "Sie ist sicher und wird gespeichert, sobald du einen Clip-Ordner auf einem anderen Laufwerk wählst."))
                self._offen.append(Wartend(art, quellen, noch_einmal))
                return
            voll = aufnahme.ist_voll(fehler)
            if voll or not self._ordner_da(ordner, gesehen):
                if ordner != gesagt_fuer:
                    gesagt_fuer, gesagt = ordner, True
                    _log.error("Clip-Ordner %s: %s wartet in %s", "voll" if voll else f"nicht erreichbar ({fehler})", art, ", ".join(map(str, quellen)))
                    if voll:
                        self._melde_voll(art, menge, gerettet)
                    elif self._nur_lesbar(ordner, gesehen):
                        self._melde_nur_lesbar(art, gerettet)
                    else:
                        self._melde_nicht_da(art, gerettet)
                self._offen.append(Wartend(art, quellen, noch_einmal, voll))
                return
            _log.error("Speichern gescheitert: %s", fehler)
            if not gescheitert_vorher:  # vielleicht war das Laufwerk nur kurz weg oder jemand räumte gerade den Ordner um
                gescheitert_vorher = True
                self._offen.append(Wartend(art, quellen, noch_einmal))
                return
            grund = fehler.args[0] if isinstance(fehler, RuntimeError) else str(fehler)
            if art == "clip":
                self._fehlschlag(art, t("Der Clip konnte nicht gespeichert werden ({fehler}). "
                                        "Der nächste Programmstart versucht es noch einmal.", fehler=grund))
            else:
                self._fehlschlag(art, t("Die Aufnahme konnte nicht gespeichert werden ({fehler}). Die Stücke liegen in {ordner}",
                                        fehler=grund, ordner=", ".join(map(str, quellen))))

        if gerettet:  # nacheinander: Nach Tagen ohne Laufwerk können es viele sein
            self._offen.append(Wartend(art, quellen, starte))
        else:
            starte()

    @staticmethod
    def _ordner_da(ordner: Path, gesehen: str) -> bool:
        return (speicherplatz.antwortet(ordner, SCHWEIGT) and not speicherplatz.fehlt(ordner, gesehen)
                and speicherplatz.beschreibbar(ordner))

    @staticmethod
    def _nur_lesbar(ordner: Path, gesehen: str) -> bool:
        """Ist der Ordner da, oder wenigstens der darüber, und erlaubt nur das Schreiben nicht? Anders als `beschreibbar` unterscheidet das
        die Gründe."""
        if not speicherplatz.antwortet(ordner, SCHWEIGT) or speicherplatz.fehlt(ordner, gesehen):
            return False
        probe = ordner / f".{uuid.uuid4().hex}.teil"
        try:
            lege_clipordner(ordner)  # beim ersten Clip gibt es ihn noch nicht, und schon das Anlegen kann verboten sein
            probe.touch(exist_ok=False)
            probe.unlink()
        except FileNotFoundError:  # so meldet Windows etwa einen zu langen Pfad; auch da hilft nur ein anderer Ordner
            return os.path.isdir(ordner) or os.path.isdir(ordner.parent)  # `Path.is_dir` wirft, wenn das Netzlaufwerk eben wegging
        except OSError as fehler:
            return fehler.errno in (errno.EACCES, errno.EPERM, errno.EROFS)
        return False

    def _melde_nur_lesbar(self, art: str, gerettet: bool) -> None:
        if gerettet:
            self._hinweis_rettung("gesperrt", t(
                "In deinem Clip-Ordner darf Clipsel nicht schreiben. Was noch nicht gespeichert ist, wartet sicher im Puffer auf diesem "
                "Computer. Erlaube dort das Schreiben oder wähle in den Einstellungen einen anderen Clip-Ordner."))
            return
        self._fehlschlag(art, t(
            "In deinem Clip-Ordner darf Clipsel nicht schreiben. Der Clip ist sicher und wird von selbst gespeichert, sobald du dort "
            "das Schreiben erlaubst oder in den Einstellungen einen anderen Clip-Ordner wählst.") if art == "clip" else t(
            "In deinem Clip-Ordner darf Clipsel nicht schreiben. Die Aufnahme ist sicher und wird von selbst gespeichert, sobald du dort "
            "das Schreiben erlaubst oder in den Einstellungen einen anderen Clip-Ordner wählst."))

    def _hinweis_rettung(self, grund: object, text: str) -> None:
        if grund not in self._rettung_gesagt:
            self._rettung_gesagt.add(grund)
            self._sende("hinweis", {"text": text})

    def _melde_voll(self, art: str, menge: int, gerettet: bool) -> None:
        if gerettet:
            self._hinweis_rettung(True, t(
                "In deinem Clip-Ordner ist zu wenig Platz. Was noch nicht gespeichert ist, wartet sicher im Puffer auf diesem Computer und "
                "folgt von selbst, sobald dort mehr frei ist. Du kannst auch einen anderen Clip-Ordner wählen."))
            return
        platz = speicherplatz.in_gb(menge + LUFT)
        self._fehlschlag(art, t(
            "Der Clip passt nicht mehr in deinen Clip-Ordner. Er ist sicher und wird von selbst gespeichert, sobald "
            "dort etwa {platz} frei sind. Du kannst auch einen anderen Clip-Ordner wählen.", platz=platz) if art == "clip" else t(
            "Die Aufnahme passt nicht mehr in deinen Clip-Ordner. Sie ist sicher und wird von selbst gespeichert, sobald "
            "dort etwa {platz} frei sind. Du kannst auch einen anderen Clip-Ordner wählen.", platz=platz))

    def _melde_nicht_da(self, art: str, gerettet: bool) -> None:
        if gerettet:
            self._hinweis_rettung(False, t(
                "Dein Clip-Ordner ist gerade nicht erreichbar. Was noch nicht gespeichert ist, wartet sicher im Puffer auf diesem "
                "Computer und folgt von selbst, sobald der Ordner wieder da ist."))
            return
        self._fehlschlag(art, t(
            "Dein Clip-Ordner ist gerade nicht erreichbar. Der Clip wartet sicher im Puffer auf diesem Computer und wird von selbst "
            "gespeichert, sobald der Ordner wieder da ist.") if art == "clip" else t(
            "Dein Clip-Ordner ist gerade nicht erreichbar. Die Aufnahme wartet sicher im Puffer auf diesem Computer und wird von selbst "
            "gespeichert, sobald der Ordner wieder da ist."))

    def _starte_speichern(self, art: str, arbeit: Callable[[], None], ordner: Path) -> None:
        self._speicher = {s: o for s, o in self._speicher.items() if s.is_alive()}
        thread = threading.Thread(target=arbeit, name=f"speichern-{art}")
        thread.start()
        self._speicher[thread] = ordner

    def _hole_nach(self, jetzt: float) -> None:
        """Was auf den Clip-Ordner wartet, eins nach dem anderen. Fehlte der Platz, dann nicht neben einer Aufnahme, die ihn auch braucht."""
        if any(s.is_alive() and o == self._e.ordner() for s, o in self._speicher.items()):
            return
        dran = None if jetzt < self._nachsehen_um else next((w for w in self._offen if self._aufnahme is None or not w.voll), None)
        if dran is not None:
            self._nachsehen_um = jetzt + NACHHOLEN
            self._offen.remove(dran)
            dran.versuche()
        elif self._nachgeholt:  # erst jetzt, eine Meldung für alle
            anzahl = len(self._nachgeholt)
            del self._nachgeholt[:anzahl]
            self._sende("nachgeholt", {"anzahl": anzahl})

    # ---- Meldungen ----

    def _sende(self, ereignis: str, daten: dict[str, Any]) -> None:
        try:
            self._melde(ereignis, daten)
        except Exception:  # fremder Rückruf
            _log.exception("melde(%s) ist gescheitert", ereignis)

    def _fehlschlag(self, art: str, text: str) -> None:
        self._sende("gescheitert", {"art": art, "text": text})

    def _zustand(self) -> dict[str, Any]:
        soll = pufferlaenge(self._e.werte)
        teile = [s for s in self._neueste(soll + 2) if aufnahme.nummer(s) >= self._puffer_ab]
        while teile and not teile[-1].stat().st_size:
            teile.pop()  # eben begonnen. Nur hinten nachsehen: Bei 5 Minuten wären es sonst 1500 Dateifragen in der Sekunde
        text, gefuellt, ruht = "", 0, self._ruht_seit is not None
        if self._pausiert:  # zuerst: Sonst böte die Seite auch ohne FFmpeg nur „pausieren“ an, nie „fortsetzen“
            puffer = "pausiert"
        elif self._ohne_ffmpeg:
            puffer, text = "fehler", t(OHNE_FFMPEG)
        elif self._gesperrt and self._prozess is None:
            puffer, text = "wartet", t("Windows zeigt gerade den gesperrten Bildschirm oder eine Sicherheitsabfrage.")
        elif ruht:
            puffer, text = "wartet", t("Wartet auf Vollbild")
        elif self._gescheitert:
            puffer, text = "fehler", t("Die Aufnahme lässt sich nicht starten. Neuer Versuch alle 30 Sekunden.")
        elif self._prozess is None and self._fehlstarts == 0:
            puffer, text = "wartet", t("Warte auf etwas zum Aufnehmen.")
        elif not teile:
            puffer = "startet"
        else:
            puffer = "laeuft"
            gefuellt = min(len(teile) - 1, soll)
        f = self._flaeche if self._prozess is not None else None
        return {"puffer": puffer, "text": text, "gefuellt": gefuellt, "ruht": ruht,
                "stockt": self._unterbrochen or (self._prozess is not None and self._stand > 0 and self._ohne >= STOCKT_NACH),
                "aufnahme_seit": self._aufnahme, "speichert": self._speichert(),
                "flaeche": [f.x, f.y, f.breite, f.hoehe] if f else None,
                **({"ohne_ffmpeg": True} if self._ohne_ffmpeg and not self._pausiert else {})}  # dann hilft kein Knopf zu den Einstellungen

    def _speichert(self) -> Optional[int]:
        """Wie weit das Zusammenfügen langer Aufnahmen ist, in Prozent; None, solange keines länger dauert."""
        jetzt = time.monotonic()
        laeuft = [(menge, getan) for beginn, menge, getan in list(self._fortschritt.values()) if jetzt - beginn >= FORTSCHRITT_AB]
        return min(99, 100 * sum(getan for _, getan in laeuft) // max(1, sum(menge for menge, _ in laeuft))) if laeuft else None

    def _berichte(self) -> None:
        neu, alt, jetzt = self._zustand(), self._gemeldet, time.monotonic()
        if neu == alt:
            return
        zahlen = {"gefuellt": 0, "speichert": neu["speichert"] is None}  # die laufen nur mit
        if alt is not None and {**alt, **zahlen, "speichert": alt["speichert"] is None} == {**neu, **zahlen} and jetzt - self._gemeldet_um < 1.0:
            return
        self._gemeldet, self._gemeldet_um = neu, jetzt
        self._sende("zustand", neu)
