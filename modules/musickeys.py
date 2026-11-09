"""Tonalidades: notación Camelot y detección de tonalidad (mayor/menor)."""

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
CAMELOT_MAJOR = {"C": "8B", "G": "9B", "D": "10B", "A": "11B", "E": "12B", "B": "1B",
                 "F#": "2B", "C#": "3B", "G#": "4B", "D#": "5B", "A#": "6B", "F": "7B"}
CAMELOT_MINOR = {"A": "8A", "E": "9A", "B": "10A", "F#": "11A", "C#": "12A", "G#": "1A",
                 "D#": "2A", "A#": "3A", "F": "4A", "C": "5A", "G": "6A", "D": "7A"}
# Perfiles de Krumhansl-Schmuckler
KS_MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def camelot(key):
    """'F#m' -> '11A', 'C' -> '8B'. Devuelve '' si no se reconoce."""
    key = (key or "").strip()
    if not key:
        return ""
    if key.endswith("m"):
        return CAMELOT_MINOR.get(key[:-1], "")
    return CAMELOT_MAJOR.get(key, "")


def detect_key(chroma_vec):
    """Tonalidad (con mayor/menor) por correlación con los perfiles de Krumhansl-Schmuckler."""
    import numpy as np
    c = np.asarray(chroma_vec, dtype=float)
    best_r, best_tonic, best_suffix = -2.0, 0, ""
    for tonic in range(12):
        rolled = np.roll(c, -tonic)
        for profile, suffix in ((KS_MAJOR, ""), (KS_MINOR, "m")):
            r = float(np.corrcoef(rolled, profile)[0, 1])
            if r > best_r:
                best_r, best_tonic, best_suffix = r, tonic, suffix
    return NOTE_NAMES[best_tonic] + best_suffix
