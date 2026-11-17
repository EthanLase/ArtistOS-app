"""ControlRoom: módulo de creación musical con pestañas Producer y LyriCraft (ADR 0001).

Sustituye a la vista única de LyriCraft. Aquí vive lo que comparten las pestañas: el tema
seleccionado y los avisos entre ellas. Producer (modules/producer.py) y LyriCraft
(modules/lyricraft.py) no se llaman nunca directamente: lo hacen a través de ControlRoomState.
"""
import os
import flet as ft
from modules import data_store as ds
from modules import applog
from modules.lyricraft import build_lyricraft_tab
from modules.producer import build_producer_tab
from modules.theme_manager import get_theme_colors
from modules.ui_helpers import build_appbar, register_cleanup

_log = applog.get_logger("controlroom")

TAB_PRODUCER, TAB_LYRICRAFT = 0, 1


class ControlRoomState:
    """Selección compartida (álbum, carpeta, tema) y avisos entre las pestañas."""

    def __init__(self, data, project_id=None):
        self.data = data
        start = next((i for i, p in enumerate(data["projects"]) if p.get("id") == project_id), 0)
        self.current = {"proj_idx": start, "sub_idx": None, "trk_idx": 0}
        self.flush_pending = lambda: None   # lo fija LyriCraft: guarda la letra sin guardar
        self.open_editor = lambda: None     # lo fija el contenedor: muestra la pestaña LyriCraft
        self.exit_focus = lambda: None      # lo fija LyriCraft: sale de «Solo letra» (y vuelve el reproductor)
        self._on_selection = []
        self._on_tree = []

    # ------------------------------------------------------------ consultas
    def project(self):
        projects = self.data["projects"]
        idx = self.current["proj_idx"]
        return projects[idx] if 0 <= idx < len(projects) else None

    def track_list(self):
        proj = self.project()
        if not proj:
            return None
        s = self.current["sub_idx"]
        if s is None:
            return proj["tracks"]
        subs = proj["subfolders"]
        return subs[s]["tracks"] if 0 <= s < len(subs) else None

    def track(self):
        tracks = self.track_list()
        if tracks is not None and 0 <= self.current["trk_idx"] < len(tracks):
            return tracks[self.current["trk_idx"]]
        return None

    def paths(self):
        """(carpeta del proyecto, carpeta del tema). Las crea si no existen."""
        proj = self.project()
        proj_folder = os.path.join(ds.MUSIC_DIR, proj.get("folder") or ds.safe_name(proj.get("name"))) \
            if proj else ds.MUSIC_DIR
        ds.ensure_folder(proj_folder)
        trk = self.track()
        if trk:
            trk.setdefault("folder", ds.safe_name(trk.get("title")))  # estable aunque se renombre el tema
            track_folder = os.path.join(proj_folder, trk["folder"])
            ds.ensure_folder(track_folder)
        else:
            track_folder = proj_folder
        return proj_folder, track_folder

    # ------------------------------------------------------------ avisos entre pestañas
    def on_selection(self, fn):
        """fn() se llama cuando cambia el tema seleccionado o sus datos."""
        self._on_selection.append(fn)

    def on_tree(self, fn):
        """fn() se llama cuando cambian nombres o estructura del árbol."""
        self._on_tree.append(fn)

    def selection_changed(self):
        for fn in self._on_selection:
            fn()

    def tree_changed(self):
        for fn in self._on_tree:
            fn()

    def restore_selection(self, track_id):
        """Vuelve a seleccionar el tema con ese id (al volver de Ajustes). False si ya no existe."""
        for pi, proj in enumerate(self.data["projects"]):
            for ti, trk in enumerate(proj.get("tracks", [])):
                if trk.get("id") == track_id:
                    self.current.update(proj_idx=pi, sub_idx=None, trk_idx=ti)
                    return True
            for si, sub in enumerate(proj.get("subfolders", [])):
                for ti, trk in enumerate(sub.get("tracks", [])):
                    if trk.get("id") == track_id:
                        self.current.update(proj_idx=pi, sub_idx=si, trk_idx=ti)
                        return True
        return False

    def select(self, proj_idx, sub_idx, trk_idx):
        """Guarda lo pendiente, cambia de tema y avisa a las dos pestañas."""
        self.flush_pending()
        self.current.update(proj_idx=proj_idx, sub_idx=sub_idx, trk_idx=trk_idx)
        self.tree_changed()
        self.selection_changed()


def build_controlroom_view(page: ft.Page, file_picker: ft.FilePicker):
    theme = get_theme_colors("LyriCraft")  # la paleta conserva su clave (ADR 0001)
    ds.ensure_folder(ds.MUSIC_DIR)
    state = ControlRoomState(ds.get_data(), ds.STATE.get("project_id"))
    if ds.STATE.get("restore_view") in ("/controlroom", "/lyricraft"):
        # Venimos de Ajustes: el mismo tema que había abierto (la pestaña ya se recuerda en ds.STATE)
        state.restore_selection(ds.STATE.get("controlroom_track"))
    # Al salir (a Ajustes o a donde sea) se anota el tema abierto, que puede haber cambiado sin pasar por select()
    register_cleanup(page, lambda: ds.STATE.__setitem__("controlroom_track", (state.track() or {}).get("id")))

    # LyriCraft primero: fija state.flush_pending antes de que Producer pueda usarlo
    lyricraft_tab = build_lyricraft_tab(page, file_picker, theme, state)
    producer_tab = build_producer_tab(page, theme, state)

    def remember(idx):
        ds.STATE["controlroom_tab"] = idx  # solo en memoria: la sesión, no el JSON

    def on_tab_change(e):
        state.flush_pending()
        remember(e.control.selected_index)
        if e.control.selected_index != TAB_LYRICRAFT:
            state.exit_focus()  # «Solo letra» no debe quedarse activo en Producer

    tabs = ft.Tabs(
        selected_index=ds.STATE.get("controlroom_tab", TAB_PRODUCER), animation_duration=200, expand=True,
        on_change=on_tab_change,
        indicator_color=theme["accent"], label_color=theme["accent"],
        unselected_label_color=theme["text_secondary"],
        tabs=[
            ft.Tab(text="Producer", icon=ft.Icons.ACCOUNT_TREE,
                   content=ft.Container(producer_tab, padding=10, expand=True)),
            ft.Tab(text="LyriCraft", icon=ft.Icons.EDIT_NOTE,
                   content=ft.Container(lyricraft_tab, padding=10, expand=True)),
        ],
    )

    def open_editor():
        if tabs.selected_index == TAB_LYRICRAFT:
            return
        tabs.selected_index = TAB_LYRICRAFT
        remember(TAB_LYRICRAFT)
        try:
            tabs.update()
        except Exception:
            _log.debug("No se pudo cambiar a la pestaña LyriCraft", exc_info=True)

    state.open_editor = open_editor

    return ft.View(
        route=page.route or "/controlroom",  # también se entra por el alias /lyricraft
        bgcolor=theme["bg_main"],
        padding=0,
        appbar=build_appbar(page, theme, "ArtistOS - ControlRoom"),
        controls=[ft.Container(content=tabs, expand=True, bgcolor=ft.Colors.with_opacity(0.04, theme["tint"]))],
    )
