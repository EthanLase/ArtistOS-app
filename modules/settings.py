import flet as ft
from modules.theme_manager import get_theme_colors, get_theme_mode, set_theme_mode
from modules.ui_helpers import build_appbar, radius, return_from_settings


def build_settings_view(page: ft.Page):
    theme = get_theme_colors("HUB")
    current_mode = get_theme_mode()

    def change_mode(e):
        set_theme_mode(radio_group.value)
        return_from_settings(page)  # route_change reconstruye la pantalla de donde venías con el nuevo tema

    def radio(value, label):
        return ft.Radio(value=value, label=label, label_style=ft.TextStyle(color=theme["text_primary"]),
                        fill_color=theme["accent"])

    radio_group = ft.RadioGroup(
        content=ft.Column([
            radio("Oscuro", "Modo Oscuro (estilo Sesión: grafito y cian)"),
            radio("Clasico", "Modo Clásico (estilo Cursor: papel y violeta)"),
            radio("Vintage", "Modo Vintage (estilo Cinta: crema y ciruela)"),
        ]),
        value=current_mode,
        on_change=change_mode,
    )

    return ft.View(
        route="/settings",
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "ArtistOS - Ajustes y Estilos", show_settings=False,
                            on_back=lambda: return_from_settings(page)),
        controls=[
            ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Icon(ft.Icons.PALETTE, size=28, color=theme["accent"]),
                        ft.Text("Selector de Tema Visual Global", size=20, weight=ft.FontWeight.BOLD,
                                color=theme["text_primary"], expand=True),
                    ], spacing=10),
                    ft.Text("Personaliza el ambiente visual de ArtistOS. Los cambios afectan a todos los módulos.",
                            size=13, color=theme["text_secondary"]),
                    ft.Divider(height=20, color=theme["border_color"]),
                    radio_group,
                    ft.Divider(height=20, color=theme["border_color"]),
                    ft.Container(
                        content=ft.Row([
                            ft.Icon(ft.Icons.INFO_OUTLINE, color=theme["accent"], size=20),
                            ft.Text("Cada módulo mantiene su identidad Pantone combinada con el tema elegido.",
                                    size=12, color=theme["text_secondary"], expand=True),
                        ]),
                        bgcolor=ft.Colors.with_opacity(0.05, theme["tint"]), padding=12, border_radius=radius(theme, 8),
                        border=ft.border.all(1, theme["border_color"]),
                    ),
                ], spacing=15, scroll=ft.ScrollMode.AUTO),
                padding=25, bgcolor=theme["surface_bg"], border_radius=radius(theme, 12),
                border=ft.border.all(1, theme["border_color"]), margin=15,
            )
        ],
    )
