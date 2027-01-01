"""Erkennt HDR-Videos und nennt die Filter, die sie an gewöhnliche Bildschirme (SDR, BT.709) anpassen."""
from __future__ import annotations

import re

_KENNUNG = re.compile(r"\((?:[^()]*, )?([\w-]+)/([\w-]+)/(?:smpte2084|arib-std-b67)[,)]")  # PQ oder HLG, sonst ist es kein HDR


def filter_dazu(strom: str) -> str:
    """`strom` ist die Zeile von `ffmpeg -i` zur Videospur, etwa „… yuv420p10le(tv, bt2020nc/bt2020/smpte2084) …“. Leer: kein HDR.

    203 nit gelten als Weiß (ITU-R BT.2408). Bis zu einem Drittel davon bleibt jede Helligkeit gleich, darüber wird bis 1000 nit gestaucht.
    """
    angaben = _KENNUNG.search(strom)
    if not angaben:
        return ""
    matrix, farben = angaben[1], angaben[2]
    fehlt = [f"{name}={wert}" for name, wert, da in (("colorspace", "bt2020nc", matrix), ("color_primaries", "bt2020", farben)) if da == "unknown"]
    return ((f"setparams={':'.join(fehlt)}," if fehlt else "") + "zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=0:peak=5,"
            "zscale=t=bt709:m=bt709:r=tv,format=yuv444p")
