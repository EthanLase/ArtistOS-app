import os

import flet as ft
from modules import applog
from modules import catalog
from modules import data_store as ds
from modules import i18n
from modules import startup_timing
from modules.theme_manager import get_theme_colors, get_theme_mode, set_theme_mode, theme_preview
from modules.ui_helpers import (
    PAGE_PAD, build_appbar, btn, is_desktop, open_with_system, panel, radius, return_from_settings, snack, two_lines,
)

_log = applog.get_logger("settings")


def data_places():
    """Dónde guarda la app los datos: {folder, json, catalog, cloud} (cloud: el servicio o None)."""
    return {"folder": ds.BASE_DIR, "json": ds.DATA_FILE, "catalog": catalog.path(),
            "cloud": catalog.cloud_service(ds.BASE_DIR)}


def open_data_folder(page):
    """Abre la carpeta de datos con el explorador del sistema (solo escritorio)."""
    try:
        open_with_system(ds.BASE_DIR)
    except Exception as ex:
        _log.warning("No se pudo abrir la carpeta de datos %s", ds.BASE_DIR, exc_info=True)
        snack(page, i18n.t("settings.open_folder_failed", error=ex))


def data_section(page, theme):
    """El bloque «Dónde están tus datos»: rutas que se pueden copiar y, en el PC, abrir la carpeta."""
    places = data_places()

    def line(text):
        return ft.Text(text, size=13, color=theme["text_secondary"], selectable=True)

    controls = [
        line(i18n.t("settings.data_folder", folder=places["folder"])),
        line(i18n.t("settings.data_json", file=os.path.basename(places["json"]))),
        line(i18n.t("settings.data_catalog", file=os.path.basename(places["catalog"]))),
    ]
    if startup_timing.finished():
        controls.append(line(i18n.t("settings.startup_time", times=startup_timing.describe())))
    if places["cloud"]:
        controls.append(ft.Text(i18n.t("settings.data_cloud", service=places["cloud"]), size=13,
                                color=theme["danger"], selectable=True))
    if is_desktop(page):
        controls.append(btn(theme, i18n.t("settings.open_folder"), ft.Icons.FOLDER_OPEN,
                            lambda e: open_data_folder(page), bgcolor=theme["neutral_btn"]))
    return ft.Column([
        ft.Text(i18n.t("settings.data_title"), size=16, weight=ft.FontWeight.W_600, color=theme["text_primary"]),
        ft.Row([panel(theme, ft.Column(controls, spacing=8), expand=True)]),
    ], spacing=10)


def build_settings_view(page: ft.Page):
    theme = get_theme_colors("HUB")
    current_mode = get_theme_mode()

    def change_mode(e):
        set_theme_mode(radio_group.value)
        return_from_settings(page)  # route_change reconstruye la pantalla de donde venías con el nuevo tema

    def choose(mode):
        radio_group.value = mode
        change_mode(None)

    def mode_card(value, label, description):
        """Una muestra del modo con sus colores y su tipografía; se elige pulsando en cualquier parte."""
        c = theme_preview(value)
        selected = value == current_mode
        sample = ft.Container(ft.Column([
            ft.Text("ArtistOS", size=18, weight=ft.FontWeight.W_600, color=c["text"], font_family=c["font"]),
            ft.Row([ft.Container(width=56, height=16, bgcolor=c["accent"], border_radius=4),
                    ft.Container(height=16, bgcolor=c["line"], border_radius=4, expand=True)], spacing=8),
        ], spacing=8), padding=14, bgcolor=c["bg"], border_radius=4, border=ft.border.all(1, theme["border_color"]))
        return ft.Container(
            ft.Column([sample, ft.Row([
                ft.Radio(value=value, fill_color=theme["accent"]), two_lines(theme, label, description),
            ], spacing=6)], spacing=10),
            padding=12, bgcolor=theme["card_bg"], border_radius=radius(theme, 8), ink=True,
            border=ft.border.all(1, theme["accent"] if selected else theme["border_color"]),
            on_click=lambda e: choose(value), col={"xs": 12, "md": 4})

    radio_group = ft.RadioGroup(
        content=ft.ResponsiveRow([
            mode_card("Oscuro", "Oscuro", "Sesión: grafito y cian"),
            mode_card("Clasico", "Clásico", "Cursor: papel y violeta"),
            mode_card("Vintage", "Vintage", "Cinta: crema y ciruela"),
        ], spacing=12, run_spacing=12),
        value=current_mode,
        on_change=change_mode,
    )

    return ft.View(
        route="/settings",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "Ajustes", show_settings=False, subtitle="Aspecto y datos de la app",
                            on_back=lambda: return_from_settings(page)),
        controls=[ft.Container(
            ft.Column([
                ft.Text("Aspecto", size=16, weight=ft.FontWeight.W_600, color=theme["text_primary"]),
                ft.Text("Afecta a todos los módulos; cada uno conserva su color.", size=13,
                        color=theme["text_secondary"]),
                radio_group,
                ft.Container(height=4),
                data_section(page, theme),
            ], spacing=10, scroll=ft.ScrollMode.AUTO, expand=True),
            padding=ft.padding.symmetric(horizontal=PAGE_PAD, vertical=12), expand=True)],
    )
