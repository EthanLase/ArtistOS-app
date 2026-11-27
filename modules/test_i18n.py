"""Pruebas de los textos por clave (modules/i18n.py) y de cómo los usa el código."""
import ast
import glob
import os
import string
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from modules import i18n  # noqa: E402

SAMPLE = {
    "saludo": "Hola, {nombre}",
    "pistas": {"one": "{n} pista", "other": "{n} pistas"},
    "copiadas": {"one": "Una pista en {destino}", "other": "{n} pistas en {destino}"},
}


class TextTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(i18n.ES, SAMPLE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_rellena_los_huecos(self):
        self.assertEqual(i18n.t("saludo", nombre="Ana"), "Hola, Ana")

    def test_las_llaves_de_un_dato_no_se_interpretan(self):
        self.assertEqual(i18n.t("saludo", nombre="{n}"), "Hola, {n}")

    def test_singular_y_plural(self):
        self.assertEqual(i18n.t("pistas", n=1), "1 pista")
        self.assertEqual(i18n.t("pistas", n=0), "0 pistas")
        self.assertEqual(i18n.t("pistas", n=2), "2 pistas")

    def test_plural_con_otros_huecos(self):
        self.assertEqual(i18n.t("copiadas", n=1, destino="USB"), "Una pista en USB")
        self.assertEqual(i18n.t("copiadas", n=5, destino="USB"), "5 pistas en USB")

    def test_clave_inexistente_devuelve_la_clave_y_lo_anota(self):
        with self.assertLogs("artistos.i18n", "WARNING"):
            self.assertEqual(i18n.t("no.existe"), "no.existe")

    def test_hueco_sin_rellenar_devuelve_la_frase_y_lo_anota(self):
        with self.assertLogs("artistos.i18n", "WARNING"):
            self.assertEqual(i18n.t("saludo"), "Hola, {nombre}")

    def test_plural_sin_numero_no_falla(self):
        with self.assertLogs("artistos.i18n", "WARNING"):
            self.assertEqual(i18n.t("pistas"), "{n} pistas")


# ---------------------------------------------------------------- uso en el código
def placeholders(text):
    return {name for _lit, name, _spec, _conv in string.Formatter().parse(text) if name}


def check_strings(strings):
    """Problemas del diccionario: plurales incompletos o con huecos distintos entre formas."""
    problems = []
    for key, text in strings.items():
        if isinstance(text, str):
            continue
        if set(text) != {"one", "other"}:
            problems.append(f"{key}: un plural necesita exactamente «one» y «other»")
        elif placeholders(text["one"]) - {"n"} != placeholders(text["other"]) - {"n"}:
            problems.append(f"{key}: el singular y el plural no tienen los mismos huecos")
    return problems


def check_source(source, strings, name="<código>"):
    """Revisa cómo usa i18n un archivo. Devuelve (nº de textos pedidos, lista de problemas)."""
    calls, problems = 0, []
    for node in ast.walk(ast.parse(source)):
        where = f"{name}:{getattr(node, 'lineno', 0)}"
        if isinstance(node, ast.ImportFrom):
            if node.module in ("modules.i18n", "i18n"):
                problems.append(f"{where}: importa el módulo (from modules import i18n), no sus funciones")
            if any(a.name == "i18n" and a.asname for a in node.names):
                problems.append(f"{where}: i18n no se renombra al importarlo")
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "t"
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "i18n"):
            continue
        calls += 1
        first = node.args[0] if node.args else None
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            problems.append(f"{where}: la clave tiene que escribirse literal")
            continue
        key = first.value
        if key not in strings:
            problems.append(f"{where}: la clave «{key}» no está en el diccionario")
            continue
        given = {k.arg for k in node.keywords if k.arg}
        spread = any(k.arg is None for k in node.keywords)       # i18n.t("x", **datos)
        text = strings[key]
        if isinstance(text, dict):
            if "n" not in given and not spread:
                problems.append(f"{where}: «{key}» es plural y necesita n=")
            needed = set().union(*(placeholders(v) for v in text.values())) - {"n"}
        else:
            needed = placeholders(text)
        if needed - given and not spread:
            problems.append(f"{where}: a «{key}» le faltan huecos: {', '.join(sorted(needed - given))}")
    return calls, problems


def app_sources():
    files = [os.path.join(ROOT, "main.py")]
    files += [p for p in sorted(glob.glob(os.path.join(HERE, "*.py")))
              if not os.path.basename(p).startswith("test_")]
    return files


class CodeTests(unittest.TestCase):
    def test_el_diccionario_esta_bien_formado(self):
        self.assertEqual(check_strings(i18n.ES), [])

    def test_el_codigo_solo_pide_textos_que_existen(self):
        total, problems = 0, []
        for path in app_sources():
            with open(path, encoding="utf-8-sig") as fh:
                calls, found = check_source(fh.read(), i18n.ES, os.path.relpath(path, ROOT))
            total += calls
            problems += found
        self.assertEqual(problems, [])
        self.assertGreater(total, 0, "la revisión no ha encontrado ninguna llamada: ¿ha dejado de funcionar?")

    def test_la_revision_detecta_los_errores(self):
        bad = {
            'i18n.t("no.existe")': "no está en el diccionario",
            'i18n.t(clave)': "literal",
            'i18n.t("saludo")': "le faltan huecos",
            'i18n.t("pistas")': "necesita n=",
            'i18n.t("copiadas", n=2)': "le faltan huecos",
            'from modules.i18n import t': "no sus funciones",
            'from modules import i18n as tr': "no se renombra",
        }
        for source, expected in bad.items():
            with self.subTest(source=source):
                _calls, problems = check_source(source, SAMPLE)
                self.assertTrue(any(expected in p for p in problems), problems)

    def test_la_revision_admite_el_uso_correcto(self):
        good = ('from modules import i18n\n'
                'i18n.t("saludo", nombre=x)\n'
                'i18n.t("pistas", n=3)\n'
                'i18n.t("copiadas", **datos)\n'
                'tema.t("otra cosa")\n')
        self.assertEqual(check_source(good, SAMPLE), (3, []))

    def test_la_revision_del_diccionario_detecta_plurales_mal_hechos(self):
        self.assertTrue(check_strings({"a": {"other": "x"}}))
        self.assertTrue(check_strings({"a": {"one": "{x}", "other": "{y}"}}))
        self.assertEqual(check_strings(SAMPLE), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
