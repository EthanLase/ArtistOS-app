"""Flet simulado mínimo para probar la lógica sin ejecutar la UI (NO sustituye una prueba real)."""
import sys
import types


class Ctl:
    def __init__(self, *args, **kw):
        self.args = args
        self.__dict__.update(kw)
        if args and isinstance(args[0], list):
            self.__dict__.setdefault("controls", args[0])      # Row([...]), Column([...])
        elif args:
            self.__dict__.setdefault("content", args[0])       # Container(control, ...)
        self.__dict__.setdefault("controls", [])
        self.updates = 0

    def __getattr__(self, name):          # como en Flet, las propiedades no fijadas valen None
        if name.startswith("_"):
            raise AttributeError(name)
        return None

    def update(self):
        self.updates += 1

    def _add_event_handler(self, name, handler):      # controles propios (p. ej. native_audio.NativeAudio)
        self.__dict__.setdefault("handlers", {})[name] = handler

    def invoke_method(self, method, arguments=None, **kw):
        self.__dict__.setdefault("invoked", []).append((method, arguments))


class IconButton(Ctl):
    def __init__(self, icon=None, **kw):
        super().__init__(icon=icon, **kw)


class Text(Ctl):
    def __init__(self, value="", **kw):
        super().__init__(value=value, **kw)


class Audio(Ctl):
    created = []

    def __init__(self, **kw):
        super().__init__(**kw)
        self.paused = False
        self.seeks = []
        Audio.created.append(self)

    def pause(self): self.paused = True
    def resume(self): self.paused = False
    def seek(self, ms): self.seeks.append(ms)


class _Names:
    def __getattr__(self, name):
        return name

    @staticmethod
    def with_opacity(o, c):
        return f"{c}@{o}"


class _NS:
    def __getattr__(self, name):
        return lambda *a, **k: (name, a, k)


class _Mod(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name[0].isupper():
            cls = type(name, (Ctl,), {})
            setattr(self, name, cls)
            return cls
        ns = _NS()
        setattr(self, name, ns)
        return ns


def install():
    existing = sys.modules.get("flet")
    if isinstance(existing, _Mod):
        return existing
    m = _Mod("flet")
    for cls in (Ctl, IconButton, Text, Audio):
        setattr(m, cls.__name__ if cls is not Ctl else "Control", cls)
    m.audio = types.SimpleNamespace(ReleaseMode=types.SimpleNamespace(RELEASE="release", LOOP="loop", STOP="stop"))
    m.Icons = m.Colors = m.colors = m.icons = _Names()
    m.FontWeight = m.TextOverflow = m.CrossAxisAlignment = m.MainAxisAlignment = _Names()
    m.ScrollMode = m.TextAlign = m.InputBorder = m.KeyboardType = m.ControlState = m.Axis = _Names()
    sys.modules["flet"] = m
    return m
