"""Die fremden Teile im Windows-Paket: Fassung, Herkunft und Lizenz. Daraus schreibt windows_paket.py den Ordner `lizenzen`.

Was sich mit einem Baustein ändert, kommt beim Bauen aus dem Baustein selbst: die Bibliotheken von FFmpeg aus dem README des Baus und
aus der ffmpeg.exe. Steckt dort etwas, das hier fehlt, bricht der Bau ab. So veralten die Angaben nicht unbemerkt.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from typing import NamedTuple

TEXTE = Path(__file__).resolve().parent / "lizenzen"  # die Lizenztexte, die kein Baustein selbst mitbringt


class Baustein(NamedTuple):
    fassung: str
    adresse: str
    sha256: str


class Teil(NamedTuple):
    lizenz: str
    quelle: str
    texte: tuple[str, ...]  # unterhalb von TEXTE
    hinweis: str = ""


BAUSTEINE = {
    "python.nupkg": Baustein(
        "3.13.17", "https://api.nuget.org/v3-flatcontainer/python/3.13.17/python.3.13.17.nupkg",
        "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5"),
    "wv.nupkg": Baustein(
        "1.0.4443.33", "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4443.33/microsoft.web.webview2.1.0.4443.33.nupkg",
        "a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b"),
    # Das Originalpaket: Anders als die Kopie in imageio-ffmpeg bringt es Lizenz und README mit den Fassungen aller Bibliotheken mit.
    "ffmpeg.zip": Baustein(
        "9.0.2", "https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/ffmpeg-9.0.2-essentials_build.zip",
        "60f467265b1e312373dbcd92200c2618a74850f98d3d078e94296bb3fa2047ba"),
}
FFMPEG_COMMIT = "946fcce07b6dcd0331c8cc609192aeff5e1924f8"  # worauf n9.0.2 zeigt; das README des Baus nennt den Anfang davon

_GPL2 = ("texte/GPL-2.txt",)
_LGPL2 = ("texte/LGPL-2.txt",)
_LGPL21 = ("texte/LGPL-2.1.txt",)
_LGPL3 = ("texte/LGPL-3.txt", "texte/GPL-2.txt")
_APACHE = ("texte/Apache-2.0.txt",)
_MPL2 = ("texte/MPL-2.0.txt",)


def _eigen(name: str, *weitere: str) -> tuple[str, ...]:
    return (f"ffmpeg/{name}.txt", *weitere)


# Schlüssel wie im README des Baus unter „external libraries' versions“
GENANNT = {
    "AMF": Teil("MIT", "https://github.com/GPUOpen-LibrariesAndSDKs/AMF", _eigen("AMF"), "nur Kopfdateien"),
    "aom": Teil("BSD-2-Clause", "https://aomedia.googlesource.com/aom", _eigen("aom")),
    "AviSynthPlus": Teil("GPL-2.0-or-later mit Ausnahme", "https://github.com/AviSynth/AviSynthPlus", _eigen("AviSynthPlus", *_GPL2), "nur Kopfdateien"),
    "cairo": Teil("LGPL-2.1 oder MPL-1.1", "https://gitlab.freedesktop.org/cairo/cairo", _eigen("cairo", *_LGPL21, "texte/MPL-1.1.txt")),
    "ffnvcodec": Teil("MIT", "https://code.ffmpeg.org/FFmpeg/nv-codec-headers", _eigen("ffnvcodec"), "nur Kopfdateien"),
    "freetype": Teil("FreeType License (FTL) oder GPL-2.0", "https://github.com/freetype/freetype", _eigen("freetype"), "hier unter der FTL"),
    "fribidi": Teil("LGPL-2.1-or-later", "https://github.com/fribidi/fribidi", _LGPL21),
    "gsm": Teil("TU-Berlin-2.0", "https://www.quut.com/gsm/", _eigen("gsm")),
    "harfbuzz": Teil("MIT (alte Form)", "https://github.com/harfbuzz/harfbuzz", _eigen("harfbuzz")),
    "lame": Teil("LGPL-2.0-or-later", "https://lame.sourceforge.io/", _eigen("lame", *_LGPL2)),
    "libass": Teil("ISC", "https://github.com/libass/libass", _eigen("libass")),
    "libgme": Teil("LGPL-2.1-or-later", "https://github.com/libgme/game-music-emu", _LGPL21,
                   "der Bau ist älter als das Tag 0.6.6, der genaue Commit ist nicht bekannt"),
    "libopencore-amrnb": Teil("Apache-2.0", "https://sourceforge.net/projects/opencore-amr/", _eigen("libopencore-amr", *_APACHE)),
    "libopencore-amrwb": Teil("Apache-2.0", "https://sourceforge.net/projects/opencore-amr/", _eigen("libopencore-amr", *_APACHE)),
    "libssh": Teil("LGPL-2.1 mit Ausnahme für OpenSSL", "https://www.libssh.org/", _eigen("libssh")),
    "libtheora": Teil("BSD-3-Clause", "https://github.com/xiph/theora", _eigen("libtheora")),
    "libwebp": Teil("BSD-3-Clause", "https://chromium.googlesource.com/webm/libwebp", _eigen("libwebp")),
    "openal-soft": Teil("LGPL-2.0-or-later, Teile BSD-3-Clause und Apache-2.0", "https://github.com/kcat/openal-soft",
                        _eigen("openal-soft", *_LGPL2, *_APACHE)),
    "openjpeg2": Teil("BSD-2-Clause", "https://github.com/uclouvain/openjpeg", _eigen("openjpeg")),
    "openmpt": Teil("BSD-3-Clause", "https://github.com/OpenMPT/openmpt", _eigen("openmpt")),
    "opus": Teil("BSD-3-Clause", "https://github.com/xiph/opus", _eigen("opus")),
    "rubberband": Teil("GPL-2.0-or-later", "https://github.com/breakfastquay/rubberband", _GPL2),
    "SDL": Teil("Zlib", "https://github.com/libsdl-org/SDL", _eigen("SDL")),
    "speex": Teil("BSD-3-Clause", "https://github.com/xiph/speex", _eigen("speex")),
    "srt": Teil("MPL-2.0", "https://github.com/Haivision/srt", _MPL2),
    "VAAPI": Teil("MIT", "https://github.com/intel/libva", _eigen("vaapi"), "ohne Tag 2.25.0, der genaue Commit ist nicht bekannt"),
    "vidstab": Teil("LGPL-2.1-or-later", "https://github.com/georgmartius/vid.stab", _eigen("vidstab", *_LGPL21), "bis Fassung 1.1.2 GPL-2.0-or-later"),
    "vmaf": Teil("BSD-2-Clause-Patent", "https://github.com/Netflix/vmaf", _eigen("vmaf")),
    "vo-amrwbenc": Teil("Apache-2.0", "https://sourceforge.net/projects/opencore-amr/", _eigen("vo-amrwbenc", *_APACHE)),
    "vorbis": Teil("BSD-3-Clause", "https://github.com/xiph/vorbis", _eigen("vorbis")),
    "VPL": Teil("MIT", "https://github.com/intel/libvpl", _eigen("vpl")),
    "vpx": Teil("BSD-3-Clause", "https://chromium.googlesource.com/webm/libvpx", _eigen("vpx")),
    "x264": Teil("GPL-2.0-or-later", "https://code.videolan.org/videolan/x264", _GPL2,
                 "die letzte Zahl ist die Zahl der Commits (git rev-list --count)"),
    "x265": Teil("GPL-2.0-or-later", "https://github.com/Multicorewareinc/x265", _GPL2),
    "xvid": Teil("GPL-2.0-or-later", "https://labs.xvid.com/source/", _GPL2),
    "zeromq": Teil("MPL-2.0", "https://github.com/zeromq/libzmq", _MPL2),
    "zimg": Teil("WTFPL-2.0", "https://github.com/sekrit-twc/zimg", _eigen("zimg")),
}
# Nicht im README, aber mit Fassung in Pfaden, die in der ffmpeg.exe stehen („../openssl-3.6.4/crypto/…“)
GEFUNDEN = {
    "gcc": Teil("GPL-3.0-or-later mit GCC Runtime Library Exception", "https://gcc.gnu.org/", _eigen("gcc"), "Laufzeitteile des Compilers"),
    "gmp": Teil("LGPL-3.0-or-later oder GPL-2.0-or-later", "https://gmplib.org/", _eigen("gmp", *_LGPL3)),
    "gnutls": Teil("LGPL-2.1-or-later", "https://gitlab.com/gnutls/gnutls", _LGPL21),
    "libsodium": Teil("ISC", "https://github.com/jedisct1/libsodium", _eigen("libsodium")),
    "libunibreak": Teil("Zlib", "https://github.com/adah1972/libunibreak", _eigen("libunibreak")),
    "nettle": Teil("LGPL-3.0-or-later oder GPL-2.0-or-later", "https://git.lysator.liu.se/nettle/nettle", _eigen("nettle", *_LGPL3)),
    "openssl": Teil("Apache-2.0", "https://github.com/openssl/openssl", _eigen("openssl"),
                    "gehört zu libssh; die Apache-Lizenz passt zu GPL 3, nicht zu GPL 2"),
    "pixman": Teil("MIT", "https://gitlab.freedesktop.org/pixman/pixman", _eigen("pixman")),
}
# Durch Schalter, Abhängigkeiten oder Spuren in der ffmpeg.exe belegt, aber ohne Fassung
OHNE_FASSUNG = {
    "brotli": Teil("MIT", "https://github.com/google/brotli", _eigen("brotli")),
    "bzip2": Teil("bzip2-1.0.6", "https://sourceware.org/bzip2/", _eigen("bzip2")),
    "expat": Teil("MIT", "https://github.com/libexpat/libexpat", _eigen("expat")),
    "fontconfig": Teil("MIT (alte Form)", "https://gitlab.freedesktop.org/fontconfig/fontconfig", _eigen("fontconfig")),
    "libiconv": Teil("LGPL-2.1-or-later", "https://www.gnu.org/software/libiconv/", _LGPL21),
    "libidn2": Teil("LGPL-3.0-or-later oder GPL-2.0-or-later", "https://gitlab.com/libidn/libidn2", _eigen("libidn2", *_LGPL3)),
    "libogg": Teil("BSD-3-Clause", "https://github.com/xiph/ogg", _eigen("ogg")),
    "libpng": Teil("libpng-2.0", "https://github.com/pnggroup/libpng", _eigen("libpng")),
    "libtasn1": Teil("LGPL-2.1-or-later", "https://gitlab.com/gnutls/libtasn1", _eigen("libtasn1", *_LGPL21)),
    "libunistring": Teil("LGPL-3.0-or-later oder GPL-2.0-or-later", "https://www.gnu.org/software/libunistring/", _eigen("libunistring", *_LGPL3),
                         "nur erschlossen: libidn2 braucht sie"),
    "libxml2": Teil("MIT", "https://gitlab.gnome.org/GNOME/libxml2", _eigen("libxml2")),
    "mingw-w64": Teil("ZPL-2.1, MIT und weitere", "https://www.mingw-w64.org/", _eigen("mingw-w64"), "Laufzeitteile und winpthreads"),
    "xz (liblzma)": Teil("0BSD", "https://github.com/tukaani-project/xz", _eigen("xz")),
    "zlib": Teil("Zlib", "https://github.com/madler/zlib", _eigen("zlib")),
}
FFMPEG = Teil("GPL-3.0-or-later", "https://github.com/FFmpeg/FFmpeg", _eigen("FFmpeg"))
WEITERE_TEXTE = {"Python-Bestandteile.rst", "NSIS.txt"}


class Bau(NamedTuple):
    """Was der FFmpeg-Bau über sich selbst sagt."""
    fassung: str
    commit: str
    schalter: str
    compiler: str
    genannt: dict[str, str]
    gefunden: dict[str, str]


def _muss(muster: str, text: str, was: str) -> str:
    treffer = re.search(muster, text, re.MULTILINE)
    if not treffer:
        sys.exit(f"FFmpeg-Bau: {was} nicht gefunden.")
    return treffer[1].strip()


def lies_bau(readme: str, exe: bytes) -> Bau:
    readme = readme.replace("\r\n", "\n")
    fassung = _muss(r"^Version: (\S+)", readme, "Version")
    commit = _muss(r"^Source Code: \S+/commit/([0-9a-f]{7,40})$", readme, "Commit")
    if not FFMPEG_COMMIT.startswith(commit):
        sys.exit(f"FFmpeg-Bau: Er nennt den Commit {commit}, erwartet war {FFMPEG_COMMIT}.")
    liste = _muss(r"external libraries' versions:\s*\n((?:\s*\S.*\n?)+)", readme, "Liste der Bibliotheken")
    genannt = {}
    for zeile in filter(str.strip, liste.splitlines()):
        name, _, version = zeile.strip().partition(" ")
        genannt[name] = version.strip().rstrip(".")
    text = exe.decode("latin-1")
    schalter = _muss(r"(--enable-gpl --enable-version3 [ -~]+)", text, "Schalter")
    if "nonfree" in schalter:
        sys.exit("FFmpeg-Bau: Mit --enable-nonfree darf er nicht weitergegeben werden.")
    # Bibliotheken aus dem README tragen ihre Fassung schon dort
    gefunden = {n: v for n, v in sorted(re.findall(r"\.\./([a-z][a-z0-9]*)-(\d+(?:\.\d+)+)/", text)) if n not in genannt}
    for art, da, bekannt in (("README", genannt, GENANNT), ("ffmpeg.exe", gefunden, GEFUNDEN)):
        if da.keys() != bekannt.keys():
            sys.exit(f"FFmpeg-Bau: Die Bibliotheken laut {art} passen nicht zu tools/fremde_teile.py. "
                     f"Neu: {sorted(da.keys() - bekannt.keys())}, weg: {sorted(bekannt.keys() - da.keys())}")
    return Bau(fassung, commit, schalter, _muss(r"(gcc \d[ -~]+)", text, "Compiler"), genannt, gefunden)


def _zeile(name: str, version: str, teil: Teil) -> str:
    stand = re.search(r"-g([0-9a-f]{7,40})$", version)
    zeilen = [f"{name} {version}".rstrip(), f"  Quelle: {teil.quelle}" + (f", Commit {stand[1]}" if stand else ""), f"  Lizenz: {teil.lizenz}, siehe {', '.join(teil.texte)}"]
    return "\n".join(zeilen + ([f"  Hinweis: {teil.hinweis}"] if teil.hinweis else []))


def ffmpeg_text(bau: Bau) -> str:
    baustein = BAUSTEINE["ffmpeg.zip"]
    abschnitte = [
        f"""FFmpeg {bau.fassung}: Quellen und Bau

In short (English): ffmpeg.exe is an unmodified GPL-3.0 build by www.gyan.dev. This file says where to find the source code of
FFmpeg and of the libraries linked into it, and how it was configured. The license texts are in this folder.

Clipsel startet programm\\ffmpeg\\ffmpeg.exe als eigenes Programm. Die Datei ist unverändert aus diesem Paket übernommen:
  {baustein.adresse}
  SHA-256 {baustein.sha256}
Sie steht als Ganzes unter der GPL 3 (GPL-3.0.txt), denn sie ist mit --enable-gpl und --enable-version3 gebaut.
Was der Bau selbst über sich sagt, steht unverändert in FFmpeg-README.txt.""",
        f"""QUELLTEXT VON FFMPEG

  git clone {FFMPEG.quelle}.git
  git checkout {FFMPEG_COMMIT}
Das ist die Fassung n{baustein.fassung}. Als Archiv: https://ffmpeg.org/releases/ffmpeg-{baustein.fassung}.tar.xz
Lizenzhinweise von FFmpeg: ffmpeg/FFmpeg.txt
Dieses Programm beruht zum Teil auf der Arbeit der Independent JPEG Group.
(This software is based in part on the work of the Independent JPEG Group.)""",
        f"""BAU

Compiler: {bau.compiler}, 64 Bit, statisch gebunden
Umgebung: MSYS2 (UCRT64). Pfade in der ffmpeg.exe deuten auf die media-autobuild_suite: https://github.com/m-ab-s/media-autobuild_suite
Aufruf im Quelltext, nachdem die Bibliotheken unten für diese Umgebung gebaut oder installiert sind:
  ./configure {bau.schalter}
  make""",
        "BIBLIOTHEKEN IN DER FFMPEG.EXE, FASSUNG LAUT README DES BAUS\n\n" + "\n".join(_zeile(n, v, GENANNT[n]) for n, v in bau.genannt.items()),
        "WEITERE BIBLIOTHEKEN, FASSUNG AUS PFADEN IN DER FFMPEG.EXE\n\n" + "\n".join(_zeile(n, v, GEFUNDEN[n]) for n, v in bau.gefunden.items()),
        "WEITERE BIBLIOTHEKEN, DEREN FASSUNG DER BAU NICHT NENNT\n\n" + "\n".join(_zeile(n, "", t) for n, t in OHNE_FASSUNG.items()),
        """WAS OFFEN IST

- www.gyan.dev nennt keine eigenen Bauskripte und keine Änderungen an den Quellen. Ob es welche gibt, ist hier nicht bekannt.
- Bei den Bibliotheken der letzten Liste fehlt die genaue Fassung. Weitere kleine Hilfsbibliotheken sind nicht ausgeschlossen.
- Manche Lizenztexte stammen aus einer anderen Fassung derselben Bibliothek. Die erste Zeile der Datei nennt dann die Herkunft.""",
    ]
    return "\n\n\n".join(abschnitte) + "\n"


def uebersicht(version: str) -> str:
    python, webview, ffmpeg = BAUSTEINE["python.nupkg"], BAUSTEINE["wv.nupkg"], BAUSTEINE["ffmpeg.zip"]
    return f"""Clipsel {version}: GPL-3.0, siehe GPL-3.0.txt
Der Quelltext dieser Fassung liegt unter programm\\clipping, die Skripte für den Bau unter programm\\tools.
Symbol, Signaltöne und Wasserzeichen gehören zu Clipsel. Schriften liegen nicht bei, die Oberfläche benutzt die des Systems. Das Wasserzeichen
ist ein Bild, gesetzt in Noto Sans (SIL Open Font License 1.1).

In short (English): Clipsel is licensed under the GPL 3. This folder holds the licenses of all third-party parts and says where they come from.


FREMDE TEILE

FFmpeg {ffmpeg.fassung} (essentials build von www.gyan.dev), GPL-3.0
  Datei:    programm\\ffmpeg\\ffmpeg.exe, unverändert, läuft als eigenes Programm
  Herkunft: {ffmpeg.adresse}
  SHA-256:  {ffmpeg.sha256}
  Quellen, Bau, enthaltene Bibliotheken und ihre Lizenzen: FFmpeg-Quellen.txt

Python {python.fassung}, Python Software Foundation License 2
  Dateien:  Ordner python. Die Standardbibliothek liegt gekürzt und vorübersetzt in python313.zip.
  Herkunft: {python.adresse}
  SHA-256:  {python.sha256}
  Quelle:   https://github.com/python/cpython/tree/v{python.fassung}
  Lizenzen: Python.txt, dazu Python-Bestandteile.txt für die darin enthaltenen fremden Teile

Microsoft Visual C++ Runtime, nicht frei
  Dateien:  python\\vcruntime140.dll und python\\vcruntime140_1.dll, aus dem Paket von Python
  Lizenz:   Bedingungen von Microsoft für „Distributable Code“, siehe Python.txt, „Additional Conditions for this Windows binary build“.
            Ihren Quelltext gibt Microsoft nicht heraus. FFmpeg braucht sie nicht.

Microsoft WebView2 Loader {webview.fassung}, BSD-3-Clause
  Datei:    programm\\clipping\\windows\\WebView2Loader.dll
  Herkunft: {webview.adresse}
  SHA-256:  {webview.sha256}
  Lizenzen: WebView2Loader.txt, dazu WebView2-NOTICE.txt aus demselben Paket
            Die Lizenz ist frei, das Paket enthält aber nur die fertige Datei und nicht ihren Quelltext.
  Die WebView2-Laufzeit selbst liegt nicht bei, sie gehört zu Windows oder wird von Microsoft bezogen.

NSIS, zlib/libpng-Lizenz, das Kompressionsmodul Common Public License 1.0 mit Ausnahme
  Nur in Clipsel-Setup.exe und Deinstallieren.exe, siehe dort NSIS.txt. Quelle: https://nsis.sourceforge.io/
"""


def nsis_text(version: str) -> str:
    return f"""NSIS {version}: Damit sind Clipsel-Setup.exe und Deinstallieren.exe gebaut. Quelle: https://nsis.sourceforge.io/
Das Skript dazu liegt unter programm\\tools\\clipsel.nsi.

""" + (TEXTE / "NSIS.txt").read_text("utf-8")


def ffmpeg_teile() -> list[Teil]:
    return [FFMPEG, *GENANNT.values(), *GEFUNDEN.values(), *OHNE_FASSUNG.values()]


def lege_texte_ab(ziel: Path) -> None:
    for name in sorted({text for teil in ffmpeg_teile() for text in teil.texte}):
        (ziel / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TEXTE / name, ziel / name)
    shutil.copyfile(TEXTE / "Python-Bestandteile.rst", ziel / "Python-Bestandteile.txt")
