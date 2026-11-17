"""Hub: módulos de ArtistOS y lista de proyectos.

Desde la tarea 7 de ControlRoom (ADR 0004) el Hub solo lista los proyectos: crearlos y borrarlos
es cosa de Producer. «Abrir» lleva a ControlRoom › Producer con el álbum seleccionado.
"""
import datetime
import os
import flet as ft
from modules import applog
from modules import data_store as ds
from modules.controlroom import TAB_PRODUCER
from modules.producer import project_summary, DEFAULT_STATUS
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import btn, confirm_dialog, is_desktop, open_settings, snack

_log = applog.get_logger("hub")


def describe(summary):
    """«2 proyectos, 5 temas, 1 bolos y 3 contactos» a partir de ds.shared_summary."""
    return (f"{summary['projects']} proyectos, {summary['tracks']} temas, "
            f"{summary['events']} bolos y {summary['contacts']} contactos")


def build_hub_view(page: ft.Page, file_picker=None):
    theme = get_theme_colors("HUB")
    data = ds.get_data()
    vintage = theme["mode"] == "Vintage"
    ready = {"v": False}

    projects_col = ft.Column(spacing=10)

    def render_projects():
        projects_col.controls.clear()
        if not data["projects"]:
            projects_col.controls.append(
                ft.Text("Crea tu primer proyecto en ControlRoom", size=12,
                        color=theme["text_secondary"], italic=True))
        for proj in data["projects"]:
            def open_proj(e, p=proj):
                # Todos los proyectos son de ControlRoom: el campo "module" ("LyriCraft") ya no decide la ruta
                ds.STATE["project_id"] = p.get("id")
                ds.STATE["controlroom_tab"] = TAB_PRODUCER
                page.go("/controlroom")

            projects_col.controls.append(
                ft.Card(
                    color=theme["card_bg"],
                    content=ft.Container(
                        content=ft.Column([
                            ft.Row([
                                ft.Text(proj.get("name", "Sin título"), weight=ft.FontWeight.BOLD, size=16,
                                        color=theme["text_primary"], expand=True, max_lines=1,
                                        overflow=ft.TextOverflow.ELLIPSIS),
                                btn(theme, "Abrir", ft.Icons.FOLDER_OPEN, open_proj),
                            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                            ft.Row([
                                ft.Chip(label=ft.Text("ControlRoom", color=ft.Colors.WHITE),
                                        bgcolor=theme["dark_accent"]),
                                ft.Text(f"{ds.count_tracks(proj)} Temas", size=12, color=theme["text_secondary"]),
                                ft.Text(project_summary(proj) or DEFAULT_STATUS, size=12, color=theme["ok"]),
                            ], wrap=True, spacing=12),
                        ]),
                        padding=12,
                        border=ft.border.all(1, theme["border_color"]),
                        border_radius=8,
                    ),
                )
            )
        if ready["v"]:
            projects_col.update()

    modules = [
        {"name": "ControlRoom", "icon": ft.Icons.EDIT_NOTE, "desc": "Producción y letras", "route": "/controlroom",
         "color": "#b45309" if vintage else ft.Colors.YELLOW_ACCENT, "tint": "#ffd600"},
        {"name": "LaSelecta", "icon": ft.Icons.MUSIC_NOTE, "desc": "Descargas & Beats", "route": "/laselecta",
         "color": "#c2410c" if vintage else ft.Colors.ORANGE_ACCENT, "tint": "#ff6d00"},
        {"name": "StagePass", "icon": ft.Icons.EVENT, "desc": "Giras y Bolos", "route": "/stagepass",
         "color": "#b91c1c" if vintage else ft.Colors.RED_ACCENT, "tint": "#ff1744"},
        {"name": "Balance", "icon": ft.Icons.ACCOUNT_BALANCE_WALLET, "desc": "Finanzas", "route": "/balance",
         "color": "#15803d" if vintage else ft.Colors.GREEN_ACCENT, "tint": "#00e676"},
        {"name": "Roster", "icon": ft.Icons.PEOPLE, "desc": "CRM & Contactos", "route": "/roster",
         "color": "#1d4ed8" if vintage else ft.Colors.BLUE_ACCENT, "tint": "#2979ff"},
    ]

    # Row con wrap: se adapta solo a móvil y escritorio (más fiable que un GridView sin altura)
    modules_row = ft.Row(wrap=True, spacing=10, run_spacing=10, alignment=ft.MainAxisAlignment.START)
    for mod in modules:
        modules_row.controls.append(
            ft.GestureDetector(
                on_tap=lambda e, r=mod["route"]: page.go(r),
                content=ft.Container(
                    content=ft.Column([
                        ft.Icon(mod["icon"], size=30, color=mod["color"]),
                        ft.Text(mod["name"], weight=ft.FontWeight.BOLD, size=14, color=theme["text_primary"]),
                        ft.Text(mod["desc"], size=10, color=theme["text_secondary"]),
                    ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=4),
                    width=150, height=100,
                    bgcolor=ft.Colors.with_opacity(0.06, mod["tint"]),
                    border_radius=12,
                    padding=10,
                    alignment=ft.alignment.center,
                    border=ft.border.all(1.5, ft.Colors.with_opacity(0.3, mod["tint"])),
                ),
            )
        )

    # ---- Exportar e importar los datos a mano (ADR 0010, tarea 3)
    desktop = is_desktop(page)

    def on_export_result(e):
        if not e.path:
            return  # cancelado
        path = e.path if e.path.lower().endswith(".json") else e.path + ".json"
        try:
            ds.export_shared(path)
        except (OSError, ValueError) as ex:
            _log.warning("No se pudieron exportar los datos a %s", path, exc_info=True)
            snack(page, f"No se pudo exportar: {ex}")
            return
        snack(page, f"Datos exportados a {path}")

    def do_export(e):
        # En Android, FilePicker.save_file de Flet 0.25 no puede escribir (no admite bytes): sin verificar
        file_picker.on_result = on_export_result
        file_picker.save_file(dialog_title="Exportar datos de ArtistOS",
                              file_name=f"artistos-datos-{datetime.date.today():%Y-%m-%d}.json",
                              allowed_extensions=["json"])

    def apply_import(payload):
        try:
            backup = ds.import_shared(payload)
        except (OSError, ValueError) as ex:
            snack(page, f"No se pudo importar: {ex}")
            return
        # Los proyectos se sustituyen: el seleccionado puede ya no existir
        if ds.STATE.get("project_id") not in {p.get("id") for p in data["projects"]}:
            ds.STATE["project_id"] = None
        render_projects()
        snack(page, f"Datos importados. Copia anterior: {os.path.basename(backup)}")

    def on_import_result(e):
        if not e.files:
            return  # cancelado
        path = e.files[0].path
        if not path:
            snack(page, "No se pudo leer el archivo elegido")
            return
        try:
            payload = ds.read_export(path)
        except ValueError as ex:
            snack(page, str(ex))
            return
        confirm_dialog(
            page, theme, "Importar datos",
            f"Se sustituirán tus datos ({describe(ds.shared_summary(data))}) por los del archivo "
            f"({describe(ds.shared_summary(payload['datos']))}). Tu tema visual, el volumen y LaSelecta no "
            "cambian. Antes se guarda una copia de seguridad.",
            lambda: apply_import(payload), ok_text="Importar")

    def do_import(e):
        file_picker.on_result = on_import_result
        file_picker.pick_files(dialog_title="Importar datos de ArtistOS", file_type=ft.FilePickerFileType.ANY,
                               allow_multiple=False)

    def backup_btn(text, icon, handler, disabled=False, tooltip=None):
        return ft.OutlinedButton(text, icon=icon, on_click=handler, style=ft.ButtonStyle(color=theme["accent"]),
                                 disabled=disabled or file_picker is None, tooltip=tooltip)

    backup_note = ("Sincroniza tus datos (proyectos, letras, bolos, finanzas y contactos) con tu otro dispositivo "
                   "por la wifi, o llévalos con un archivo: importar sustituye lo que tienes y guarda antes una copia.")
    if not desktop:
        backup_note += " En Android todavía no se puede exportar: expórtalo desde el PC."

    render_projects()
    ready["v"] = True

    settings_btn = ft.IconButton(icon=ft.Icons.SETTINGS, icon_color=theme["accent"],
                                 tooltip="Ajustes y Selector de Tema", on_click=lambda _: open_settings(page))

    return ft.View(
        route="/",
        bgcolor=theme["bg_main"],
        padding=0,
        controls=[
            ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Column([
                            ft.Text("ArtistOS Studio", size=26, weight=ft.FontWeight.BOLD, color=theme["accent"]),
                            ft.Text("Gestión integral y producción musical (PC y Android)", size=13,
                                    color=theme["text_secondary"]),
                        ], expand=True, spacing=2),
                        settings_btn,
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Divider(height=15, color=theme["border_color"]),
                    ft.Text("Módulos ArtistOS:", weight=ft.FontWeight.BOLD, size=15, color=theme["text_primary"]),
                    modules_row,
                    ft.Divider(height=15, color=theme["border_color"]),
                    ft.Text("Proyectos:", weight=ft.FontWeight.BOLD, size=15, color=theme["text_primary"]),
                    ft.Container(content=projects_col, padding=10, bgcolor=theme["surface_bg"], border_radius=8,
                                 border=ft.border.all(1, theme["border_color"])),
                    ft.Divider(height=15, color=theme["border_color"]),
                    ft.Text("Datos:", weight=ft.FontWeight.BOLD, size=15, color=theme["text_primary"]),
                    ft.Text(backup_note, size=12, color=theme["text_secondary"]),
                    ft.Row([
                        ft.OutlinedButton("Sincronizar con otro dispositivo", icon=ft.Icons.SYNC,
                                          on_click=lambda _: page.go("/sync"),
                                          style=ft.ButtonStyle(color=theme["accent"])),
                        backup_btn("Exportar datos", ft.Icons.UPLOAD_FILE, do_export, disabled=not desktop,
                                   tooltip=None if desktop else "Solo disponible en el PC"),
                        backup_btn("Importar datos", ft.Icons.DOWNLOAD, do_import),
                    ], wrap=True, spacing=10, run_spacing=10),
                ], scroll=ft.ScrollMode.AUTO, expand=True, spacing=10),
                padding=20,
                expand=True,
            )
        ],
    )
