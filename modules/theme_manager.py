import flet as ft
from modules import data_store as ds

VALID_MODES = ("Oscuro", "Clasico", "Vintage")


def get_theme_mode():
    mode = ds.get_data().get("theme_mode", "Oscuro")
    return mode if mode in VALID_MODES else "Oscuro"


def set_theme_mode(mode_name):
    if mode_name in VALID_MODES:
        ds.get_data()["theme_mode"] = mode_name
        ds.save_data()


def get_theme_colors(module_name="HUB"):
    mode = get_theme_mode()
    C = ft.Colors

    if mode == "Clasico":
        pantones = {
            "LyriCraft": {"accent": "#d4a017", "tint": "#e6b800", "dark_accent": "#b8860b", "classic_btn": "#b8860b"},
            "LaSelecta": {"accent": C.ORANGE_ACCENT, "tint": "#ff6d00", "dark_accent": "#e65100", "classic_btn": "#c2410c"},
            "StagePass": {"accent": C.RED_ACCENT, "tint": "#ff1744", "dark_accent": "#c62828", "classic_btn": "#b91c1c"},
            "Balance": {"accent": "#2e7d32", "tint": "#388e3c", "dark_accent": "#1b5e20", "classic_btn": "#1b5e20"},
            "Roster": {"accent": C.BLUE_ACCENT, "tint": "#2979ff", "dark_accent": "#1565c0", "classic_btn": "#1d4ed8"},
            "HUB": {"accent": "#d4a017", "tint": "#e6b800", "dark_accent": "#b8860b", "classic_btn": "#b8860b"},
        }
    elif mode == "Vintage":
        # Pergamino: fondo claro suave, tonos tinta y ámbar profundo
        pantones = {
            "LyriCraft": {"accent": "#b45309", "tint": "#d97706", "dark_accent": "#b45309", "classic_btn": "#b45309"},
            "LaSelecta": {"accent": "#c2410c", "tint": "#ff6d00", "dark_accent": "#9a3412", "classic_btn": "#c2410c"},
            "StagePass": {"accent": "#b91c1c", "tint": "#ff1744", "dark_accent": "#991b1b", "classic_btn": "#b91c1c"},
            "Balance": {"accent": "#15803d", "tint": "#16a34a", "dark_accent": "#166534", "classic_btn": "#15803d"},
            "Roster": {"accent": "#1d4ed8", "tint": "#2979ff", "dark_accent": "#1e40af", "classic_btn": "#1d4ed8"},
            "HUB": {"accent": "#b45309", "tint": "#d97706", "dark_accent": "#78350f", "classic_btn": "#b45309"},
        }
    else:
        pantones = {
            "LyriCraft": {"accent": C.YELLOW_ACCENT, "tint": "#ffd600", "dark_accent": "#f57f17", "classic_btn": "#d4a017"},
            "LaSelecta": {"accent": C.ORANGE_ACCENT, "tint": "#ff6d00", "dark_accent": "#e65100", "classic_btn": "#c2410c"},
            "StagePass": {"accent": C.RED_ACCENT, "tint": "#ff1744", "dark_accent": "#c62828", "classic_btn": "#b91c1c"},
            "Balance": {"accent": C.GREEN_ACCENT, "tint": "#00e676", "dark_accent": "#2e7d32", "classic_btn": "#15803d"},
            "Roster": {"accent": C.BLUE_ACCENT, "tint": "#2979ff", "dark_accent": "#1565c0", "classic_btn": "#1d4ed8"},
            "HUB": {"accent": C.CYAN_ACCENT, "tint": "#00e5ff", "dark_accent": "#00838f", "classic_btn": "#0e7490"},
        }

    pantone = pantones.get(module_name, pantones["HUB"])

    if mode == "Clasico":
        t = dict(text_primary="#f4ecd8", text_secondary="#c8bca0", bg_main="#1e1b18", surface_bg="#2a2420",
                 card_bg="#231f1c", appbar_bg="#362e28", dropdown_bg="#332a24", border_color="#5c4d41",
                 button_bg=pantone["dark_accent"])
    elif mode == "Vintage":
        t = dict(text_primary="#1a1a1a", text_secondary="#595344", bg_main="#fcfaf2", surface_bg="#f5f0e1",
                 card_bg="#ffffff", appbar_bg="#ede6d3", dropdown_bg="#faf5e8", border_color="#d9ceb8",
                 button_bg=pantone["classic_btn"])
    else:
        t = dict(text_primary="#f0f6fc", text_secondary="#8b949e", bg_main="#0d1117", surface_bg="#161b22",
                 card_bg="#21262d", appbar_bg="#161b22", dropdown_bg="#1f242c", border_color=pantone["dark_accent"],
                 button_bg=pantone["dark_accent"])

    vintage = mode == "Vintage"
    t.update(
        mode=mode,
        accent=pantone["accent"],
        tint=pantone["tint"],
        dark_accent=pantone["dark_accent"],
        # Colores semánticos (legibles en cada tema)
        ok="#15803d" if vintage else C.GREEN_ACCENT,
        danger="#b91c1c" if vintage else C.RED_ACCENT,
        warn="#c2410c" if vintage else C.ORANGE_ACCENT,
        neutral_btn="#4b5563" if vintage else C.BLUE_GREY_700,
    )
    return t
