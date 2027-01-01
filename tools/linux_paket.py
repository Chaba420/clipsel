#!/usr/bin/env python3
"""Baut das Paket für Debian und Verwandte: clipsel_VERSION_all.deb.

Aufruf: python3 tools/linux_paket.py ZIEL
Im Paket steckt nur Clipsel selbst; Python, GTK, WebKitGTK und FFmpeg holt apt über `Depends`. Gleicher Quelltext ergibt mit dem gleichen
dpkg die gleiche Datei: Alle Zeiten sind die des letzten Commits, oder `SOURCE_DATE_EPOCH`, wenn gesetzt. Braucht weder root noch Netz.
"""
from __future__ import annotations

import gzip
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))
from clipping import NAME, VERSION  # noqa: E402

PAKET = "clipsel"
# Die öffentliche Adresse aus den Commits, die GitHub für das Konto vergibt
BETREUER = "Chaba420 <192910918+Chaba420@users.noreply.github.com>"
ADRESSE = "https://github.com/Chaba420/clipsel"

# `setpriv` und `nice` fehlen hier: util-linux und coreutils sind „Essential“, die nennt man nicht.
ABHAENGIG = (
    "python3 (>= 3.12)",  # das bringt auch py3compile und py3clean für die Wartungsskripte mit
    "python3-gi",
    "python3-gi-cairo",  # Marke, kleines Fenster und Bereichswahl zeichnen mit cairo
    "gir1.2-gtk-3.0",
    "gir1.2-webkit2-4.1",
    "python3-xlib",
    "ffmpeg",  # Aufnahme und Umwandeln, mit ffprobe
    "pulseaudio-utils",  # pactl für die Mikrofone, paplay für die Signaltöne
    "pipewire-pulse | pulseaudio",  # irgendein Tonserver mit dieser Schnittstelle
    "gstreamer1.0-plugins-good",  # ohne diese beiden spielt das Fenster keinen Clip ab (MP4 mit H.264 und AAC)
    "gstreamer1.0-libav",
    "ca-certificates",  # für „Nach Updates suchen“ über https
    # Die Download-Seite öffnet Pythons `webbrowser`: mit `xdg-open`, ersatzweise mit `gio`
    "xdg-utils | libglib2.0-bin",
)

BESCHREIBUNG = f"""save the last seconds of your screen as a clip
 {NAME} keeps the last seconds of your screen in a buffer and saves them as
 a video when you press a key. Clips can be viewed, trimmed and converted.
 Needs an X11 session.
 .
 Die letzten Sekunden vom Bildschirm auf Tastendruck als Clip speichern,
 ansehen, kürzen und umwandeln. Braucht eine Sitzung mit X11."""

# Unter Debians eigenem Python: Nur dafür gibt es gi und Xlib. `-B`: Im Programmordner wird nie etwas angelegt, übersetzt wird bei der
# Installation. Der Ordner steht relativ da, so läuft auch ein nur entpacktes Paket.
STARTER = """#!/usr/bin/python3 -B
import os
import runpy
import sys

sys.path[0] = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "share", "clipsel")
runpy.run_module("clipping", run_name="__main__", alter_sys=True)
"""
# Eigener Name: Ein `clipsel.desktop` im Heimordner, von einem Quelltext-Ordner angelegt, verdeckte sonst diesen Eintrag.
EINTRAG = f"""[Desktop Entry]
Type=Application
Name={NAME}
Comment=Save the last seconds of your screen as a clip
Comment[de]=Die letzten Sekunden vom Bildschirm als Clip speichern
Exec=/usr/bin/clipsel
Icon=clipsel
Terminal=false
Categories=AudioVideo;Video;Recorder;
StartupWMClass=clipsel
"""
RNNOISE = (WURZEL / "tools/lizenzen/RNNoise.txt").read_text("ascii")  # `COPYING` von RNNoise, oben stehen die Urheber
_COPYRIGHT, _, _BEDINGUNGEN = RNNOISE.partition("\n\n")
URHEBER = f"""Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: {NAME}
Source: {ADRESSE}

Files: *
Copyright: 2026-2027 Chaba420
License: GPL-3

Files: usr/share/clipsel/clipping/rauschfilter.rnnn
Copyright: {_COPYRIGHT.replace("Copyright (c) ", "").replace(chr(10), chr(10) + "           ")}
License: BSD-3-clause
Comment: The noise suppression model of RNNoise 0.1.1, converted by
 tools/rauschmodell.py from src/rnn_data.c of
 https://gitlab.xiph.org/xiph/rnnoise

License: GPL-3
 This program is free software: you can redistribute it and/or modify it
 under the terms of the GNU General Public License, version 3, as published
 by the Free Software Foundation.
 .
 This program is distributed in the hope that it will be useful, but WITHOUT
 ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
 FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
 more details.
 .
 On Debian systems, the full text of the license is in
 /usr/share/common-licenses/GPL-3.

License: BSD-3-clause
{textwrap.indent(_BEDINGUNGEN.strip(), " ", lambda zeile: True).replace(" " + chr(10), " ." + chr(10))}
"""
# Übersetzt wird wie bei Debian üblich; beendet wird nichts, ein laufendes Clipsel behält seine Aufnahme.
SKRIPTE = {
    "postinst": """#!/bin/sh
set -e
if [ "$1" = configure ]; then
    py3compile -p clipsel /usr/share/clipsel
fi
""",
    "prerm": """#!/bin/sh
set -e
py3clean -p clipsel
""",
}


def zeitpunkt() -> int:
    fest = os.environ.get("SOURCE_DATE_EPOCH")
    if fest:
        return int(fest)
    return int(subprocess.run(["git", "-C", str(WURZEL), "log", "-1", "--format=%ct"], check=True, capture_output=True, text=True).stdout)


def changelog(text: str) -> str:
    """CHANGELOG.md in der Form von Debian (deb-changelog(5)), neueste Version zuerst."""
    teile = re.split(r"^## (\S+) \((\d{4}-\d\d-\d\d)\)$", text, flags=re.MULTILINE)[1:]
    if VERSION not in teile[::3]:
        sys.exit(f"CHANGELOG.md nennt kein Datum für {VERSION}.")
    eintraege = []
    for version, tag, inhalt in zip(teile[::3], teile[1::3], teile[2::3]):
        zeilen: list[str] = []
        for zeile in filter(None, (z.strip() for z in inhalt.splitlines())):
            if zeile.startswith("### "):
                zeilen.append(f"  [ {zeile[4:]} ]")
            else:
                zeilen += textwrap.wrap(zeile.removeprefix("- "), 78, initial_indent="  * ", subsequent_indent="    ",
                                        break_long_words=False, break_on_hyphens=False)
        datum = format_datetime(datetime.fromisoformat(tag).replace(hour=12, tzinfo=timezone.utc))
        eintraege.append(f"{PAKET} ({version}) unstable; urgency=medium\n\n" + "\n".join(zeilen) + f"\n\n -- {BETREUER}  {datum}\n")
    return "\n".join(eintraege)


def lege_ab(datei: Path, inhalt: bytes) -> None:
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_bytes(inhalt)


def quelldateien() -> list[Path]:
    """Was zum Programm gehört. Mit Git nur, was darin steht, sonst käme eine liegen gebliebene Notiz mit ins Paket."""
    if not (WURZEL / ".git").exists():
        return sorted((WURZEL / "clipping").rglob("*"))
    namen = subprocess.run(["git", "-C", str(WURZEL), "ls-files", "-z", "clipping"], check=True, capture_output=True).stdout
    return sorted(WURZEL / os.fsdecode(name) for name in namen.split(b"\0") if name)


def fuelle(baum: Path) -> None:
    programm = baum / "usr/share/clipsel/clipping"
    for datei in quelldateien():
        teil = datei.relative_to(WURZEL / "clipping")
        # `windows/` und das Symbol für Windows lädt unter Linux nichts
        if datei.is_file() and not {"windows", "__pycache__"} & set(teil.parts) and datei.suffix != ".ico":
            lege_ab(programm / teil, datei.read_bytes())
    lege_ab(baum / "usr/bin/clipsel", STARTER.encode())
    lege_ab(baum / "usr/share/applications/lokal.clipsel.Programm.desktop", EINTRAG.encode())
    lege_ab(baum / "usr/share/icons/hicolor/256x256/apps/clipsel.png", (WURZEL / "clipping/ui/clipsel.png").read_bytes())
    doku = baum / "usr/share/doc/clipsel"
    lege_ab(doku / "copyright", URHEBER.encode())
    lege_ab(doku / "changelog.gz", gzip.compress(changelog((WURZEL / "CHANGELOG.md").read_text("utf-8")).encode(), 9, mtime=0))


def steuerdateien(baum: Path) -> None:
    dateien = sorted((p.relative_to(baum).as_posix(), p.read_bytes()) for p in baum.rglob("*") if p.is_file())
    # Wie dpkg-gencontrol: je Datei in angefangenen KiB, je Ordner eines
    groesse = sum((len(inhalt) + 1023) // 1024 for _, inhalt in dateien) + sum(p.is_dir() for p in baum.rglob("*"))
    angaben = (f"Package: {PAKET}\nVersion: {VERSION}\nArchitecture: all\nMaintainer: {BETREUER}\nInstalled-Size: {groesse}\n"
               f"Depends: {', '.join(ABHAENGIG)}\nSection: video\nPriority: optional\n"
               f"Homepage: {ADRESSE}\nDescription: {BESCHREIBUNG}\n")
    lege_ab(baum / "DEBIAN/control", angaben.encode())
    lege_ab(baum / "DEBIAN/md5sums", "".join(f"{hashlib.md5(inhalt).hexdigest()}  {name}\n" for name, inhalt in dateien).encode())
    for name, text in SKRIPTE.items():
        lege_ab(baum / "DEBIAN" / name, text.encode())


def baue(ziel: Path) -> Path:
    if not shutil.which("dpkg-deb"):
        sys.exit("dpkg-deb fehlt: Das Paket lässt sich nur unter Debian und Verwandten bauen.")
    zeit = zeitpunkt()
    ziel.mkdir(parents=True, exist_ok=True)
    deb = ziel / f"{PAKET}_{VERSION}_all.deb"
    with tempfile.TemporaryDirectory() as t:
        baum = Path(t) / PAKET
        fuelle(baum)
        steuerdateien(baum)
        for p in (baum, *baum.rglob("*")):  # Rechte und Zeiten hingen sonst vom Rechner ab, der baut
            p.chmod(0o755 if p.is_dir() or p.parent.name == "bin" or p.name in SKRIPTE else 0o644)
            os.utime(p, (zeit, zeit))
        subprocess.run(["dpkg-deb", "--root-owner-group", "--threads-max=1", "-Zxz", "--build", str(baum), str(deb)], check=True,
                       stdout=subprocess.DEVNULL, env={**os.environ, "SOURCE_DATE_EPOCH": str(zeit)})
    return deb


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    fertig = baue(Path(sys.argv[1]))
    print(f"{fertig}: {fertig.stat().st_size / 1e3:.0f} kB, SHA256 {hashlib.sha256(fertig.read_bytes()).hexdigest()}")
