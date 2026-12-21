import os
from modules import startup_timing  # lo primero: marca cuándo empieza Python (tarea 4 del backlog del móvil)
import flet as ft
from modules import data_store
from modules.theme_manager import LIGHT_MODES, available_fonts, get_theme_colors, get_theme_mode, get_player_colors
from modules.player import get_player
from modules import applog
from modules import media_access
from modules import native_audio
from modules.hub import build_hub_view
from modules.controlroom import build_controlroom_view
from modules.laselecta import build_laselecta_view
from modules.stagepass import build_stagepass_view
from modules.balance import build_balance_view
from modules.roster import build_roster_view
from modules.settings import build_settings_view
from modules.sync_ui import build_sync_view
from modules.ui_helpers import install_snack, return_from_settings

_log = applog.get_logger("main")

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

# Ruta -> constructor de vista. El Hub siempre es la vista base de la pila.
ROUTES = {
    "/controlroom": lambda page, fp: build_controlroom_view(page, fp),
    # Alias heredado de la ruta antigua de LyriCraft. Desde la tarea 7 el Hub ya no navega aquí
    "/lyricraft": lambda page, fp: build_controlroom_view(page, fp),
    "/laselecta": lambda page, fp: build_laselecta_view(page, fp),
    "/stagepass": lambda page, fp: build_stagepass_view(page, fp),
    "/balance": lambda page, fp: build_balance_view(page, fp),
    "/roster": lambda page, fp: build_roster_view(page, fp),
    "/settings": lambda page, fp: build_settings_view(page),
    "/sync": lambda page, fp: build_sync_view(page),
}


# Módulo de cada ruta (para dar a la barra del reproductor la paleta del módulo)
MODULE_BY_ROUTE = {"/controlroom": "LyriCraft", "/lyricraft": "LyriCraft", "/laselecta": "LaSelecta",
                   "/stagepass": "StagePass", "/balance": "Balance", "/roster": "Roster"}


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

    def run_cleanups():
        for fn in reversed(page.data["cleanups"]):
            try:
                fn()
            except Exception:
                _log.warning("Falló una función de limpieza de la vista", exc_info=True)
        page.data["cleanups"].clear()
        page.on_resized = None
        file_picker.on_result = None

    def apply_fonts():
        """Tipografía del modo (docs/branding). Solo se usan las que están en assets/fonts/; sin ellas, la de siempre."""
        fonts = available_fonts(ASSETS_DIR)
        page.fonts = fonts
        body = get_theme_colors("HUB")["font_body"]
        page.theme = ft.Theme(font_family=body) if body in fonts else ft.Theme()

    def route_change(e):
        run_cleanups()
        page.theme_mode = ft.ThemeMode.LIGHT if get_theme_mode() in LIGHT_MODES else ft.ThemeMode.DARK
        apply_fonts()

        page.views.clear()
        page.views.append(build_hub_view(page, file_picker))
        builder = ROUTES.get(page.route)
        if builder:
            page.views.append(builder(page, file_picker))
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
