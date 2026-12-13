"""
Importar una lista M3U o M3U8 como tracklist (tarea 20 de LaSelecta). Sin Flet: la pantalla está en
modules/m3u_review.py.

1. `read_file(ruta)`: el texto, probando UTF-8 (con o sin BOM), UTF-16 con BOM y, si no, Windows-1252.
2. `parse(texto)`: las entradas con lo que diga su `#EXTINF` (duración y «Artista - Título") y el nombre de
   `#PLAYLIST`, si lo hay. Los enlaces (http…) y las líneas que no son de un archivo de audio no valen.
3. `match(lista, carpeta, biblioteca)`: cada entrada, por su ruta si el archivo está; si no, los candidatos
   de la biblioteca por nombre y duración. **Ninguno se da por bueno sin que lo confirme el usuario**: solo
   viene marcado el que no ofrece dudas (ADR 0020).
4. `chosen_tracks(filas, elegidos)`: los temas en el orden de la lista, cada archivo una vez.

Un M3U no lleva huella: una ruta de otro sistema (C:\\… abierta en el móvil) o un archivo movido solo se
encuentran por su nombre.
"""
import os
import re
import urllib.parse

from modules import fingerprint as fp
from modules import tracklists as tl
from modules.library_list import normalize

MAX_BYTES = 10 * 1024 * 1024          # una lista de miles de temas ocupa mucho menos
MAX_CANDIDATES = 5
DURATION_SLACK = 3.0                  # segundos: lo mismo que con Spotify (spotify_match)
EXTENSIONS = fp.EXTENSIONS

BY_PATH, SURE, DOUBTFUL, NONE, REPEATED = "path", "sure", "doubtful", "none", "repeated"

_WIN_ABS = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+://")


class M3UError(Exception):
    """Una lista que no se puede importar. `reason`: unreadable, too_big o empty."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# ----------------------------------------------------------------- leer
def decode(data):
    """(texto, codificación) de los bytes de una lista."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace"), "utf-16"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "cp1252"
    except UnicodeDecodeError:            # cp1252 deja sin definir cinco bytes: latin-1 los acepta todos
        return data.decode("latin-1"), "latin-1"


def read_file(path):
    """El texto de la lista (lanza M3UError)."""
    try:
        if os.path.getsize(path) > MAX_BYTES:
            raise M3UError("too_big")
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as ex:
        raise M3UError("unreadable") from ex
    if len(data) > MAX_BYTES:
        raise M3UError("too_big")
    return decode(data)[0]


def _extinf(line):
    """(duración, «Artista - Título») de una línea #EXTINF. Una duración -1 o rara es 0."""
    body = line[len("#EXTINF:"):]
    head, _comma, label = body.partition(",")
    try:
        seconds = float(head.strip().split()[0]) if head.strip() else 0.0
    except ValueError:
        seconds = 0.0
    return (seconds if seconds > 0 else 0.0), label.strip()


def _location(line):
    """La ruta de una línea de la lista, o None si no es un archivo de audio (un enlace, texto suelto…)."""
    if "\x00" in line:
        return None
    if line.lower().startswith("file:"):
        parsed = urllib.parse.urlparse(line)
        path = urllib.parse.unquote(parsed.path)
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            path = "//" + parsed.netloc + path            # file://servidor/carpeta: ruta de red
        if re.match(r"^/[A-Za-z]:/", path):                # file:///C:/… → C:/…
            path = path[1:]
        line = path
    elif _SCHEME.match(line):
        return None
    if not line.lower().endswith(EXTENSIONS):
        return None
    return line


def parse(text):
    """{"name": nombre de #PLAYLIST o "", "items": [entradas], "invalid": líneas que no valen}.

    Cada entrada: {"line": número de línea, "location": la ruta tal como viene, "duration", "label"}.
    """
    items, invalid, name = [], 0, ""
    pending = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip("\ufeff")
        if not line:
            continue
        if line.startswith("#"):
            if line.upper().startswith("#EXTINF:"):
                pending = _extinf(line)
            elif line.upper().startswith("#PLAYLIST:"):
                name = line[len("#PLAYLIST:"):].strip()
            continue                       # #EXTM3U, comentarios y etiquetas que no se usan
        location = _location(line)
        if location is None:
            invalid += 1
        else:
            duration, label = pending or (0.0, "")
            items.append({"line": number, "location": location, "duration": duration, "label": label})
        pending = None
    return {"name": name, "items": items, "invalid": invalid}


def local_path(location, base_dir, windows=None):
    """La ruta de este sistema a la que apunta `location`, o "" si es de otro sistema.

    Relativa: desde la carpeta de la lista, con `\\` o `/`. `windows` es para las pruebas.
    """
    windows = os.name == "nt" if windows is None else windows
    if _WIN_ABS.match(location):
        return os.path.normpath(location) if windows else ""
    if location.startswith(("/", "\\")):
        return "" if windows else os.path.normpath(location)
    parts = [p for p in re.split(r"[\\/]", location) if p]
    return os.path.normpath(os.path.join(base_dir, *parts)) if parts else ""


def file_name(location):
    return re.split(r"[\\/]", location)[-1]


# ----------------------------------------------------------------- emparejar
def _key(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _names_of(track):
    """(«artista - título», título) de una ficha, normalizados para comparar."""
    title, artist = normalize(track.get("title")), normalize(tl.clean_meta(track.get("artist")))
    return (f"{artist} - {title}" if artist else title), title


class _Library:
    """Índices de la biblioteca: por ruta, por nombre de archivo y por nombre del tema."""

    def __init__(self, tracks):
        self.by_key, self.by_file, self.by_label, self.by_title = {}, {}, {}, {}
        for t in tracks:
            self.by_key.setdefault(_key(t["path"]), t)
            self.by_file.setdefault(os.path.basename(t["path"]).casefold(), []).append(t)
            label, title = _names_of(t)
            if label:
                self.by_label.setdefault(label, []).append(t)
            if title:
                self.by_title.setdefault(title, []).append(t)

    def candidates(self, item):
        """[(puntos, mismo nombre, duración que cuadra, ficha)], de más a menos puntos."""
        name = file_name(item["location"])
        label = normalize(item["label"])
        stem = normalize(os.path.splitext(name)[0])
        found = {}

        def add(tracks, points, same_name):
            for t in tracks:
                entry = found.setdefault(id(t), [0, False, t])
                entry[0] += points
                entry[1] = entry[1] or same_name

        add(self.by_file.get(name.casefold(), []), 3, True)
        for text in {label, stem} - {""}:
            add(self.by_label.get(text, []), 2, True)
            # Solo el título: puede haber otro tema con el mismo; no basta para marcarlo.
            title = text.split(" - ", 1)[1] if " - " in text else text
            add(self.by_title.get(title, []), 1, False)
        out = []
        for points, same_name, t in found.values():
            fits = _fits(item["duration"], t.get("duration"))
            points += {True: 2, False: -2, None: 0}[fits]
            out.append((points, same_name, fits, t))
        out.sort(key=lambda c: (-c[0], normalize(c[3].get("title")), c[3]["path"]))
        return out


def _fits(a, b):
    """True o False si las dos duraciones se conocen y cuadran o no; None si falta alguna."""
    try:
        a, b = float(a or 0), float(b or 0)
    except (TypeError, ValueError):
        return None
    if a <= 0 or b <= 0:
        return None
    return abs(a - b) <= DURATION_SLACK


def match(playlist, base_dir, library, read_info=None, exists=os.path.isfile, windows=None):
    """Una fila por entrada de `playlist` (lo que da `parse`), en su orden.

    Fila: {"item", "status", "track" (por ruta) o None, "candidates": [fichas], "suggested": ruta o ""}.
    `status`: BY_PATH (el archivo está en su ruta), SURE (un solo candidato, con el mismo nombre y la
    misma duración: viene marcado), DOUBTFUL (hay que elegir), NONE (nada que proponer) o REPEATED (ese
    archivo ya estaba antes en la lista). `library`: las fichas cuyo archivo está. Un archivo que está en
    su ruta pero no en la biblioteca se lee con `read_info(ruta)`; sin él, solo con su nombre.
    """
    index = _Library(library)
    rows, seen, written = [], set(), set()
    for item in playlist["items"]:
        path = local_path(item["location"], base_dir, windows)
        row = {"item": item, "status": NONE, "track": None, "candidates": [], "suggested": ""}
        same_text = item["location"].replace("\\", "/").casefold()
        if same_text in written:                   # la misma línea otra vez: no hace falta volver a elegir
            row["status"] = REPEATED
            rows.append(row)
            continue
        written.add(same_text)
        if path and exists(path):
            key = _key(path)
            row["status"] = REPEATED if key in seen else BY_PATH
            seen.add(key)
            row["track"] = index.by_key.get(key) or _read(path, item, read_info)
        else:
            found = index.candidates(item)[:MAX_CANDIDATES]
            row["candidates"] = [c[3] for c in found]
            if found:
                _points, same_name, fits, track = found[0]
                sure = len(found) == 1 and same_name and fits is True
                row["status"] = SURE if sure else DOUBTFUL
                row["suggested"] = track["path"] if sure else ""
        rows.append(row)
    # Un candidato marcado que ya está por su ruta, o marcado para dos entradas, deja de ser seguro.
    picked = {}
    for row in rows:
        if row["status"] == SURE:
            picked.setdefault(_key(row["suggested"]), []).append(row)
    for key, same in picked.items():
        if key in seen or len(same) > 1:
            for row in same:
                row["status"], row["suggested"] = DOUBTFUL, ""
    return rows


def _read(path, item, read_info):
    if read_info is not None:
        return read_info(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    artist, _sep, title = (item["label"] or stem).rpartition(" - ")
    return {"path": path, "title": title or stem, "artist": artist, "album": "", "genre": "",
            "duration": item["duration"], "bpm": "", "key": ""}


def chosen_tracks(rows, choices):
    """Los temas a importar, en el orden de la lista y cada archivo una vez: (temas, repetidos).

    `choices`: {índice de fila: ruta elegida o ""}. Las filas por ruta van siempre; las demás, si se
    eligió un candidato.
    """
    tracks, keys, repeated = [], set(), 0
    for i, row in enumerate(rows):
        if row["status"] in (BY_PATH, REPEATED):
            track = row["track"]          # None en una línea repetida de un archivo que no está
        else:
            chosen = choices.get(i) or ""
            track = next((t for t in row["candidates"] if t["path"] == chosen), None)
        if track is None:
            repeated += row["status"] == REPEATED
            continue
        key = _key(track["path"])
        if key in keys:
            repeated += 1
            continue
        keys.add(key)
        tracks.append(track)
    return tracks, repeated


def counts(rows):
    """{estado: cuántas filas}."""
    out = {}
    for row in rows:
        out[row["status"]] = out.get(row["status"], 0) + 1
    return out


def playlist_name(parsed, path):
    """El nombre de la tracklist: el de #PLAYLIST o el del archivo."""
    return parsed["name"] or os.path.splitext(os.path.basename(path))[0] or "Tracklist"
