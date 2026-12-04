"""
Huella del audio de un archivo (ADR 0012, tarea 8 de LaSelecta): reconocer un archivo aunque cambien su
nombre, su carpeta o sus etiquetas.

Solo librería estándar, para que sirva también en el APK. De cada formato se lee **solo la parte de
audio** y se saltan etiquetas y carátulas; no se decodifica nada. Es un SHA-256 que empieza por el tipo
de contenedor:

- MP3 y AAC: lo que queda tras quitar las etiquetas ID3v2 del principio (y su relleno) y las del final
  (ID3v1, ID3v1 ampliada, Lyrics3v2, APE e ID3v2 añadida).
- FLAC: lo que sigue a los bloques de metadatos, sin las etiquetas del final.
- WAV: solo los bloques `fmt ` y `data`.
- M4A: solo las cajas `mdat`.
- OGG y Opus: los paquetes reconstruidos, cada uno con su longitud delante, sin los de comentarios.
- WebM: los datos de cada bloque, sin número de pista, marca de tiempo ni opciones.

Convertir o volver a exportar un archivo da otra huella. Un archivo cortado suele dar **otra huella sin
error** (en MP3 y AAC cualquier contenido da una): la huella no dice si un archivo está sano.

`METHOD_VERSION` se guarda con cada huella en el catálogo. **Si cambia algo de lo que entra en la huella,
hay que subirla**: el siguiente escaneo recalcula las guardadas con la versión anterior.

Nace del prototipo `spike/huella.py` de la tarea 4 (rama `spike/tarea-4`), con el mismo resultado.
Solo lee: abre los archivos en modo `rb` y nunca escribe en ellos.
"""
import hashlib
import io
import os
import struct

METHOD_VERSION = 1
CHUNK = 256 * 1024


class FingerprintError(ValueError):
    """El archivo no se entiende (formato no admitido, cortado o sin audio): solo admite enlace manual."""


class _Hash:
    def __init__(self, kind):
        self._h = hashlib.sha256()
        self._h.update(kind.encode("ascii") + b"\0")
        self.bytes = 0                       # bytes de audio leídos: 0 significa que no se encontró nada

    def add(self, data):
        self._h.update(data)
        self.bytes += len(data)

    def add_packet(self, data):
        """Un paquete suelto: con su longitud delante, para que no dé igual dónde se corta."""
        self._h.update(struct.pack(">I", len(data)))
        self.add(data)

    def copy(self, f, start, end):
        f.seek(start)
        left = end - start
        while left > 0:
            data = f.read(min(CHUNK, left))
            if not data:
                raise FingerprintError("El archivo está cortado")
            self.add(data)
            left -= len(data)

    def result(self):
        if not self.bytes:
            raise FingerprintError("No se ha encontrado audio")
        return self._h.hexdigest()


def _read_at(f, pos, n):
    f.seek(pos)
    return f.read(n)


def _synchsafe(b):
    return (b[0] & 127) << 21 | (b[1] & 127) << 14 | (b[2] & 127) << 7 | (b[3] & 127)


def _skip_id3_head(f, pos, size):
    """Salta las etiquetas ID3v2 del principio (puede haber más de una) y el relleno de ceros que dejen."""
    while True:
        head = _read_at(f, pos, 10)
        if len(head) < 10 or head[:3] != b"ID3":
            break
        pos += 10 + _synchsafe(head[6:10]) + (10 if head[5] & 0x10 else 0)
    while pos < size:
        block = _read_at(f, pos, 4096)
        rest = block.lstrip(b"\0")
        pos += len(block) - len(rest)
        if rest or not block:
            break
    return pos


def _trim_tail(f, start, end):
    """Quita del final ID3v1, ID3v1 ampliada, Lyrics3v2, APE e ID3v2 añadida, en cualquier orden."""
    while True:
        before = end
        if end - start >= 128 and _read_at(f, end - 128, 3) == b"TAG":
            end -= 128
            if end - start >= 227 and _read_at(f, end - 227, 4) == b"TAG+":
                end -= 227
        if end - start >= 15 and _read_at(f, end - 9, 9) == b"LYRICS200":
            digits = _read_at(f, end - 15, 6)
            if digits.isdigit() and int(digits) + 15 <= end - start:
                end -= int(digits) + 15
        if end - start >= 32 and _read_at(f, end - 32, 8) == b"APETAGEX":
            footer = _read_at(f, end - 32, 32)
            length, flags = struct.unpack_from("<I", footer, 12)[0], struct.unpack_from("<I", footer, 20)[0]
            total = length + (32 if flags & 0x80000000 else 0)
            if 32 <= total <= end - start:
                end -= total
        if end - start >= 10 and _read_at(f, end - 10, 3) == b"3DI":
            total = _synchsafe(_read_at(f, end - 4, 4)) + 20
            if total <= end - start:
                end -= total
        if end == before:
            return end


def _plain(f, size, h):
    """MP3 y AAC: lo que queda entre las etiquetas del principio y las del final."""
    start = _skip_id3_head(f, 0, size)
    h.copy(f, start, max(start, _trim_tail(f, start, size)))


def _flac(f, size, h):
    pos = _skip_id3_head(f, 0, size)
    if _read_at(f, pos, 4) != b"fLaC":
        raise FingerprintError("No es un FLAC")
    pos += 4
    while True:
        head = _read_at(f, pos, 4)
        if len(head) < 4:
            raise FingerprintError("El archivo está cortado")
        pos += 4 + int.from_bytes(head[1:], "big")
        if head[0] & 0x80:
            break
    h.copy(f, pos, max(pos, _trim_tail(f, pos, size)))


def _wav(f, size, h):
    head = _read_at(f, 0, 12)
    if head[:4] != b"RIFF" or head[8:] != b"WAVE":
        raise FingerprintError("No es un WAV")
    pos, found = 12, False
    while pos + 8 <= size:
        name, length = struct.unpack("<4sI", _read_at(f, pos, 8))
        end = min(size, pos + 8 + length)
        if name in (b"fmt ", b"data"):
            h.copy(f, pos + 8, end)
            found = found or name == b"data"
        pos += 8 + length + (length & 1)
    if not found:
        raise FingerprintError("No se ha encontrado audio")


def _mp4(f, size, h):
    pos = 0
    while pos + 8 <= size:
        length, name = struct.unpack(">I4s", _read_at(f, pos, 8))
        header = 8
        if length == 1:
            length, header = int.from_bytes(f.read(8), "big"), 16
        elif length == 0:
            length = size - pos
        if length < header:
            raise FingerprintError("Estructura MP4 no válida")
        if name == b"mdat":
            h.copy(f, pos + header, min(size, pos + length))
        pos += length


_OGG_COMMENTS = (b"\x03vorbis", b"OpusTags")


def _ogg(f, size, h):
    """Reconstruye los paquetes: al editar comentarios cambian las páginas, pero no los paquetes de audio."""
    f.seek(0)
    partial = {}                            # por flujo: trozos del paquete a medias
    pages = 0
    while True:
        head = f.read(27)
        if len(head) < 27:
            break
        if head[:4] != b"OggS":
            raise FingerprintError("Estructura Ogg no válida")
        serial = head[14:18]
        lacing = f.read(head[26])
        data = f.read(sum(lacing))
        if len(lacing) < head[26] or len(data) < sum(lacing):
            raise FingerprintError("El archivo está cortado")
        pages += 1
        at = 0
        parts = partial.setdefault(serial, [])
        for length in lacing:
            parts.append(data[at:at + length])
            at += length
            if length < 255:
                packet = b"".join(parts)
                parts.clear()
                if not packet.startswith(_OGG_COMMENTS):
                    h.add_packet(packet)
    if not pages:
        raise FingerprintError("No es un Ogg")


# Matroska/WebM: elementos en los que hay que entrar y los que llevan el audio
_EBML = 0x1A45DFA3
_ENTER = {0x18538067, 0x1F43B675, 0xA0}     # Segment, Cluster, BlockGroup
_BLOCKS = {0xA3, 0xA1}                      # SimpleBlock, Block


def _vint(f, keep_marker):
    first = f.read(1)
    if not first:
        return None, 0
    mask, length = 0x80, 1
    while length <= 8 and not first[0] & mask:
        mask >>= 1
        length += 1
    if length > 8:
        raise FingerprintError("Estructura WebM no válida")
    rest = f.read(length - 1)
    if len(rest) < length - 1:
        raise FingerprintError("El archivo está cortado")
    value = first[0] if keep_marker else first[0] & (mask - 1)
    for b in rest:
        value = value << 8 | b
    if not keep_marker and value == (1 << (7 * length)) - 1:
        value = -1                          # tamaño desconocido (archivos grabados al vuelo)
    return value, length


def _webm(f, size, h):
    """Recorrido plano: entra en los contenedores sin fiarse de su tamaño y salta todo lo demás.

    De cada bloque se toman los datos, sin el número de pista, la marca de tiempo ni las opciones: al
    rehacer el contenedor, los grupos y los tiempos pueden cambiar sin que cambie el audio."""
    f.seek(0)
    first = True
    while f.tell() < size:
        element, _ = _vint(f, True)
        if element is None:
            break
        if first and element != _EBML:
            raise FingerprintError("No es un WebM")
        first = False
        length, _ = _vint(f, False)
        if length is None:
            raise FingerprintError("El archivo está cortado")
        if element in _ENTER:
            continue
        if length < 0 or f.tell() + length > size:
            raise FingerprintError("El archivo está cortado")
        if element in _BLOCKS:
            block = f.read(length)
            inner = io.BytesIO(block)
            _vint(inner, False)             # número de pista
            h.add_packet(block[inner.tell() + 3:])
        else:
            f.seek(length, os.SEEK_CUR)


_FORMATS = {".mp3": ("mp3", _plain), ".aac": ("aac", _plain), ".flac": ("flac", _flac), ".wav": ("wav", _wav),
            ".m4a": ("mp4", _mp4), ".ogg": ("ogg", _ogg), ".opus": ("ogg", _ogg), ".webm": ("webm", _webm)}
EXTENSIONS = tuple(_FORMATS)


def fingerprint(path):
    """Huella (hex de SHA-256) del audio de `path`.

    Lanza FingerprintError si el formato no se admite o el archivo no se entiende, y OSError si no se
    puede leer.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext not in _FORMATS:
        raise FingerprintError(f"Formato no admitido: {ext or '(sin extensión)'}")
    kind, reader = _FORMATS[ext]
    h = _Hash(kind)
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        try:
            reader(f, size, h)
        except struct.error:
            raise FingerprintError("El archivo está cortado") from None
    return h.result()
