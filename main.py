import flet as ft
from modules import data_store
from modules.theme_manager import get_theme_mode
from modules.hub import build_hub_view
from modules.lyricraft import build_lyricraft_view
from modules.laselecta import build_laselecta_view
from modules.stagepass import build_stagepass_view
from modules.balance import build_balance_view
from modules.roster import build_roster_view
from modules.settings import build_settings_view

# Ruta -> constructor de vista. El Hub siempre es la vista base de la pila.
ROUTES = {
    "/lyricraft": lambda page, fp: build_lyricraft_view(page, fp),
    "/laselecta": lambda page, fp: build_laselecta_view(page, fp),
    "/stagepass": lambda page, fp: build_stagepass_view(page, fp),
    "/balance": lambda page, fp: build_balance_view(page, fp),
    "/roster": lambda page, fp: build_roster_view(page, fp),
    "/settings": lambda page, fp: build_settings_view(page),
}


def main(page: ft.Page):
    page.title = "ArtistOS - Mobile & PC Suite"
    page.padding = 0
    page.data = {"cleanups": []}  # funciones a ejecutar al salir de cada vista

    data_store.get_data()  # carga única de datos

    file_picker = ft.FilePicker()
    page.overlay.append(file_picker)

    def run_cleanups():
        for fn in reversed(page.data["cleanups"]):
            try:
                fn()
            except Exception:
                pass
        page.data["cleanups"].clear()
        page.on_resized = None
        file_picker.on_result = None

    def route_change(e):
        run_cleanups()
        page.theme_mode = ft.ThemeMode.LIGHT if get_theme_mode() == "Vintage" else ft.ThemeMode.DARK

        page.views.clear()
        page.views.append(build_hub_view(page))
        builder = ROUTES.get(page.route)
        if builder:
            page.views.append(builder(page, file_picker))
        page.update()

    def view_pop(e):
        # Pila real: [Hub, Módulo]. El botón atrás de Android vuelve al Hub sin IndexError.
        if len(page.views) > 1:
            page.views.pop()
            page.go(page.views[-1].route)

    page.on_route_change = route_change
    page.on_view_pop = view_pop
    page.go("/")


if __name__ == "__main__":
    ft.app(target=main)
