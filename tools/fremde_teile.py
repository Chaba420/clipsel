"""Die fremden Teile im Windows-Paket: Fassung, Herkunft und Lizenz. Daraus schreibt windows_paket.py den Ordner `lizenzen`.

Was sich mit einem Baustein ändert, kommt beim Bauen aus dem Baustein selbst: die Bibliotheken von FFmpeg aus den Bauskripten, Schalter
und Compiler aus der ffmpeg.exe. Steckt dort etwas, das hier fehlt, bricht der Bau ab. So veralten die Angaben nicht unbemerkt.
"""
from __future__ import annotations

import io
import re
import shutil
import sys
import textwrap
import zipfile
from pathlib import Path
from typing import NamedTuple

TEXTE = Path(__file__).resolve().parent / "lizenzen"  # die Lizenztexte, die kein Baustein selbst mitbringt


class Baustein(NamedTuple):
    fassung: str
    adresse: str
    sha256: str


class Teil(NamedTuple):
    lizenz: str
    texte: tuple[str, ...]  # unterhalb von TEXTE
    hinweis: str = ""


BAUSTEINE = {
    "python.nupkg": Baustein(
        "3.13.17", "https://api.nuget.org/v3-flatcontainer/python/3.13.17/python.3.13.17.nupkg",
        "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5"),
    "wv.nupkg": Baustein(
        "1.0.4443.33", "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4443.33/microsoft.web.webview2.1.0.4443.33.nupkg",
        "a570cb0767db31c525040c4f889aa32cedbd71ff92d5fc2e0e98b85f9530d44b"),
    # Nichts Älteres nehmen: Bis zum 7.11.2026 steckte zvbi in den GPL-Bauten, und das hat Teile, die nur unter der GPL 2 stehen.
    # Der letzte Bau eines Monats bleibt zwei Jahre liegen, dieser also bis etwa Dezember 2028. Danach hilft nur die eigene Kopie.
    "ffmpeg.zip": Baustein(
        "n9.1-70-g8012bd6348",
        "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-31-12-43/ffmpeg-n9.1-70-g8012bd6348-win64-gpl-9.1.zip",
        "ba936c68e91db64e31774f1f01d91d205dbeb9f9832efd32d587ff6d71af009c"),
    # Die Bauskripte dazu: der Commit, auf den das Tag autobuild-2026-12-31-12-43 zeigt. Sie nennen Quelle und Commit jeder Bibliothek.
    "btbn.zip": Baustein(
        "f9657781b2b015692f7de1cbb54cb5a8301eb323", "https://github.com/FFmpeg-Builds/FFmpeg-Builds/archive/f9657781b2b015692f7de1cbb54cb5a8301eb323.zip",
        "a33167a5985ab68909bb21097ea0c71c68cc4d11413f93f6c07b596ef786309a"),
}
FFMPEG_COMMIT = "8012bd6348d71fba31006a7eb94d8d9c3b877be2"  # steht gekürzt in der Fassung des Baus
CROSSTOOL_COMMIT = "fbb637297fef385204304f5ee32a168ea6145280"  # ebenso in der des Compilers

_GPL2 = ("texte/GPL-2.txt",)
_LGPL2 = ("texte/LGPL-2.txt",)
_LGPL21 = ("texte/LGPL-2.1.txt",)
_LGPL3 = ("texte/LGPL-3.txt", "texte/GPL-2.txt")
_APACHE = ("texte/Apache-2.0.txt",)
_MPL2 = ("texte/MPL-2.0.txt",)
_RUST = ("ffmpeg/Rust-Pakete.txt", "texte/Apache-2.0.txt")


def _eigen(name: str, *weitere: str) -> tuple[str, ...]:
    return (f"ffmpeg/{name}.txt", *weitere)


# Was in der ffmpeg.exe steckt. Schlüssel: Name des Bauskripts; die zweite Quelle eines Skripts trägt eine 2. Adresse und Commit stehen im Skript.
GENANNT = {
    "mingw-std-threads": Teil("BSD-2-Clause", _eigen("mingw-std-threads"), "nur Kopfdateien"),
    "mingw": Teil("ZPL-2.1, MIT und weitere", _eigen("mingw"), "Laufzeitteile und winpthreads"),
    "libiconv": Teil("LGPL-2.1-or-later", _LGPL21),
    "libiconv2": Teil("LGPL-2.1-or-later und freiere", _eigen("libiconv2", *_LGPL21), "gnulib, einzelne Hilfsdateien in libiconv"),
    "zlib": Teil("Zlib", _eigen("zlib")),
    "fftw3": Teil("GPL-2.0-or-later", _eigen("fftw3", *_GPL2), "gehört zu rubberband"),
    "fribidi": Teil("LGPL-2.1-or-later", _LGPL21),
    "gmp": Teil("LGPL-3.0-or-later oder GPL-2.0-or-later", _LGPL3, "Kopie des Projekts https://gmplib.org/ bei BtbN"),
    "libogg": Teil("BSD-3-Clause", _eigen("libogg")),
    "libpng": Teil("libpng-2.0", _eigen("libpng")),
    "libxml2": Teil("MIT", _eigen("libxml2")),
    "openssl": Teil("Apache-2.0", _eigen("openssl"), "gehört zu libcurl, libssh und srt; die Apache-Lizenz passt zu GPL 3, nicht zu GPL 2"),
    "xz": Teil("0BSD", _eigen("xz"), "liblzma"),
    "brotli": Teil("MIT", _eigen("brotli")),
    "freetype": Teil("FreeType License (FTL) oder GPL-2.0", _eigen("freetype"), "hier unter der FTL"),
    "fontconfig": Teil("MIT (alte Form)", _eigen("fontconfig")),
    "harfbuzz": Teil("MIT (alte Form)", _eigen("harfbuzz")),
    "lcms2": Teil("MIT", _eigen("lcms2")),
    "libffi": Teil("MIT", _eigen("libffi")),
    "libsamplerate": Teil("BSD-2-Clause", _eigen("libsamplerate")),
    "libudfread": Teil("LGPL-2.1-or-later", _LGPL21),
    "libunibreak": Teil("Zlib", _eigen("libunibreak")),
    "libvorbis": Teil("BSD-3-Clause", _eigen("libvorbis")),
    "opencl": Teil("Apache-2.0", _APACHE, "nur Kopfdateien"),
    "opencl2": Teil("Apache-2.0", _APACHE, "OpenCL-ICD-Loader"),
    "pcre2": Teil("BSD-3-Clause mit Ausnahme", _eigen("pcre2")),
    "pixman": Teil("MIT", _eigen("pixman")),
    "vmaf": Teil("BSD-2-Clause-Patent", _eigen("vmaf")),
    "xxhash": Teil("BSD-2-Clause", _eigen("xxhash")),
    "vulkan-headers": Teil("Apache-2.0 oder MIT", _eigen("vulkan-headers", *_APACHE), "nur Kopfdateien"),
    "vulkan-loader": Teil("MIT", _eigen("vulkan-loader"), "lädt vulkan-1.dll erst bei Bedarf"),
    "vulkan-loader2": Teil("Apache-2.0 oder MIT", _eigen("vulkan-headers", *_APACHE), "nur Kopfdateien"),
    "shaderc": Teil("Apache-2.0", _eigen("shaderc", *_APACHE), "enthält glslang und SPIRV-Tools, deren Stand in der Datei DEPS steht"),
    "spirv-cross": Teil("Apache-2.0", _APACHE),
    "spirv-headers": Teil("MIT", _eigen("spirv-headers"), "nur Kopfdateien"),
    "amf": Teil("MIT", _eigen("amf"), "nur Kopfdateien"),
    "aom": Teil("BSD-2-Clause", _eigen("aom")),
    "avisynth": Teil("GPL-2.0-or-later mit Ausnahme", _eigen("avisynth", *_GPL2), "nur Kopfdateien"),
    "chromaprint": Teil("MIT, Teile LGPL-2.1-or-later, kissfft BSD-3-Clause", _eigen("chromaprint", *_LGPL21)),
    "dav1d": Teil("BSD-2-Clause", _eigen("dav1d")),
    "davs2": Teil("GPL-2.0-or-later", _GPL2),
    "zstd": Teil("BSD-3-Clause oder GPL-2.0", _eigen("zstd"), "gehört zu libcurl, hier unter BSD"),
    "libpsl": Teil("MIT", _eigen("libpsl"), "gehört zu libcurl"),
    "libpsl2": Teil("MPL-2.0", _MPL2, "die Public Suffix List, als Tabelle in libpsl"),
    "nghttp2": Teil("MIT", _eigen("nghttp2"), "gehört zu libcurl"),
    "nghttp3": Teil("MIT", _eigen("nghttp3"), "gehört zu libcurl, enthält sfparse"),
    "ngtcp2": Teil("MIT", _eigen("ngtcp2"), "gehört zu libcurl"),
    "libcurl": Teil("curl (MIT-artig)", _eigen("libcurl"), "Clipsel benutzt es nicht"),
    "libdvdcss": Teil("GPL-2.0-or-later", _GPL2),
    "libdvdread": Teil("GPL-2.0-or-later", _GPL2),
    "libdvdnav": Teil("GPL-2.0-or-later", _GPL2),
    "ffnvcodec": Teil("MIT", _eigen("ffnvcodec"), "nur Kopfdateien"),
    "frei0r": Teil("GPL-2.0-or-later", _GPL2, "nur Kopfdateien"),
    "gme": Teil("LGPL-2.1-or-later", _LGPL21),
    "kvazaar": Teil("BSD-3-Clause", _eigen("kvazaar")),
    "lcevcdec": Teil("BSD-3-Clause-Clear", _eigen("lcevcdec"), "die Lizenz erteilt ausdrücklich keine Patentrechte"),
    "libaribb24": Teil("LGPL-3.0-or-later", _LGPL3),
    "libaribcaption": Teil("MIT", _eigen("libaribcaption")),
    "libass": Teil("ISC", _eigen("libass")),
    "libbluray": Teil("LGPL-2.1-or-later", _LGPL21),
    "libjxl": Teil("BSD-3-Clause", _eigen("libjxl"), "enthält highway"),
    "libmp3lame": Teil("LGPL-2.0-or-later", _eigen("libmp3lame", *_LGPL2)),
    "libopus": Teil("BSD-3-Clause", _eigen("libopus")),
    "libplacebo": Teil("LGPL-2.1-or-later", _LGPL21, "enthält fast_float"),
    "mbedtls": Teil("Apache-2.0 oder GPL-2.0-or-later", _eigen("mbedtls", *_APACHE), "gehört zu librist, enthält TF-PSA-Crypto"),
    "librist": Teil("BSD-2-Clause", _eigen("librist")),
    "glib": Teil("LGPL-2.1-or-later", _LGPL21, "enthält gvdb und proxy-libintl (LGPL-2.0-or-later)"),
    "cairo": Teil("LGPL-2.1 oder MPL-1.1", _eigen("cairo", *_LGPL21, "texte/MPL-1.1.txt")),
    "pango": Teil("LGPL-2.0-or-later", _LGPL2),
    "librsvg": Teil("LGPL-2.1-or-later", _LGPL21 + _RUST, "in Rust geschrieben, Cargo.lock nennt die Fassungen der Pakete"),
    "libssh": Teil("LGPL-2.1 mit Ausnahme für OpenSSL", _eigen("libssh")),
    "libtheora": Teil("BSD-3-Clause", _eigen("libtheora")),
    "libvpx": Teil("BSD-3-Clause", _eigen("libvpx")),
    "libwebp": Teil("BSD-3-Clause", _eigen("libwebp")),
    "libzmq": Teil("MPL-2.0", _MPL2),
    "lv2": Teil("ISC", _eigen("lv2")),
    "serd": Teil("ISC", _eigen("serd")),
    "zix": Teil("ISC", _eigen("zix")),
    "sord": Teil("ISC", _eigen("sord")),
    "sratom": Teil("ISC", _eigen("sratom")),
    "lilv": Teil("ISC", _eigen("lilv")),
    "onevpl": Teil("MIT", _eigen("onevpl")),
    "openal": Teil("LGPL-2.0-or-later, Teile BSD-3-Clause und Apache-2.0", _eigen("openal", *_LGPL2, *_APACHE)),
    "openapv": Teil("BSD-3-Clause", _eigen("openapv")),
    "opencore-amr": Teil("Apache-2.0", _eigen("opencore-amr", *_APACHE)),
    "openh264": Teil("BSD-2-Clause", _eigen("openh264")),
    "openjpeg": Teil("BSD-2-Clause", _eigen("openjpeg")),
    "openmpt": Teil("BSD-3-Clause", _eigen("openmpt")),
    "rav1e": Teil("BSD-2-Clause", _eigen("rav1e", *_RUST), "in Rust geschrieben, Cargo.lock nennt die Fassungen der Pakete"),
    "rubberband": Teil("GPL-2.0-or-later", _GPL2),
    "sdl": Teil("Zlib", _eigen("sdl")),
    "snappy": Teil("BSD-3-Clause", _eigen("snappy")),
    "soxr": Teil("LGPL-2.1-or-later", _eigen("soxr", *_LGPL21)),
    "srt": Teil("MPL-2.0", _MPL2),
    "svtav1": Teil("BSD-3-Clause-Clear", _eigen("svtav1")),
    "twolame": Teil("LGPL-2.1-or-later", _LGPL21),
    "uavs3d": Teil("BSD-3-Clause", _eigen("uavs3d")),
    "libva": Teil("MIT", _eigen("libva")),
    "vapoursynth": Teil("LGPL-2.1-or-later", _LGPL21, "nur Kopfdateien"),
    "vidstab": Teil("LGPL-2.1-or-later", _eigen("vidstab", *_LGPL21)),
    "vvenc": Teil("BSD-3-Clause-Clear", _eigen("vvenc")),
    "x264": Teil("GPL-2.0-or-later", _GPL2),
    "x265": Teil("GPL-2.0-or-later", _GPL2),
    "xavs2": Teil("GPL-2.0-or-later", _GPL2),
    "xvid": Teil("GPL-2.0-or-later", _GPL2),
    "zimg": Teil("WTFPL-2.0", _eigen("zimg"), "enthält graphengine"),
}
# Steht in den Skripten, aber nicht in dieser ffmpeg.exe
NICHT_DABEI = {
    **dict.fromkeys(("xorg-macros", "xcbproto", "xproto", "xtrans", "libxau", "libxcb", "libx11", "libxext", "libxfixes", "libxi", "libxinerama", "libxrender",
                     "libxscrnsaver", "libxxf86vm", "libglvnd", "libxcursor", "libxrandr", "libxv", "pulseaudio", "libpciaccess", "libdrm"), "nur unter Linux"),
    **dict.fromkeys(("ffnvcodec2", "ffnvcodec3"), "für ältere Fassungen von FFmpeg"),
    **dict.fromkeys(("fdk-aac", "zvbi"), "nur im Bau „nonfree“, der nicht weitergegeben werden darf"), "whisper": "im Skript abgeschaltet",
}
# Kein eigenes Skript: vom Compiler oder in den Quellen der Bibliotheken enthalten
MITGELIEFERT = {
    "gcc 16.2.0": Teil("GPL-3.0-or-later mit GCC Runtime Library Exception", _eigen("gcc"), "Laufzeitteile des Compilers: libgcc, libstdc++, libgomp; https://gcc.gnu.org/"),
    "Rust 1.100.1": Teil("Apache-2.0 oder MIT", _RUST, "Standardbibliothek; https://github.com/rust-lang/rust, Commit 20ddd01716a87c0fcf06ae4752d85a4abc15bcdf"),
    "Pakete für Rust": Teil("meist MIT oder Apache-2.0, einzelne MPL-2.0, BSD, ISC, Zlib, Unicode-3.0", _RUST + _MPL2,
                            "aus https://crates.io/, Fassungen und Prüfsummen in Cargo.lock von librsvg und rav1e"),
    "glslang": Teil("BSD-3-Clause und weitere", _eigen("glslang"), "in shaderc; https://github.com/KhronosGroup/glslang"),
    "SPIRV-Tools": Teil("Apache-2.0", _APACHE, "in shaderc; https://github.com/KhronosGroup/SPIRV-Tools"),
    "highway": Teil("Apache-2.0 oder BSD-3-Clause", _APACHE, "in libjxl; https://github.com/google/highway"),
    "fast_float": Teil("Apache-2.0, MIT oder BSL-1.0", _APACHE, "in libplacebo; https://github.com/fastfloat/fast_float"),
    "TF-PSA-Crypto": Teil("Apache-2.0 oder GPL-2.0-or-later", _APACHE, "in mbedtls; https://github.com/Mbed-TLS/TF-PSA-Crypto"),
    "sfparse": Teil("MIT", _eigen("sfparse"), "in nghttp3; https://github.com/ngtcp2/sfparse"),
    "proxy-libintl": Teil("LGPL-2.0-or-later", _LGPL2, "in glib; https://github.com/frida/proxy-libintl"),
}
# Kein Baustein zum Herunterladen: tools/rauschmodell.py hat das Modell aus rnn_data.c umgeschrieben, es liegt im Quelltext
RNNOISE = Baustein("0.1.1", "https://gitlab.xiph.org/xiph/rnnoise/-/blob/6cbfd53eb348a8d394e0757b4025c6ded34eb2b6/src/rnn_data.c",
                   "7b90ed18f065a34597d80b4c00e140a7c5eb6380ef8c9c6bf265384c944ae708")
FFMPEG_QUELLE = "https://github.com/FFmpeg/FFmpeg"
FFMPEG = Teil("GPL-3.0-or-later", _eigen("FFmpeg"))
WEITERE_TEXTE = {"Python-Bestandteile.rst", "NSIS.txt", "RNNoise.txt"}


class Quelle(NamedTuple):
    adresse: str
    stand: str  # Commit, Tag oder bei Subversion die Revision


class Bau(NamedTuple):
    """Was Bauskripte und ffmpeg.exe über den Bau sagen."""
    schalter: str
    compiler: str
    quellen: dict[str, Quelle]


def lies_skripte(archiv: bytes) -> dict[str, Quelle]:
    """Jede Quelle aus `scripts.d`, auch die der Skripte, die dieser Bau nicht benutzt."""
    quellen: dict[str, Quelle] = {}
    with zipfile.ZipFile(io.BytesIO(archiv)) as z:
        for pfad in sorted(z.namelist()):
            if "/scripts.d/" not in pfad or not pfad.endswith(".sh"):
                continue
            werte = dict(re.findall(r'^SCRIPT_(\w+)="(.+)"$', z.read(pfad).decode("utf-8"), re.MULTILINE))
            for nummer in ("", *(n[4:] for n in werte if re.fullmatch(r"REPO\d", n))):
                if f"REPO{nummer}" not in werte:
                    continue
                name = re.sub(r"^\d+-", "", Path(pfad).stem) + nummer
                quelle = Quelle(werte[f"REPO{nummer}"], werte.get(f"COMMIT{nummer}") or werte.get(f"REV{nummer}", ""))
                if not quelle.stand or quellen.setdefault(name, quelle) != quelle:
                    sys.exit(f"FFmpeg-Bau: Das Skript {pfad} nennt keinen eindeutigen Stand.")
    return quellen


def _muss(muster: str, text: str, was: str) -> str:
    treffer = re.search(muster, text)
    if not treffer:
        sys.exit(f"FFmpeg-Bau: {was} nicht gefunden.")
    return treffer[1].strip()


def lies_bau(skripte: bytes, exe: bytes) -> Bau:
    text, fassung = exe.decode("latin-1"), BAUSTEINE["ffmpeg.zip"].fassung
    if not re.search(rf"\0{re.escape(fassung)}-\d{{8}}\0", text):
        sys.exit(f"FFmpeg-Bau: Die ffmpeg.exe nennt nicht die Fassung {fassung}.")
    if not FFMPEG_COMMIT.startswith(fassung.rpartition("-g")[2]):
        sys.exit(f"FFmpeg-Bau: Zur Fassung {fassung} passt der Commit {FFMPEG_COMMIT} nicht.")
    schalter = _muss(r"(--prefix=[ -~]+)", text, "Schalter")
    if "--enable-gpl --enable-version3" not in schalter:
        sys.exit("FFmpeg-Bau: Er steht nicht unter der GPL 3.")
    if "nonfree" in schalter or any(f"--disable-{name}" not in schalter for name in ("libfdk-aac", "libzvbi")):
        sys.exit("FFmpeg-Bau: Mit --enable-nonfree, libfdk-aac oder libzvbi darf er nicht weitergegeben werden.")
    compiler = _muss(r"(gcc \d[ -~]+)", text, "Compiler")
    if _muss(r"_([0-9a-f]{7,})\)", compiler, "Stand von crosstool-NG") != CROSSTOOL_COMMIT[:7]:
        sys.exit(f"FFmpeg-Bau: Er ist mit einem anderen Compiler gebaut: {compiler}")
    quellen, bekannt = lies_skripte(skripte), GENANNT.keys() | NICHT_DABEI.keys()
    if quellen.keys() != bekannt:
        sys.exit("FFmpeg-Bau: Die Bauskripte passen nicht zu tools/fremde_teile.py. "
                 f"Neu: {sorted(quellen.keys() - bekannt)}, weg: {sorted(bekannt - quellen.keys())}")
    return Bau(schalter, compiler, {name: quellen[name] for name in GENANNT})


def _zeile(name: str, teil: Teil, quelle: Quelle | None = None) -> str:
    zeilen = [name]
    if quelle:
        art = "Revision" if "svn" in quelle.adresse else "Commit" if re.fullmatch("[0-9a-f]{40}", quelle.stand) else "Tag"
        zeilen.append(f"  Quelle: {quelle.adresse}, {art} {quelle.stand}")
    zeilen.append(f"  Lizenz: {teil.lizenz}, siehe {', '.join(dict.fromkeys(teil.texte))}")
    return "\n".join(zeilen + ([f"  Hinweis: {teil.hinweis}"] if teil.hinweis else []))


def ffmpeg_text(bau: Bau) -> str:
    baustein, skripte = BAUSTEINE["ffmpeg.zip"], BAUSTEINE["btbn.zip"]
    abschnitte = [
        f"""FFmpeg {baustein.fassung}: Quellen und Bau

In short (English): ffmpeg.exe is an unmodified GPL-3.0 build by BtbN. This file says where to find the source code of FFmpeg and of
the libraries linked into it. The complete build scripts are in FFmpeg-Bauskripte.zip, the license texts are in this folder.

Clipsel startet programm\\ffmpeg\\ffmpeg.exe als eigenes Programm. Die Datei ist unverändert aus diesem Paket übernommen:
  {baustein.adresse}
  SHA-256 {baustein.sha256}
Sie steht als Ganzes unter der GPL 3 (GPL-3.0.txt), denn sie ist mit --enable-gpl und --enable-version3 gebaut.""",
        f"""QUELLTEXT VON FFMPEG

  git clone {FFMPEG_QUELLE}.git
  git checkout {FFMPEG_COMMIT}
Das ist der Zweig release/9.1, 70 Änderungen nach n9.1. Als Archiv: {FFMPEG_QUELLE}/archive/{FFMPEG_COMMIT}.tar.gz
Lizenzhinweise von FFmpeg: ffmpeg/FFmpeg.txt
Dieses Programm beruht zum Teil auf der Arbeit der Independent JPEG Group.
(This software is based in part on the work of the Independent JPEG Group.)""",
        f"""BAU

Die Bauskripte liegen unverändert bei: FFmpeg-Bauskripte.zip. Sie laden jede Quelle im Stand unten, ändern einzelne davon (Ordner
patches und Befehle in scripts.d) und bauen alles unter Linux mit Docker. Herkunft:
  {skripte.adresse}
  SHA-256 {skripte.sha256}
Aufruf darin: ./makeimage.sh win64 gpl 9.1 und dann ./build.sh win64 gpl 9.1
  Damit build.sh genau diesen Stand von FFmpeg baut, darin nach dem „git clone“ und „cd ffmpeg“ einfügen: git checkout {FFMPEG_COMMIT}
Compiler: {bau.compiler}, 64 Bit, statisch gebunden
  crosstool-NG: https://github.com/crosstool-ng/crosstool-ng, Commit {CROSSTOOL_COMMIT}
Schalter laut ffmpeg.exe:
  ./configure {bau.schalter}""",
        "BIBLIOTHEKEN IN DER FFMPEG.EXE, STAND LAUT BAUSKRIPTEN\n\n" + "\n".join(_zeile(n, GENANNT[n], q) for n, q in bau.quellen.items()),
        "DARIN ENTHALTEN ODER VOM COMPILER\n\n" + "\n".join(_zeile(n, t) for n, t in MITGELIEFERT.items()),
        """WAS OFFEN IST

- Die Skripte legen die Quellen fest, aber nicht jedes Werkzeug: Ubuntu, CMake, Meson, NASM und Rust kamen in der am Tag des Baus
  neuesten Fassung dazu. Die von GCC und Rust stehen in der ffmpeg.exe. Ein neuer Bau ergibt deshalb nicht dieselbe Datei Byte für Byte.
- Manche Bibliothek ist gebaut, aber vielleicht nur zum Teil in der ffmpeg.exe. Die Liste nennt dann eher zu viel als zu wenig.""",
    ]
    return "\n\n\n".join(abschnitte) + "\n"


# Zusätzliche Erlaubnis des Urhebers nach GPL 3, § 7. Sonst dürften andere das Windows-Paket nicht weitergeben. Steht wortgleich in der README.
ZUSATZ = (
    "Additional permission under GNU GPL version 3 section 7: If you modify this Program, or any covered work, by linking or combining it "
    "with the Microsoft Visual C++ Runtime or the Microsoft WebView2 Loader (or a modified version of either), containing parts covered by "
    "the terms of their licenses, the licensors of this Program grant you additional permission to convey the resulting work.")


def uebersicht(version: str) -> str:
    python, webview, ffmpeg, skripte = (BAUSTEINE[name] for name in ("python.nupkg", "wv.nupkg", "ffmpeg.zip", "btbn.zip"))
    return f"""Clipsel {version}: GPL-3.0, siehe GPL-3.0.txt
Copyright © 2026–2027 Chaba420. Ohne jede Gewährleistung, siehe Abschnitte 15 und 16 der Lizenz.
Der Quelltext dieser Fassung liegt unter programm\\clipping, die Skripte für den Bau unter programm\\tools.
Symbol, Signaltöne und Wasserzeichen gehören zu Clipsel. Schriften liegen nicht bei, die Oberfläche benutzt die des Systems. Das Wasserzeichen
ist ein Bild, gesetzt in Noto Sans (SIL Open Font License 1.1).

In short (English): Clipsel is licensed under the GPL 3. This folder holds the licenses of all third-party parts and says where they come from.


ZUSÄTZLICHE ERLAUBNIS

Damit auch andere Clipsel zusammen mit der Laufzeit von Visual C++ und dem WebView2 Loader weitergeben dürfen, gilt zusätzlich zur GPL:

{textwrap.fill(ZUSATZ, 140)}


FREMDE TEILE

FFmpeg {ffmpeg.fassung} (Bau „win64-gpl“ von BtbN), GPL-3.0
  Datei:    programm\\ffmpeg\\ffmpeg.exe, unverändert, läuft als eigenes Programm
  Herkunft: {ffmpeg.adresse}
  SHA-256:  {ffmpeg.sha256}
  Quellen, Bau, enthaltene Bibliotheken und ihre Lizenzen: FFmpeg-Quellen.txt
  Bauskripte: FFmpeg-Bauskripte.zip, MIT-Lizenz (Datei LICENSE darin), unverändert aus
            {skripte.adresse}
            Commit {skripte.fassung}, SHA-256 {skripte.sha256}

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

RNNoise {RNNOISE.fassung}, BSD-3-Clause
  Datei:    programm\\clipping\\rauschfilter.rnnn, das Modell gegen Störgeräusche im Mikrofon. Die Zahlen sind unverändert, nur die Form
            ist die, die FFmpeg liest. Umgeschrieben hat es tools\\rauschmodell.py aus dem Quelltext von Clipsel.
  Herkunft: {RNNOISE.adresse}
  SHA-256:  {RNNOISE.sha256} (rnn_data.c)
  Lizenz:   RNNoise.txt

NSIS, zlib/libpng-Lizenz, das Kompressionsmodul Common Public License 1.0 mit Ausnahme
  Nur in Clipsel-Setup.exe und Deinstallieren.exe, siehe dort NSIS.txt. Quelle: https://nsis.sourceforge.io/
"""


def nsis_text(version: str) -> str:
    return f"""NSIS {version}: Damit sind Clipsel-Setup.exe und Deinstallieren.exe gebaut. Quelle: https://nsis.sourceforge.io/
Das Skript dazu liegt unter programm\\tools\\clipsel.nsi.

""" + (TEXTE / "NSIS.txt").read_text("utf-8")


def ffmpeg_teile() -> list[Teil]:
    return [FFMPEG, *GENANNT.values(), *MITGELIEFERT.values()]


def lege_texte_ab(ziel: Path) -> None:
    for name in sorted({text for teil in ffmpeg_teile() for text in teil.texte}):
        (ziel / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TEXTE / name, ziel / name)
    shutil.copyfile(TEXTE / "Python-Bestandteile.rst", ziel / "Python-Bestandteile.txt")
    shutil.copyfile(TEXTE / "RNNoise.txt", ziel / "RNNoise.txt")
