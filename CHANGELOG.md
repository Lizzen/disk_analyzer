# Changelog

[English](#english) | [Español](#español)

All notable changes to Disk Analyzer are listed here. Format based on [Keep a Changelog](https://keepachangelog.com/).

---

<a id="english"></a>

## [Unreleased] — Linux version (`DEV-Linux` branch)

Disk Analyzer 2.0 now also runs on **Linux**. It is the same app, with the same window, sections, shortcuts, themes and AI assistant. Only what depends on the operating system changes, and it uses the Linux equivalent. The Windows version does not change.

### Added

- **Linux support** (Ubuntu 22.04, Debian 12, Fedora 39 or later; X11 and Wayland).
  - **Disks.** Mounted disks instead of drive letters. A scan of `/` never crosses into another disk, `/proc`, `/sys`, `/dev` or `/run`, just as scanning `C:` never enters `D:`. Files with several hard links are counted once, and symbolic links and special files are not listed.
  - **Trash.** Items go to the desktop trash, so they can be restored from the file manager. Each disk uses its own trash.
  - **Open location.** Opens the file manager (Files, Dolphin…) with the file selected.
  - **Cleanup.** Chrome, Chromium, Edge, Brave and Firefox caches, including snap and flatpak, and thumbnails. In `/tmp` and `/var/tmp`, only your own files from before the last boot and older than a day are deleted. Linux does not lock files in use, so deleting newer ones could break running programs.
  - **System.** The same data as on Windows without root. Disk health comes from SMART through UDisks and RAM modules from udev. It loads in about 1 second.
  - **Risks.** Scripts and installers in `/tmp` (`.sh`, `.run`, `.AppImage`, `.deb`). The swap file is treated like `pagefile.sys`, not as a suspicious file or an installer.
  - **AI assistant.** It knows it is on Linux and which distribution, uses Linux paths and has a Linux glossary (`~/.cache`, snap, flatpak, journald, Docker…).
  - **Settings.** API keys go to the system keyring (GNOME Keyring or KWallet). Settings, scan index and logs follow the XDG folders (`~/.config`, `~/.cache`, `~/.local/state`).
- **Linux packaging.**
  - `./build_linux.sh` builds an AppImage and a `.tar.gz`, and `./run.sh` runs the app from source.
  - `--install-desktop` adds the app to the applications menu, with its icon in the Wayland dock.
- **CI.** The tests run on Windows and Ubuntu on every push. The Linux packages are built on Ubuntu 22.04 for every `v*` tag.

### Changed (Windows and Linux)

- **Switching drives keeps the previous analysis.** Going back to a drive already analyzed shows it instantly, without scanning it again, and you stay in the same section. "Scan again" still rescans it. Analyses are kept until the app closes; one that was still running when you switched is discarded, as before.
- Cleaning temporary files also updates the other drives already analyzed.
- Folders: after switching drives the view goes back to the root of the new drive.

## [2.0.0] — Unreleased (`DEV-UI` branch)

Version 2.0.0 replaces the web interface (React + FastAPI inside pywebview) with a **native Windows desktop app** built with PySide6 and Qt Quick (QML). It has its own window and launcher and does not use a browser or local web server. The changes below are relative to the `DEV` branch (1.1.0).

### Added

- **Native desktop app.** Start it with `python run_desktop.py` or the packaged `DiskAnalyzer.exe`. It asks for administrator rights at launch so it can read every folder. Releases ship it as a single `DiskAnalyzer.exe` of about 58 MB.
- **New main screen.**
  - Large used-space figure for the drive.
  - Dot map of the drive: each dot is a fixed amount of space, coloured by file type. It can be collapsed into a single bar.
  - Dense, keyboard-driven list of the largest files.
- **Sections.**
  - **Files**: the largest files, with filters by name, type, folder and "not opened in 6 months".
  - **Folders**: browse level by level to see what each subfolder takes up. The scanned root also counts the files sitting directly in it, such as `pagefile.sys`.
  - **Duplicates**: on-demand verification by content. A group is only marked identical when every file matches; separate sets of identical copies are reported as partial. Program and AppData groups are hidden and cannot be deleted.
  - **Cleanup**: Windows temp files, Chrome/Edge/Firefox caches, and dependencies that can be regenerated (`node_modules`, `venv`, `__pycache__`…).
  - **Risks**: post-scan alerts, each with an "ask the assistant" button.
  - **System**: computer, CPU, RAM, GPU, physical disks and live processes, ported from the `DEV` system-information panel.
- **Right-click menu on files.** Open location, ask the AI, copy path, show only files from that folder, filter by its type, move to Recycle Bin, and delete permanently. The Menu key and Shift+F10 open it from the keyboard. When the clicked file is marked, the Recycle Bin and delete actions apply to every marked file.
- **AI assistant as a side drawer (Ctrl+K).**
  - Pick the provider and the **model** from the chat itself.
  - Edit and resend your questions, or regenerate a reply. With the input empty, ↑ edits your last question.
  - Ask about a specific file or risk alert.
  - It receives the real totals of the whole scan: number of files and folders and space per type.
  - Temperature and maximum response length are adjustable in Settings.
- **Themes.** **Grafito** is the new default and **Negro** is new. The 15 existing themes keep their ids and are adapted to the new design, with colours derived to keep WCAG text contrast.
- **Settings in collapsible sections**: Appearance, AI assistant (keys, model list from the API or local server, llama.cpp URL, connection test), Chat parameters, Documentation, Keyboard shortcuts, About.
- **Keyboard shortcuts** for everything: 1–6 for sections, `/` filter, Space mark, Del Recycle Bin, Shift+Del delete, F5 rescan and F1 for the full list.
- Collapsible left rail (Ctrl+B) and right panel (Ctrl+J).
- New app icon (disk platter).
- Status bar shows what the app is doing, such as emptying temp files or moving items to the Recycle Bin.

### Changed

- **Much faster scanning.** A full scan of drive C: (about 1.2 million files) dropped from about 346 s to about 42 s on our test machine.
  - The SQLite index is filled in bulk mode, and its indexes are built when the scan ends.
  - Per-folder debug logging is now off unless `DKA_DEBUG=1` is set.
- **Temp cleanup.**
  - Files are deleted one by one. Files in use are skipped and the rest are still deleted; previously the first locked file stopped the whole folder.
  - Sizes are measured over the full folder, not capped.
  - The app warns when a browser is open and its cache cannot be emptied.
  - Links and junctions inside temp folders are removed without following them.
- **Permanent delete** also removes read-only files, and in the new app it is confirmed only by clicking, never by Enter.
- **System information loads faster.**
  - Its queries are grouped into three PowerShell sessions that run at the same time. Everything takes about 1.7 s on our test machine.
  - The GPU query has a longer timeout, so the GPU no longer goes missing.
  - Names with accents are read correctly (UTF-8 output).
  - The desktop app preloads it in the background shortly after starting, and its process list only reads name, PID and memory.
- Temp-file and system-information code moved to `core/temp_files.py` and `core/system_info.py`, shared by the desktop app and the web API.

### Fixed

- Scan index files are deleted when the app closes.
- Duplicates no longer list program DLLs, AppData caches or the app's own index files as files you can delete.
- The same temp folder is no longer listed and counted twice when `%TEMP%` and `%LOCALAPPDATA%\Temp` write it differently (letter case or a short name such as `JOHNDO~1`).

### Not yet in the new interface

These features still exist only in the web interface (`app_web.py`), which stays in the repository:

- Export to CSV, JSON or HTML.
- Scan history, favourites and folder comparison.
- Treemap, timeline and bar chart views.
- Mermaid diagrams and image attachments in the chat.

## [1.1.0]

- Fixed race conditions when deleting during a scan.
- Updated the LLM model lists.

---

<a id="español"></a>

## [Sin publicar] — Versión de Linux (rama `DEV-Linux`)

Disk Analyzer 2.0 ahora también funciona en **Linux**. Es la misma app, con la misma ventana, secciones, atajos, temas y asistente de IA. Solo cambia lo que depende del sistema operativo, que usa su equivalente en Linux. La versión de Windows no cambia.

### Añadido

- **Soporte de Linux** (Ubuntu 22.04, Debian 12, Fedora 39 o posteriores; X11 y Wayland).
  - **Discos.** Discos montados en lugar de letras de unidad. Analizar `/` nunca entra en otro disco ni en `/proc`, `/sys`, `/dev` o `/run`, igual que analizar `C:` no entra en `D:`. Los archivos con varios enlaces duros cuentan una sola vez, y los enlaces simbólicos y archivos especiales no se listan.
  - **Papelera.** Los elementos van a la papelera del escritorio y se pueden restaurar desde el gestor de archivos. Cada disco usa su propia papelera.
  - **Abrir ubicación.** Abre el gestor de archivos (Archivos, Dolphin…) con el archivo seleccionado.
  - **Limpieza.** Cachés de Chrome, Chromium, Edge, Brave y Firefox, también snap y flatpak, y miniaturas. En `/tmp` y `/var/tmp` solo se borran tus archivos anteriores al último arranque y de más de un día. Linux no bloquea los archivos en uso, así que borrar los más recientes podría romper programas abiertos.
  - **Sistema.** Los mismos datos que en Windows, sin root. La salud del disco sale del SMART vía UDisks y los módulos de RAM de udev. Carga en 1 segundo aproximadamente.
  - **Riesgos.** Scripts e instaladores en `/tmp` (`.sh`, `.run`, `.AppImage`, `.deb`). El archivo de intercambio se trata como `pagefile.sys`, no como archivo sospechoso ni como instalador.
  - **Asistente de IA.** Sabe que está en Linux y en qué distribución, usa rutas de Linux y tiene un glosario propio (`~/.cache`, snap, flatpak, journald, Docker…).
  - **Ajustes.** Las claves de API van al llavero del sistema (GNOME Keyring o KWallet). Los ajustes, el índice del análisis y los registros siguen las carpetas XDG (`~/.config`, `~/.cache`, `~/.local/state`).
- **Empaquetado para Linux.**
  - `./build_linux.sh` genera un AppImage y un `.tar.gz`, y `./run.sh` abre la app desde el código.
  - `--install-desktop` la añade al menú de aplicaciones, con su icono en el dock de Wayland.
- **Integración continua.** Los tests se ejecutan en Windows y Ubuntu en cada push. Los paquetes de Linux se generan en Ubuntu 22.04 con cada etiqueta `v*`.

### Cambiado (Windows y Linux)

- **Al cambiar de unidad se conserva el análisis anterior.** Al volver a una unidad ya analizada se muestra al instante, sin analizarla otra vez, y sigues en la misma sección. «Volver a analizar» la analiza de nuevo. Los análisis se guardan hasta cerrar la app; si cambias mientras uno sigue en curso, ese se descarta, como antes.
- Vaciar temporales también actualiza las otras unidades ya analizadas.
- Carpetas: al cambiar de unidad se vuelve a la raíz de la nueva.

## [2.0.0] — Sin publicar (rama `DEV-UI`)

La versión 2.0.0 sustituye la interfaz web (React + FastAPI dentro de pywebview) por una **aplicación de escritorio nativa para Windows** hecha con PySide6 y Qt Quick (QML). Tiene ventana y lanzador propios y no usa navegador ni servidor web local. Los cambios son respecto a la rama `DEV` (1.1.0).

### Añadido

- **Aplicación de escritorio nativa.** Se abre con `python run_desktop.py` o con el ejecutable `DiskAnalyzer.exe`. Pide permisos de administrador al arrancar para poder leer todas las carpetas. En Releases se publica como un único `DiskAnalyzer.exe` de unos 58 MB.
- **Nueva pantalla principal.**
  - Cifra grande del espacio ocupado.
  - Mapa de puntos de la unidad: cada punto es una cantidad fija de espacio, coloreada por tipo de archivo. Se puede plegar a una sola barra.
  - Lista densa de los archivos más grandes, manejable con el teclado.
- **Secciones.**
  - **Archivos**: los más grandes, con filtros por nombre, tipo, carpeta y «sin abrir en 6 meses».
  - **Carpetas**: navegación por niveles para ver cuánto ocupa cada subcarpeta. La raíz analizada también cuenta los archivos que están directamente en ella, como `pagefile.sys`.
  - **Duplicados**: verificación del contenido bajo demanda. Un grupo solo se marca como idéntico si todos sus archivos coinciden; si hay conjuntos distintos de copias iguales, sale como parcial. Los grupos de programas y AppData se ocultan y no se pueden borrar.
  - **Limpieza**: temporales de Windows, cachés de Chrome/Edge/Firefox y dependencias que se pueden regenerar (`node_modules`, `venv`, `__pycache__`…).
  - **Riesgos**: alertas tras el análisis, cada una con un botón para preguntar al asistente.
  - **Sistema**: equipo, CPU, RAM, GPU, discos físicos y procesos en vivo. Viene del panel de información del sistema de `DEV`.
- **Menú del clic derecho en los archivos.** Abrir ubicación, preguntar a la IA, copiar ruta, ver solo los archivos de su carpeta, filtrar por su tipo, mover a la papelera y eliminar para siempre. La tecla Menú y Mayús+F10 lo abren desde el teclado. Si el archivo pulsado está marcado, la papelera y el borrado se aplican a todos los marcados.
- **Asistente de IA en un panel lateral (Ctrl+K).**
  - Elige el proveedor y el **modelo** desde el propio chat.
  - Edita y reenvía tus preguntas, o regenera una respuesta. Con la caja vacía, ↑ edita tu última pregunta.
  - Pregunta por un archivo o por una alerta de riesgo concretos.
  - Recibe los totales reales de todo el análisis: número de archivos y carpetas y espacio por tipo.
  - La temperatura y la longitud máxima de respuesta se ajustan en Ajustes.
- **Temas.** **Grafito** es el nuevo tema por defecto y **Negro** es nuevo. Los 15 temas anteriores conservan su id y se adaptan al nuevo diseño, con colores calculados para mantener el contraste de texto WCAG.
- **Ajustes en secciones plegables**: Apariencia, Asistente de IA (claves, lista de modelos desde la API o el servidor local, dirección de llama.cpp, prueba de conexión), Parámetros del chat, Documentación, Atajos de teclado y Acerca de.
- **Atajos de teclado** para todo: 1–6 para las secciones, `/` filtrar, Espacio marcar, Supr papelera, Mayús+Supr eliminar, F5 volver a analizar y F1 para la lista completa.
- Menú lateral izquierdo plegable (Ctrl+B) y panel derecho plegable (Ctrl+J).
- Nuevo icono de la aplicación (plato de disco).
- La barra de estado indica lo que está haciendo la app, por ejemplo vaciar temporales o mover a la papelera.

### Cambiado

- **Análisis mucho más rápido.** Analizar entera la unidad C: (unos 1,2 millones de archivos) ha pasado de unos 346 s a unos 42 s en nuestro equipo de pruebas.
  - El índice SQLite se llena en modo masivo y sus índices se crean al terminar.
  - El registro de depuración por carpeta solo se activa con `DKA_DEBUG=1`.
- **Limpieza de temporales.**
  - Se borra archivo a archivo. Lo que está en uso se salta y el resto se sigue borrando; antes, el primer archivo bloqueado paraba toda la carpeta.
  - El tamaño se mide sobre la carpeta completa, sin límite.
  - La app avisa cuando un navegador está abierto y no se puede vaciar su caché.
  - Los enlaces y uniones (junctions) dentro de las carpetas temporales se quitan sin entrar en ellos.
- **El borrado permanente** también elimina archivos de solo lectura y, en la nueva app, solo se confirma con un clic, nunca con Intro.
- **La información del sistema carga más rápido.**
  - Sus consultas se agrupan en tres sesiones de PowerShell que van a la vez. Todo tarda unos 1,7 s en nuestro equipo de pruebas.
  - La consulta de la gráfica tiene más margen de tiempo, así que ya no falta la GPU.
  - Los nombres con acentos se leen bien (salida en UTF-8).
  - La app de escritorio la precarga en segundo plano poco después de arrancar, y su lista de procesos solo lee nombre, PID y memoria.
- El código de temporales y de información del sistema pasa a `core/temp_files.py` y `core/system_info.py`, compartido por la app de escritorio y la API web.

### Corregido

- Los archivos del índice del análisis se borran al cerrar la app.
- Duplicados ya no ofrece borrar DLL de programas, cachés de AppData ni los propios archivos de índice de la app.
- La misma carpeta temporal ya no aparece ni se cuenta dos veces cuando `%TEMP%` y `%LOCALAPPDATA%\Temp` la escriben de forma distinta (mayúsculas o un nombre corto como `JOHNDO~1`).

### Todavía no está en la nueva interfaz

Estas funciones siguen solo en la interfaz web (`app_web.py`), que se mantiene en el repositorio:

- Exportar a CSV, JSON o HTML.
- Historial de análisis, favoritos y comparador de carpetas.
- Vistas de treemap, línea de tiempo y gráfica de barras.
- Diagramas Mermaid e imágenes adjuntas en el chat.

## [1.1.0]

- Corregidas las condiciones de carrera al borrar durante un análisis.
- Actualizadas las listas de modelos de IA.
