"""Pruebas de modules/cover_art.py (carátulas para la notificación del reproductor nativo, tarea 3c del móvil).

Los archivos se fabrican en carpetas temporales con las piezas de test_fingerprint: nunca música real.
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from modules import cover_art  # noqa: E402
from modules.test_fingerprint import HAVE_MUTAGEN, flac, mp3_frames, noise  # noqa: E402

if HAVE_MUTAGEN:
    from mutagen.flac import FLAC, Picture
    from mutagen.id3 import APIC, ID3

PNG = b"\x89PNG\r\n\x1a\n" + noise(7, 500)


def read(path):
    with open(path, "rb") as f:
        return f.read()


@unittest.skipUnless(HAVE_MUTAGEN, "hace falta mutagen")
class CoverArtTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cache = os.path.join(self.dir, "cache", "covers")

    def write(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def mp3(self, name="a.mp3", pictures=()):
        path = self.write(name, mp3_frames(1))
        tags = ID3()
        for kind, data in pictures:
            tags.add(APIC(encoding=3, mime="image/png", type=kind, desc=str(kind), data=data))
        tags.save(path)
        return path

    def test_mp3_cover_goes_to_the_cache_and_the_audio_is_untouched(self):
        path = self.mp3(pictures=[(3, PNG)])
        before = read(path)
        out = cover_art.extract(path, self.cache)
        self.assertEqual(out, cover_art.cache_path(path, self.cache))
        self.assertEqual(read(out), PNG)
        self.assertTrue(out.startswith(self.cache))
        self.assertEqual(read(path), before)
        self.assertEqual(sorted(os.listdir(self.dir)), ["a.mp3", "cache"])

    def test_the_front_cover_wins_over_other_pictures(self):
        back = b"\xff\xd8\xff" + noise(8, 300)
        path = self.mp3(pictures=[(4, back), (3, PNG)])
        self.assertEqual(read(cover_art.extract(path, self.cache)), PNG)

    def test_flac_cover(self):
        path = self.write("a.flac", flac(noise(2, 2000)))
        audio = FLAC(path)
        pic = Picture()
        pic.type, pic.mime, pic.data = 3, "image/png", PNG
        audio.add_picture(pic)
        audio.save()
        self.assertEqual(read(cover_art.extract(path, self.cache)), PNG)

    def test_without_cover_nothing_is_written(self):
        path = self.mp3()
        self.assertIsNone(cover_art.extract(path, self.cache))
        self.assertFalse(os.path.exists(self.cache))

    def test_unreadable_or_missing_files_give_none(self):
        self.assertIsNone(cover_art.extract(self.write("roto.mp3", b"nada"), self.cache))
        self.assertIsNone(cover_art.extract(os.path.join(self.dir, "no.mp3"), self.cache))
        self.assertIsNone(cover_art.cache_path(os.path.join(self.dir, "no.mp3"), self.cache))

    def test_huge_pictures_are_ignored(self):
        path = self.mp3(pictures=[(3, b"\x89PNG" + b"\0" * (cover_art.MAX_BYTES + 1))])
        self.assertIsNone(cover_art.extract(path, self.cache))

    def test_cache_path_changes_when_the_file_changes(self):
        path = self.mp3(pictures=[(3, PNG)])
        first = cover_art.cache_path(path, self.cache)
        self.assertEqual(first, cover_art.cache_path(path, self.cache))
        os.utime(path, ns=(time.time_ns(), time.time_ns() + 10**9))
        self.assertNotEqual(first, cover_art.cache_path(path, self.cache))

    def test_a_cached_cover_is_not_read_again(self):
        path = self.mp3(pictures=[(3, PNG)])
        out = cover_art.extract(path, self.cache)
        with open(out, "wb") as f:
            f.write(b"ya estaba")
        self.assertEqual(read(cover_art.extract(path, self.cache)), b"ya estaba")

    def test_prune_keeps_the_newest_and_removes_leftovers(self):
        os.makedirs(self.cache)
        for i in range(5):
            p = os.path.join(self.cache, f"{i}.img")
            open(p, "wb").close()
            os.utime(p, (1000 + i, 1000 + i))
        open(os.path.join(self.cache, "x.part"), "wb").close()
        cover_art.prune(self.cache, keep=2)
        self.assertEqual(sorted(os.listdir(self.cache)), ["3.img", "4.img"])
        cover_art.prune(os.path.join(self.dir, "no-existe"))     # sin carpeta: no falla


if __name__ == "__main__":
    unittest.main()
