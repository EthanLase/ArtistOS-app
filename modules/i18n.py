"""
Textos de la interfaz, por clave (ADR 0011). De momento, solo en español.

    from modules import i18n

    i18n.t("common.unknown_artist")
    i18n.t("clave.con_huecos", nombre="Ana")
    i18n.t("clave.en_plural", n=3)        # {n} se rellena solo

- Se importa siempre el módulo, nunca la función suelta: en LaSelecta y en las
  tracklists «t» es el nombre de la variable de cada tema.
- La clave se escribe literal en la llamada: modules/test_i18n.py recorre el código y
  comprueba que existe y que se le dan todos sus huecos.
- Un fallo en un texto nunca cierra la app: se anota en el registro y se devuelve la
  clave (si no existe) o la frase sin rellenar (si falta un hueco).
"""
from modules import applog

_log = applog.get_logger("i18n")

# Cada entrada es una frase completa con huecos {así}. Si cambia con un número, es un
# diccionario {"one": ..., "other": ...}.
ES = {
    "common.unknown_artist": "Desconocido",
}


def _plural_form(n):
    # Regla del español. Cuando haya más idiomas dependerá de cada uno
    # (en francés, el 0 también va en singular).
    return "one" if n == 1 else "other"


def t(key, /, *, n=None, **values):
    """El texto de «key» con sus huecos rellenos. «n» elige el singular o el plural."""
    text = ES.get(key)
    if text is None:
        _log.warning("No existe el texto «%s»", key)
        return key
    if isinstance(text, dict):
        if n is None:
            _log.warning("El texto «%s» es plural y no se le ha dado «n»", key)
        text = text[_plural_form(n)]
    if n is not None:
        values["n"] = n
    try:
        return text.format(**values)
    except (KeyError, IndexError, ValueError):
        _log.warning("No se pudieron rellenar los huecos del texto «%s»", key, exc_info=True)
        return text
