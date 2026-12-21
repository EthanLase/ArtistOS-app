"""Cuánto tarda en arrancar la app, por tramos (tarea 4 de docs/modulos/movil-backlog.md).

El APK y el .exe ejecutan Python dentro del propio proceso de la app, así que la edad del proceso al llegar a cada
punto dice cuánto se esperó hasta ahí:

- «python»: al importar este módulo, lo primero de main.py. Incluye lo que hace Flet antes de Python (en la primera ejecución, descomprimir la
  app) y el arranque del intérprete.
- «main»: empieza `main(page)`. Las pantallas aún no se han importado: main.py las importa después de enseñar
  «Cargando…», así que su peso cae en «hub».
- «hub»: el Hub enviado a la pantalla.

Si no se puede saber la edad del proceso (otro sistema, permisos), se mide solo desde «python» con `time.monotonic`.
Nada de esto lanza: medir no debe impedir arrancar.
"""
import os
import sys
import time

_t0 = time.monotonic()
_marks = {}          # nombre -> segundos desde que arrancó el proceso (o desde «python» si no se sabe)
_base = None         # edad del proceso en _t0; None si no se pudo leer


def _age_linux():
    """Edad del proceso en Linux y Android: inicio en /proc/self/stat contra el reloj desde el arranque."""
    with open("/proc/self/stat", encoding="ascii") as fh:
        stat = fh.read()
    # El nombre del proceso va entre paréntesis y puede llevar espacios: se cuenta desde el último «)»
    fields = stat[stat.rindex(")") + 2:].split()
    start_ticks = int(fields[19])                  # campo 22 de la línea completa: starttime
    started = start_ticks / os.sysconf("SC_CLK_TCK")
    boot = getattr(time, "CLOCK_BOOTTIME", None)
    if boot is not None:
        uptime = time.clock_gettime(boot)
    else:
        with open("/proc/uptime", encoding="ascii") as fh:
            uptime = float(fh.read().split()[0])
    return uptime - started


def _age_windows():
    """Edad del proceso en Windows: hora de creación (GetProcessTimes) contra la hora actual del sistema."""
    import ctypes
    from ctypes import wintypes

    # Tipos declarados en una copia propia de kernel32: sin ellos, ctypes pasa el pseudo-handle (-1) como un int de
    # 32 bits y la llamada falla en Windows de 64 bits (lo detectó el CI en windows-latest).
    k32 = ctypes.WinDLL("kernel32")
    pft = ctypes.POINTER(wintypes.FILETIME)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetCurrentProcess.argtypes = []
    k32.GetProcessTimes.restype = wintypes.BOOL
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE, pft, pft, pft, pft]
    k32.GetSystemTimeAsFileTime.restype = None
    k32.GetSystemTimeAsFileTime.argtypes = [pft]
    created, exited, kernel, user, now = (wintypes.FILETIME() for _ in range(5))
    if not k32.GetProcessTimes(k32.GetCurrentProcess(), ctypes.byref(created), ctypes.byref(exited),
                               ctypes.byref(kernel), ctypes.byref(user)):
        return None
    k32.GetSystemTimeAsFileTime(ctypes.byref(now))

    def value(ft):
        return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

    return (value(now) - value(created)) / 1e7      # FILETIME cuenta de 100 en 100 ns


def process_age():
    """Segundos desde que arrancó el proceso, o None si no se puede saber aquí."""
    try:
        if sys.platform.startswith("linux"):
            age = _age_linux()
        elif sys.platform == "win32":
            age = _age_windows()
        else:
            return None
    except Exception:
        return None
    return age if age is not None and 0 <= age < 24 * 3600 else None


def _now():
    return (_base or 0.0) + time.monotonic() - _t0


def mark(name):
    """Apunta un punto del arranque. El primero que se marca fija la base («python»)."""
    global _base
    if not _marks and _base is None:
        _base = process_age()
    _marks.setdefault(name, _now())


def finished():
    """True cuando ya se ha llegado al Hub."""
    return "hub" in _marks


def summary():
    """{"before_python", "imports", "to_hub", "total"} en segundos; None en lo que no se pudo medir."""
    python, main, hub = _marks.get("python"), _marks.get("main"), _marks.get("hub")

    def span(a, b):
        return round(b - a, 2) if a is not None and b is not None else None

    known = _base is not None
    return {
        "before_python": round(python, 2) if known and python is not None else None,
        "imports": span(python, main),
        "to_hub": span(main, hub),
        "total": round(hub, 2) if known and hub is not None else None,
    }


def describe(s=None):
    """Una línea legible, para el registro y Ajustes."""
    s = s or summary()

    def fmt(v):
        return "?" if v is None else f"{v:.1f} s".replace(".", ",")

    from modules import i18n          # aquí y no arriba: este módulo se importa antes que nada
    return i18n.t("startup.parts", before=fmt(s["before_python"]), imports=fmt(s["imports"]),
                  hub=fmt(s["to_hub"]), total=fmt(s["total"]))


mark("python")       # al importarlo: main.py lo importa lo primero
