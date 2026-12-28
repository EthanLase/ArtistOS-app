"""Inicio: módulos de ArtistOS con lo que hay en cada uno, proyectos y próximos bolos.

Desde la tarea 7 de ControlRoom (ADR 0004) el Hub solo lista los proyectos: crearlos y borrarlos
es cosa de Producer. «Abrir» lleva a ControlRoom › Producer con el álbum seleccionado.
"""
import datetime
import os
import flet as ft
from modules import applog
from modules import data_store as ds
from modules import i18n
from modules.controlroom import TAB_PRODUCER
from modules.producer import DEFAULT_STATUS
from modules.theme_manager import get_theme_colors, module_tile_colors
from modules.ui_helpers import (
    PAGE_PAD, badge, confirm_dialog, date_block, fmt_date, fmt_eur, icon_box, is_desktop, is_wide, open_settings,
    page_title, panel, radius, snack, status_color, two_lines, wordmark,
)

_log = applog.get_logger("hub")
MAX_GIGS = 4        # los siguientes; la lista entera está en StagePass
WEEKDAYS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
MONTH_NAMES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
               "noviembre", "diciembre")


def describe(summary):
    """«2 proyectos, 5 temas, 1 bolos y 3 contactos» a partir de ds.shared_summary."""
    return (f"{summary['projects']} proyectos, {summary['tracks']} temas, "
            f"{summary['events']} bolos y {summary['contacts']} contactos")


def build_hub_view(page: ft.Page, file_picker=None):
    theme = get_theme_colors("HUB")
    data = ds.get_data()
    ready = {"v": False}

    projects_col, gigs_col = ft.Column(spacing=0), ft.Column(spacing=0)

    def section(title, col, route):
        """Tarjeta con título, «Ver todos» y las filas de `col`."""
        return panel(theme, ft.Column([
            ft.Container(ft.Row([
                ft.Text(title, size=15, weight=ft.FontWeight.W_600, color=theme["text_primary"], expand=True),
                ft.TextButton(i18n.t("home.see_all"), on_click=lambda _: page.go(route),
                              style=ft.ButtonStyle(color=theme["text_secondary"])),
            ]), padding=ft.padding.only(left=14, right=6, top=4, bottom=4)),
            col,
        ], spacing=0), padding=0)

    def line_row(controls, on_click):
        return ft.Container(ft.Row(controls, spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                            padding=ft.padding.symmetric(horizontal=14, vertical=9), on_click=on_click, ink=True,
                            border=ft.border.only(top=ft.BorderSide(1, theme["border_color"])))

    def note(text):
        return ft.Container(ft.Text(text, size=14, color=theme["text_secondary"]), padding=14,
                            border=ft.border.only(top=ft.BorderSide(1, theme["border_color"])))

    def render_projects():
        rows = []
        for proj in data["projects"]:
            def open_proj(e, p=proj):
                # Todos los proyectos son de ControlRoom: el campo "module" ("LyriCraft") ya no decide la ruta
                ds.STATE["project_id"] = p.get("id")
                ds.STATE["controlroom_tab"] = TAB_PRODUCER
                page.go("/controlroom")

            info = [i18n.t("home.tracks", n=ds.count_tracks(proj))]
            if proj.get("target_date"):
                info.append(fmt_date(proj["target_date"]))
            rows.append(line_row([
                ft.Icon(ft.Icons.FOLDER_OUTLINED, size=20, color=get_theme_colors("LyriCraft")["accent"]),
                two_lines(theme, proj.get("name", "Sin título"), " · ".join(info)),
                badge(theme, proj.get("status") or DEFAULT_STATUS, theme["ok"]),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, size=20, color=theme["text_secondary"]),
            ], open_proj))
        projects_col.controls = rows or [note(i18n.t("home.no_projects"))]

    def next_gigs():
        return [e for e in ds.split_events(data["events"])[0] if e.get("status") != ds.CANCELLED]

    def render_gigs():
        rows = [line_row([date_block(theme, evt.get("date")),
                          two_lines(theme, evt.get("title") or "", evt.get("venue") or ""),
                          badge(theme, evt.get("status") or ds.CONFIRMED,
                                status_color(theme, evt.get("status") or ds.CONFIRMED))],
                         lambda e: page.go("/stagepass")) for evt in next_gigs()[:MAX_GIGS]]
        gigs_col.controls = rows or [note(i18n.t("home.no_gigs"))]

    # «theme» es el nombre del módulo en theme_manager (ControlRoom conserva la paleta de LyriCraft)
    modules = [
        {"name": "ControlRoom", "icon": ft.Icons.EDIT_NOTE, "route": "/controlroom", "theme": "LyriCraft"},
        {"name": "LaSelecta", "icon": ft.Icons.MUSIC_NOTE, "route": "/laselecta", "theme": "LaSelecta"},
        {"name": "StagePass", "icon": ft.Icons.EVENT, "route": "/stagepass", "theme": "StagePass"},
        {"name": "Balance", "icon": ft.Icons.ACCOUNT_BALANCE_WALLET_OUTLINED, "route": "/balance", "theme": "Balance"},
        {"name": "Roster", "icon": ft.Icons.PEOPLE_OUTLINE, "route": "/roster", "theme": "Roster"},
    ]

    def live_info():
        """La línea de cada mosaico: lo que hay ahora mismo en el módulo."""
        gigs = next_gigs()
        return {
            "/controlroom": i18n.t("home.projects_count", n=len(data["projects"])),
            "/laselecta": i18n.t("home.library"),
            "/stagepass": i18n.t("home.next_gig", date=fmt_date(gigs[0].get("date"))) if gigs
            else i18n.t("home.no_next_gig"),
            "/balance": i18n.t("home.net", amount=fmt_eur(ds.balance_totals()["net"])),
            "/roster": i18n.t("home.contacts", n=len(data["contacts"])),
        }

    # En el móvil, ControlRoom ocupa la fila entera y los otros cuatro van de dos en dos; en PC, los cinco en línea
    modules_row = ft.ResponsiveRow(columns=10, spacing=12, run_spacing=12)
    descs = {}
    for i, mod in enumerate(modules):
        c = module_tile_colors(mod["theme"])      # relleno sólido, recuadro y colores al pasar el ratón
        desc = descs[mod["route"]] = ft.Text("", size=13, color=c["text"], max_lines=1,
                                             overflow=ft.TextOverflow.ELLIPSIS)
        # Es un botón de Flet (no un Container con ink y animaciones): el estado «pasar el ratón» y el velo al
        # pulsar los resuelve el propio ButtonStyle, igual que en los botones de icono
        modules_row.controls.append(ft.ElevatedButton(
            content=ft.Row([ft.Column([
                ft.Icon(mod["icon"], size=24, color=c["text"]),
                ft.Text(mod["name"], weight=ft.FontWeight.W_600, size=15, color=c["text"]),
                desc,
            ], alignment=ft.MainAxisAlignment.CENTER, spacing=4, expand=True)]),
            col={"xs": 5 if i else 10, "md": 2}, height=104,
            on_click=lambda e, r=mod["route"]: page.go(r),
            style=ft.ButtonStyle(
                bgcolor={ft.ControlState.HOVERED: c["hover_fill"], ft.ControlState.DEFAULT: c["fill"]},
                side={ft.ControlState.HOVERED: ft.BorderSide(1, c["hover_border"]),
                      ft.ControlState.DEFAULT: ft.BorderSide(1, c["border"])},
                shape=ft.RoundedRectangleBorder(radius=radius(theme, 12)),
                overlay_color=ft.Colors.with_opacity(0.18, c["text"]),
                padding=ft.padding.symmetric(horizontal=14, vertical=8), elevation=0,
            ),
        ))

    def render():
        render_projects()
        render_gigs()
        for route, text in live_info().items():
            descs[route].value = text
        if ready["v"]:
            page.update()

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
        render()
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

    render()
    ready["v"] = True

    # Los botones de datos van arriba. Importar sustituye lo que tienes (guarda antes una copia) y en Android
    # todavía no se puede exportar: lo dicen sus tooltips. En PC, Sincronizar y Ajustes ya están en la barra lateral.
    sync_btn = top_btn(ft.Icons.SYNC, "Sincronizar con otro dispositivo (wifi)", lambda _: page.go("/sync"))
    settings_btn = icon_box(theme, ft.Icons.SETTINGS_OUTLINED, "Ajustes y Selector de Tema",
                            lambda _: open_settings(page))
    top_buttons = [
        sync_btn,
        top_btn(ft.Icons.UPLOAD_FILE, "Exportar datos a un archivo" if desktop else "Exportar datos (solo en el PC)",
                do_export, disabled=not desktop or file_picker is None),
        top_btn(ft.Icons.DOWNLOAD, "Importar datos de un archivo (sustituye los tuyos)", do_import,
                disabled=file_picker is None),
        settings_btn,
    ]
    logo = ft.Container(wordmark(theme, 24), expand=True)
    today = datetime.date.today()
    title = page_title(theme, i18n.t("nav.home"),
                       i18n.t("home.today", weekday=WEEKDAYS[today.weekday()], day=today.day,
                              month=MONTH_NAMES[today.month - 1]))

    def fit(e=None):
        wide = is_wide(page)
        logo.visible = sync_btn.visible = settings_btn.visible = not wide
        title.visible = wide
        if e is not None:
            page.update()

    fit()
    page.on_resized = fit

    return ft.View(
        route="/",
        bgcolor=theme["bg_main"],
        padding=0,
        controls=[
            ft.SafeArea(ft.Container(
                content=ft.Column([
                    ft.Row([logo, title, ft.Row(top_buttons, spacing=8, tight=True)]),
                    modules_row,
                    ft.ResponsiveRow([
                        ft.Container(section(i18n.t("home.projects"), projects_col, "/controlroom"),
                                     col={"xs": 12, "lg": 7}),
                        ft.Container(section(i18n.t("home.gigs"), gigs_col, "/stagepass"),
                                     col={"xs": 12, "lg": 5}),
                    ], spacing=12, run_spacing=12),
                ], scroll=ft.ScrollMode.AUTO, expand=True, spacing=16),
                padding=ft.padding.symmetric(horizontal=PAGE_PAD, vertical=16),
                expand=True,
            ), expand=True, bottom=False)
        ],
    )
