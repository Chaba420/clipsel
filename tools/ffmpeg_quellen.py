#!/usr/bin/env python3
"""Sichert die Quellen der ffmpeg.exe im Windows-Paket: FFmpeg, jede Bibliothek darin und die Bauskripte, genau im benutzten Stand.

Aufruf: python3.13 tools/ffmpeg_quellen.py BAUSTEINE ZIEL
Braucht Git und Netz. Welche Stände gelten, steht in den Bauskripten (Baustein btbn.zip). Abgelegt wird je Quelle ein Archiv, dazu `INHALT.txt`
mit Herkunft und Prüfsummen. Nach einem Abbruch einfach neu starten, fertige Archive bleiben.
"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import lzma
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fremde_teile  # noqa: E402

# Untermodule, die in die Bibliothek gehören. Die übrigen sind Tests, oder der Bau nimmt dafür eine eigene Quelle.
UNTERMODULE = {"glib": ("subprojects/gvdb",), "libjxl": ("third_party/highway",), "mbedtls": ("framework", "tf-psa-crypto"), "tf-psa-crypto": ("framework",),
               "libplacebo": ("3rdparty/Vulkan-Headers", "3rdparty/fast_float", "3rdparty/glad", "3rdparty/jinja", "3rdparty/markupsafe"), "nghttp3": ("lib/sfparse",), "zimg": ("graphengine",)}
SHADERC = {"glslang": "glslang", "spirv_headers": "SPIRV-Headers", "spirv_tools": "SPIRV-Tools"}  # stehen dort in der Datei DEPS
NUR = {"amf": ("LICENSE.txt", "amf/public/include")}  # benutzt werden nur diese Kopfdateien, das Ganze sind 2 GB mit fertigen Programmen
UMGEBUNG = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}


def git(ordner: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ordner), *args], check=True, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, env=UMGEBUNG).stdout


def lade(adresse: str, anmeldung: str = "") -> bytes:
    kopf = {"User-Agent": "curl", **({"Authorization": "Basic " + base64.b64encode(anmeldung.encode()).decode()} if anmeldung else {})}
    with urllib.request.urlopen(urllib.request.Request(adresse, headers=kopf), timeout=120) as antwort:
        return antwort.read()


def packe(ziel: Path, dateien: dict[str, bytes]) -> None:
    neu = ziel.with_suffix(".teil")
    with tarfile.open(neu, "w:xz") as archiv:
        for name, inhalt in sorted(dateien.items()):
            eintrag = tarfile.TarInfo(f"{ziel.name.removesuffix('.tar.xz')}/{name}")
            eintrag.size, eintrag.mode = len(inhalt), 0o644
            archiv.addfile(eintrag, io.BytesIO(inhalt))
    neu.replace(ziel)


def aus_git(name: str, quelle: str, stand: str, ziel: Path, inhalt: dict[str, str]) -> None:
    """Mit Untermodulen, jedes als eigenes Archiv, und mit den Rust-Paketen aus Cargo.lock."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:  # Git legt schreibgeschützte Dateien an
        ordner = Path(t)
        git(ordner, "init", "-q", "--bare")
        git(ordner, "remote", "add", "origin", quelle)
        git(ordner, "fetch", "-q", "--depth=1", *(["--filter=blob:none"] if name in NUR else []), "origin", stand)
        commit = git(ordner, "rev-parse", "FETCH_HEAD^{commit}").decode().strip()
        datei = ziel / f"{name}-{commit[:12]}.tar.xz"
        inhalt[datei.name] = f"{quelle} {commit}"
        if not datei.is_file():
            (ordner / "info").mkdir(exist_ok=True)
            (ordner / "info" / "attributes").write_text("* -export-ignore -export-subst\n", "ascii")  # sonst fehlten Dateien
            git(ordner, "-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "--format=tar", f"--prefix={name}-{commit[:12]}/", "-o", "roh.tar", commit, *NUR.get(name, ()))
            neu = datei.with_suffix(".teil")
            with (ordner / "roh.tar").open("rb") as roh, lzma.open(neu, "wb") as aus:
                shutil.copyfileobj(roh, aus)
            neu.replace(datei)
        baum = {z.split("\t")[1]: z.split()[2] for z in git(ordner, "ls-tree", "-r", commit).decode("utf-8", "replace").splitlines()}

        def lies(pfad: str) -> str:
            return git(ordner, "cat-file", "blob", f"{commit}:{pfad}").decode("utf-8")
        weitere = []
        for pfad in UNTERMODULE.get(name, ()):
            block = re.search(rf"path = {re.escape(pfad)}\s+url = (\S+)", lies(".gitmodules")) or sys.exit(f"{name}: Untermodul {pfad} nicht gefunden.")
            weitere.append((pfad.split("/")[-1], urllib.parse.urljoin(quelle + "/", block[1]), baum[pfad]))
        if name == "shaderc":
            deps = dict(re.findall(r"'(\w+)_revision':\s*'([0-9a-f]{40})'", lies("DEPS")))
            weitere += [(n, f"https://github.com/KhronosGroup/{projekt}.git", deps[n]) for n, projekt in SHADERC.items()]
        if name == "glib":
            wrap = dict(re.findall(r"(?m)^(\w+) = (\S+)$", lies("subprojects/proxy-libintl.wrap")))
            fest(wrap["source_url"], wrap["source_hash"], ziel / wrap["source_filename"], inhalt)
        if "Cargo.lock" in baum:
            (ziel / "rust").mkdir(exist_ok=True)
            for paket, version, summe in re.findall(r'name = "(.+?)"\nversion = "(.+?)"\nsource = "registry.+?"\nchecksum = "([0-9a-f]{64})"', lies("Cargo.lock")):
                fest(f"https://static.crates.io/crates/{paket}/{paket}-{version}.crate", summe, ziel / "rust" / f"{paket}-{version}.crate", inhalt)
    for n, adresse, c in weitere:
        aus_git(n if n in UNTERMODULE else f"{name}-{n}", adresse, c, ziel, inhalt)


def fest(adresse: str, sha256: str, datei: Path, inhalt: dict[str, str]) -> None:
    if not datei.is_file():
        roh = lade(adresse)
        if hashlib.sha256(roh).hexdigest() != sha256:
            sys.exit(f"Falsche Prüfsumme: {adresse}")
        datei.write_bytes(roh)
    inhalt["/".join(datei.parts[-2:]) if datei.parent.name == "rust" else datei.name] = adresse


def aus_svn(name: str, quelle: str, stand: str, ziel: Path, inhalt: dict[str, str]) -> None:
    """Über die Webseite des Servers, so braucht es kein Subversion. Xvid lässt jeden als „anonymous“ ohne Passwort lesen."""
    anmeldung = "anonymous:" if "xvid" in quelle else ""
    wurzel, zweig = quelle.split("/trunk", 1)
    basis = f"{wurzel}/!svn/bc/{stand}/trunk{zweig}/"
    dateien: dict[str, bytes] = {}

    def gehe(pfad: str) -> None:
        for verweis in re.findall(r'<li><a href="([^"]+)">', lade(basis + pfad, anmeldung).decode("utf-8", "replace")):
            verweis = html.unescape(verweis)
            if verweis.startswith(("..", "/", "http")):
                continue
            if verweis.endswith("/"):
                gehe(pfad + verweis)
            else:
                dateien[urllib.parse.unquote(pfad + verweis)] = lade(basis + pfad + verweis, anmeldung)
    datei = ziel / f"{name}-r{stand}.tar.xz"
    if not datei.is_file():
        gehe("")
        packe(datei, dateien)
    inhalt[datei.name] = f"{quelle} Revision {stand}"


def sichere(bausteine: Path, ziel: Path) -> None:
    ziel.mkdir(parents=True, exist_ok=True)
    skripte = (bausteine / "btbn.zip").read_bytes()
    if hashlib.sha256(skripte).hexdigest() != fremde_teile.BAUSTEINE["btbn.zip"].sha256:
        sys.exit("Der Baustein btbn.zip hat eine falsche Prüfsumme.")
    (ziel / "FFmpeg-Bauskripte.zip").write_bytes(skripte)
    inhalt = {"FFmpeg-Bauskripte.zip": fremde_teile.BAUSTEINE["btbn.zip"].adresse}
    aus_git("ffmpeg", f"{fremde_teile.FFMPEG_QUELLE}.git", fremde_teile.FFMPEG_COMMIT, ziel, inhalt)
    for name, quelle in fremde_teile.lies_skripte(skripte).items():
        if name in fremde_teile.GENANNT:
            print(name, flush=True)
            (aus_svn if "svn" in quelle.adresse else aus_git)(name, quelle.adresse, quelle.stand, ziel, inhalt)
    zeilen = [f"{hashlib.sha256((ziel / name).read_bytes()).hexdigest()}  {name}  {herkunft}" for name, herkunft in sorted(inhalt.items())]
    (ziel / "INHALT.txt").write_text("\n".join(zeilen) + "\n", "utf-8", newline="\n")
    print(f"{len(inhalt)} Archive, {sum((ziel / n).stat().st_size for n in inhalt) / 1e6:.0f} MB")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sichere(Path(sys.argv[1]), Path(sys.argv[2]))
