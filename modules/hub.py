import flet as ft
from modules import data_store as ds
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import btn, field, snack, confirm_dialog

OPENABLE = {"/controlroom", "/lyricraft", "/laselecta", "/stagepass", "/balance", "/roster"}


def build_hub_view(page: ft.Page):
    theme = get_theme_colors("HUB")
    data = ds.get_data()
    vintage = theme["mode"] == "Vintage"
    ready = {"v": False}

    projects_col = ft.Column(spacing=10)

    def render_projects():
        projects_col.controls.clear()
        if not data["projects"]:
            projects_col.controls.append(
                ft.Text("Aún no hay proyectos. Crea el primero arriba.", size=12,
                        color=theme["text_secondary"], italic=True))
        for proj in data["projects"]:
            def open_proj(e, p=proj):
                ds.STATE["project_id"] = p.get("id")
                route = f"/{p.get('module', 'LyriCraft').lower()}"
                if route in OPENABLE:
                    page.go(route)
                else:
                    snack(page, f"Accediendo a {p.get('module')}...")

            def delete_proj(e, p=proj):
                def do_delete():
                    data["projects"].remove(p)
                    if ds.STATE.get("project_id") == p.get("id"):
                        ds.STATE["project_id"] = None
                    ds.save_data()
                    render_projects()
                confirm_dialog(page, theme, "Eliminar proyecto",
                               f"¿Eliminar «{p.get('name')}» de ArtistOS? Los archivos del disco no se borran.",
                               do_delete)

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
                                ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color=theme["danger"],
                                              tooltip="Eliminar proyecto", on_click=delete_proj),
                            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                            ft.Row([
                                ft.Chip(label=ft.Text(proj.get("module", "LyriCraft"), color=ft.Colors.WHITE),
                                        bgcolor=theme["dark_accent"]),
                                ft.Text(f"{ds.count_tracks(proj)} Temas", size=12, color=theme["text_secondary"]),
                                ft.Text(proj.get("status", "Activo"), size=12, color=theme["ok"]),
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

    new_proj_input = field(theme, "Nuevo proyecto o álbum...", expand=True, text_size=13)

    def add_project(e):
        name = (new_proj_input.value or "").strip()
        if not name:
            return
        folder = ds.safe_name(name)
        data["projects"].append({
            "id": ds.new_id("proj"), "name": name, "folder": folder, "module": "LyriCraft",
            "status": "Activo", "subfolders": [], "tracks": [],
        })
        ds.save_data()
        ds.ensure_folder(f"{ds.MUSIC_DIR}/{folder}")
        new_proj_input.value = ""
        new_proj_input.update()
        render_projects()

    new_proj_input.on_submit = add_project
    render_projects()
    ready["v"] = True

    settings_btn = ft.IconButton(icon=ft.Icons.SETTINGS, icon_color=theme["accent"],
                                 tooltip="Ajustes y Selector de Tema", on_click=lambda _: page.go("/settings"))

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
                    ft.Text("Proyectos Sincronizados:", weight=ft.FontWeight.BOLD, size=15,
                            color=theme["text_primary"]),
                    ft.Row([new_proj_input, btn(theme, "Añadir", ft.Icons.ADD, add_project)]),
                    ft.Container(content=projects_col, padding=10, bgcolor=theme["surface_bg"], border_radius=8,
                                 border=ft.border.all(1, theme["border_color"])),
                ], scroll=ft.ScrollMode.AUTO, expand=True, spacing=10),
                padding=20,
                expand=True,
            )
        ],
    )
