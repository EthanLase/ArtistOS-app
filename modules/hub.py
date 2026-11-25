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
from modules.theme_manager import get_theme_colors, module_tile_colors
from modules.ui_helpers import btn, confirm_dialog, icon_box, is_desktop, open_settings, radius, snack, wordmark

_log = applog.get_logger("hub")


def describe(summary):
    """«2 proyectos, 5 temas, 1 bolos y 3 contactos» a partir de ds.shared_summary."""
    return (f"{summary['projects']} proyectos, {summary['tracks']} temas, "
            f"{summary['events']} bolos y {summary['contacts']} contactos")


def build_hub_view(page: ft.Page, file_picker=None):
    theme = get_theme_colors("HUB")
    data = ds.get_data()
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
                                ft.Container(ft.Text("ControlRoom", size=12, color=ft.Colors.WHITE),
                                             bgcolor=get_theme_colors("LyriCraft")["button_bg"],
                                             border_radius=radius(theme, 8),
                                             padding=ft.padding.symmetric(horizontal=10, vertical=4)),
                                ft.Text(f"{ds.count_tracks(proj)} Temas", size=12, color=theme["text_secondary"]),
                                ft.Text(project_summary(proj) or DEFAULT_STATUS, size=12, color=theme["ok"]),
                            ], wrap=True, spacing=12),
                        ]),
                        padding=12,
                        border=ft.border.all(1, theme["border_color"]),
                        border_radius=radius(theme, 8),
                    ),
                )
            )
        if ready["v"]:
            projects_col.update()

    # «theme» es el nombre del módulo en theme_manager (ControlRoom conserva la paleta de LyriCraft)
    modules = [
        {"name": "ControlRoom", "icon": ft.Icons.EDIT_NOTE, "desc": "Producción y letras", "route": "/controlroom",
         "theme": "LyriCraft"},
        {"name": "LaSelecta", "icon": ft.Icons.MUSIC_NOTE, "desc": "Descargas & Beats", "route": "/laselecta",
         "theme": "LaSelecta"},
        {"name": "StagePass", "icon": ft.Icons.EVENT, "desc": "Giras y Bolos", "route": "/stagepass",
         "theme": "StagePass"},
        {"name": "Balance", "icon": ft.Icons.ACCOUNT_BALANCE_WALLET, "desc": "Finanzas", "route": "/balance",
         "theme": "Balance"},
        {"name": "Roster", "icon": ft.Icons.PEOPLE, "desc": "CRM & Contactos", "route": "/roster",
         "theme": "Roster"},
    ]

    # Row con wrap: se adapta solo a móvil y escritorio (más fiable que un GridView sin altura)
    modules_row = ft.Row(wrap=True, spacing=10, run_spacing=10, alignment=ft.MainAxisAlignment.START)
    def tile_hover(tile, c):
        def hover(e):
            on = e.data == "true"
            tile.bgcolor = c["hover_fill"] if on else c["fill"]
            tile.border = ft.border.all(2, c["hover_border"] if on else c["border"])
            tile.scale = 1.04 if on else 1
            tile.update()
        return hover

    for mod in modules:
        c = module_tile_colors(mod["theme"])      # relleno sólido, recuadro y colores al pasar el ratón
        tile = ft.Container(
            content=ft.Column([
                ft.Icon(mod["icon"], size=30, color=c["text"]),
                ft.Text(mod["name"], weight=ft.FontWeight.BOLD, size=14, color=c["text"]),
                ft.Text(mod["desc"], size=10, color=c["text"]),
            ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=4),
            width=150, height=100,
            bgcolor=c["fill"],
            border=ft.border.all(2, c["border"]),
            border_radius=radius(theme, 12),
            padding=10,
            alignment=ft.alignment.center,
            ink=True,                                   # velo al pulsar
            on_click=lambda e, r=mod["route"]: page.go(r),
            animate=ft.Animation(120, "easeOut"),
            animate_scale=ft.Animation(120, "easeOut"),
        )
        tile.on_hover = tile_hover(tile, c)
        modules_row.controls.append(tile)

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

    def top_btn(icon, tooltip, handler, disabled=False):
        return icon_box(theme, icon, tooltip, handler, disabled)

    render_projects()
    ready["v"] = True

    # Los tres botones de datos van arriba, junto a Ajustes. Importar sustituye lo que tienes (guarda antes
    # una copia) y en Android todavía no se puede exportar: lo dicen sus tooltips.
    top_buttons = [
        top_btn(ft.Icons.SYNC, "Sincronizar con otro dispositivo (wifi)", lambda _: page.go("/sync")),
        top_btn(ft.Icons.UPLOAD_FILE, "Exportar datos a un archivo" if desktop else "Exportar datos (solo en el PC)",
                do_export, disabled=not desktop or file_picker is None),
        top_btn(ft.Icons.DOWNLOAD, "Importar datos de un archivo (sustituye los tuyos)", do_import,
                disabled=file_picker is None),
        icon_box(theme, ft.Icons.SETTINGS, "Ajustes y Selector de Tema", lambda _: open_settings(page)),
    ]

    return ft.View(
        route="/",
        bgcolor=theme["bg_main"],
        padding=0,
        controls=[
            ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Column([
                            wordmark(theme),
                            ft.Text("Gestión integral y producción musical (PC y Android)", size=13,
                                    color=theme["text_secondary"]),
                        ], expand=True, spacing=2),
                        ft.Row(top_buttons, spacing=0, tight=True),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Divider(height=15, color=theme["border_color"]),
                    ft.Text("Módulos ArtistOS:", weight=ft.FontWeight.BOLD, size=15, color=theme["text_primary"]),
                    modules_row,
                    ft.Divider(height=15, color=theme["border_color"]),
                    ft.Text("Proyectos:", weight=ft.FontWeight.BOLD, size=15, color=theme["text_primary"]),
                    ft.Container(content=projects_col, padding=10, bgcolor=theme["surface_bg"], border_radius=radius(theme, 8),
                                 border=ft.border.all(1, theme["border_color"])),
                ], scroll=ft.ScrollMode.AUTO, expand=True, spacing=10),
                padding=20,
                expand=True,
            )
        ],
    )
