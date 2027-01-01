"""Navegación fija de la app (ADR 0029): barra lateral en PC y barra inferior en el móvil.

    shell.decorate_view(page, view, route)

`main.py` lo llama con la vista ya construida y **antes** de `player.decorate_view`, así los módulos no saben que
existe. La vista conserva su AppBar para el móvil; en pantallas anchas se oculta y la sustituye una cabecera con el
título, la descripción y las acciones de la pantalla (`build_appbar` deja en `appbar.data` cómo volver a crearlas).

Nada se mueve entre contenedores al cambiar de tamaño: las dos versiones existen siempre y solo cambia `visible`
(como en la barra del reproductor, ADR 0007).

`show_view` enseña la vista: la nueva se pone encima de la que había y la vieja se retira un momento después.
"""
import itertools
import threading
import flet as ft
from modules import applog
from modules import i18n
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import SIDEBAR_W, is_wide, open_settings, page_title, radius, wordmark

_log = applog.get_logger("shell")

# (ruta, tema del módulo en theme_manager, icono). El orden es el de las dos barras.
MODULES = (
    ("/", "HUB", ft.Icons.HOME_OUTLINED),
    ("/controlroom", "LyriCraft", ft.Icons.EDIT_NOTE),
    ("/laselecta", "LaSelecta", ft.Icons.MUSIC_NOTE),
    ("/stagepass", "StagePass", ft.Icons.EVENT),
    ("/balance", "Balance", ft.Icons.ACCOUNT_BALANCE_WALLET_OUTLINED),
    ("/roster", "Roster", ft.Icons.PEOPLE_OUTLINE),
)
ALIASES = {"/lyricraft": "/controlroom", None: "/", "": "/"}
RETIRE_DELAY = 0.4      # segundos que la pantalla vieja sigue debajo de la nueva
_views_lock = threading.Lock()
_numbers = itertools.count(1)
_KEY = "shell"          # en page.data: lo que decorate_view montó para la vista actual


def _names():
    """{ruta: (nombre completo, nombre corto para la barra inferior)}."""
    return {
        "/": (i18n.t("nav.home"), i18n.t("nav.home")),
        "/controlroom": ("ControlRoom", i18n.t("nav.controlroom_short")),
        "/laselecta": ("LaSelecta", i18n.t("nav.laselecta_short")),
        "/stagepass": ("StagePass", i18n.t("nav.stagepass_short")),
        "/balance": ("Balance", "Balance"),
        "/roster": ("Roster", "Roster"),
    }


def _go(page, route, current):
    if route != current:
        page.go(route)


def _side_item(theme, icon, text, color, active, on_click):
    return ft.Container(
        ft.Row([ft.Icon(icon, size=20, color=color),
                ft.Text(text, size=14, color=theme["text_primary"] if active else theme["text_secondary"],
                        weight=ft.FontWeight.W_600 if active else None)], spacing=12),
        height=44, padding=ft.padding.symmetric(horizontal=12), border_radius=radius(theme, 4),
        bgcolor=ft.Colors.with_opacity(0.15, color) if active else None, on_click=on_click, ink=True)


def _sidebar(page, theme, route):
    names = _names()
    items = [_side_item(theme, icon, names[r][0], get_theme_colors(module)["accent"], r == route,
                        lambda e, r=r: _go(page, r, route)) for r, module, icon in MODULES]
    grey = theme["text_secondary"]
    extra = [
        _side_item(theme, ft.Icons.SYNC, i18n.t("nav.sync"), grey, route == "/sync",
                   lambda e: _go(page, "/sync", route)),
        _side_item(theme, ft.Icons.SETTINGS_OUTLINED, i18n.t("nav.settings"), grey, route == "/settings",
                   lambda e: open_settings(page) if route != "/settings" else None),
    ]
    return ft.Container(
        ft.Column([ft.Container(wordmark(theme, 22), padding=ft.padding.only(left=12, top=4, bottom=18)),
                   *items, ft.Container(expand=True), *extra], spacing=4),
        width=SIDEBAR_W, padding=ft.padding.symmetric(horizontal=12, vertical=16), bgcolor=theme["side_bg"],
        border=ft.border.only(right=ft.BorderSide(1, theme["border_color"])))


def _bottom_item(theme, icon, text, color, active, on_click):
    tone = color if active else theme["text_secondary"]
    return ft.Container(
        ft.Column([ft.Icon(icon, size=22, color=tone),
                   ft.Text(text, size=12, color=tone, max_lines=1, no_wrap=True,
                           weight=ft.FontWeight.W_600 if active else None)],
                  spacing=2, alignment=ft.MainAxisAlignment.CENTER,
                  horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        expand=True, on_click=on_click, ink=True)


def _bottom_bar(page, theme, route):
    names = _names()
    items = [_bottom_item(theme, icon, names[r][1], get_theme_colors(module)["accent"], r == route,
                          lambda e, r=r: _go(page, r, route)) for r, module, icon in MODULES]
    return ft.BottomAppBar(
        content=ft.Container(ft.Row(items, spacing=0, vertical_alignment=ft.CrossAxisAlignment.STRETCH),
                             border=ft.border.only(top=ft.BorderSide(1, theme["border_color"]))),
        height=64, padding=0, elevation=0, bgcolor=theme["side_bg"])


def _wide_header(theme, appbar):
    """La cabecera de las pantallas anchas, con las mismas acciones que la AppBar (otras copias)."""
    info = getattr(appbar, "data", None)
    if not isinstance(info, dict):
        return None
    make = info.get("actions")
    return ft.Container(
        ft.Row([page_title(theme, info["title"], info.get("subtitle")),
                ft.Row(make() if make else [], spacing=8, tight=True)],
               vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.padding.only(left=20, right=20, top=16, bottom=8))


def decorate_view(page, view, route):
    """Rodea la vista con la navegación. Llamar antes de `player.decorate_view`."""
    route = ALIASES.get(route, route)
    theme = get_theme_colors("HUB")
    header = _wide_header(theme, view.appbar)
    side, bottom = _sidebar(page, theme, route), _bottom_bar(page, theme, route)
    content = ft.Column(([header] if header else []) + list(view.controls), spacing=0, expand=True)
    view.controls = [ft.Row([side, content], spacing=0, expand=True,
                            vertical_alignment=ft.CrossAxisAlignment.STRETCH)]
    view.bottom_appbar = bottom
    parts = {"side": side, "bottom": bottom, "header": header, "appbar": view.appbar, "hidden": False, "wide": None}
    page.data[_KEY] = parts
    _apply(page, parts)

    prev = getattr(page, "on_resized", None)        # el del módulo, si lo hay

    def on_resized(e=None):
        if is_wide(page) != parts["wide"]:
            _apply(page, parts)
            page.update()
        if prev:
            try:
                prev(e)
            except Exception:
                _log.warning("Falló el handler de cambio de tamaño del módulo", exc_info=True)
    page.on_resized = on_resized


def _apply(page, parts):
    wide = parts["wide"] = is_wide(page)
    shown = not parts["hidden"]
    parts["side"].visible = wide and shown
    parts["bottom"].visible = not wide and shown
    if parts["header"] is not None:
        parts["header"].visible = wide and shown
        parts["appbar"].visible = not wide and shown


def set_nav_visible(page, visible):
    """Oculta o muestra la navegación («Solo letra» de LyriCraft). No refresca: lo hace quien llama."""
    parts = page.data.get(_KEY) if isinstance(getattr(page, "data", None), dict) else None
    if parts:
        parts["hidden"] = not visible
        _apply(page, parts)


def show_view(page, view, route):
    """Pone `view` en pantalla sin que la ventana se quede vacía.

    Flet borra los controles de la pantalla vieja en cuanto sale de `page.views`, pero Flutter la sigue pintando: un
    fotograma al abrir otra y unos 300 ms al cerrarla para ver la de debajo. Por eso la vieja se queda debajo de la
    nueva y se retira pasado `RETIRE_DELAY`. Flutter identifica cada vista por su `route`, que no puede repetirse:
    se numera, y la ruta de verdad es `page.route`.
    """
    view.route = f"{route}#{next(_numbers)}"
    with _views_lock:
        page.views[:] = page.views[-1:] + [view]
        page.update()
    timer = threading.Timer(RETIRE_DELAY, _retire_old_views, (page, view, route))
    timer.daemon = True
    timer.start()


def _retire_old_views(page, view, route):
    with _views_lock:
        if not page.views or page.views[-1] is not view:
            return                                       # ya se ha abierto otra: se encarga su propio temporizador
        # Debajo de un módulo tiene que haber algo para que el botón atrás de Android no cierre la app
        below = [] if route == "/" else [ft.View(route="/", bgcolor=get_theme_colors("HUB")["bg_main"])]
        page.views[:] = below + [view]
        try:
            page.update()
        except Exception:
            _log.warning("No se pudo retirar la pantalla anterior", exc_info=True)
