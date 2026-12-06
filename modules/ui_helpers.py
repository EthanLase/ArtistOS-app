"""Utilidades de UI y sistema compartidas por todos los módulos (Flet 0.25)."""
import os
import sys
import subprocess
import threading
import flet as ft
from modules import applog
from modules import data_store as ds

_log = applog.get_logger("ui_helpers")


# ----------------------------------------------------------------- plataforma
def is_desktop(page: ft.Page):
    return page.platform in (ft.PagePlatform.WINDOWS, ft.PagePlatform.LINUX, ft.PagePlatform.MACOS)


def open_with_system(path):
    """Abre un archivo o carpeta con la app por defecto del SO (solo escritorio).

    En Windows, una carpeta se abre con el Explorador: `os.startfile` con una carpeta no abrió nada al
    pulsar «Abrir la carpeta» de Ajustes (2026-12-04), sin dar ningún error.
    """
    if sys.platform == "win32":
        if os.path.isdir(path):
            subprocess.Popen(["explorer", os.path.normpath(path)])  # noqa: S603, S607
        else:
            os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def register_cleanup(page: ft.Page, fn):
    """Registra una función que main.py ejecuta al salir de la vista actual."""
    page.data["cleanups"].append(fn)


# ----------------------------------------------------------------- formato
def parse_amount(text):
    try:
        return float(str(text).strip().replace(",", "."))
    except ValueError:
        return None


def fmt_eur(value):
    s = f"{value:,.2f}"  # 1,500.00
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def fmt_time(seconds):
    """Duración en minutos y segundos: 3:07."""
    m, s = divmod(int(seconds or 0), 60)
    return f"{m}:{s:02d}"


# ----------------------------------------------------------------- widgets
_SNACK_KEY = "snack_bar"
_SNACK_MS = 4000                    # la duración por defecto de Flet
_snack_lock = threading.Lock()      # dos avisos a la vez no deben mezclar texto y duración


def install_snack(page: ft.Page):
    """Crea el único SnackBar de la sesión. Llamar una vez al iniciar, antes de que suene nada.

    Flet 0.25 envuelve el navegador de la app con cada SnackBar del overlay. Si aparece uno nuevo con
    música sonando, el árbol se recoloca y `flet_audio` cancela los avisos del `ft.Audio` sin volver a
    crearlos: la barra se congela y no pasa al siguiente tema (2026-12-05). Con uno solo, el árbol no cambia.
    """
    bar = page.data.get(_SNACK_KEY)
    if bar is None:
        bar = page.data[_SNACK_KEY] = ft.SnackBar(ft.Text(""))
        page.overlay.append(bar)
    return bar


def snack(page: ft.Page, message, duration=None):
    """Muestra un aviso reutilizando el SnackBar de `install_snack` (`duration` en ms; sin ella, la de Flet)."""
    data = getattr(page, "data", None)
    bar = data.get(_SNACK_KEY) if isinstance(data, dict) else None
    if bar is None:
        if isinstance(data, dict):
            _log.warning("Aviso sin install_snack: se crea un SnackBar nuevo y el reproductor puede dejar de avanzar")
        bar = ft.SnackBar(ft.Text(""))
        if isinstance(data, dict):
            data[_SNACK_KEY] = bar
    with _snack_lock:
        bar.content = ft.Text(message)
        bar.duration = duration or _SNACK_MS  # siempre un número: quitarla deja "" y Flet no sabe leerla
        bar.open = False                # el cliente lo da por cerrado tras mostrarlo: así «open» vuelve a enviarse
        page.open(bar)                  # ya está en el overlay: no añade nada, solo lo abre


def radius(theme, default):
    """Esquinas del tema. Los modos que no fijan ninguna (`radius` es None) conservan la de cada pantalla."""
    value = theme.get("radius")
    return default if value is None else value


def wordmark(theme, size=26):
    """«ArtistOS» como en el branding: «Artist» en el color del texto y «OS» en el de la marca.
    Oscuro va en mayúsculas; Vintage lleva «OS» dentro de una píldora con contorno."""
    mode, head = theme["mode"], theme.get("font_head")
    base = dict(size=size, weight=ft.FontWeight.BOLD, font_family=head)
    artist = ft.Text("ARTIST" if mode == "Oscuro" else "Artist", color=theme["text_primary"], **base)
    if mode == "Vintage":
        os_part = ft.Container(
            ft.Text("OS", color=theme["brand"], size=round(size * 0.6), weight=ft.FontWeight.BOLD, font_family=head),
            border=ft.border.all(2, theme["brand"]), border_radius=size,
            padding=ft.padding.symmetric(horizontal=8, vertical=1))
        return ft.Row([artist, os_part], spacing=8, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    return ft.Row([artist, ft.Text("OS", color=theme["brand"], **base)], spacing=0, tight=True)


def btn(theme, text, icon=None, on_click=None, bgcolor=None, **kw):
    if theme.get("radius") is not None and "style" not in kw:
        kw["style"] = ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=theme["radius"]))
    return ft.ElevatedButton(text, icon=icon, on_click=on_click,
                             bgcolor=bgcolor or theme["button_bg"], color=ft.Colors.WHITE, **kw)


def field(theme, hint, **kw):
    if theme.get("radius") is not None:
        kw.setdefault("border_radius", theme["radius"])
    return ft.TextField(
        hint_text=hint,
        color=theme["text_primary"],
        border_color=theme["border_color"],
        focused_border_color=theme["accent"],
        hint_style=ft.TextStyle(color=theme["text_secondary"]),
        **kw,
    )


def open_settings(page: ft.Page):
    """Abre Ajustes recordando desde qué pantalla, para volver a ella (y no siempre al Hub)."""
    ds.STATE["settings_return"] = page.route if isinstance(page.route, str) else "/"
    page.go("/settings")


def settings_return_route():
    """La ruta a la que vuelven los Ajustes: la pantalla desde la que se abrieron, o el Hub."""
    route = ds.STATE.get("settings_return")
    ok = isinstance(route, str) and route.startswith("/") and not route.startswith("//") and route != "/settings"
    return route if ok else "/"


def return_from_settings(page: ft.Page):
    """Sale de los Ajustes y vuelve a la pantalla de la que venías, para que deje lo que estabas viendo."""
    route = settings_return_route()
    if route != "/":
        ds.STATE["restore_view"] = route    # el módulo lo lee al construirse y main.py lo borra después
    page.go(route)


def icon_box(theme, icon, tooltip=None, on_click=None, disabled=False):
    """Botón de icono con recuadro: borde fino que se marca con el color del módulo al pasar el ratón,
    y un velo al pulsar."""
    style = ft.ButtonStyle(
        shape=ft.RoundedRectangleBorder(radius=radius(theme, 8)),
        side={ft.ControlState.HOVERED: ft.BorderSide(2, theme["accent"]),
              ft.ControlState.DEFAULT: ft.BorderSide(1, theme["border_color"])},
        overlay_color=ft.Colors.with_opacity(0.14, theme["accent"]),
    )
    return ft.IconButton(icon=icon, icon_color=theme["accent"], tooltip=tooltip, on_click=on_click,
                         disabled=disabled, style=style)


def build_appbar(page: ft.Page, theme, title, show_settings=True, on_back=None):
    """Barra superior. `on_back()` sustituye al «volver al Hub» (los Ajustes vuelven a donde estabas)."""
    actions = []
    if show_settings:
        actions.append(icon_box(theme, ft.Icons.SETTINGS, "Ajustes y Estilos", lambda _: open_settings(page)))
    return ft.AppBar(
        leading=icon_box(theme, ft.Icons.ARROW_BACK, "Volver" if on_back else "Volver al Hub",
                         (lambda _: on_back()) if on_back else (lambda _: page.go("/"))),
        title=ft.Text(title, size=17, weight=ft.FontWeight.BOLD, color=theme["accent"],
                      max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
        bgcolor=theme["appbar_bg"],
        actions=actions,
    )


def form_dialog(page: ft.Page, theme, title, controls, ok_text, on_ok, width=380):
    """Diálogo modal genérico. on_ok() devuelve False para mantenerlo abierto."""
    def ok(e):
        if on_ok() is not False:
            page.close(dlg)

    w = min(width, int((page.width or width) - 60))
    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text(title, color=theme["text_primary"], size=17),
        content=ft.Column(controls, tight=True, width=w, scroll=ft.ScrollMode.AUTO, spacing=10),
        bgcolor=theme["surface_bg"],
        actions=[
            ft.TextButton("Cancelar", on_click=lambda _: page.close(dlg),
                          style=ft.ButtonStyle(color=theme["text_secondary"])),
            btn(theme, ok_text, on_click=ok),
        ],
    )
    page.open(dlg)
    return dlg


def confirm_dialog(page: ft.Page, theme, title, text, on_confirm, ok_text="Eliminar"):
    def yes(e):
        page.close(dlg)
        on_confirm()

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text(title, color=theme["text_primary"], size=17),
        content=ft.Text(text, color=theme["text_secondary"]),
        bgcolor=theme["surface_bg"],
        actions=[
            ft.TextButton("Cancelar", on_click=lambda _: page.close(dlg),
                          style=ft.ButtonStyle(color=theme["text_secondary"])),
            btn(theme, ok_text, on_click=yes, bgcolor=theme["danger"]),
        ],
    )
    page.open(dlg)
    return dlg
