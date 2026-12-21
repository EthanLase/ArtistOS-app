"""Pruebas de modules/startup_timing.py: la edad del proceso y los tramos del arranque."""
import sys
import time
import unittest
from unittest import mock

from modules import startup_timing as st


class ProcessAgeTests(unittest.TestCase):
    def test_age_is_known_and_plausible_on_linux_and_windows(self):
        if not (sys.platform.startswith("linux") or sys.platform == "win32"):
            self.skipTest("solo Linux, Android y Windows saben la edad del proceso")
        age = st.process_age()
        self.assertIsNotNone(age)
        self.assertGreaterEqual(age, 0)
        self.assertLess(age, 3600)               # esta prueba no lleva una hora corriendo
        time.sleep(0.2)
        self.assertGreater(st.process_age(), age)

    def test_a_failure_reading_it_gives_none(self):
        with mock.patch.object(st, "_age_linux", side_effect=OSError("sin /proc")), \
                mock.patch.object(st, "_age_windows", side_effect=OSError("sin kernel32")):
            self.assertIsNone(st.process_age())

    def test_absurd_values_give_none(self):
        for bad in (-5.0, 10 ** 9):
            with mock.patch.object(st, "_age_linux", return_value=bad), \
                    mock.patch.object(st, "_age_windows", return_value=bad):
                self.assertIsNone(st.process_age())

    def test_other_systems_give_none(self):
        with mock.patch.object(st.sys, "platform", "darwin"):
            self.assertIsNone(st.process_age())


class MarksTests(unittest.TestCase):
    def setUp(self):
        saved = (dict(st._marks), st._base, st._t0)
        self.addCleanup(self._restore, saved)

    def _restore(self, saved):
        st._marks.clear(); st._marks.update(saved[0])
        st._base, st._t0 = saved[1], saved[2]

    def test_python_is_marked_on_import(self):
        self.assertIn("python", st._marks)

    def test_spans_with_a_known_process_age(self):
        st._marks.clear()
        st._marks.update(python=3.0, main=4.5, hub=5.25)
        st._base = 3.0
        self.assertEqual(st.summary(), {"before_python": 3.0, "imports": 1.5, "to_hub": 0.75, "total": 5.25})
        self.assertTrue(st.finished())

    def test_without_process_age_only_the_spans_after_python(self):
        st._marks.clear()
        st._marks.update(python=0.0, main=2.0, hub=2.5)
        st._base = None
        self.assertEqual(st.summary(), {"before_python": None, "imports": 2.0, "to_hub": 0.5, "total": None})

    def test_a_mark_is_kept_the_first_time(self):
        st._marks.clear(); st._base = None
        with mock.patch.object(st, "process_age", return_value=7.0):
            st.mark("python")
        first = st._marks["python"]
        self.assertGreaterEqual(first, 7.0)
        st.mark("python")
        self.assertEqual(st._marks["python"], first)
        self.assertFalse(st.finished())

    def test_describe_reads_well_and_marks_what_is_missing(self):
        text = st.describe({"before_python": 12.34, "imports": 1.5, "to_hub": None, "total": None})
        self.assertEqual(text, "antes de Python 12,3 s · módulos 1,5 s · hasta el Hub ? · total ?")


if __name__ == "__main__":
    unittest.main()
