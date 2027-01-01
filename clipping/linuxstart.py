"""Unter Linux: die Einträge zum Anmelden und fürs Anwendungsmenü, aus dem Quelltext oder dem .deb, und das Ende, wenn das Terminal zugeht.

Gefragt wird immer die Datei selbst, nie die Einstellungen: Die Systemeinstellungen schalten einen Autostart ab, ohne ihn zu löschen.
"""
from __future__ import annotations

import logging
import os
import re
import signal
import stat
import threading
from pathlib import Path
from typing import Callable, Optional

from . import NAME

_log = logging.getLogger(__name__)
WURZEL = Path(__file__).resolve().parent.parent
_MARKE = "X-Clipsel-Start"  # nur an ihr erkennt Clipsel seine Dateien; darin steht, welches `start.sh` oder welcher Starter gemeint ist
# Art -> (Variable, Ersatz im Heimordner, Unterordner), nach der XDG Base Directory Specification
_ORTE = {"autostart": ("XDG_CONFIG_HOME", ".config", "autostart"), "menue": ("XDG_DATA_HOME", ".local/share", "applications")}


def aus_paket() -> bool:
    """Aus dem .deb (tools/linux_paket.py): Das Programm liegt in `share/clipsel`, der Starter in `bin`, und es gibt kein `start.sh`."""
    return (WURZEL.name == "clipsel" and WURZEL.parent.name == "share" and (WURZEL.parents[1] / "bin" / "clipsel").is_file()
            and not (WURZEL / "start.sh").exists())


def _start() -> Optional[Path]:
    """Was die Einträge starten. None in Proben, sie dürfen die echten Einträge nicht anfassen, und wo sich kein Befehl hinschreiben lässt."""
    start = WURZEL.parents[1] / "bin" / "clipsel" if aus_paket() else WURZEL / "start.sh"
    if os.environ.get("CLIPSEL_ORDNER") or re.search("[\x00-\x1f\x7f\udc80-\udcff]", str(start)) or not start.is_file():
        return None
    return start


def _datei(art: str) -> Path:
    variable, ersatz, ordner = _ORTE[art]
    basis = os.environ.get(variable, "")
    return (Path(basis) if os.path.isabs(basis) else Path.home() / ersatz) / ordner / "clipsel.desktop"


def _lies(datei: Path) -> Optional[dict[str, str]]:
    """None: Es gibt sie nicht. Was sich nicht lesen lässt, ist leer und damit nicht von uns."""
    if not (datei.exists() or datei.is_symlink()):
        return None
    try:
        zeilen = datei.read_text("utf-8").split("\n")
    except (OSError, UnicodeError):
        return {}
    werte, gruppe = {}, ""
    for zeile in zeilen:
        if zeile.startswith("["):
            gruppe = zeile.strip()
        elif gruppe == "[Desktop Entry]" and "=" in zeile and not zeile.startswith("#"):
            name, _, wert = zeile.partition("=")
            werte[name.strip()] = wert.strip()
    return werte


def _wert(text: str) -> str:
    return text.replace("\\", "\\\\")


def _argument(text: str) -> str:
    """Ein Argument in `Exec=` (Desktop Entry Specification): in Anführungszeichen, darin mit Backslash, `%` doppelt, und das Ganze
    noch einmal wie jeder Wert."""
    return _wert('"' + re.sub(r'(["`$\\])', r"\\\1", text).replace("%", "%%") + '"')


def _inhalt(art: str, start: Path) -> str:
    # Über `/bin/sh`, so braucht start.sh kein Ausführungsrecht, und Python wird gewählt wie im Terminal
    befehl = ("" if aus_paket() else "/bin/sh ") + _argument(str(start)) + (" --leise" if art == "autostart" else "")
    symbol = "clipsel" if aus_paket() else _wert(str(WURZEL / "clipping" / "ui" / "clipsel.png"))
    return "\n".join(["[Desktop Entry]", "Type=Application", f"Name={NAME}",
                      "Comment=Save the last seconds of your screen as a clip",
                      "Comment[de]=Die letzten Sekunden vom Bildschirm als Clip speichern",
                      f"Exec={befehl}", f"Icon={symbol}", "Terminal=false",
                      "Categories=AudioVideo;Video;Recorder;", f"{_MARKE}={_wert(str(start))}", ""])


def stand(art: str) -> Optional[bool]:
    """Gibt es den Eintrag `art` („autostart“ oder „menue“), und wirkt er? None: lässt sich hier nicht einstellen."""
    if _start() is None or art == "menue" and aus_paket():  # den Menüeintrag bringt das Paket mit
        return None
    werte = _lies(_datei(art))
    if not werte or _MARKE not in werte:
        return False
    if art == "autostart":
        aus = werte.get("X-GNOME-Autostart-enabled") == "false"
    else:
        aus = werte.get("NoDisplay") == "true"
    # sonst zeigt er auf einen verschobenen Programmordner
    return not aus and werte.get("Hidden") != "true" and os.path.isfile(werte[_MARKE].replace("\\\\", "\\"))


def stelle(art: str, an: bool) -> bool:
    """False, wenn danach nicht gilt, was gewünscht war. Eine Datei, die nicht von uns ist, bleibt, wie sie ist."""
    start = _start()
    if start is None or art == "menue" and aus_paket():
        return False
    datei = _datei(art)
    werte = _lies(datei)
    try:
        if werte is None or _MARKE in werte:
            if an:
                datei.parent.mkdir(parents=True, exist_ok=True)
                datei.write_text(_inhalt(art, start), "utf-8")
            else:
                datei.unlink(missing_ok=True)
    except OSError:
        _log.exception("Der Eintrag ließ sich nicht ändern")
    return stand(art) is an


def uebernimm_eintraege() -> None:
    """Nur im Paket, beim Start: Was Clipsel früher aus einem Quelltext-Ordner eingetragen hat, gilt jetzt der installierten Fassung.

    Der eigene Menüeintrag geht: Das Paket bringt einen mit, sonst stünde Clipsel doppelt im Menü. Der Autostart startet künftig das
    Paket; ob er ein- oder abgeschaltet ist, bleibt. Fremde Dateien bleiben, wie sie sind."""
    start = _start()
    if start is None or not aus_paket():
        return
    try:
        if _MARKE in (_lies(_datei("menue")) or {}):
            _datei("menue").unlink()
        datei = _datei("autostart")
        werte = _lies(datei) or {}
        if _MARKE not in werte or werte[_MARKE] == _wert(str(start)):
            return
        neu = {z.partition("=")[0]: z for z in _inhalt("autostart", start).split("\n")}
        zeilen = datei.read_text("utf-8").split("\n")
        for i, zeile in enumerate(zeilen):
            name = zeile.partition("=")[0].strip()
            if name in ("Exec", "Icon", _MARKE):
                zeilen[i] = neu[name]
        datei.write_text("\n".join(zeilen), "utf-8")
    except OSError:
        _log.exception("Die Einträge aus dem Quelltext-Ordner ließen sich nicht übernehmen")


def vergiss_autostart() -> None:
    """Nach dem Deinstallieren: Der eigene Eintrag geht, auch ein abgeschalteter. Anders als `stelle` verlangt das keinen Starter mehr."""
    datei, start = _datei("autostart"), WURZEL.parents[1] / "bin" / "clipsel"
    if os.environ.get("CLIPSEL_ORDNER") or (_lies(datei) or {}).get(_MARKE) != _wert(str(start)):
        return  # fremd, oder er gehört einem Quelltext-Ordner
    try:
        datei.unlink()
    except OSError:
        _log.exception("Der Eintrag zum Anmelden ließ sich nicht löschen")


def sperre_auflegen() -> bool:
    """Hält SIGHUP zurück, bis `beim_auflegen` es abholt. Vor allen anderen Threads aufrufen, unter Linux also vor `import gi`.

    Das Signal geht beim Schließen des Terminals an die ganze Prozessgruppe, also auch an FFmpeg. Deshalb wird es gesperrt statt nur
    abgefangen: Die Sperre erben Threads und Kindprozesse, eine laufende Aufnahme oder ein Clip, der gerade gespeichert wird, bricht so
    nicht mittendrin ab. False: mit `nohup` gestartet, Clipsel soll weiterlaufen."""
    if signal.getsignal(signal.SIGHUP) == signal.SIG_IGN:
        return False
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGHUP})
    return True


def beim_auflegen(funktion: Callable[[], object]) -> None:
    """Ruft `funktion` aus einem eigenen Thread, wenn das Terminal zugeht."""
    if not sperre_auflegen():
        return

    def warte() -> None:
        while True:
            signal.sigwait({signal.SIGHUP})
            _verstumme()
            funktion()
    threading.Thread(target=warte, name="auflegen", daemon=True).start()


def _verstumme() -> None:
    """Das Terminal nimmt nichts mehr an: Meldungen gehen ins Leere, statt beim Schreiben zu scheitern. Umgeleitete bleiben."""
    leer = os.open(os.devnull, os.O_WRONLY)
    for griff in (1, 2):
        try:
            if stat.S_ISCHR(os.fstat(griff).st_mode):
                os.dup2(leer, griff)
        except OSError:
            pass  # schon geschlossen
    if leer > 2:
        os.close(leer)
