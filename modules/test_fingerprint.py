"""Pruebas de la huella del audio (modules/fingerprint.py).

Los archivos se fabrican aquí, byte a byte, en una carpeta temporal: nunca música real. El audio es ruido
pseudoaleatorio; lo que importa es la estructura de cada contenedor y sus etiquetas. Las pruebas que editan
etiquetas con mutagen se saltan si no está instalado (el CI de pruebas solo tiene la librería estándar).
"""
import os
import random
import shutil
import struct
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from modules import fingerprint as fp  # noqa: E402

try:
    import mutagen  # noqa: F401
    from mutagen.flac import FLAC, Picture
    from mutagen.id3 import APIC, ID3, TIT2, TPE1
    HAVE_MUTAGEN = True
except ImportError:
    HAVE_MUTAGEN = False


def noise(seed, n=6000):
    return random.Random(seed).randbytes(n)


# ------------------------------------------------------------------ MP3 y AAC

def _synchsafe(n):
    return bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])


def id3v2(text, footer=False):
    body = b"TIT2" + struct.pack(">I", len(text) + 1) + b"\0\0\x03" + text.encode()
    head = b"ID3\x04\x00" + bytes([0x10 if footer else 0]) + _synchsafe(len(body))
    return head + body + ((b"3DI\x04\x00\x10" + _synchsafe(len(body))) if footer else b"")


def id3v1(title):
    return b"TAG" + title.encode().ljust(30, b"\0") + b"\0" * 95


def ape(text, with_header=True):
    item = struct.pack("<II", len(text), 0) + b"Title\0" + text.encode()
    size = len(item) + 32
    flags = 0x80000000 if with_header else 0
    footer = b"APETAGEX" + struct.pack("<IIII", 2000, size, 1, flags) + b"\0" * 8
    header = (b"APETAGEX" + struct.pack("<IIII", 2000, size, 1, flags | 0x20000000) + b"\0" * 8) if with_header else b""
    return header + item + footer


def lyrics3(text):
    content = b"LYRICSBEGIN" + b"IND00002" + b"10" + b"LYR" + f"{len(text):05d}".encode() + text.encode()
    return content + f"{len(content):06d}".encode() + b"LYRICS200"


def mp3_frames(seed, count=12):
    """Tramas MPEG-1 capa III a 128 kbps y 44,1 kHz (417 bytes cada una): mutagen las reconoce."""
    rnd = random.Random(seed)
    return b"".join(b"\xff\xfb\x90\x64" + rnd.randbytes(413) for _ in range(count))


# ------------------------------------------------------------------ FLAC

def streaminfo():
    rate, channels, bps, samples = 44100, 2, 16, 44100
    packed = (rate << 44) | ((channels - 1) << 41) | ((bps - 1) << 36) | samples
    return struct.pack(">HH", 4096, 4096) + b"\0" * 6 + packed.to_bytes(8, "big") + b"\0" * 16


def flac_block(kind, body, last=False):
    return bytes([kind | (0x80 if last else 0)]) + len(body).to_bytes(3, "big") + body


def vorbis_comment(text):
    vendor = b"prueba"
    entry = f"TITLE={text}".encode()
    return struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", 1) + struct.pack("<I", len(entry)) + entry


def flac(audio, comment="uno", padding=0):
    blocks = [flac_block(0, streaminfo()), flac_block(4, vorbis_comment(comment), last=not padding)]
    if padding:
        blocks.append(flac_block(1, b"\0" * padding, last=True))
    return b"fLaC" + b"".join(blocks) + audio


# ------------------------------------------------------------------ WAV

def chunk(name, body):
    return name + struct.pack("<I", len(body)) + body + (b"\0" if len(body) & 1 else b"")


def wav(audio, info="uno", info_first=False):
    fmt = chunk(b"fmt ", struct.pack("<HHIIHH", 1, 2, 44100, 176400, 4, 16))
    listing = chunk(b"LIST", b"INFO" + chunk(b"INAM", info.encode() + b"\0"))
    data = chunk(b"data", audio)
    body = b"WAVE" + (listing + fmt if info_first else fmt + listing) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


# ------------------------------------------------------------------ M4A

def box(name, payload):
    return struct.pack(">I4s", 8 + len(payload), name) + payload


def m4a(audio, title="uno", mdat_first=False):
    ftyp = box(b"ftyp", b"M4A \0\0\0\0M4A isom")
    moov = box(b"moov", box(b"udta", box(b"meta", b"\0\0\0\0" + box(b"ilst", box(b"\xa9nam", title.encode())))))
    mdat = box(b"mdat", audio)
    return ftyp + (mdat + moov if mdat_first else moov + mdat)


# ------------------------------------------------------------------ OGG y Opus

def ogg(packets, per_page=4, serial=1):
    """Reparte los paquetes en páginas de `per_page` segmentos (un paquete puede quedar entre dos)."""
    segments = []
    for packet in packets:
        n, rest = divmod(len(packet), 255)
        sizes = [255] * n + [rest]
        at = 0
        for s in sizes:
            segments.append(packet[at:at + s])
            at += s
    out, seq = b"", 0
    for i in range(0, len(segments), per_page):
        page = segments[i:i + per_page]
        head = b"OggS\0\0" + b"\0" * 8 + struct.pack("<II", serial, seq) + b"\0\0\0\0" + bytes([len(page)])
        out += head + bytes(len(s) for s in page) + b"".join(page)
        seq += 1
    return out


def vorbis_packets(seed, comment="uno"):
    rnd = random.Random(seed)
    audio = [rnd.randbytes(rnd.randint(100, 700)) for _ in range(12)]
    return [b"\x01vorbis" + b"\0" * 23, b"\x03vorbis" + comment.encode() * 40, b"\x05vorbis" + b"\0" * 30] + audio


def opus_packets(seed, comment="uno"):
    rnd = random.Random(seed)
    audio = [rnd.randbytes(rnd.randint(60, 400)) for _ in range(12)]
    return [b"OpusHead" + b"\x01\x02" + b"\0" * 9, b"OpusTags" + comment.encode() * 40] + audio


# ------------------------------------------------------------------ WebM

def ebml_size(n):
    return b"\x01" + n.to_bytes(7, "big")


def element(ident, payload):
    return ident + ebml_size(len(payload)) + payload


def webm(seed, title="uno", track=1, base_time=0, unknown_segment=True):
    rnd = random.Random(seed)
    frames = [rnd.randbytes(rnd.randint(50, 500)) for _ in range(10)]
    header = element(b"\x1a\x45\xdf\xa3", element(b"\x42\x82", b"webm"))
    tags = element(b"\x12\x54\xc3\x67", element(b"\x73\x73", element(b"\x67\xc8", element(b"\x45\xa3", title.encode()))))
    blocks = b"".join(element(b"\xa3", bytes([0x80 | track]) + struct.pack(">h", base_time + i) + b"\x80" + data)
                      for i, data in enumerate(frames))
    cluster = element(b"\x1f\x43\xb6\x75", element(b"\xe7", base_time.to_bytes(2, "big")) + blocks)
    body = tags + cluster
    segment = (b"\x18\x53\x80\x67" + (b"\x01\xff\xff\xff\xff\xff\xff\xff" if unknown_segment else ebml_size(len(body)))
               + body)
    return header + segment


# ------------------------------------------------------------------ pruebas

class FileCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def fp_of(self, name, data):
        return fp.fingerprint(self.write(name, data))


class SameAudioSameFingerprintTests(FileCase):
    """Editar etiquetas no cambia la huella; otro audio, sí. Un caso por formato."""

    def check(self, ext, variants, other):
        prints = {self.fp_of(f"v{i}{ext}", data) for i, data in enumerate(variants)}
        self.assertEqual(len(prints), 1, f"{ext}: las etiquetas cambiaron la huella")
        self.assertNotIn(self.fp_of(f"otro{ext}", other), prints, f"{ext}: otro audio dio la misma huella")
        self.assertRegex(prints.pop(), r"^[0-9a-f]{64}$")

    def test_mp3(self):
        audio = mp3_frames(1)
        self.check(".mp3", [
            audio,
            id3v2("uno") + audio,
            id3v2("dos más largo") + b"\0" * 300 + audio + id3v1("dos"),
            id3v2("a") + id3v2("b") + audio + ape("tres") + id3v1("tres"),
            audio + lyrics3("letra") + id3v1("cuatro"),
            audio + ape("sin cabecera", with_header=False),
            audio + id3v2("al final", footer=True),
        ], mp3_frames(2))

    def test_aac(self):
        audio = noise(3)
        self.check(".aac", [audio, id3v2("uno") + audio, audio + ape("dos") + id3v1("dos")], noise(4))

    def test_flac(self):
        audio = noise(5)
        self.check(".flac", [flac(audio), flac(audio, "otro título mucho más largo", padding=512),
                             id3v2("delante") + flac(audio) + id3v1("detrás")], flac(noise(6)))

    def test_wav(self):
        audio = noise(7)
        self.check(".wav", [wav(audio), wav(audio, "otro nombre más largo"), wav(audio, "x", info_first=True)],
                   wav(noise(8)))

    def test_m4a(self):
        audio = noise(9)
        self.check(".m4a", [m4a(audio), m4a(audio, "otro título"), m4a(audio, "x", mdat_first=True)], m4a(noise(10)))

    def test_ogg(self):
        self.check(".ogg", [ogg(vorbis_packets(11)), ogg(vorbis_packets(11, "otro comentario")),
                            ogg(vorbis_packets(11), per_page=7, serial=9)], ogg(vorbis_packets(12)))

    def test_opus(self):
        self.check(".opus", [ogg(opus_packets(13)), ogg(opus_packets(13, "otro")), ogg(opus_packets(13), per_page=3)],
                   ogg(opus_packets(14)))

    def test_webm(self):
        self.check(".webm", [webm(15), webm(15, "otro título"), webm(15, track=2, base_time=500),
                             webm(15, unknown_segment=False)], webm(16))

    def test_a_copy_with_another_name_matches(self):
        data = flac(noise(17))
        self.assertEqual(self.fp_of("a.flac", data), self.fp_of("Artista - Tema (copia).FLAC", data))

    def test_the_container_counts(self):
        """El mismo contenido en dos contenedores no da la misma huella."""
        audio = noise(18)
        self.assertNotEqual(self.fp_of("x.mp3", audio), self.fp_of("x.aac", audio))

    def test_a_shorter_audio_is_another_file(self):
        audio = noise(19)
        self.assertNotEqual(self.fp_of("a.wav", wav(audio)), self.fp_of("b.wav", wav(audio[:-100])))


@unittest.skipUnless(HAVE_MUTAGEN, "mutagen no está instalado")
class EditedWithMutagenTests(FileCase):
    """Las ediciones que haría un programa de etiquetas de verdad."""

    def test_mp3_tags_and_cover(self):
        path = self.write("tema.mp3", mp3_frames(20, 40))
        before = fp.fingerprint(path)
        tags = ID3()
        tags.add(TIT2(encoding=3, text=["Título"]))
        tags.add(TPE1(encoding=3, text=["Artista"]))
        tags.add(APIC(encoding=3, mime="image/png", type=3, desc="", data=noise(21, 3000)))
        tags.save(path, v2_version=3)
        self.assertEqual(fp.fingerprint(path), before)
        tags = ID3(path)
        tags.delall("APIC")
        tags.save(path, v2_version=4, v1=2)
        self.assertEqual(fp.fingerprint(path), before)

    def test_flac_tags_and_cover(self):
        path = self.write("tema.flac", flac(noise(22, 20000)))
        before = fp.fingerprint(path)
        audio = FLAC(path)
        audio["title"] = ["Título nuevo"]
        picture = Picture()
        picture.type, picture.mime, picture.data = 3, "image/png", noise(23, 3000)
        audio.add_picture(picture)
        audio.save()
        self.assertEqual(fp.fingerprint(path), before)


class BrokenFileTests(FileCase):
    def assert_error(self, name, data):
        with self.assertRaises(fp.FingerprintError):
            self.fp_of(name, data)

    def test_unsupported_formats(self):
        self.assert_error("nota.txt", b"hola")
        self.assert_error("sin_extension", noise(30))

    def test_files_without_audio(self):
        self.assert_error("vacio.mp3", b"")
        self.assert_error("solo_etiquetas.mp3", id3v2("solo") + id3v1("solo"))
        self.assert_error("sin_data.wav", b"RIFF\x10\0\0\0WAVE" + chunk(b"fmt ", b"\0" * 16))
        self.assert_error("sin_mdat.m4a", box(b"ftyp", b"M4A ") + box(b"moov", b""))
        self.assert_error("solo_cabeceras.ogg", ogg(vorbis_packets(31)[1:2]))

    def test_wrong_contents(self):
        self.assert_error("texto.flac", b"no soy un flac")
        self.assert_error("texto.wav", b"no soy un wav")
        self.assert_error("texto.ogg", b"no soy un ogg ni de lejos")
        self.assert_error("texto.webm", b"no soy un webm")
        self.assert_error("caja_mala.m4a", struct.pack(">I4s", 3, b"ftyp") + noise(32, 50))

    def test_a_cut_file_never_passes_for_the_original(self):
        samples = {".mp3": id3v2("x") + mp3_frames(33) + id3v1("x"), ".flac": flac(noise(34)),
                   ".wav": wav(noise(35)), ".m4a": m4a(noise(36)), ".ogg": ogg(vorbis_packets(37)),
                   ".opus": ogg(opus_packets(38)), ".webm": webm(39), ".aac": noise(40)}
        for ext, data in samples.items():
            original = self.fp_of(f"entero{ext}", data)
            for cut in (len(data) // 3, len(data) // 2, len(data) - 1):
                try:
                    result = self.fp_of(f"cortado{ext}", data[:cut])
                except fp.FingerprintError:
                    continue
                self.assertNotEqual(result, original, f"{ext} cortado en {cut} dio la huella del original")

    def test_garbage_gives_a_fingerprint_or_a_controlled_error(self):
        rnd = random.Random(41)
        for ext in fp.EXTENSIONS:
            for i in range(30):
                data = rnd.randbytes(rnd.randint(0, 3000))
                try:
                    self.fp_of(f"basura{i}{ext}", data)
                except fp.FingerprintError:
                    pass

    def test_a_missing_file_is_an_os_error(self):
        with self.assertRaises(OSError):
            fp.fingerprint(os.path.join(self.dir, "no_existe.mp3"))


class ReadOnlyTests(FileCase):
    def test_the_file_is_not_modified(self):
        samples = {".mp3": id3v2("x") + mp3_frames(50), ".flac": flac(noise(51)), ".wav": wav(noise(52)),
                   ".m4a": m4a(noise(53)), ".ogg": ogg(vorbis_packets(54)), ".opus": ogg(opus_packets(55)),
                   ".webm": webm(56), ".aac": noise(57)}
        for ext, data in samples.items():
            path = self.write(f"tema{ext}", data)
            os.utime(path, ns=(1_000_000_000_000_000_000, 1_000_000_000_000_000_000))
            fp.fingerprint(path)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), data)
            self.assertEqual(os.stat(path).st_mtime_ns, 1_000_000_000_000_000_000)

    def test_the_eight_formats_of_laselecta(self):
        self.assertEqual(sorted(fp.EXTENSIONS),
                         sorted((".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac", ".webm")))
        self.assertEqual(fp.METHOD_VERSION, 1)


if __name__ == "__main__":
    unittest.main()
