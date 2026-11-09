"""Utilidades de UI y sistema compartidas por todos los módulos (Flet 0.25)."""
import os
import sys
import subprocess
import flet as ft


# ----------------------------------------------------------------- plataforma
def is_desktop(page: ft.Page):
    return page.platform in (ft.PagePlatform.WINDOWS, ft.PagePlatform.LINUX, ft.PagePlatform.MACOS)


def open_with_system(path):
    """Abre un archivo o carpeta con la app por defecto del SO (solo escritorio)."""
    if sys.platform == "win32":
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


# ----------------------------------------------------------------- widgets
def snack(page: ft.Page, message):
    page.open(ft.SnackBar(ft.Text(message)))


def btn(theme, text, icon=None, on_click=None, bgcolor=None, **kw):
    return ft.ElevatedButton(text, icon=icon, on_click=on_click,
                             bgcolor=bgcolor or theme["button_bg"], color=ft.Colors.WHITE, **kw)


def field(theme, hint, **kw):
    return ft.TextField(
        hint_text=hint,
        color=theme["text_primary"],
        border_color=theme["border_color"],
        focused_border_color=theme["accent"],
        hint_style=ft.TextStyle(color=theme["text_secondary"]),
        **kw,
    )


def build_appbar(page: ft.Page, theme, title, show_settings=True):
    actions = []
    if show_settings:
        actions.append(ft.IconButton(icon=ft.Icons.SETTINGS, icon_color=theme["accent"],
                                     tooltip="Ajustes y Estilos", on_click=lambda _: page.go("/settings")))
    return ft.AppBar(
        leading=ft.IconButton(icon=ft.Icons.ARROW_BACK, icon_color=theme["accent"],
                              tooltip="Volver al Hub", on_click=lambda _: page.go("/")),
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
