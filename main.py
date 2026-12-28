import os
from modules import startup_timing  # lo primero: marca cuándo empieza Python (tarea 4 del backlog del móvil)
import flet as ft
from modules import data_store
from modules.theme_manager import LIGHT_MODES, available_fonts, flet_theme, get_theme_colors, get_theme_mode, get_player_colors
from modules.player import get_player
from modules import applog
from modules import media_access
from modules import native_audio
from modules import i18n
from modules import shell
from modules.ui_helpers import install_snack, return_from_settings

_log = applog.get_logger("main")

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

# Constructores de las pantallas. Se importan en `load_views`, con la pantalla de carga ya visible: importarlas
# es lo que más tarda de Python (tarea 4 del backlog del móvil).
_VIEWS = {}


def load_views():
    """Importa las pantallas la primera vez y devuelve {nombre: constructor}."""
    if not _VIEWS:
        from modules.hub import build_hub_view
        from modules.controlroom import build_controlroom_view
        from modules.laselecta import build_laselecta_view
        from modules.stagepass import build_stagepass_view
        from modules.balance import build_balance_view
        from modules.roster import build_roster_view
        from modules.settings import build_settings_view
        from modules.sync_ui import build_sync_view
        _VIEWS.update(hub=build_hub_view, controlroom=build_controlroom_view, laselecta=build_laselecta_view,
                      stagepass=build_stagepass_view, balance=build_balance_view, roster=build_roster_view,
                      settings=build_settings_view, sync=build_sync_view)
    return _VIEWS


# Ruta -> constructor de vista. El Hub siempre es la vista base de la pila.
ROUTES = {
    "/controlroom": lambda page, fp: load_views()["controlroom"](page, fp),
    # Alias heredado de la ruta antigua de LyriCraft. Desde la tarea 7 el Hub ya no navega aquí
    "/lyricraft": lambda page, fp: load_views()["controlroom"](page, fp),
    "/laselecta": lambda page, fp: load_views()["laselecta"](page, fp),
    "/stagepass": lambda page, fp: load_views()["stagepass"](page, fp),
    "/balance": lambda page, fp: load_views()["balance"](page, fp),
    "/roster": lambda page, fp: load_views()["roster"](page, fp),
    "/settings": lambda page, fp: load_views()["settings"](page),
    "/sync": lambda page, fp: load_views()["sync"](page),
}


# Módulo de cada ruta (para dar a la barra del reproductor la paleta del módulo)
MODULE_BY_ROUTE = {"/controlroom": "LyriCraft", "/lyricraft": "LyriCraft", "/laselecta": "LaSelecta",
                   "/stagepass": "StagePass", "/balance": "Balance", "/roster": "Roster"}


def show_loading(page):
    """Logo, rueda y «Cargando…» con los colores del modo, mientras se importan las pantallas. Solo usa lo que ya
    está importado: si la pantalla de carga tardara en salir, no serviría de nada."""
    theme = get_theme_colors("HUB")
    page.theme_mode = ft.ThemeMode.LIGHT if theme["light"] else ft.ThemeMode.DARK
    page.bgcolor = theme["bg_main"]
    page.add(ft.Container(
        content=ft.Column(
            [ft.Image(src="icon.png", width=96, height=96),
             ft.ProgressRing(width=28, height=28, stroke_width=3, color=theme["brand"]),
             ft.Text(i18n.t("startup.loading"), color=theme["text_primary"])],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER, alignment=ft.MainAxisAlignment.CENTER,
            spacing=20, tight=True),
        alignment=ft.alignment.center, expand=True))
    page.update()


def main(page: ft.Page):
    startup_timing.mark("main")
    page.title = "ArtistOS - Mobile & PC Suite"
    page.padding = 0
    page.data = {"cleanups": []}  # funciones a ejecutar al salir de cada vista
    applog.setup()  # a partir de aquí los errores quedan en logs/artistos.log
    _log.info("Sesión iniciada (plataforma: %s)", getattr(page, "platform", "?"))

    data_store.get_data()  # carga única de datos
    native_audio.install(page)  # Android: el audio nativo del reproductor (ADR 0024), antes de crear el reproductor
    player = get_player(page)  # reproductor global: sobrevive a los cambios de módulo

    file_picker = ft.FilePicker()
    page.overlay.append(file_picker)
    media_access.install(page)  # permisos de audio en Android (solo allí crea algo)
    install_snack(page)  # un solo aviso por sesión: uno nuevo con música sonando congela la barra (ver ui_helpers)
    # El overlay queda completo antes del primer update(): no se añaden controles no visuales después (CLAUDE.md)
    show_loading(page)
    views = load_views()

    def run_cleanups():
        for fn in reversed(page.data["cleanups"]):
            try:
                fn()
            except Exception:
                _log.warning("Falló una función de limpieza de la vista", exc_info=True)
        page.data["cleanups"].clear()
        page.on_resized = None
        file_picker.on_result = None

    def apply_theme(module):
        """Colores por defecto de los controles, con el módulo de la pantalla, y tipografía del modo
        (docs/branding). Solo se usan las que están en assets/fonts/; sin ellas, la de siempre."""
        fonts = available_fonts(ASSETS_DIR)
        page.fonts = fonts
        body = get_theme_colors("HUB")["font_body"]
        page.theme = flet_theme(module, body if body in fonts else None)

    def route_change(e):
        run_cleanups()
        page.theme_mode = ft.ThemeMode.LIGHT if get_theme_mode() in LIGHT_MODES else ft.ThemeMode.DARK
        apply_theme(MODULE_BY_ROUTE.get(page.route, "HUB"))

        page.views.clear()
        builder = ROUTES.get(page.route)
        if builder:
            # Debajo de un módulo solo hace falta que exista la vista «/» para el botón atrás: volver la construye
            page.views.append(ft.View(route="/", bgcolor=get_theme_colors("HUB")["bg_main"]))
            page.views.append(builder(page, file_picker))
        else:
            page.views.append(views["hub"](page, file_picker))
        shell.decorate_view(page, page.views[-1], page.route)      # navegación, antes que el reproductor
        # Barra del reproductor en la vista visible (la música no se corta al navegar)
        player.decorate_view(page.views[-1], get_player_colors(MODULE_BY_ROUTE.get(page.route, "HUB")))
        # «Volver desde Ajustes»: el módulo ya ha leído la marca al construirse; que no valga para otra visita
        data_store.STATE.pop("restore_view", None)
        page.update()
        if not startup_timing.finished():           # solo la primera vez: el arranque
            startup_timing.mark("hub")
            _log.info("Arranque: %s", startup_timing.describe())

    def view_pop(e):
        # Pila real: [Hub, Módulo]. El botón atrás de Android vuelve al Hub sin IndexError,
        # salvo desde Ajustes, que vuelve a la pantalla de la que venías.
        if len(page.views) > 1:
            top = page.views.pop()
            if top.route == "/settings":
                return_from_settings(page)
            else:
                page.go(page.views[-1].route)

    page.on_route_change = route_change
    page.on_view_pop = view_pop
    page.go("/")


if __name__ == "__main__":
    ft.app(target=main, assets_dir=ASSETS_DIR)
