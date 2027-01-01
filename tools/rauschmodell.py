"""Erzeugt clipping/rauschfilter.rnnn, das Modell für „Störgeräusche unterdrücken“, aus dem Quelltext von RNNoise.

Aufruf: python3 tools/rauschmodell.py RNN_DATA_C [ZIEL]
RNN_DATA_C ist `src/rnn_data.c` aus https://gitlab.xiph.org/xiph/rnnoise, Fassung v0.1.1 (Commit 6cbfd53eb348a8d394e0757b4025c6ded34eb2b6,
auch unter https://github.com/xiph/rnnoise). Urheber: Jean-Marc Valin, Mozilla, Xiph.Org Foundation und Mark Borgerding, BSD-3-Clause, der Text
liegt in tools/lizenzen/RNNoise.txt. Die Zahlen bleiben dieselben, nur die Form wird die, die FFmpegs `arnndn` liest. Beschrieben ist sie in
`src/rnn_reader.c` derselben Fassung. Hinter den Zahlen steht der Lizenztext: So weit liest `arnndn` nicht, und er reist immer mit.
"""
import hashlib
import re
import sys
from pathlib import Path

QUELLE = "7b90ed18f065a34597d80b4c00e140a7c5eb6380ef8c9c6bf265384c944ae708"  # SHA-256 von rnn_data.c
LIZENZ = Path(__file__).resolve().parent / "lizenzen" / "RNNoise.txt"  # wörtlich `COPYING` aus RNNoise
SCHICHTEN = ("input_dense", "vad_gru", "noise_gru", "denoise_gru", "denoise_output", "vad_output")  # in dieser Folge liest sie `arnndn`
AKTIVIERUNG = {"TANH": "0", "SIGMOID": "1", "RELU": "2"}


def wandle(quelltext: str) -> str:
    zeilen = ["rnnoise-nu model file version 1"]
    for name in SCHICHTEN:
        treffer = re.search(rf"Layer {name} = {{[^}}]*?(\d+), (\d+), ACTIVATION_(\w+)\s*}};", quelltext)
        if not treffer:
            sys.exit(f"Die Schicht {name} fehlt.")
        zeilen.append(f"{treffer[1]} {treffer[2]} {AKTIVIERUNG[treffer[3]]}")
        ein, aus = int(treffer[1]), int(treffer[2])
        felder = ({"weights": ein * aus * 3, "recurrent_weights": aus * aus * 3, "bias": aus * 3} if name.endswith("_gru")
                  else {"weights": ein * aus, "bias": aus})
        for feld, anzahl in felder.items():
            inhalt = re.search(rf"rnn_weight {name}_{feld}\[(\d+)\] = {{([^}}]*)}};", quelltext)
            zahlen = re.findall(r"-?\d+", inhalt[2]) if inhalt else []
            if len(zahlen) != anzahl or not all(-128 <= int(z) <= 127 for z in zahlen):
                sys.exit(f"{name}_{feld} passt nicht zu seiner Schicht.")
            zeilen.append(" ".join(zahlen))
    return "\n".join(zeilen) + "\n"


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    roh = Path(sys.argv[1]).read_bytes()
    if hashlib.sha256(roh).hexdigest() != QUELLE:
        sys.exit("Das ist nicht rnn_data.c aus RNNoise v0.1.1.")
    ziel = Path(sys.argv[2]) if len(sys.argv) == 3 else Path(__file__).resolve().parent.parent / "clipping" / "rauschfilter.rnnn"
    ziel.write_text(wandle(roh.decode("ascii")) + "\nRNNoise, https://gitlab.xiph.org/xiph/rnnoise\n\n" + LIZENZ.read_text("ascii"), "ascii", newline="\n")
    print(f"{ziel}: {ziel.stat().st_size} Bytes, SHA-256 {hashlib.sha256(ziel.read_bytes()).hexdigest()}")
