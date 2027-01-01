import flet as ft
from modules import data_store as ds

VALID_MODES = ("Oscuro", "Clasico", "Vintage")
# Modos de fondo claro: necesitan tonos de texto y de color más profundos para que se lean
LIGHT_MODES = ("Clasico", "Vintage")

# Identidad visual (docs/branding): Oscuro = «Sesión» (grafito y cian), Clásico = «Cursor» (papel y violeta),
# Vintage = «Cinta» (crema y ciruela). El color de marca va en lo global (Hub, reproductor); dentro de cada
# módulo las superficies se tiñen un poco con el color del módulo.
BRAND = {
    "Oscuro": {"accent": "#19C2C9", "tint": "#19C2C9", "dark_accent": "#0e8a90", "classic_btn": "#0e8a90"},
    "Clasico": {"accent": "#6D4AFF", "tint": "#8A6CFF", "dark_accent": "#7B5CFF", "classic_btn": "#6D4AFF"},
    "Vintage": {"accent": "#6B2D5C", "tint": "#6B2D5C", "dark_accent": "#6B2D5C", "classic_btn": "#6B2D5C"},
}
# Tipografías de cada modo (docs/branding): «head» para titulares y marca, «body» para textos y cifras.
# Son los nombres con que main.py registra los archivos de assets/fonts/ (si falta alguno se usa la fuente por defecto).
FONTS = {
    "Oscuro": {"head": "IBM Plex Sans Condensed", "body": "IBM Plex Sans"},
    "Clasico": {"head": "Space Grotesk", "body": "Inter"},
    "Vintage": {"head": "Fraunces", "body": "DM Mono"},
}
# Archivo de cada tipografía, relativo a la carpeta assets/. Los de IBM Plex Sans, Space Grotesk, Inter y
# Fraunces son fuentes variables: un solo archivo con todos los pesos.
FONT_FILES = {
    "IBM Plex Sans Condensed": "fonts/IBMPlexSansCondensed-SemiBold.ttf",
    "IBM Plex Sans": "fonts/IBMPlexSans-Variable.ttf",
    "Space Grotesk": "fonts/SpaceGrotesk-Variable.ttf",
    "Inter": "fonts/Inter-Variable.ttf",
    "Fraunces": "fonts/Fraunces-Variable.ttf",
    "DM Mono": "fonts/DMMono-Regular.ttf",
}
# Esquinas de botones, campos y tarjetas globales. Es la forma de los botones de «Sesión» para todos los modos.
RADIUS = 4
# Cuánto se tiñen fondo, superficies y bordes con el color del módulo (0 = nada, 1 = todo el color)
TINT_BG, TINT_SURFACE, TINT_BORDER = 0.025, 0.015, 0.05


def _mix(base, tint, amount):
    """Mezcla dos colores #rrggbb: `amount` = 0 deja `base`, 1 deja `tint`."""
    b = [int(base[i:i + 2], 16) for i in (1, 3, 5)]
    t = [int(tint[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * amount) for x, y in zip(b, t))


def get_theme_mode():
    mode = ds.get_data().get("theme_mode", "Oscuro")
    return mode if mode in VALID_MODES else "Oscuro"      # un modo desconocido o retirado cae en Oscuro


def set_theme_mode(mode_name):
    if mode_name in VALID_MODES:
        ds.get_data()["theme_mode"] = mode_name
        ds.save_data()


# Colores de módulo. Sobre fondo oscuro, los vivos; sobre fondo claro, los profundos.
def _module_colors(light):
    if light:
        return {
            "LyriCraft": {"accent": "#b45309", "tint": "#d97706", "dark_accent": "#a16207", "classic_btn": "#a16207"},
            "LaSelecta": {"accent": "#c2410c", "tint": "#ff6d00", "dark_accent": "#9a3412", "classic_btn": "#c2410c"},
            "StagePass": {"accent": "#b91c1c", "tint": "#ff1744", "dark_accent": "#991b1b", "classic_btn": "#b91c1c"},
            "Balance": {"accent": "#15803d", "tint": "#16a34a", "dark_accent": "#166534", "classic_btn": "#15803d"},
            "Roster": {"accent": "#1d4ed8", "tint": "#2979ff", "dark_accent": "#1e40af", "classic_btn": "#1d4ed8"},
        }
    return {
        "LyriCraft": {"accent": "#f2c230", "tint": "#ffd600", "dark_accent": "#b8860b", "classic_btn": "#d4a017"},
        "LaSelecta": {"accent": "#ff8a3d", "tint": "#ff6d00", "dark_accent": "#e65100", "classic_btn": "#c2410c"},
        "StagePass": {"accent": "#ff6b6b", "tint": "#ff1744", "dark_accent": "#c62828", "classic_btn": "#b91c1c"},
        "Balance": {"accent": "#3dd68c", "tint": "#00e676", "dark_accent": "#2e7d32", "classic_btn": "#15803d"},
        "Roster": {"accent": "#6ba6ff", "tint": "#2979ff", "dark_accent": "#1565c0", "classic_btn": "#1d4ed8"},
    }


# Superficies base de cada modo (sin teñir): fondo, superficie, tarjeta, barra, desplegable y borde
_SURFACES = {
    "Oscuro": dict(text_primary="#e9ecef", text_secondary="#a0a7b1", bg_main="#0e1013", surface_bg="#1b1d21",
                   card_bg="#16181c", appbar_bg="#1b1d21", dropdown_bg="#1b1d21", border_color="#2a2d33"),
    "Clasico": dict(text_primary="#17171c", text_secondary="#5e5e6b", bg_main="#ffffff", surface_bg="#f6f6f9",
                    card_bg="#ffffff", appbar_bg="#ffffff", dropdown_bg="#ffffff", border_color="#e2e2e9"),
    "Vintage": dict(text_primary="#2a2024", text_secondary="#6b5c5e", bg_main="#ede3cf", surface_bg="#f7f1e3",
                    card_bg="#fbf7ec", appbar_bg="#e4d8bf", dropdown_bg="#f7f1e3", border_color="#d3c6ac"),
}
_TINT_AMOUNT = {"bg_main": TINT_BG, "surface_bg": TINT_SURFACE, "card_bg": TINT_SURFACE, "appbar_bg": TINT_SURFACE,
                "dropdown_bg": TINT_SURFACE, "border_color": TINT_BORDER}


def get_theme_colors(module_name="HUB"):
    mode = get_theme_mode()
    light = mode in LIGHT_MODES

    pantones = _module_colors(light)
    pantones["HUB"] = BRAND[mode]
    brand = pantones["HUB"]["accent"]
    pantone = pantones.get(module_name, pantones["HUB"])

    # Teñido: cada módulo carga un poco sus superficies con su color. El Hub (marca) queda neutro.
    k = 0 if module_name == "HUB" or module_name not in pantones else 1
    t = dict(_SURFACES[mode])
    for key, amount in _TINT_AMOUNT.items():
        t[key] = _mix(t[key], pantone["tint"], amount * k)
    # Botón principal: relleno del color del módulo con el texto que mejor se lee encima (ADR 0029)
    t["button_bg"] = pantone["classic_btn"] if light else pantone["accent"]
    t["on_button"] = "#ffffff" if light else "#0e1013"

    t.update(
        mode=mode,
        light=light,
        font_head=FONTS[mode]["head"],
        font_body=FONTS[mode]["body"],
        brand=brand,                                   # color de marca del modo
        radius=RADIUS,
        accent=pantone["accent"],
        tint=pantone["tint"],
        dark_accent=pantone["dark_accent"],
        # Colores semánticos (legibles en cada tema)
        ok="#15803d" if light else "#3dd68c",
        danger="#b91c1c" if light else "#ff6b6b",
        warn="#b45309" if light else "#f2b84b",
        # Botón secundario: se apoya en la superficie y no compite con el principal
        neutral_btn={"Oscuro": "#23262c", "Clasico": "#ececf2", "Vintage": "#e4d8bf"}[mode],
        side_bg={"Oscuro": "#121418", "Clasico": "#f6f6f9", "Vintage": "#e4d8bf"}[mode],
    )
    return t


def module_tile_colors(module_name):
    """Colores del mosaico de un módulo en el Hub. Relleno sólido; el texto sigue al del modo (claro en Oscuro,
    oscuro en Clásico y Vintage, donde el relleno es el tono vivo del módulo para que contraste); recuadro más
    marcado que el relleno, y colores más claros al pasar el ratón."""
    t = get_theme_colors(module_name)
    if t["light"]:
        vivid = t["tint"]
        return dict(fill=_mix(vivid, "#ffffff", 0.20), text=t["text_primary"], border=_mix(vivid, "#000000", 0.35),
                    hover_fill=_mix(vivid, "#ffffff", 0.30), hover_border=t["text_primary"])
    vivid = t["dark_accent"]     # en oscuro el color vivo va en el recuadro y el relleno es su versión profunda
    return dict(fill=_mix(vivid, "#000000", 0.40), text=t["text_primary"], border=vivid,
                hover_fill=_mix(vivid, "#000000", 0.20), hover_border=t["text_primary"])


def available_fonts(assets_dir):
    """Las tipografías que se pueden registrar: {nombre: archivo}. Si la carpeta assets/ no está junto al código
    (app empaquetada, donde los recursos van aparte) se dan todas por buenas; si está, solo las que existen."""
    import os
    if not os.path.isdir(assets_dir):
        return dict(FONT_FILES)
    return {name: path for name, path in FONT_FILES.items() if os.path.isfile(os.path.join(assets_dir, path))}


def get_player_colors(module_name="HUB"):
    """Colores de la barra del reproductor. Es global (sigue sonando al cambiar de módulo), así que lleva
    siempre la marca del modo y no la paleta del módulo en el que estés. En Vintage va rellena de ciruela."""
    t = get_theme_colors("HUB")
    if t["mode"] == "Vintage":
        t.update(surface_bg=t["brand"], border_color=t["brand"], text_primary="#f7f1e3", text_secondary="#d9c3d3",
                 accent="#f7f1e3")
    return t


def flet_theme(module_name="HUB", font=None):
    """El `ft.Theme` de la pantalla. Sin esquema propio, los controles que no reciben color (casillas, botones de
    texto, desplegables) salían con el azul de Flet, ajeno a los módulos."""
    t = get_theme_colors(module_name)
    scheme = ft.ColorScheme(
        primary=t["accent"], on_primary=t["on_button"], secondary=t["accent"], surface=t["surface_bg"],
        on_surface=t["text_primary"], on_surface_variant=t["text_secondary"], outline=t["text_secondary"],
        outline_variant=t["border_color"], surface_tint=t["surface_bg"], error=t["danger"])
    # `canvas_color`: el fondo de las filas `ListTile`, que si no sale de un tono azulado de Flet
    kw = {"font_family": font} if font else {}
    # Sin transición: la de serie vacía la ventana y agranda la pantalla nueva, y con la navegación fija (shell.py)
    # cada cambio de módulo parecía abrir otra ventana
    none = ft.PageTransitionTheme.NONE
    still = ft.PageTransitionsTheme(android=none, ios=none, linux=none, macos=none, windows=none)
    return ft.Theme(color_scheme=scheme, canvas_color=t["card_bg"], page_transitions=still, **kw)


def theme_preview(mode):
    """Los colores de un modo sin activarlo, para su muestra en Ajustes."""
    s = _SURFACES[mode]
    return dict(bg=s["bg_main"], text=s["text_primary"], line=s["border_color"], accent=BRAND[mode]["accent"],
                font=FONTS[mode]["head"])
