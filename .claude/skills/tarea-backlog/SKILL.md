---
name: tarea-backlog
description: Hacer la siguiente tarea (o una concreta) de un backlog de ArtistOS en docs/modulos/*-backlog.md, de principio a fin, con su definición de terminado. Úsala cuando el usuario diga "sigue con el backlog", "haz la tarea N" o similar.
---

# Hacer una tarea del backlog

1. **Situarse**
   - Lee `docs/estado.md` (arriba) y el backlog del módulo. Si el usuario no dice cuál, coge la primera tarea sin «hecha».
   - Comprueba git: `git status`, rama actual, `git fetch` y si `main` local va por detrás de `origin/main`. Si hay cambios sin commitear o ramas sin fusionar, dilo antes de seguir.
   - Lee en `docs/notas-arquitectura.md` la parte de los módulos que vas a tocar, y los ADR que cite la tarea.

2. **Proponer antes de escribir código** (y esperar el visto bueno del usuario):
   - Qué archivos se tocan y qué decisiones de diseño se toman.
   - Si hay que elegir entre alternativas → propón un ADR nuevo.
   - Si cambia el esquema del JSON → explica la migración y por qué no basta con `setdefault`.

3. **Hacer**
   - Rama desde `main` actualizado, con el nombre del commit: `feat/catalog-sqlite`, `fix/...`.
   - Cambios mínimos; conserva los finales de línea de cada archivo (`laselecta.py` en CRLF en la copia de trabajo).
   - Textos visibles nuevos con `i18n.t(...)`. Errores con `_log`. Listas en pantalla: nunca `append`/`extend` sobre una lista visible (CLAUDE.md §5).
   - Pruebas de la lógica con datos inventados en carpetas temporales. Nunca `artist_os_data.json` ni música real.

4. **Comprobar** (cada suite en su propio proceso)
   - Las suites que toque el cambio, y después todas las de `.github/workflows/ci.yml`.
   - `python -m ruff check .`
   - Si la tarea crea una suite nueva: añádela a `ci.yml`, al README y a la lista de `docs/ci-y-releases.md`.

5. **Documentar en el mismo PR**
   - Marca la tarea como hecha en el backlog, con la fecha y lo probado.
   - Actualiza `docs/estado.md` y, si cambió algo no evidente, `docs/notas-arquitectura.md`.

6. **Entregar**
   - Commit convencional en español y PR que explique qué cambia, por qué y cómo se comprueba.
   - Al usuario: enlace al PR, lista de lo **no verificado** (Flet real, `.exe`, Android) y qué debe probar en PC.
   - Fusiona **solo** con el CI en verde y el usuario diciendo que funciona en PC: `gh pr merge --merge --delete-branch`.
   - **La copia local del usuario la mueve Claude, no el usuario** (pedido el 2026-12-06). Al abrir el PR para probar en
     PC, deja `C:\Proyectos\ArtistOS` en la rama del PR; al fusionarlo, en `main` al día. Ver «Copia local del usuario»
     en CLAUDE.md §7.
   - Di si al acabar la entrega procede publicar una versión (skill `release`).
