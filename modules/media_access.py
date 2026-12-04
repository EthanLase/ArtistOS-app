"""
Permiso para leer los audios de una carpeta en Android (ADR 0015, tarea 10 bis de LaSelecta).

Sin permiso, Android enseña las subcarpetas pero ningún audio, y no da ningún error: una carpeta
que parece vacía puede ser solo una carpeta sin permiso. Por eso, antes de leer la biblioteca se
mira qué se puede leer:

- ALL: audio y vídeo (los .webm cuentan como vídeo para Android). Fuera de Android, siempre.
- AUDIO_ONLY: solo audio; pueden faltar los .webm.
- NONE: nada; no hay que leer la carpeta ni dar nada por desaparecido.

Se piden READ_MEDIA_AUDIO y READ_MEDIA_VIDEO (declarados en pyproject.toml), nunca el acceso a
todos los archivos. El control de permisos lo crea main.py una sola vez (install): vive en
page.overlay, como el selector de archivos. Consultar o pedir espera la respuesta del móvil,
así que se llama desde un hilo, nunca al construir la vista.
"""
import flet as ft

from modules import applog

_log = applog.get_logger("media_access")

ALL, AUDIO_ONLY, NONE = "all", "audio", "none"
_KEY = "media_permissions"
_OK = ("granted", "limited")
_ASK_TIMEOUT = 120          # el usuario tiene que leer el diálogo del sistema


def is_android(page):
    return getattr(page.platform, "value", page.platform) == "android"


def install(page):
    """Crea el control de permisos en Android. Llamar una vez, al iniciar la sesión."""
    if is_android(page) and _KEY not in page.data:
        handler = ft.PermissionHandler()
        page.overlay.append(handler)
        page.data[_KEY] = handler


def level(audio_ok, video_ok):
    if not audio_ok:
        return NONE
    return ALL if video_ok else AUDIO_ONLY


def _value(status):
    return getattr(status, "value", status)


def _status(handler, kind, ask):
    """El estado de un permiso («granted», «denied»…), pidiéndolo si hace falta y se puede."""
    ptype = getattr(ft.PermissionType, kind)
    try:
        status = _value(handler.check_permission(ptype))
        if ask and status not in _OK and status != "permanentlyDenied":
            status = _value(handler.request_permission(ptype, wait_timeout=_ASK_TIMEOUT))
        return status
    except Exception:
        _log.warning("No se pudo consultar el permiso %s", kind, exc_info=True)
        return None


def check(page, ask=False):
    """Qué se puede leer (ALL, AUDIO_ONLY o NONE). Con ask=True pide lo que falte.

    Si el audio quedó denegado para siempre, el sistema ya no enseña el diálogo: se abren los
    ajustes de la app para que el usuario lo dé desde allí.
    """
    handler = (page.data or {}).get(_KEY)
    if handler is None:
        return ALL
    audio = _status(handler, "AUDIO", ask)
    video = _status(handler, "VIDEOS", ask) if audio in _OK else None
    result = level(audio in _OK, video in _OK)
    if ask and audio == "permanentlyDenied":
        try:
            handler.open_app_settings()
        except Exception:
            _log.warning("No se pudieron abrir los ajustes de la app", exc_info=True)
    return result
