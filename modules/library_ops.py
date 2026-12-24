"""
Mover temas y carpetas entre álbumes y carpetas (LyriCraft).

Modelo de datos:  álbum -> {tracks: [temas], subfolders: [{name, tracks: [temas]}]}
En disco cada tema vive en  Proyectos/<carpeta del álbum>/<carpeta del tema>/ ; las carpetas del árbol
son solo organización (no existen en disco), así que:
  * mover un tema dentro del MISMO álbum no toca archivos;
  * mover un tema a OTRO álbum mueve su carpeta y reescribe las rutas relativas de su beat y su mezcla.
"""
import os
import shutil
from modules import data_store as ds


def album_folder(proj):
    return proj.get("folder") or ds.safe_name(proj.get("name"))


def _unique_name(parent, name):
    cand, i = name, 2
    while os.path.exists(os.path.join(parent, cand)):
        cand = f"{name}_{i}"
        i += 1
    return cand


def move_track(src_proj, src_list, track, dst_proj, dst_list):
    """
    Mueve 'track' de src_list a dst_list (raíz de un álbum o una carpeta).
    Si cambia de álbum, mueve también su carpeta en disco y actualiza 'folder', 'beat_path' y 'mix_path'.
    Lanza OSError si el disco falla (en ese caso los datos NO se han modificado).
    """
    if track not in src_list:
        raise ValueError("El tema ya no está en su ubicación original")
    if dst_list is src_list:
        return
    if src_proj is not dst_proj:
        old_pf, new_pf = album_folder(src_proj), album_folder(dst_proj)
        track.setdefault("folder", ds.safe_name(track.get("title")))
        old_tf = track["folder"]
        new_tf = old_tf
        src_dir = os.path.join(ds.MUSIC_DIR, old_pf, old_tf)
        if os.path.isdir(src_dir):
            dst_parent = os.path.join(ds.MUSIC_DIR, new_pf)
            os.makedirs(dst_parent, exist_ok=True)
            new_tf = _unique_name(dst_parent, old_tf)  # evita pisar una carpeta homónima del destino
            shutil.move(src_dir, os.path.join(dst_parent, new_tf))
        # Disco movido sin error: ahora sí se actualizan los datos
        track["folder"] = new_tf
        old_prefix = f"{old_pf}/{old_tf}/"
        for key in ("beat_path", "mix_path"):
            audio = str(track.get(key) or "").replace("\\", "/")
            if audio.startswith(old_prefix):
                track[key] = f"{new_pf}/{new_tf}/" + audio[len(old_prefix):]
    src_list.remove(track)
    dst_list.append(track)


def move_subfolder(src_proj, sub, dst_proj):
    """
    Mueve una carpeta (con todos sus temas) a otro álbum. Si el destino ya tiene una carpeta con el
    mismo nombre, la movida se llama «nombre (2)». Devuelve el nombre final.
    Si el disco falla a medias, cada tema queda en exactamente un sitio (nada se pierde).
    """
    if src_proj is dst_proj:
        raise ValueError("La carpeta ya está en ese álbum")
    taken = {s.get("name") for s in dst_proj["subfolders"]}
    base = sub.get("name", "Carpeta")
    name, i = base, 2
    while name in taken:
        name = f"{base} ({i})"
        i += 1
    new_sub = {k: v for k, v in sub.items() if k not in ("name", "tracks")}
    new_sub.update(name=name, tracks=[])
    dst_proj["subfolders"].append(new_sub)
    try:
        for t in list(sub["tracks"]):
            move_track(src_proj, sub["tracks"], t, dst_proj, new_sub["tracks"])
    except Exception:
        if not new_sub["tracks"]:  # no se movió nada: no dejar una carpeta vacía de más
            dst_proj["subfolders"].remove(new_sub)
        raise
    src_proj["subfolders"].remove(sub)
    return name
