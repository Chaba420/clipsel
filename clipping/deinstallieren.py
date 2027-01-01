"""„Clipsel deinstallieren“ mit dem .deb: das Paket entfernen lassen und danach aufräumen. Clips fasst hier niemand an. Die Rückfrage
benutzt auch Windows, den Rest macht dort `windows/deinstallieren.py`.

Das Passwort fragt das System (`pkexec`), der Befehl steht fest in `BEFEHL`. Gelöscht wird erst, wenn die Programmdateien wirklich weg
sind, und nur, was Clipsel selbst angelegt hat. Python und FFmpeg bleiben installiert, alles Eigene ist beim Start geladen.
"""
from __future__ import annotations

import json
import logging
import os
import re
import stat
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from . import linuxstart, pfade, speicherplatz
from .aufnahme import stuecke
from .motor import MARKE, VORMERK, VORSAETZE, ZETTEL
from .sprache import Satz, t
from .umwandler import TON, VIDEO

ORT = Path("/usr/share/clipsel")  # nur von hier: Aus einem bloß entpackten Paket träfe der Befehl das installierte
# `--no-purge` und `--no-auto-remove` auch gegen eine andere Vorgabe in apt.conf. Ohne grafische Frage nach dem Passwort soll keine im
# Terminal warten, die niemand sieht
BEFEHL = ("/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/apt-get", "--assume-yes", "--no-purge", "--no-auto-remove", "remove", "clipsel")
SELBST = "sudo apt remove clipsel"
SAETZE = {
    "fehlt": Satz("Clipsel kann hier nicht nach deinem Passwort fragen, weil das Programm „pkexec“ fehlt. Es ist nichts geändert."),
    "verboten": Satz("Dein System hat das Entfernen nicht erlaubt, zum Beispiel weil das Passwort nicht stimmte. Es ist nichts geändert."),
    "gescheitert": Satz("Das Entfernen ging nicht. Vielleicht wird gerade etwas anderes installiert oder aktualisiert. Warte, bis das fertig ist, "
                        "und versuche es noch einmal."),
}
_BLEIBT = {f".{endung}" for endung in (*VIDEO, *TON, "png")}  # so heißen Clips, Bilder und Umgewandeltes, auch aus einem früheren Clip-Ordner
_BILD = re.compile(r"[0-9a-f]{24}\.(jpg|\d+\.teil)")
_EINSTELLUNG = re.compile(r"(einstellungen|sterne)\.(json|teil|defekt\d*\.json)")
# Was WebKit in seinem Ordner anlegt, je nach Fassung
_WEB = ("cache", "databases", "deviceidhashsalts", "hsts-storage.sqlite", "hsts-storage.sqlite-shm", "hsts-storage.sqlite-wal", "indexeddb", "itp",
        "localstorage", "mediakeys", "serviceworkers", "storage")
_log = logging.getLogger(__name__)


def moeglich() -> bool:
    """Nicht in Proben: Sie dürfen das installierte Clipsel nicht anfassen."""
    return linuxstart.aus_paket() and linuxstart.WURZEL == ORT and not os.environ.get("CLIPSEL_ORDNER")


def _ist_weg() -> bool:
    """Das allein zählt, nicht, was apt zurückgibt: Es kann auch nach dem Entfernen noch an etwas anderem scheitern."""
    return not (os.path.lexists(linuxstart.WURZEL / "clipping" / "__init__.py") or os.path.lexists(linuxstart.WURZEL.parents[1] / "bin" / "clipsel"))


def entferne() -> str:
    """„weg“, „abgebrochen“ oder ein Schlüssel aus `SAETZE`. Wartet auf das Passwort, also nie im Hauptthread."""
    if not moeglich():
        return "gescheitert"
    if not os.access(BEFEHL[0], os.X_OK):
        return "fehlt"
    try:
        with tempfile.TemporaryFile() as meldungen:
            # Eigene Sitzung: Strg+C im Terminal, aus dem Clipsel kommt, träfe sonst auch apt mitten in der Arbeit
            code = subprocess.run(BEFEHL, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=meldungen, cwd="/",
                                  start_new_session=True).returncode
            meldungen.seek(0)
            text = meldungen.read().decode("utf-8", "replace").strip()
    except OSError:
        _log.exception("Das Paket ließ sich nicht entfernen")
        return "gescheitert"
    if _ist_weg():
        return "weg"
    _log.warning("Das Paket ist noch da, Code %s: %s", code, text[-2000:])
    return {126: "abgebrochen", 127: "verboten"}.get(code, "gescheitert")  # so steht es in pkexec(1)


# ---- Aufräumen ----

def _ist_ordner(pfad: Path) -> bool:
    """Ein Ordner und kein Verweis woandershin."""
    try:
        return stat.S_ISDIR(os.lstat(pfad).st_mode)
    except OSError:
        return False


def ungespeichert(puffer: Path) -> dict[tuple[float, str], set[Path]]:
    """Je Clip oder Aufnahme, was im Puffer noch auf das Speichern wartet: (Zeit, Art) und die Ordner. Liest dieselben Marken wie
    `Motor._beginne`, im Zweifel zählt etwas als ungespeichert."""
    try:
        alle = [o for o in puffer.iterdir() if o.name.startswith(VORSAETZE) and _ist_ordner(o)]
        zettel = list(puffer.glob(ZETTEL + "*.json"))
    except FileNotFoundError:
        return {}
    erledigt = {name for z in zettel for name in _lies_json(z, list) if isinstance(name, str)}
    offen: dict[tuple[float, str], set[Path]] = {}
    for ordner in alle:
        if ordner.name in erledigt:
            continue
        for marke in (*ordner.glob(MARKE), *ordner.glob(VORMERK + "*.json")):
            daten, teile = _lies_json(marke, dict), {ordner}
            teile |= {o for o in alle if o.name == daten.get("ablage")}
            if any(_hat_inhalt(s) for o in teile for s in stuecke(o)):
                zeit = daten.get("zeit")
                schluessel = (float(zeit) if isinstance(zeit, (int, float)) else marke.stat().st_mtime, str(daten.get("art", "aufnahme")))
                offen.setdefault(schluessel, set()).update(teile)
    return offen


def _hat_inhalt(datei: Path) -> bool:
    try:
        return datei.stat().st_size > 0
    except FileNotFoundError:  # der Motor löscht dauernd alte Stücke
        return False


def _lies_json(datei: Path, art: type) -> Any:
    try:
        daten = json.loads(datei.read_text("utf-8"))
    except (OSError, ValueError, RecursionError):
        daten = None
    return daten if isinstance(daten, art) else art()


class _Besen:
    """Löscht, ohne je zu werfen. Der Clip-Ordner, Verweise, andere Laufwerke und alles, was wie ein Clip heißt, bleiben."""

    def __init__(self, clipordner: Path) -> None:
        self._clips: Optional[tuple[int, int]] = None
        if speicherplatz.antwortet(clipordner, 5.0):  # ein Laufwerk, das schweigt, liegt nicht bei den Zwischendaten
            try:
                s = os.stat(clipordner)
                self._clips = s.st_dev, s.st_ino
            except OSError:
                pass  # es gibt ihn nicht

    def datei(self, pfad: Path) -> None:
        try:
            s = os.lstat(pfad)
            if stat.S_ISREG(s.st_mode) and pfad.suffix.lower() not in _BLEIBT:
                os.unlink(pfad)
        except FileNotFoundError:
            pass
        except OSError as fehler:
            _log.warning("Bleibt liegen: %s", fehler)

    def ordner(self, pfad: Path) -> None:
        """Mit allem darin."""
        try:
            s = os.lstat(pfad)
            if not stat.S_ISDIR(s.st_mode) or (s.st_dev, s.st_ino) == self._clips:
                return
            for eintrag in list(os.scandir(pfad)):
                if not eintrag.is_dir(follow_symlinks=False):
                    self.datei(Path(eintrag.path))
                elif eintrag.stat(follow_symlinks=False).st_dev == s.st_dev:
                    self.ordner(Path(eintrag.path))
        except FileNotFoundError:
            return
        except OSError as fehler:
            _log.warning("Bleibt liegen: %s", fehler)
        self.leeren(pfad)

    def leeren(self, pfad: Path) -> None:
        """Nur den Ordner selbst und nur, wenn nichts mehr darin ist. Einen leeren Clip-Ordner hat der Nutzer so gewollt."""
        try:
            s = os.lstat(pfad)
            if (s.st_dev, s.st_ino) != self._clips:
                os.rmdir(pfad)
        except OSError:
            pass  # da liegt noch etwas, das nicht von Clipsel ist oder bleiben soll


def raeume_zwischendaten(clipordner: Path, klein: Any) -> None:
    """Puffer, Vorschaubilder, kleine Fassungen, Webdaten und Protokoll. `klein` ist die `Kleinkopie`, sie kennt ihre Dateien am besten.
    Was im Puffer noch nicht gespeichert ist, bleibt: Ein wieder installiertes Clipsel speichert es."""
    besen, puffer, wurzel = _Besen(clipordner), pfade.puffer(), pfade.puffer().parent
    if not _ist_ordner(wurzel):
        return  # ein Verweis: Wohin er zeigt, hat Clipsel nicht angelegt
    if _ist_ordner(puffer):
        bleibt = {o for teile in ungespeichert(puffer).values() for o in teile}
        for ordner in puffer.iterdir():
            if ordner.name.startswith(VORSAETZE) and ordner not in bleibt:
                besen.ordner(ordner)
        for zettel in puffer.glob(ZETTEL + "*.json"):  # erst jetzt: Er sagt, welche Reste schon gespeichert sind
            if not any((puffer / str(name)).exists() for name in _lies_json(zettel, list)):
                besen.datei(zettel)
        besen.leeren(puffer)
    if _ist_ordner(pfade.vorschau()):
        for bild in pfade.vorschau().iterdir():
            if _BILD.fullmatch(bild.name):
                besen.datei(bild)
        besen.leeren(pfade.vorschau())
    if _ist_ordner(pfade.klein()):
        for fach in klein._faecher():
            klein._leere(fach)
        besen.leeren(pfade.klein())
    if _ist_ordner(pfade.webdaten()):
        for name in _WEB:
            besen.ordner(pfade.webdaten() / name)
            besen.datei(pfade.webdaten() / name)
        besen.leeren(pfade.webdaten())
    vorschau = pfade.vorschau()
    for datei in (vorschau.with_name(vorschau.name + ".json"), vorschau.with_name(vorschau.name + ".teil"), pfade.fensterlage(), pfade.protokoll()):
        besen.datei(datei)
    besen.leeren(wurzel)


def raeume_einstellungen(clipordner: Path) -> bool:
    """Einstellungen und Sterne. False, wenn davon etwas geblieben ist."""
    besen, ordner = _Besen(clipordner), pfade.einstellungsdatei().parent
    if _ist_ordner(ordner):
        for datei in ordner.iterdir():
            if _EINSTELLUNG.fullmatch(datei.name):
                besen.datei(datei)
        besen.leeren(ordner)
    alt = ordner.with_name(pfade.FRUEHER)  # sonst holte sie ein wieder installiertes Clipsel von dort zurück
    if _ist_ordner(alt):
        besen.datei(alt / pfade.einstellungsdatei().name)
        besen.leeren(alt)
    return not (os.path.lexists(pfade.einstellungsdatei()) or os.path.lexists(pfade.sterne()))


# ---- Ablauf ----

class Deinstallation:
    """Rückfrage, Passwort, Ergebnis. Python führt den Stand, die Seite zeigt ihn nur (`stand.deinstallieren`). Alles im Hauptthread."""

    DAZU: dict[str, Any] = {}  # was die Seite zur Rückfrage noch wissen muss

    def __init__(self, ablauf: Any) -> None:
        self._a = ablauf
        self._stand: Optional[dict[str, Any]] = {"zustand": "bereit"} if self._moeglich() else None
        self._genannt: set[tuple[float, str]] = set()  # was im Puffer wartet und in der Rückfrage stand

    def _moeglich(self) -> bool:
        return moeglich()

    def laeuft(self) -> bool:
        return self._stand is not None and self._stand["zustand"] == "laeuft"

    def nachricht(self, typ: str, daten: dict[str, Any]) -> None:
        if self._stand is None or self._a.endet:
            return
        zustand = self._stand["zustand"]
        if typ == "bereit":
            self._setze(self._stand)
        elif typ == "deinstallieren" and zustand == "bereit":
            self._frage()
        elif typ == "deinstallieren_nicht" and zustand in ("frage", "fehler"):
            self._setze({"zustand": "bereit"})
        elif typ == "deinstallieren_doch" and zustand == "frage":
            if set(self._a._noch_offen()) - set(self._stand["unfertig"]):
                self._frage()  # davon stand noch nichts da
                return
            self._los(daten["einstellungen"])

    def _los(self, einstellungen: bool) -> None:
        """Der Nutzer hat Ja gesagt."""
        self._setze({"zustand": "laeuft"})
        threading.Thread(target=lambda: self._a.im_hauptthread(self._ergebnis, entferne(), einstellungen), name="deinstallieren", daemon=True).start()

    def auftrag_neu(self) -> None:
        """Ein Auftrag ist weiter oder fertig: Die offene Rückfrage nennt nur, was noch stimmt."""
        if self._stand and self._stand["zustand"] == "frage" and self._stand["unfertig"] != self._a._noch_offen():
            self._frage()

    def _setze(self, stand: dict[str, Any]) -> None:
        self._stand = stand
        self._a.fenster.sende({"typ": "stand", "deinstallieren": stand})

    def _frage(self) -> None:
        seit = (self._a._zustand or {}).get("aufnahme_seit")
        wartet = {k for k in self._ungespeichert() if k[0] != seit}
        self._genannt = wartet
        saetze = [t("Deine laufende Aufnahme endet dabei und wird gespeichert.")] if seit is not None else []
        if len(wartet) == 1:
            saetze.append(t("Ein Clip ist noch nicht gespeichert. Klappt es nicht mehr, bleibt er in {ordner} liegen, und Clipsel speichert ihn, "
                            "wenn du es wieder installierst.", ordner=pfade.puffer()))
        elif wartet:
            saetze.append(t("{n} Clips sind noch nicht gespeichert. Klappt es nicht mehr, bleiben sie in {ordner} liegen, und Clipsel speichert sie, "
                            "wenn du es wieder installierst.", n=len(wartet), ordner=pfade.puffer()))
        self._setze({"zustand": "frage", "unfertig": self._a._noch_offen(), "saetze": saetze, **self.DAZU})

    @staticmethod
    def _ungespeichert() -> dict[tuple[float, str], set[Path]]:
        try:
            return ungespeichert(pfade.puffer())
        except OSError:
            _log.warning("Der Puffer ließ sich nicht durchsehen", exc_info=True)
            return {}

    def _ergebnis(self, was: str, einstellungen: bool) -> None:
        if self._a.endet:
            return
        if was == "weg":
            self._setze({"zustand": "weg"})
            self._a.beende(lambda: self._raeume_auf(einstellungen))
        elif was == "abgebrochen":
            self._setze({"zustand": "bereit"})
            self._a.toast(t("Abgebrochen. Clipsel bleibt installiert."))
        else:
            self._setze({"zustand": "fehler", "text": t(SAETZE[was]), "befehl": SELBST})

    def _raeume_auf(self, einstellungen: bool) -> None:
        """Im Thread, der das Programm beendet: Motor und Umwandler sind schon zu Ende, eine Aufnahme ist gespeichert."""
        clips, zu = self._a.einstellungen.ordner(), threading.Event()
        self._a.im_hauptthread(lambda: (self._a.schliesse_seite(), zu.set()))  # sonst legt WebKit seinen Ordner gleich wieder an
        zu.wait(5.0)
        for schritt in (linuxstart.vergiss_autostart, lambda: raeume_zwischendaten(clips, self._a.klein)):
            self._versuche(schritt)
        rest = self._ungespeichert().keys() - self._genannt

        def schluss() -> None:
            """Im Hauptthread, denn nur er schreibt Einstellungen."""
            saetze = [t("Clipsel ist deinstalliert, aber nicht alles ließ sich noch speichern. Der Rest liegt in {ordner}. Clipsel speichert ihn, "
                        "wenn du es wieder installierst.", ordner=pfade.puffer())] if rest else []
            if einstellungen and not self._versuche(lambda: raeume_einstellungen(clips)):
                saetze.append(t("Die Einstellungen in {ordner} ließen sich nicht löschen.", ordner=pfade.einstellungsdatei().parent))
            if saetze:
                self._a.sage_zuletzt("\n\n".join(saetze))
            else:
                self._a.verlasse()
        self._a.im_hauptthread(schluss)

    @staticmethod
    def _versuche(schritt: Callable[[], Any]) -> Any:
        try:
            return schritt()
        except Exception:  # was auch liegen bleibt, das Programm muss enden
            _log.exception("Beim Aufräumen ging etwas schief")
            return None
