"""
Textos de la interfaz, por clave (ADR 0011). De momento, solo en español.

    from modules import i18n

    i18n.t("common.unknown_artist")
    i18n.t("clave.con_huecos", nombre="Ana")
    i18n.t("clave.en_plural", n=3)        # {n} se rellena solo

- Se importa siempre el módulo, nunca la función suelta: en LaSelecta y en las
  tracklists «t» es el nombre de la variable de cada tema.
- La clave se escribe literal en la llamada: modules/test_i18n.py recorre el código y
  comprueba que existe y que se le dan todos sus huecos.
- Un fallo en un texto nunca cierra la app: se anota en el registro y se devuelve la
  clave (si no existe) o la frase sin rellenar (si falta un hueco).
"""
from modules import applog

_log = applog.get_logger("i18n")

# Cada entrada es una frase completa con huecos {así}. Si cambia con un número, es un
# diccionario {"one": ..., "other": ...}.
ES = {
    "common.unknown_artist": "Desconocido",
    # LyriCraft: la mezcla del tema (ADR 0026).
    "lyricraft.mix_load": "Cargar Mezcla",
    "lyricraft.mix_play": "Play Mezcla",
    "lyricraft.mix_none": "Sin mezcla cargada",
    "lyricraft.mix_pick_title": "Seleccionar la mezcla (con la voz)",
    "lyricraft.mix_loaded": "Mezcla vinculada: {name}",
    "lyricraft.mix_player_title": "{title} · mezcla",
    "lyricraft.mix_first": "Primero carga la mezcla del tema.",
    "lyricraft.mix_missing": "No se encuentra el archivo de la mezcla en este dispositivo. Vuelve a cargarla o "
                             "sincroniza los audios.",
    "lyricraft.metro_mute": "Quitar el sonido del metrónomo",
    "lyricraft.metro_unmute": "Poner sonido al metrónomo",
    "lyricraft.mix_play_failed": "No se pudo reproducir la mezcla.",

    # ---------------- Biblioteca: permiso de Android (ADR 0015)
    "library.no_permission": "ArtistOS no tiene permiso para leer tu música, así que no se ha leído la carpeta. "
                             "Pulsa «Añadir carpeta» para darlo.",
    "library.audio_only": "Sin el permiso de vídeo pueden faltar los archivos .webm de la carpeta. Pulsa «Añadir "
                          "carpeta» para darlo.",
    "library.no_permission_snack": "Sin permiso para leer tu música no se puede usar la biblioteca. Si no sale "
                                   "la pregunta, dalo en los ajustes de la app.",

    # ---------------- Biblioteca desde el catálogo (tarea 10)
    "library.add_folder": "Añadir carpeta",
    "library.add_folder_title": "Añadir una carpeta a la biblioteca",
    "library.folders_button": "Carpetas",
    "library.folders_title": "Carpetas de la biblioteca",
    "library.folders": "Carpetas: {folders}",
    "library.no_folders": "Todavía no hay carpetas: pulsa «Añadir carpeta».",
    "library.folder_missing": "(no está: ¿un disco desconectado?)",
    "library.close": "Cerrar",
    "library.folder_already_added": "Esa carpeta ya está en la biblioteca.",
    "library.folder_inside_other": "Esa carpeta ya se lee, porque está dentro de {folder}.",
    "library.folder_not_found": "No se encuentra esa carpeta.",
    "library.remove_folder_title": "Quitar carpeta",
    "library.remove_folder_ok": "Quitar",
    "library.remove_folder_text": {
        "one": "Se quitará «{folder}» de la biblioteca, con su ficha. Los archivos no se borran y las tracklists "
               "conservan sus temas.",
        "other": "Se quitará «{folder}» de la biblioteca, con sus {n} fichas. Los archivos no se borran y las "
                 "tracklists conservan sus temas."},
    "library.remove_folder_manual": {
        "one": "Una de ellas tiene BPM, tonalidad o cambios hechos a mano que no se recuperan al volver a añadirla.",
        "other": "{n} de ellas tienen BPM, tonalidad o cambios hechos a mano que no se recuperan al volver a "
                 "añadirla."},
    "library.scan_preparing": "Buscando archivos en las carpetas…",
    "library.scanning": "Leyendo la biblioteca: {done} de {total}",
    "library.scan_done": "✔ Biblioteca al día · Nuevos: {added} · Movidos: {relocated} · No encontrados: {missing}",
    "library.scan_cancel": "Cancelar",
    "library.scan_cancelling": "Cancelando…",
    "library.scan_cancelled": "Lectura cancelada: lo leído hasta ahora queda guardado.",
    "library.scan_failed": "No se pudo leer la biblioteca: {error}",
    "library.lists_not_saved": "No se pudieron guardar las tracklists: {error}",
    # La lista de la Biblioteca (tarea 11): búsqueda, orden y filtros.
    "library.search_hint": "Buscar título, artista, álbum, género…",
    "library.count": "{shown} / {total} pistas",
    "library.sort_title": "Título",
    "library.sort_artist": "Artista",
    "library.sort_type": "Tipo",
    "library.sort_bpm": "BPM",
    "library.sort_key": "Tonalidad (Camelot)",
    "library.sort_duration": "Duración",
    "library.sort_genre": "Género",
    "library.sort_album": "Álbum",
    "library.sort_added": "Fecha de alta",
    "library.sort_folder": "Carpeta",
    "library.col_key": "Tono",
    "library.col_time": "Dur.",
    "library.order_asc": "De menor a mayor (pulsa para invertir)",
    "library.order_desc": "De mayor a menor (pulsa para invertir)",
    "library.filters": "Filtros",
    "library.actions": "Acciones",
    "library.filters_count": "Filtros ({count})",
    "library.filter_folders": "Carpetas (sin marcar ninguna, se ven todas)",
    "library.only_unanalyzed": "Solo las que no tienen BPM o tonalidad",
    "library.show_missing": {
        "one": "Ver la que no se encuentra ({n})",
        "other": "Ver las que no se encuentran ({n})",
    },
    "library.clear_filters": "Quitar filtros",
    "library.no_matches": "Ninguna pista coincide con la búsqueda y los filtros.",
    "library.missing_badge": "No encontrado",
    "library.missing_tooltip": "El archivo no está donde estaba. Si es de un disco externo, conéctalo y pulsa «Refrescar».",
    "library.load_more": "Mostrar {count} más (quedan {left})",
    # Tipos y etiquetas (tarea 12, ADR 0013).
    "library.type_beat": "Beat",
    "library.type_own_song": "Tema propio",
    "library.type_dj_music": "Música para pinchar",
    "library.type_sample": "Sample",
    "library.no_type": "Sin tipo",
    "library.filter_types": "Tipo (sin marcar ninguno, se ven todos)",
    "library.filter_tags": "Etiquetas (se ven las que tienen todas las marcadas)",
    "library.col_type": "Tipo",
    "library.col_tags": "Etiquetas",
    "library.menu_type": "Tipo…",
    "library.menu_tags": "Etiquetas…",
    "library.type_title": "Tipo de «{title}»",
    "library.type_from_folder": "El de su carpeta ({type})",
    "library.type_none_short": "ninguno",
    "library.type_from_own_folder": "El de su carpeta",
    "library.type_title_many": {"one": "Tipo de {n} ficha", "other": "Tipo de {n} fichas"},
    "library.tags_title_many": {"one": "Etiquetas de {n} ficha", "other": "Etiquetas de {n} fichas"},
    # Selección múltiple (tarea 13).
    "library.selected_count": {"one": "{n} seleccionada", "other": "{n} seleccionadas"},
    "library.selected_hidden": {"one": "({n} oculta por la búsqueda o los filtros)",
                                "other": "({n} ocultas por la búsqueda o los filtros)"},
    "library.bulk_type": "Tipo",
    "library.bulk_tags": "Etiquetar",
    "library.bulk_tracklist": "A tracklist",
    "library.select_visible": "Seleccionar las que se ven",
    "library.clear_selection": "Quitar selección",
    "library.select_tooltip": "Seleccionar",
    "library.save": "Guardar",
    "library.cancel": "Cancelar",
    "library.bulk_write": "Escribir en los archivos",
    "library.menu_sheet": "Ficha…",
    "library.open_sheet_tooltip": "Abrir la ficha",
    "library.field_title": "Título",
    "library.field_artist": "Artista",
    "library.field_album": "Álbum",
    "library.field_genre": "Género",
    "library.field_bpm": "BPM",
    "library.field_musical_key": "Tonalidad",
    "library.sheet_title": "Ficha de «{title}»",
    "library.sheet_gone": "Esa ficha ya no está en el catálogo.",
    "library.sheet_title_empty": "El título no puede quedar vacío.",
    "library.sheet_bad_bpm": "El BPM tiene que ser un número entre 1 y 999, o quedar vacío.",
    "library.sheet_save_failed": "No se pudo guardar la ficha: {error}",
    "library.sheet_type": "Tipo",
    "library.sheet_tags": "Etiquetas",
    "library.sheet_folder": "Carpeta",
    "library.sheet_file": "Archivo",
    "library.sheet_format": "En el archivo",
    "library.sheet_format_yes": "se pueden escribir todos los campos",
    "library.sheet_format_partial": "se pueden escribir todos menos la tonalidad",
    "library.sheet_format_no": "este formato no se escribe (los cambios quedan solo en el catálogo)",
    "library.sheet_catalog_only": "«Guardar» cambia solo el catálogo: el archivo no se toca. El tipo y las etiquetas "
                                  "nunca se escriben en el archivo.",
    "library.sheet_write": "Guardar y escribir en el archivo…",

    # ---------------- Biblioteca: origen y licencia en la ficha (tarea 16, ADR 0017)
    "library.license_section": "Origen y licencia",
    "library.license_origin": "Origen",
    "library.license_origin_hint": "Productor, tienda, web… de dónde viene",
    "library.license_type": "Tipo de licencia",
    "library.license_none": "Sin indicar",
    "library.license_own": "Propio (lo has producido tú)",
    "library.license_exclusive": "Exclusiva",
    "library.license_lease": "No exclusiva (lease)",
    "library.license_free_credit": "Gratis con crédito («prod. by»)",
    "library.license_non_commercial": "Solo uso no comercial",
    "library.license_royalty_free": "Libre de derechos (pack o biblioteca)",
    "library.license_commission": "Encargo o colaboración",
    "library.license_other": "Otra",
    "library.license_notes": "Notas",
    "library.license_notes_hint": "Límites del lease, reparto, crédito que hay que poner…",
    "library.license_file": "Justificante: archivo",
    "library.license_file_hint": "El PDF de la licencia, una captura…",
    "library.license_file_pick": "Elegir el archivo del justificante",
    "library.license_file_choose": "Elegir archivo…",
    "library.license_file_open": "Abrir el archivo",
    "library.license_file_missing": "No se encuentra el archivo del justificante en este dispositivo.",
    "library.license_url": "Justificante: enlace",
    "library.license_url_hint": "https://… (la página del pedido, el contrato en la nube…)",
    "library.license_url_open": "Abrir el enlace",
    "library.license_bad_url": "El enlace tiene que empezar por http:// o https://, o quedar vacío.",
    "library.license_open_failed": "No se pudo abrir: {error}",
    "library.license_help": "La app solo lleva el registro: no comprueba que una licencia sea válida. El origen y la "
                            "licencia nunca se escriben en el archivo de audio.",
    "library.sheet_used_in": "Usado en",
    "library.sheet_use": "Guardar y usar en un tema…",

    # ---------------- Biblioteca: fuentes de samples (tarea 17, ADR 0017)
    "samples.manage_button": "Fuentes de samples",
    "samples.manage_title": "Fuentes de samples",
    "samples.manage_help": "Cada fuente (un disco, un pack…) se escribe una vez y se enlaza desde la ficha de cada "
                           "pista que la usa.",
    "samples.sheet_section": "Samples",
    "samples.sheet_button": "Guardar y editar samples…",
    "samples.sheet_none": "Ninguno",
    "samples.track_title": "Samples de «{title}»",
    "samples.none_in_track": "Esta pista todavía no tiene samples.",
    "samples.help": "La app solo lleva el registro: no comprueba que un permiso sea válido. Nada de esto se escribe "
                    "en el archivo de audio.",
    "samples.add_use": "Añadir sample",
    "samples.edit_use": "Editar sample",
    "samples.remove_use": "Quitar sample",
    "samples.remove_use_text": "Se quitará «{source}» de esta pista. La fuente se queda en la lista.",
    "samples.remove": "Quitar",
    "samples.search": "Buscar fuente",
    "samples.search_hint": "Título, artista o de dónde salió",
    "samples.source": "Fuente",
    "samples.pick_source": "Elige una fuente o crea una nueva.",
    "samples.no_sources_yet": "Todavía no hay fuentes: pulsa «Nueva fuente…».",
    "samples.no_match": "Ninguna fuente coincide con la búsqueda.",
    "samples.new_source": "Nueva fuente…",
    "samples.edit_source": "Editar «{name}»",
    "samples.edit_source_short": "Editar",
    "samples.source_title": "Obra o pack",
    "samples.source_title_hint": "El disco, la canción o el pack de samples",
    "samples.source_artist": "Artista",
    "samples.source_artist_hint": "Quién lo hizo",
    "samples.source_obtained_from": "De dónde salió",
    "samples.source_obtained_from_hint": "Vinilo propio, Splice, una web…",
    "samples.source_conditions": "Condiciones",
    "samples.source_conditions_hint": "Si es un pack, lo que permite su licencia",
    "samples.fragment": "Fragmento",
    "samples.fragment_hint": "Qué parte se usa: 0:12–0:20, el bajo de la intro…",
    "samples.permission": "Permiso",
    "samples.permission_none": "Sin indicar",
    "samples.permission_not_needed": "No hace falta",
    "samples.permission_pending": "Pendiente",
    "samples.permission_granted": "Concedido",
    "samples.permission_denied": "Denegado",
    "samples.proof": "Justificante",
    "samples.proof_hint": "Un enlace (https://…) o una nota: «correo del 3 de mayo»…",
    "samples.proof_open": "Abrir el enlace del justificante",
    "samples.proof_not_link": "El justificante no es un enlace http:// o https://: es una nota.",
    "samples.where_used": "Dónde se usa",
    "samples.usage_title": "Dónde se usa «{name}»",
    "samples.unused": "Esta fuente no se usa en ninguna pista.",
    "samples.use_count": {"one": "en {n} pista", "other": "en {n} pistas"},
    "samples.delete_source": "Borrar la fuente",
    "samples.delete_source_title": "¿Borrar «{name}»?",
    "samples.delete_source_text": "No se usa en ninguna pista.",
    "samples.delete_source_in_use": {
        "one": "Se usa {n} vez: se quitará también de esa pista, con su fragmento, permiso y justificante.",
        "other": "Se usa {n} veces: se quitará también de esas pistas, con sus fragmentos, permisos y "
                 "justificantes.",
    },
    "samples.filter": "Permiso de samples",
    "samples.error_empty": "La fuente necesita al menos el título o el artista.",
    "samples.error_bad_permission": "Ese estado del permiso no existe.",
    "samples.error_unknown": "Ya no existe: puede que se haya borrado.",
    "samples.error_read_only": "El catálogo es de una versión más nueva de la app: no se puede cambiar.",
    "samples.failed": "No se pudo guardar: {error}",

    # ---------------- Biblioteca: usar un beat en un tema (tarea 15, ADR 0016)
    "library.menu_use": "Usar en un tema…",
    "library.use_title": "Usar «{title}» en un tema",
    "library.use_song": "Tema",
    "library.use_help": "Se copia el audio en la carpeta del tema y queda anotado de qué ficha salió. El original no "
                        "se toca.",
    "library.use_ok": "Usar",
    "library.use_pick_one": "Elige un tema.",
    "library.use_replaces": "Este tema ya tiene beat ({beat}): se sustituirá. El archivo anterior se queda en su "
                            "carpeta.",
    "library.use_no_songs": "Todavía no hay temas: créalos en ControlRoom › Producer.",
    "library.use_missing": "No se encuentra el archivo de esta ficha.",
    "library.use_song_gone": "Ese tema ya no existe.",
    "library.use_failed": "No se pudo copiar el beat: {error}",
    "library.use_done": "Beat copiado en «{song}».",
    "library.write_title": "Escribir en los archivos",
    "library.write_reading": {"one": "Leyendo {n} archivo…", "other": "Leyendo {n} archivos…"},
    "library.write_preview_failed": "No se pudo terminar: {error}",
    "library.write_to_write": {"one": "Se cambiará {n} archivo.", "other": "Se cambiarán {n} archivos."},
    "library.write_unchanged": {"one": "{n} ya tiene lo mismo que su ficha.",
                                "other": "{n} ya tienen lo mismo que su ficha."},
    "library.write_no_mutagen": "No se puede escribir: falta la biblioteca mutagen.",
    "library.write_unsupported": {"one": "{n} archivo tiene un formato que no se escribe (WAV, AAC, WEBM…).",
                                  "other": "{n} archivos tienen un formato que no se escribe (WAV, AAC, WEBM…)."},
    "library.write_missing": {"one": "{n} archivo no se encuentra.", "other": "{n} archivos no se encuentran."},
    "library.write_unreadable": {"one": "{n} archivo no se pudo leer.", "other": "{n} archivos no se pudieron leer."},
    "library.write_no_key": {"one": "En {n} archivo M4A no se escribe la tonalidad (no tiene un campo para ella).",
                             "other": "En {n} archivos M4A no se escribe la tonalidad (no tienen un campo para ella)."},
    "library.write_change": "{field}: {old} → {new}",
    "library.write_more": {"one": "…y {n} más.", "other": "…y {n} más."},
    "library.write_reason_unsupported": "formato que no se escribe",
    "library.write_reason_missing": "no se encuentra",
    "library.write_reason_unreadable": "no se pudo leer",
    "library.write_help": "Un campo vacío en la ficha no borra lo que tenga el archivo. Haz copia antes si es música "
                          "que no puedes recuperar.",
    "library.write_confirm": {"one": "Escribir {n} archivo", "other": "Escribir {n} archivos"},
    "library.write_progress": "Escribiendo… {done} de {total}",
    "library.write_stop": "Parar",
    "library.write_stopping": "Parando al terminar el archivo actual…",
    "library.write_done": {"one": "Escrito {n} archivo.", "other": "Escritos {n} archivos."},
    "library.write_cancelled": "Parado antes de terminar: el resto no se ha tocado.",
    "library.write_failed": {"one": "{n} archivo falló:", "other": "{n} archivos fallaron:"},
    "library.tags_title": "Etiquetas de «{title}»",
    "library.no_tags_yet": "Todavía no hay etiquetas: escribe una y pulsa «Añadir».",
    "library.new_tag_hint": "Nueva etiqueta",
    "library.add": "Añadir",
    "library.labels_button": "Tipos y etiquetas",
    "library.labels_help": "El tipo dice qué es cada archivo (uno por ficha); las etiquetas, cómo lo quieres "
                           "encontrar (las que quieras). Nada de esto se escribe en los archivos.",
    "library.types_header": "Tipos",
    "library.tags_header": "Etiquetas",
    "library.track_count": {"one": "{n} ficha", "other": "{n} fichas"},
    "library.new_type": "Nuevo tipo",
    "library.new_tag": "Nueva etiqueta",
    "library.name_hint": "Nombre",
    "library.rename": "Renombrar",
    "library.rename_title": "Renombrar «{name}»",
    "library.rename_builtin_hint": "Déjalo vacío para que vuelva a llamarse «{name}».",
    "library.delete": "Borrar",
    "library.builtin_type_tooltip": "Es un tipo inicial: se puede renombrar, pero no borrar.",
    "library.delete_type_title": "Borrar el tipo «{name}»",
    "library.delete_type_text": "Fichas con este tipo: {tracks}. Carpetas que lo tienen por defecto: {folders}. Las "
                                "fichas a las que se lo pusiste a mano pasarán a tener el tipo de su carpeta, y las "
                                "de esas carpetas se quedarán sin tipo.",
    "library.delete_tag_title": "Borrar la etiqueta «{name}»",
    "library.delete_tag_text": {"one": "Se quitará de la ficha que la tiene.",
                                "other": "Se quitará de las fichas que la tienen ({n})."},
    "library.folder_default_type": "Tipo por defecto",
    "library.no_default_type": "Ninguno",
    "library.label_empty": "Escribe un nombre.",
    "library.label_duplicate": "Ya hay uno con ese nombre.",
    "library.label_builtin": "Los tipos iniciales no se pueden borrar.",
    "library.label_unknown": "Ya no existe: puede que se haya borrado.",
    "library.label_read_only": "El catálogo es de una versión más nueva de la app: no se puede cambiar.",
    "library.label_failed": "No se pudo guardar: {error}",

    # ---------------- Descargas (solo lo nuevo o cambiado; el resto, cuando se toque)
    "downloads.saving_in": "Guardando en: {folder}",
    "downloads.output_folder": "Carpeta de salida",
    "downloads.picker_title": "Carpeta de salida de las descargas",
    "downloads.cancel": "Cancelar",
    "downloads.cancelling": "Cancelando…",
    "downloads.checking": "Consultando el enlace…",
    "downloads.percent": "{song} — {percent} %",
    "downloads.size": "{song} — {size} MB",
    "downloads.converting": "{song} — Convirtiendo a MP3…",
    "downloads.in_list": "{index} de {total} · {title}",
    "downloads.next_song": "Preparando la siguiente canción…",
    "downloads.song_done": "✓ {title}",
    "downloads.failed_song": "✗ {song}: {reason}",
    "downloads.failed_other": "❌ Error: {reason}",
    "downloads.done_count": {"one": "Se ha descargado {n} canción.",
                             "other": "Se han descargado {n} canciones."},
    "downloads.what_failed": "Lo que ha fallado ({count}):",
    "downloads.partial_status": {"one": "⚠ Terminado con {n} fallo", "other": "⚠ Terminado con {n} fallos"},
    "downloads.nothing_status": "❌ No se ha descargado nada",
    "downloads.stopped_status": "⚠ Detenido tras {max} fallos seguidos",
    "downloads.stopped": "Se ha detenido tras {max} fallos seguidos, sin intentar lo que quedaba. Puede ser algo "
                         "común a todo (la conexión, una verificación de la web o el disco lleno) o varios vídeos "
                         "no disponibles seguidos.",
    "downloads.cancelled_status": "⏹ Cancelado",
    "downloads.cancelled": "⏹ Descarga cancelada.",
    "downloads.kept": {"one": "Se conserva {n} canción que ya había terminado.",
                       "other": "Se conservan {n} canciones que ya habían terminado."},
    "downloads.not_removed": "No se ha podido borrar «{name}»: se ha quedado en la carpeta de salida.",
    "downloads.not_checked": "No se ha podido revisar la carpeta de salida: puede quedar algún archivo a medias.",
    "downloads.single_video_status": "⚠ No se ha descargado nada",
    "downloads.single_video": "⚠ No se ha podido leer la lista de este enlace: solo aparece un vídeo. No se ha "
                              "descargado nada. Si quieres solo ese vídeo, desactiva «Descargar lista de "
                              "reproducción completa» y vuelve a pulsar «INICIAR DESCARGA».",

    # ---------------- Exportar a Serato
    "serato.export_note": "Se guarda en la carpeta _Serato_ de cada disco con canciones. Cierra Serato antes.",
    "serato.main_disk": "el disco principal",
    "serato.replace_title": "¿Reemplazar la lista de Serato?",
    "serato.replace_text": "Ya hay una lista «{name}» con otras canciones o en otro orden en: {disks}. Antes de "
                           "reemplazarla se guarda una copia en «ArtistOS-copias», dentro de _Serato_.",
    "serato.merge_title": "Hay otra parte de esa lista",
    "serato.others_text": "En {disks} hay otra parte de «{name}». No se toca, y Serato la juntará con esta.",
    "serato.replace_ok": "Guardar copia y reemplazar",
    "serato.export_ok": "Exportar",
    "serato.saved": {"one": "«{name}» guardada para Serato: {n} tema en {disks}.",
                     "other": "«{name}» guardada para Serato: {n} temas en {disks}."},
    "serato.unchanged": "«{name}» ya estaba igual en Serato: no se ha cambiado nada.",
    "serato.backup_saved": "La lista anterior está en «ArtistOS-copias», dentro de _Serato_.",
    "serato.multi_disk": "La lista está repartida en varios discos: comprueba el orden en Serato.",
    "serato.network_skipped": {"one": "No se ha incluido {n} tema de una carpeta de red.",
                               "other": "No se han incluido {n} temas de carpetas de red."},
    "serato.missing_skipped": {"one": "No se ha incluido {n} tema sin archivo.",
                               "other": "No se han incluido {n} temas sin archivo."},
    "serato.nothing_usable": "Ningún tema se puede poner en Serato: los de carpetas de red no sirven.",
    "serato.failed": "No se ha podido guardar toda la lista: {error}. Si algo se ha reemplazado, su copia está "
                     "en «ArtistOS-copias», dentro de _Serato_.",
    "serato.single_file_mixed": "El archivo mezcla canciones de varios discos: Serato solo encontrará bien las "
                                "del disco donde lo pongas.",

    # ---------------- Tracklist: reordenar arrastrando (tarea 18)
    "tracklist.drag": "Arrastra para mover",

    # ---------------- Tracklist: duplicar (tarea 19)
    "tracklist.duplicate": "Duplicar tracklist",
    "tracklist.duplicate_title": "Duplicar «{name}»",
    "tracklist.duplicate_ok": "Duplicar",
    "tracklist.duplicate_name": "Nombre de la copia",
    "tracklist.name_required": "Obligatorio",
    "tracklist.copy_name": {"one": "{name} (copia)", "other": "{name} (copia {n})"},

    # ---------------- Tracklist: importar M3U y M3U8 (tarea 20)
    "m3u.import": "Importar M3U",
    "m3u.import_tooltip": "Crea una tracklist desde una lista .m3u o .m3u8",
    "m3u.picker_title": "Elegir la lista M3U o M3U8",
    "m3u.title": "Importar «{name}»",
    "m3u.name_label": "Nombre de la tracklist",
    "m3u.name": {"one": "{name}", "other": "{name} ({n})"},
    "m3u.hint": "Lo que está en su ruta entra solo. Lo demás se busca en la biblioteca por nombre y duración: "
                "revisa lo propuesto. No se crea nada hasta que pulses «Importar».",
    "m3u.count_path": {"one": "{n} en su ruta", "other": "{n} en su ruta"},
    "m3u.count_sure": {"one": "{n} por nombre, sin dudas", "other": "{n} por nombre, sin dudas"},
    "m3u.count_doubtful": {"one": "{n} para decidir", "other": "{n} para decidir"},
    "m3u.count_none": {"one": "{n} sin coincidencias", "other": "{n} sin coincidencias"},
    "m3u.count_repeated": {"one": "{n} repetido", "other": "{n} repetidos"},
    "m3u.count_invalid": {"one": "{n} línea no válida", "other": "{n} líneas no válidas"},
    "m3u.in_list": "En la lista: {path}",
    "m3u.skip": "No importar",
    "m3u.no_match": "Sin coincidencias en la biblioteca: no se importa.",
    "m3u.apply": "Importar ({n})",
    "m3u.done": {"one": "{n} tema importado en «{name}».", "other": "{n} temas importados en «{name}»."},
    "m3u.done_left": {"one": "{n} sin importar.", "other": "{n} sin importar."},
    "m3u.error_unreadable": "No se ha podido leer la lista.",
    "m3u.error_too_big": "La lista es demasiado grande para ser un M3U.",
    "m3u.error_empty": "La lista no tiene ningún archivo de audio que importar.",

    # ---------------- Buscar archivo
    "relocate.find": "Buscar archivo",
    "relocate.title": "Buscar archivo",
    "relocate.expected_at": "Tenía que estar en: {path}",
    "relocate.searching": "Buscando archivos con el mismo nombre…",
    "relocate.found": {"one": "{n} archivo con el mismo nombre. Púlsalo si es este:",
                       "other": "{n} archivos con el mismo nombre. Pulsa el que sea:"},
    "relocate.too_many": "Hay más de {limit} con el mismo nombre; estos son los primeros:",
    "relocate.none_found": "No hay ningún archivo con ese nombre en tus carpetas.",
    "relocate.pick_other": "Elegir otro archivo…",
    "relocate.picker_title": "Elegir el archivo",
    "relocate.cancel": "Cancelar",
    "relocate.confirm_title": "¿Usar este archivo?",
    "relocate.before": "Antes: {path}",
    "relocate.after": "Ahora: {path}",
    "relocate.affects": "Se cambiará en: {names}",
    "relocate.same_name": "Tiene el mismo nombre: se conservan sus datos y su análisis. Comprueba que es la "
                          "misma canción; ArtistOS no puede saberlo.",
    "relocate.other_name": "Tiene otro nombre: los datos se leen de este archivo. Lo que no traiga, como el BPM "
                           "o la tonalidad, quedará vacío.",
    "relocate.would_repeat": "Este archivo ya está en: {names}. Quedará repetido; no se borra ninguna entrada.",
    "relocate.use_this": "Usar este archivo",
    "relocate.not_audio": "Ese archivo no es de un formato de audio admitido.",
    "relocate.gone": "Ese archivo ya no está disponible.",
    "relocate.done": {"one": "Ruta cambiada en {n} tracklist.", "other": "Ruta cambiada en {n} tracklists."},

    "relocate.find_all": "Buscar todos los que faltan ({n})",
    "relocate.find_all_tooltip": "Busca de una vez los de todas las tracklists",
    "relocate.all_title": "Buscar los archivos que faltan",
    "relocate.all_hint": "Se buscan por su nombre. Revisa las rutas: no cambia nada hasta que pulses «{apply}».",
    "relocate.apply_name": "Aplicar",
    "relocate.apply": "Aplicar ({n})",
    "relocate.other_folder": "Buscar en otra carpeta…",
    "relocate.folder_title": "Otra carpeta donde buscar",
    "relocate.leave": "No cambiar",
    "relocate.no_match": "Sin coincidencias por su nombre.",
    "relocate.pick_row": "Elegir archivo…",
    "relocate.in_folder": "En «{folder}», originales que faltan encontrados por su nombre: {found} de {total}.",
    "relocate.count_manual": {"one": "{n} elegido a mano", "other": "{n} elegidos a mano"},
    "relocate.shared_name": "Faltan varios originales distintos con este nombre: comprueba cuál es cada uno.",
    "relocate.same_file_twice": "Has elegido el mismo archivo para varios originales distintos. Comprueba que "
                                "es correcto.",
    "relocate.count_sure": {"one": "{n} sin dudas", "other": "{n} sin dudas"},
    "relocate.count_doubtful": {"one": "{n} para decidir", "other": "{n} para decidir"},
    "relocate.count_none": {"one": "{n} sin coincidencias", "other": "{n} sin coincidencias"},
    "relocate.nothing_missing": "No falta ningún archivo.",
    "relocate.all_done": {"one": "{n} original enlazado.", "other": "{n} originales enlazados."},
    "relocate.all_gone": {"one": "{n} archivo elegido ya no estaba y no se ha cambiado.",
                          "other": "{n} archivos elegidos ya no estaban y no se han cambiado."},

    # ---------------- Gig Sync
    "gig.title": "Sincronización de directos (Gig Sync)",
    "gig.description": "Copia una tracklist al USB o disco de tus bolos y comprueba que lo copiado coincide.",
    "gig.choose_playlist": "Selecciona la tracklist que quieres copiar",
    "gig.pick_destination": "Destino USB / Disco",
    "gig.check": "Comprobar",
    "gig.sync": "Sincronizar tracklist",
    "gig.cancel": "Cancelar",
    "gig.destination_label": "Ruta de destino:",
    "gig.no_destination_set": "No configurado (selecciona un USB o disco)",
    "gig.need_destination": "⚠️ Elige una carpeta de destino válida (USB o disco externo).",
    "gig.need_destination_hint": "Elige arriba el USB o disco para ver qué falta.",
    "gig.need_playlist": "Selecciona una tracklist con temas.",
    "gig.empty_playlist_hint": "La tracklist seleccionada está vacía.",
    "gig.destination_gone": "El destino ha dejado de estar disponible.",
    "gig.quick_hint": "Contenido sin comprobar. «{check}» lo compara sin escribir nada; «{sync}» además "
                      "copia lo que falte.",
    "gig.preparing": "Preparando…",
    "gig.comparing": "Comparando el contenido: {done} de {total}",
    "gig.copying": "Copiando y comprobando {number} de {total}: {name}",
    "gig.cancelling": "Cancelando…",
    "gig.busy": "Todavía se está cerrando la operación anterior. Espera un momento.",
    "gig.unexpected_error": "No se ha podido completar. El detalle está en el registro de errores.",
    "gig.does_not_fit": "No cabe: hacen falta {needed} MB y quedan {free} MB libres. No se ha copiado nada.",

    "gig.state_unchecked": "Sin comprobar",
    "gig.state_new": "Falta en el destino",
    "gig.state_occupied": "Hay otro con ese nombre",
    "gig.state_update": "Versión anterior",
    "gig.state_same": "✔ Comprobado",
    "gig.state_copied": "✔ Copiado",
    "gig.state_updated": "✔ Actualizado",
    "gig.state_missing": "Original no encontrado",
    "gig.state_unreadable": "No se puede leer",
    "gig.state_failed": "No se ha copiado",
    "gig.state_pending": "Sin copiar",

    "gig.detail_stored_as": "En el destino se llama «{name}»",
    "gig.detail_would_copy_as": "Se copiaría como «{name}»",
    "gig.detail_would_update": "Se actualizaría «{name}»",
    "gig.detail_would_share": "Compartirá la copia «{name}»",

    "gig.reason_source_unreadable": "No se puede leer el original",
    "gig.reason_source_changed": "El original ha cambiado mientras se copiaba",
    "gig.reason_target_taken": "Otro archivo ha ocupado ese nombre",
    "gig.reason_target_changed": "La copia del destino ha cambiado: no se ha tocado",
    "gig.reason_bad_copy": "Lo escrito no coincide con el original",
    "gig.reason_write_failed": "Error al escribir en el destino",
    "gig.reason_disconnected": "El destino ha dejado de estar disponible",
    "gig.reason_no_space": "No queda espacio en el destino",

    "gig.check_all_good": "✔ Comprobado: toda la lista está en el destino y coincide.",
    "gig.check_done": "Comprobado, sin escribir nada: {details}",
    "gig.check_cancelled": "Cancelado.",
    "gig.copy_ok": "✔ Copia terminada: la lista está en el destino.",
    "gig.copy_with_problems": "Copia terminada con problemas.",
    "gig.copy_cancelled": "Copia cancelada. Lo ya copiado se queda en el destino.",
    "gig.copy_stopped_disconnected": "Copia detenida: el destino ha dejado de estar disponible.",
    "gig.copy_stopped_no_space": "Copia detenida: no queda espacio en el destino.",
    "gig.registry_not_saved": "No se ha podido guardar el registro en el destino: puede que estas copias "
                              "no se puedan actualizar la próxima vez.",
    "gig.eject": "Expulsa el USB antes de quitarlo.",

    "gig.lists_option": "Crear también las listas para Serato y otros programas",
    "gig.lists_close_serato": "Cierra Serato antes de sincronizar.",
    "gig.lists_system_disk": "Las listas solo se crean si el destino no está en el disco del sistema.",
    "gig.lists_network": "En una carpeta de red no se crean listas.",
    "gig.lists_not_windows": "Las listas solo se pueden crear en Windows.",
    "gig.lists_skipped": "No se han tocado las listas.",
    "gig.lists_nothing": "No se han tocado las listas: no hay ningún tema en el destino.",
    "gig.lists_omitted": {"one": "En las listas falta {n} tema que no se ha copiado.",
                          "other": "En las listas faltan {n} temas que no se han copiado."},
    "gig.lists_record_not_saved": "No se ha podido apuntar lo escrito: la próxima vez puede crearse otra lista "
                                  "en lugar de actualizar esta.",
    "gig.list_serato_new": "Lista para Serato creada: «{name}».",
    "gig.list_serato_new_other": "Lista para Serato creada como «{name}»: la que ya había no se ha tocado.",
    "gig.list_serato_updated": "Lista para Serato «{name}» actualizada. La anterior está en «ArtistOS-copias», "
                               "dentro de _Serato_.",
    "gig.list_serato_unchanged": "La lista para Serato «{name}» ya estaba al día.",
    "gig.list_serato_failed": "No se ha podido guardar la lista para Serato: {error}",
    "gig.list_m3u8_new": "Lista M3U8 creada en ArtistOS-listas: «{name}».",
    "gig.list_m3u8_new_other": "Lista M3U8 creada como «{name}»: la que ya había no se ha tocado.",
    "gig.list_m3u8_updated": "Lista M3U8 «{name}» actualizada.",
    "gig.list_m3u8_unchanged": "La lista M3U8 «{name}» ya estaba al día.",
    "gig.list_m3u8_failed": "No se ha podido guardar la lista M3U8: {error}",

    "gig.count_copied": {"one": "{n} copiado", "other": "{n} copiados"},
    "gig.count_renamed": {"one": "{n} con otro nombre", "other": "{n} con otro nombre"},
    "gig.count_updated": {"one": "{n} actualizado", "other": "{n} actualizados"},
    "gig.count_same": {"one": "{n} ya estaba", "other": "{n} ya estaban"},
    "gig.count_to_copy": {"one": "{n} por copiar", "other": "{n} por copiar"},
    "gig.count_missing": {"one": "{n} sin original", "other": "{n} sin original"},
    "gig.count_unreadable": {"one": "{n} ilegible", "other": "{n} ilegibles"},
    "gig.count_failed": {"one": "{n} con error", "other": "{n} con error"},
    "gig.count_pending": {"one": "{n} sin copiar", "other": "{n} sin copiar"},

    # ---------------- Catálogo: exportar e importar (tarea 7)
    # ---------------- Ajustes: dónde están los datos (tarea 10 de LaSelecta)
    "settings.data_title": "Dónde están tus datos",
    "settings.data_folder": "Carpeta de datos: {folder}",
    "settings.data_json": "Proyectos, contactos, bolos y ajustes: {file}",
    "settings.data_catalog": "Catálogo de LaSelecta (biblioteca y tracklists): {file}",
    "settings.startup_time": "Este arranque: {times}",
    "startup.loading": "Cargando…",
    "startup.parts": "antes de Python {before} · módulos {imports} · hasta el Hub {hub} · total {total}",
    "settings.data_cloud": "Esta carpeta está en {service}. Si se sincroniza con ArtistOS abierto, el catálogo "
                           "puede quedar copiado a medias: cierra la app antes de que sincronice.",
    "settings.open_folder": "Abrir la carpeta",
    "settings.open_folder_failed": "No se pudo abrir la carpeta: {error}",

    "catalog.export": "Exportar catálogo",
    "catalog.export_tooltip": "Guardar una copia del catálogo en un archivo",
    "catalog.export_desktop_only": "Exportar el catálogo (solo en el PC)",
    "catalog.export_title": "Exportar el catálogo de LaSelecta",
    "catalog.exported": "Catálogo exportado a {path}",
    "catalog.export_failed": "No se ha podido exportar el catálogo: {error}",
    "catalog.import": "Importar catálogo",
    "catalog.import_tooltip": "Sustituir el catálogo por el de un archivo (antes se guarda una copia)",
    "catalog.import_title": "Importar un catálogo de LaSelecta",
    "catalog.confirm_title": "¿Sustituir el catálogo?",
    "catalog.confirm_text": "Se sustituirá tu catálogo entero por el de «{name}». Antes se guarda una copia del "
                            "actual en la carpeta catalog_backups, dentro de la carpeta de datos.",
    "catalog.confirm_ok": "Importar",
    "catalog.imported": "Catálogo importado. Copia del anterior: {name}",
    "catalog.import_failed": "No se ha podido importar el catálogo: {error}",
    "catalog.error_unreadable": "No se ha podido leer el archivo.",
    "catalog.error_damaged": "El archivo no es una base de datos o está dañado. No se ha cambiado nada.",
    "catalog.error_not_catalog": "El archivo no es un catálogo de ArtistOS. No se ha cambiado nada.",
    "catalog.error_newer": "El archivo es de una versión más nueva de ArtistOS. Actualiza la app para "
                           "importarlo.",
    "catalog.error_migration_failed": "El archivo es de una versión anterior y no se ha podido poner al día. "
                                      "No se ha cambiado nada.",
    "catalog.error_read_only": "Tu catálogo es de una versión más nueva de ArtistOS. Actualiza la app antes "
                               "de importar.",
    "catalog.error_same_file": "Ese archivo es el propio catálogo de la app.",
}


def _plural_form(n):
    # Regla del español. Cuando haya más idiomas dependerá de cada uno
    # (en francés, el 0 también va en singular).
    return "one" if n == 1 else "other"


def t(key, /, *, n=None, **values):
    """El texto de «key» con sus huecos rellenos. «n» elige el singular o el plural."""
    text = ES.get(key)
    if text is None:
        _log.warning("No existe el texto «%s»", key)
        return key
    if isinstance(text, dict):
        if n is None:
            _log.warning("El texto «%s» es plural y no se le ha dado «n»", key)
        text = text[_plural_form(n)]
    if n is not None:
        values["n"] = n
    try:
        return text.format(**values)
    except (KeyError, IndexError, ValueError):
        _log.warning("No se pudieron rellenar los huecos del texto «%s»", key, exc_info=True)
        return text
