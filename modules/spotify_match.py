"""Enlaces de Spotify -> candidatos de YouTube que el usuario elige.

Spotify cifra su audio (DRM) y yt-dlp se niega a bajarlo, así que aquí NO se descarga nada de Spotify:
solo se lee la ficha pública de la canción (título, artista, duración) y se buscan versiones en YouTube.
Para no fiarse del primer resultado, cada candidato se puntúa por duración, canal y título y se
muestra al usuario, que decide. Las funciones de puntuación son puras (sin red) para poder probarlas.
"""
import html
import re
import unicodedata
import urllib.request
from modules import applog

_log = applog.get_logger("spotify_match")

DURATION_OK_S = 3          # diferencia de duración que se da por buena
DURATION_NEAR_S = 8        # diferencia dudosa pero posible (otra edición del mismo tema)
SEARCH_RESULTS = 8         # resultados que se piden a YouTube
SHOWN = 5                  # candidatos que se enseñan
_URL_ID = re.compile(r"open\.spotify\.com/(?:intl-[a-z-]+/)?track/([A-Za-z0-9]{22})", re.I)
_URI_ID = re.compile(r"^spotify:track:([A-Za-z0-9]{22})$", re.I)
# Palabras que delatan otra versión: si salen en el candidato y no en la canción original, restan
_VERSION_WORDS = ("live", "en vivo", "remix", "cover", "karaoke", "instrumental", "sped up", "slowed",
                  "reverb", "nightcore", "acoustic", "acustico", "8d", "bass boosted", "lyrics", "letra")


def track_id(url):
    """ID de 22 caracteres de un enlace o URI de canción de Spotify, o None (álbum, lista, otro sitio)."""
    u = (url or "").strip()
    for rx in (_URL_ID, _URI_ID):
        m = rx.search(u)
        if m:
            return m.group(1)
    return None


def norm(text):
    """Minúsculas, sin acentos ni signos, espacios simples: para comparar títulos."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _meta(page, key):
    """Contenido de <meta property|name="key" content="...">, sea cual sea el orden de atributos."""
    for tag in re.findall(r"<meta\b[^>]*>", page, re.I):
        if re.search(r'(?:property|name)\s*=\s*["\']%s["\']' % re.escape(key), tag, re.I):
            m = re.search(r'content\s*=\s*"([^"]*)"', tag, re.I) or re.search(r"content\s*=\s*'([^']*)'", tag, re.I)
            if m:
                return html.unescape(m.group(1)).strip()
    return ""


def parse_track_page(page):
    """Ficha de la canción a partir del HTML público: {title, artist, album, duration}. None si no hay título."""
    title = _meta(page, "og:title")
    if not title:
        return None
    artist = _meta(page, "music:musician_description")
    parts = [p.strip() for p in _meta(page, "og:description").split("·")]
    if not artist and parts:
        artist = parts[0]
    album = parts[1] if len(parts) > 2 else ""
    try:
        duration = int(float(_meta(page, "music:duration")))
    except ValueError:
        duration = None
    return {"title": title, "artist": artist, "album": album, "duration": duration}


def fetch_track_info(url, timeout=10):
    """Descarga la ficha pública de una canción. Solo se pide open.spotify.com/track/<id>, nunca otra URL."""
    tid = track_id(url)
    if not tid:
        return None
    req = urllib.request.Request(f"https://open.spotify.com/track/{tid}",
                                 headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "es,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # host fijo
        page = resp.read(2_000_000).decode("utf-8", "replace")
    return parse_track_page(page)


# ------------------------------------------------------------ puntuación (pura)
def score_candidate(info, entry):
    """Puntúa un resultado de YouTube frente a la ficha de Spotify. Devuelve un dict con la entrada y:
    score (más es mejor), delta (segundos de diferencia o None), good (duración y título encajan)."""
    title_n, artist_n = norm(info.get("title")), norm(info.get("artist"))
    cand_title = norm(entry.get("title"))
    channel = norm(entry.get("channel") or entry.get("uploader"))
    score, reasons = 0, []

    delta = None
    if info.get("duration") and entry.get("duration"):
        delta = abs(int(entry["duration"]) - int(info["duration"]))
        if delta <= DURATION_OK_S:
            score += 50
            reasons.append("misma duración")
        elif delta <= DURATION_NEAR_S:
            score += 20
            reasons.append("duración parecida")

    title_words = title_n.split()
    title_match = bool(title_words) and all(w in cand_title.split() for w in title_words)
    if title_match:
        score += 20
        reasons.append("título")
    if artist_n and artist_n in cand_title:
        score += 10
        reasons.append("artista en el título")
    if artist_n and artist_n in channel:
        score += 15  # subido por el propio artista: mejor que una subida de un fan con el mismo título
        reasons.append("canal del artista")
    if (entry.get("channel") or entry.get("uploader") or "").strip().lower().endswith(" - topic"):
        score += 15
        reasons.append("canal automático del artista")
    for word in _VERSION_WORDS:
        if f" {word} " in f" {cand_title} " and f" {word} " not in f" {title_n} ":  # palabra entera: «alive» no es «live»
            score -= 30
            reasons.append(f"parece «{word}»")
    good = delta is not None and delta <= DURATION_OK_S and title_match
    return {"entry": entry, "score": score, "delta": delta, "good": good, "reasons": reasons}


def rank_candidates(info, entries, limit=SHOWN):
    """Candidatos ordenados de mejor a peor. Solo el primero puede salir marcado como recomendado
    (`best`), y solo si encaja de verdad: si nada encaja, no se recomienda nada."""
    seen, ranked = set(), []
    for e in entries or []:
        vid = e.get("id") or e.get("url")
        if not vid or vid in seen:
            continue
        seen.add(vid)
        ranked.append(score_candidate(info, e))
    ranked.sort(key=lambda c: c["score"], reverse=True)
    ranked = ranked[:limit]
    for i, c in enumerate(ranked):
        c["best"] = i == 0 and c["good"]
    return ranked


def watch_url(entry):
    """Enlace normal de YouTube de un resultado (sin lista de reproducción)."""
    vid = entry.get("id")
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    return entry.get("url") or ""


# ------------------------------------------------------------ búsqueda (red)
def search_youtube(info, count=SEARCH_RESULTS):
    """Resultados de YouTube para «artista título». Sin descargar nada."""
    import yt_dlp  # perezoso: en Android no está
    query = f"{info.get('artist', '')} {info.get('title', '')}".strip()
    opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        result = ydl.extract_info(f"ytsearch{count}:{query}", download=False)
    return list((result or {}).get("entries") or [])


def find_candidates(url, fetch=fetch_track_info, search=search_youtube):
    """(ficha, candidatos) para un enlace de Spotify. `fetch` y `search` se inyectan en las pruebas.
    Lanza ValueError con un mensaje para el usuario si el enlace no es una canción o no se puede leer."""
    if not track_id(url):
        raise ValueError("Solo se admiten enlaces de una canción de Spotify (no álbumes ni listas).")
    try:
        info = fetch(url)
    except Exception as ex:
        _log.warning("No se pudo leer la ficha de Spotify", exc_info=True)
        raise ValueError(f"No se pudo leer la canción de Spotify: {ex}") from ex
    if not info:
        raise ValueError("No se pudo leer la ficha de la canción de Spotify.")
    try:
        entries = search(info)
    except Exception as ex:
        _log.warning("Falló la búsqueda en YouTube", exc_info=True)
        raise ValueError(f"Falló la búsqueda en YouTube: {ex}") from ex
    return info, rank_candidates(info, entries)
