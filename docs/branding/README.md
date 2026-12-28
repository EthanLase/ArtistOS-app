# Identidad visual de ArtistOS

> Estado a 2026-11-26: **aplicada en la app.** El logo elegido, **«Clips»** (cian `#19C2C9` sobre grafito `#0E1013`), es el icono (Windows y Android) y la pantalla de arranque desde el 2026-11-17. Los colores y las tipografías por modo están dentro de la app desde el PR #49. «Disco» queda descartado.
> La tabla de abajo es el diseño de partida; lo que la app hace distinto está en [En qué difiere la app](#en-qué-difiere-la-app).

## Idea general

Un estilo por modo de tema. La forma del logo es la misma en los tres; cambian el color de marca, la tipografía y las esquinas.

| Modo de la app | Estilo | Color de marca | Fondo | Texto | Titulares | Textos y cifras | Esquinas |
|---|---|---|---|---|---|---|---|
| Oscuro | Sesión (DAW) | Cian `#19C2C9` | Grafito `#0E1013` / `#1B1D21` | `#E9ECEF` | IBM Plex Sans Condensed 600, mayúsculas | IBM Plex Sans / IBM Plex Mono | Casi rectas (4 px) |
| Clásico | Cursor | Violeta `#6D4AFF` (texto: `#5B3BE8`) | Papel `#FAFAFB` / `#FFFFFF` | `#17171C` | Space Grotesk 500/700 | Inter | Redondas (12–16 px) |
| Vintage | Cinta | Ciruela `#6B2D5C` | Crema `#EDE3CF` / `#F7F1E3` | `#2A2024` | Fraunces 700 | DM Mono | Medias (10 px), contorno de 2 px |

Todas las tipografías están en Google Fonts con licencia SIL Open Font License.

## En qué difiere la app

Los valores exactos están en `modules/theme_manager.py`.

- **Esquinas:** 4 px en los tres modos (botones, campos, Hub, Ajustes y reproductor), a petición del usuario. No se han aplicado las esquinas redondas de Cursor, ni las medias y el contorno de 2 px de Cinta. Desde el rediseño del 2026-12-28 (ADR 0029), también en el interior de los módulos.
- **Clásico:** fondo `#FFFFFF` y superficies `#F6F6F9`, en lugar del papel `#FAFAFB`; botones en `#6D4AFF` (con `#7B5CFF` el texto blanco se quedaba en un contraste de 4,36). No se usa el violeta de texto `#5B3BE8`.
- **Oscuro:** desde el 2026-12-28 los botones usan el color vivo del módulo con texto oscuro. No se usa IBM Plex Mono.
- **Tipografías:** empaquetadas en `assets/fonts/` (unos 2,1 MB), con sus licencias en `assets/fonts/licenses/`. Sin verificar en el `.exe` ni en el APK.

## Colores de módulo

Cada módulo conserva su familia de color; los tonos exactos salen de `modules/theme_manager.py` (el de LyriCraft se oscureció para distinguirlo de LaSelecta). Dentro de cada módulo, las superficies se tiñen un poco con su color. El color de marca se reserva para lo global (logo, Inicio, barra del reproductor) y se eligió para no coincidir con ningún módulo:

| Módulo | Familia |
|---|---|
| LyriCraft | amarillos / ámbar |
| LaSelecta | naranjas |
| StagePass | rojos |
| Balance | verdes |
| Roster | azules |

## Logos

Hay dos finalistas. **Elegido el 2026-11-17: Clips** (se lee mejor a 48 px y en el recorte circular de Android, y el cian destaca sobre fondo claro y oscuro). Disco se conserva solo como referencia.

| Logo | Qué es | Oscuro | Clásico | Vintage | Icono de app |
|---|---|---|---|---|---|
| **Clips** | Una «A» hecha con clips de arreglo de un DAW | [clips-oscuro.svg](logos/clips-oscuro.svg) | [clips-clasico.svg](logos/clips-clasico.svg) | [clips-vintage.svg](logos/clips-vintage.svg) | [icono-clips.svg](logos/icono-clips.svg) |
| **Disco** | Una «A» dentro de la galleta de un vinilo | [disco-oscuro.svg](logos/disco-oscuro.svg) | [disco-clasico.svg](logos/disco-clasico.svg) | [disco-vintage.svg](logos/disco-vintage.svg) | [icono-disco.svg](logos/icono-disco.svg) |

- Los símbolos tienen fondo transparente y lienzo de 64 × 64.
- Los iconos de app son de 512 × 512 con fondo a sangre; el símbolo ocupa el 62 % central para caber en la zona segura del icono adaptativo de Android.
- El icono de app es fijo: vive fuera de la app y no cambia con el modo.
- El nombre se escribe «ArtistOS», con «OS» en el color de marca. No hay SVG del logotipo: en la app lo dibuja `ui_helpers.wordmark` con la tipografía del modo (en mayúsculas en Oscuro; con «OS» en una píldora en Vintage).

### Pendiente de comprobar

- A 24 px, las cinco barras de Clips quedan justas; puede hacer falta una versión de tres barras para el favicon.
- Disco es redondo y puede quedar blando en el modo Oscuro; Clips es anguloso y puede chocar con las esquinas del modo Clásico.
- No se ha probado ningún SVG dentro de Flet 0.25.0 ni como icono real de Android.

## Direcciones descartadas

De las cinco exploradas, se dejaron fuera como estilo principal:

- **Sello**: solo tipográfico, en tinta y papel, sin color de marca.
- **Bloque**: «A» maciza en fucsia sobre negro; el fucsia quedaba cerca del rojo de StagePass.

## Reglas

- Sin degradados, sombras ni texturas: todo debe poder dibujarse con contenedores planos de Flet.
- El color de marca nunca sustituye al color de un módulo dentro de ese módulo.

## Icono de la app (2026-11-17)

`python docs/branding/make_icons.py` (necesita Pillow) genera en `assets/` los PNG que `flet build` 0.25.0 busca por nombre (comprobado en el código de flet-cli):

| Archivo | Uso |
|---|---|
| `assets/icon.png` (1024², fondo a sangre) | Icono de Windows y por defecto en el resto |
| `assets/icon_android.png` (1024², transparente) | Primer plano del icono adaptable de Android; el fondo es el color `adaptive_icon_background` de `pyproject.toml` |
| `assets/splash.png` (768², transparente) | Pantalla de arranque; el color de fondo es `[tool.flet.splash]` en `pyproject.toml`. Sin este archivo `flet build` usaría el icono |

El símbolo ocupa el 62 % del lienzo (zona segura de Android: 66 %). La geometría del script es la de `logos/icono-clips.svg`; si se cambia una, hay que cambiar la otra. Los PNG se versionan (se necesitan en el CI) pero el origen es el script.
