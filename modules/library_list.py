"""
La lista de la Biblioteca sin Flet: búsqueda, filtros, orden y tandas (tarea 11 de LaSelecta).

Trabaja con las fichas tal como las da `laselecta.track_from_catalog`: diccionarios con `title`, `artist`,
`album`, `genre`, `file`, `bpm` (texto), `key`, `duration`, `folder_id`, `added_at` y `missing`; desde la
tarea 12, también `type` (id del tipo o None) y `tags` (conjunto de ids de etiqueta); desde la tarea 17,
`permissions` (los estados del permiso de sus samples, "" = sin indicar).

    query = Query(text="noche am", folders={1}, sort="bpm")
    shown = apply(tracks, query, index)       # index = SearchIndex(tracks), se rehace al recargar
    first = next_batch(shown, 0)              # las 100 primeras; luego next_batch(shown, 100)...

- La búsqueda no distingue mayúsculas ni tildes, y con varias palabras tienen que estar todas.
- Una ficha sin el dato por el que se ordena va al final, en los dos sentidos.
- Tipos: vale cualquiera de los marcados (`NO_TYPE` = «Sin tipo»). Etiquetas: tiene que tener todas las
  marcadas, porque sirven para afinar. Permiso de samples: vale cualquiera de los marcados en alguno de sus
  samples (una pista sin samples no sale).
"""
import unicodedata
from dataclasses import dataclass, field

from modules.musickeys import camelot

BATCH = 100          # filas por tanda (tarea 4: la primera tanda de 100 tardó 35 ms en PC y < 150 ms en el móvil)
NARROW_PX = 600      # por debajo, filas sencillas y filtros detrás de un botón (el mismo corte que el reproductor)
MEDIUM_PX = 900      # por debajo, sin las columnas de género, etiquetas y carpeta
LARGE_PX = 1150      # por debajo, sin las de etiquetas y carpeta: el título se quedaba en unas pocas letras

_TILDE = "\u0303"     # la virgulilla que separa NFKD de la ñ

NO_TYPE = 0          # en `Query.types`, las fichas sin tipo (los ids de tipo empiezan en 1)

SORT_KEYS = ("title", "artist", "type", "bpm", "key", "duration", "genre", "album", "added", "folder")


@dataclass
class Query:
    text: str = ""
    folders: set = field(default_factory=set)     # ids de carpeta; vacío = todas
    types: set = field(default_factory=set)       # ids de tipo o NO_TYPE; vacío = todos
    tags: set = field(default_factory=set)        # ids de etiqueta: tiene que tenerlas todas
    permissions: set = field(default_factory=set)  # estados del permiso de sus samples ("" = sin indicar)
    only_unanalyzed: bool = False                 # sin BPM o sin tonalidad
    show_missing: bool = False                    # también las fichas cuyo archivo no está
    sort: str = "title"
    ascending: bool = True


def normalize(text):
    """En minúsculas y sin tildes ni diéresis: «Canción Pingüino» → «cancion pinguino». La ñ se conserva
    («año» no es «ano»)."""
    decomposed = unicodedata.normalize("NFKD", (text or "").casefold())
    kept = "".join(ch for ch in decomposed if not unicodedata.combining(ch) or ch == _TILDE)
    return unicodedata.normalize("NFKC", kept.replace("n" + _TILDE, "ñ").replace(_TILDE, ""))


def _haystack(track):
    return normalize(" ".join(str(track.get(k) or "") for k in ("title", "artist", "album", "genre", "file")))


class SearchIndex:
    """El texto en el que se busca, ya normalizado, por ficha. Se calcula una vez por carga."""

    def __init__(self, tracks=()):
        self._text = {id(t): _haystack(t) for t in tracks}

    def text(self, track):
        found = self._text.get(id(track))
        if found is None:                     # una ficha que llegó después (p. ej., editada): se calcula
            found = self._text[id(track)] = _haystack(track)
        return found

    def forget(self, track):
        """Tras cambiar a mano un campo de la ficha (el género), para que se busque con el valor nuevo."""
        self._text.pop(id(track), None)


def _words(text):
    return normalize(text).split()


def is_analyzed(track):
    return bool(track.get("bpm")) and bool(track.get("key"))


def matches(track, query, index=None, words=None):
    if track.get("missing") and not query.show_missing:
        return False
    if query.folders and track.get("folder_id") not in query.folders:
        return False
    if query.types and (track.get("type") or NO_TYPE) not in query.types:
        return False
    if query.tags and not query.tags <= (track.get("tags") or set()):
        return False
    if query.permissions and not query.permissions & (track.get("permissions") or set()):
        return False
    if query.only_unanalyzed and is_analyzed(track):
        return False
    words = _words(query.text) if words is None else words
    if words:
        hay = index.text(track) if index is not None else _haystack(track)
        return all(w in hay for w in words)
    return True


def filter_tracks(tracks, text):
    """Solo la búsqueda por texto (la usa «Añadir temas» de Tracklist)."""
    return apply(tracks, Query(text=text, show_missing=True), sort=False)


def _bpm(track):
    value = str(track.get("bpm") or "").strip()
    return int(value) if value.isdigit() and int(value) > 0 else None


def sort_value(track, key, folder_names=None, type_names=None):
    """El valor por el que se ordena, o None si la ficha no tiene ese dato. Los tipos, por su nombre."""
    if key == "bpm":
        return _bpm(track)
    if key == "duration":
        return track.get("duration") or None
    if key == "key":
        code = camelot(track.get("key", ""))
        return (int(code[:-1]), code[-1]) if code else None      # rueda Camelot: 1A, 1B, 2A…
    if key == "added":
        return track.get("added_at") or None
    if key == "type":
        return normalize((type_names or {}).get(track.get("type"), "")) or None
    if key == "folder":
        name = (folder_names or {}).get(track.get("folder_id"), "")
        return normalize(name) or None
    value = track.get(key, "")
    return normalize(value) if value else None


def sort_tracks(tracks, key, ascending=True, folder_names=None, type_names=None):
    """Ordena por `key`; las que no tienen el dato, al final y en su orden de antes. Los empates van por título,
    de la A a la Z, también en orden inverso."""
    pairs = [(sort_value(t, key, folder_names, type_names), t) for t in tracks]
    with_value = [p for p in pairs if p[0] is not None]
    without = [t for v, t in pairs if v is None]
    if key != "title":
        with_value.sort(key=lambda p: normalize(p[1].get("title", "")))
    with_value.sort(key=lambda p: p[0], reverse=not ascending)
    return [t for _v, t in with_value] + without


def apply(tracks, query, index=None, folder_names=None, sort=True, type_names=None):
    """Las fichas que se ven con esa búsqueda y esos filtros, en su orden."""
    words = _words(query.text)
    shown = [t for t in tracks if matches(t, query, index, words)]
    return sort_tracks(shown, query.sort, query.ascending, folder_names, type_names) if sort else shown


def next_batch(shown, loaded, size=BATCH):
    """Las fichas de la siguiente tanda, a partir de las `loaded` que ya están en pantalla."""
    return shown[loaded:loaded + size]


def layout_for(width):
    """«narrow» (filas sencillas), «medium» y «large» (con menos columnas) o «wide». Sin ancho: «wide»."""
    width = width or 0
    if 0 < width < NARROW_PX:
        return "narrow"
    if 0 < width < MEDIUM_PX:
        return "medium"
    if 0 < width < LARGE_PX:
        return "large"
    return "wide"


def active_filters(query):
    """Cuántos filtros hay puestos (sin contar la búsqueda ni el orden): el número del botón «Filtros»."""
    return (1 if query.folders else 0) + (1 if query.types else 0) + (1 if query.tags else 0) \
        + (1 if query.permissions else 0) + int(query.only_unanalyzed) + int(query.show_missing)
