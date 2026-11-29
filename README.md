# Disk Analyzer (DKA)

[English](#english) | [Español](#español) · [Changelog](CHANGELOG.md)

---

<a id="english"></a>
# Disk Analyzer (DKA) — English

[![Version](https://img.shields.io/badge/version-2.0.0-6366f1.svg)](CHANGELOG.md)
[![Python Version](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: Non-Commercial](https://img.shields.io/badge/License-Non_Commercial-red.svg)](#license)
[![OS: Windows | Linux](https://img.shields.io/badge/OS-Windows%2010%2F11%20%7C%20Linux-lightgrey.svg)]()

A fast disk space analyzer for Windows and Linux with an **integrated AI assistant**. Scan a drive, see what is taking up space, clean it up safely and ask the assistant what to do next.

> The interface is in Spanish. In this README, button and menu names are quoted as they appear in the app, with a translation.

> ### 🆕 What's new in 2.0.0
> Disk Analyzer is now a **native desktop app** (PySide6 + Qt Quick) with its own window and launcher. It no longer runs a browser or local web server.
> - New dot map of the drive and a keyboard-driven file list.
> - Folders, Duplicates, Cleanup, Risks and System sections.
> - A full C: scan is about 8× faster: about 42 s instead of 346 s on our test machine.
> - The chat can now switch models and lets you edit and resend messages.
> - Right-click menu on files, and 19 themes.
>
> **Full list of changes in the [Changelog](CHANGELOG.md).**

---

## ⬇️ Download

Get the latest published version from the **[Releases page](https://github.com/Lizzen/disk_analyzer/releases/latest)**.

> Version 2.0.0 is not published yet. Until it is, Releases offers the 1.x version (web interface). To try 2.0.0 now, [run it from source](#running-from-source).

Windows asks for administrator rights when the app starts. This is needed to scan every folder on the drive.

On **Linux**, download `DiskAnalyzer-<version>-x86_64.AppImage`, make it executable and open it. See [Linux](#-linux) for details.

---

## 🐧 Linux

The Linux version is the same app: the same window, sections, shortcuts, themes and AI assistant. Only what depends on the operating system changes, and it uses the Linux equivalent.

Requirements: a 64-bit distribution from 2022 or later (Ubuntu 22.04, Debian 12, Fedora 39 or newer), with X11 or Wayland.

```bash
chmod +x DiskAnalyzer-*-x86_64.AppImage
./DiskAnalyzer-*-x86_64.AppImage                     # open the app
./DiskAnalyzer-*-x86_64.AppImage --install-desktop   # add it to the applications menu
```

`--uninstall-desktop` removes the menu entry again. Neither needs root.

| On Windows | On Linux |
|---|---|
| Drives `C:`, `D:` | Mounted disks: `/`, `/home`, USB drives… A scan never crosses into another disk, `/proc` or `/sys`. |
| Asks for administrator rights | Runs as your user (Linux desktop apps do not run as root). Folders you cannot read are counted as *Sistema y sin acceso* (System and no access). |
| Recycle Bin | The desktop trash, so items can be restored from Files, Dolphin… |
| Open in Explorer | Opens your file manager with the file selected. |
| Windows temp files and browser caches | Chrome, Chromium, Edge, Brave and Firefox caches (including snap and flatpak) and thumbnails. In `/tmp` and `/var/tmp` only your own files older than a day and from before the last boot are deleted, because Linux does not lock files that are in use. |
| Windows Credential Manager | The system keyring (GNOME Keyring or KWallet). |
| `%APPDATA%\DiskAnalyzer` | `~/.config/DiskAnalyzer` (settings), `~/.cache/DiskAnalyzer` (scan index), `~/.local/state/DiskAnalyzer/logs` |
| System section (PowerShell) | The same data without root: `/sys`, `lsblk`, UDisks (SMART), udev (RAM modules), `lspci`, `nvidia-smi`. |

From source, `./run.sh` creates the virtual environment the first time and opens the app. It needs `python3-venv`, and `libxcb-cursor0` on X11:

```bash
sudo apt install python3-venv libxcb-cursor0   # Ubuntu/Debian
./run.sh
```

To build the AppImage and a `.tar.gz` (tests, PyInstaller, dependency check and packaging):

```bash
./build_linux.sh                # downloads appimagetool 1.9.0 the first time
./build_linux.sh --no-appimage  # only dist/DiskAnalyzer-Linux and the .tar.gz
```

Build on the oldest distribution you want to support: the AppImage works on newer ones, not older ones. The GitHub workflow (`.github/workflows/ci.yml`) builds it on Ubuntu 22.04 for every `v*` tag.

---

## Key Features

### Scanning
- **Fast multithreaded scan.** Results appear live while it runs. Files are indexed in a local SQLite database, so lists of over 1 million files stay smooth.
- **Dot map of the drive.** Each dot is a fixed amount of space, coloured by file type. Hover to see details and click to filter; it can be collapsed into a single bar.
- **Files.** The largest files, filtered by name, type, folder or "not opened in 6 months".
- **Folders.** Browse level by level to see what each subfolder takes up.

### Cleaning up
- **Duplicates.** Same name and size, verified on demand by content: a group is only marked identical when every file matches. Program and AppData groups are hidden and protected.
- **Cleanup.**
  - Windows temp files and Chrome/Edge/Firefox caches are deleted permanently; files in use are skipped.
  - Project dependencies you can regenerate (`node_modules`, `venv`, `__pycache__`, `.next`…) go to the Recycle Bin.
- **Right-click menu.** Open location, ask the AI, copy path, show only that folder, filter by type, move to Recycle Bin, and delete permanently.
- **Risks.** Post-scan alerts such as executables in TEMP, huge files without an extension, abnormal folders and wasted duplicate space.

### System
- **System.** Computer, CPU, RAM, GPU, physical disks with health status, and live processes. It loads in about 2 seconds and is preloaded in the background shortly after the app starts.

### Interface
- **Keyboard first.** Every action has a shortcut (see [Keyboard shortcuts](#keyboard-shortcuts)).
- **19 themes.**
  - **Grafito** (default), **Negro** and **Perlado oscuro**.
  - Dark Void, Midnight Blue, Forest Dark, Dark Premium, Profile Neon, Crystal Dark, Crystal Dusk, Dracula, Nord, Tokyo Night, Catppuccin Mocha and GitHub Dark.
  - Light themes: Perlado claro, Light Vanilla, Profile Pastel and Crystal Mist.
- **Collapsible panels.** Left rail (Ctrl+B), right panel (Ctrl+J) and the map.
- **Built-in documentation.** Under Ajustes › Documentación.

---

## AI Assistant

Open it with **Ctrl+K**. It knows your last scan: folders, largest files, categories and duplicates. Ask it things like:

- *"What can I delete safely?"*
- *"What is taking up the most space?"*
- *"Are these duplicates safe to remove?"*

The assistant can also be used in these ways:

- **Ask about a file or alert.** Right-click a file › *Preguntar a la IA* (Ask the AI), or use the button on any risk alert.
- **Choose provider and model** from the chips at the top of the chat.
- **Edit and resend** a question, or **regenerate** a reply. Hover over the message to see the buttons; with the input empty, ↑ edits your last question.

### Supported Providers

| Provider | Models | Free Tier | Requires Key |
|---|---|---|---|
| **Google Gemini** | gemini-3.5-flash-lite (default), gemini-3.6-flash, gemini-3.8-flash, gemini-4-hydrogen; paid: gemini-4-argon/carbon/neon… | ✓ Free tier | Yes — [aistudio.google.com](https://aistudio.google.com/app/apikey) |
| **Groq** | openai/gpt-oss-120b (default), openai/gpt-oss-20b; preview: qwen/qwen3.8-27b, minimaxai/minimax-m2.7 | ✓ Free tier | Yes — [console.groq.com](https://console.groq.com/keys) |
| **Claude (Anthropic)** | claude-haiku-5-5 (default), claude-sonnet-5-5, claude-opus-5-5, claude-fable-5-2… | Trial credits | Yes — [platform.claude.com](https://platform.claude.com/settings/keys) |
| **Ollama (local)** | Auto-detected from your local installation | ✓ Unlimited | No — requires [Ollama](https://ollama.com) |
| **LM Studio (local)** | Auto-detected from the local OpenAI-compatible server | ✓ Unlimited | No — requires [LM Studio](https://lmstudio.ai) |
| **llama.cpp (local)** | Model loaded in `llama-server` ("Automatic") or one chosen from `/v1/models` | ✓ Unlimited | No — requires [llama.cpp](https://github.com/ggml-org/llama.cpp) |

### Setup

1. Open **Ajustes › Asistente de IA** (Settings › AI assistant) with Ctrl+,, or *Configurar claves y modelos…* from the provider menu in the chat.
2. Expand a provider and paste its API key. Keys are stored in the Windows Credential Manager (on Linux, in the system keyring).
3. Choose a model. *Consultar API* lists the models available to your key, and *Buscar en el servidor* lists local models for Ollama, LM Studio and llama.cpp.
4. Press **Probar conexión** (Test connection) to send a real minimal call, then **Usar en el chat** (Use in chat).

Local server addresses:

- **Ollama** uses `http://127.0.0.1:11434`. Override it with `OLLAMA_HOST`.
- **LM Studio** uses `http://127.0.0.1:1234/v1`. Override it with `LM_STUDIO_URL`.
- **llama.cpp** uses `llama-server` at `http://127.0.0.1:9931`, and the app also tries the old port `8080`.
  - Change the address in its settings row or with `LLAMACPP_URL`.
  - If the server runs with `--api-key`, set `LLAMACPP_API_KEY`.

Temperature and maximum response length are under **Ajustes › Parámetros del chat** (Chat parameters).

---

## Keyboard Shortcuts

| Key | Action |
|---|---|
| `1` … `6` | Files, Folders, Duplicates, Cleanup, Risks, System |
| `Ctrl+K` | Open or close the assistant |
| `Ctrl+,` | Settings |
| `Ctrl+B` / `Ctrl+J` | Collapse the left rail / right panel |
| `F5` | Scan the drive again |
| `/` | Filter the list by name or path |
| `↑` `↓` | Move through the list |
| `Space` | Mark or unmark the file |
| `Enter` | Open its folder in Explorer |
| `Del` | Move marked files (or the current one) to the Recycle Bin |
| `Shift+Del` | Delete permanently (asks for confirmation) |
| `Menu` / `Shift+F10` | File options (also right-click) |
| `Esc` | Clear marks and filters |
| `F1` | Show all shortcuts |

---

## Screenshots

*(Add screenshots here)*

---

## Running from Source

Requirements: **Windows 10/11** and **Python 3.11+**. Node.js is not needed for the desktop app.

```bash
git clone https://github.com/Lizzen/disk_analyzer.git
cd disk_analyzer
pip install -r requirements.txt

# Launch (asks for administrator rights)
python run_desktop.py
```

### Building the executable

```bash
# Single file for GitHub Releases (about 58 MB)
pyinstaller disk_analyzer_desktop_onefile.spec --noconfirm --distpath dist
elease
# Output: dist
elease\DiskAnalyzer.exe

# Folder version for development (starts faster, nothing to unpack)
pyinstaller disk_analyzer_desktop.spec --noconfirm
# Output: dist\DiskAnalyzer-Desktop\DiskAnalyzer.exe
```

Both builds drop Qt styles, modules and packages the app does not use (`scripts/pyinstaller_trim.py`).

To regenerate the icon (`icon.ico` and PNGs) from `assets/icon/*.svg`, run `python scripts/build_icon.py`.

### Tests

```bash
python -m pytest
```

---

## Project Structure

```text
disk_analyzer/
├── run_desktop.py              # Desktop launcher (asks for administrator rights)
├── disk_analyzer_desktop.spec  # PyInstaller build (folder, for development)
├── disk_analyzer_desktop_onefile.spec  # PyInstaller build (single .exe for Releases)
├── run.sh, build_linux.sh      # Linux: run from source; build AppImage and .tar.gz
├── disk_analyzer_linux.spec    # PyInstaller build for Linux
├── packaging/linux/            # Linux applications menu entry (.desktop)
├── desktop/                    # Native interface (PySide6 + QML)
│   ├── app.py                  # Window, engine and bridges to QML
│   ├── scan_controller.py      # Scan, index, totals, deletion and cleanup
│   ├── file_model.py           # Paged file list (filters, sorting, marks)
│   ├── analysis.py             # Folders, duplicates and regenerable dependencies
│   ├── chat_controller.py      # AI assistant (providers, models, history)
│   ├── system_controller.py    # System information and processes
│   ├── theme.py                # 19 themes with contrast-checked colours
│   └── qml/                    # Screens and components
├── core/
│   ├── scanner.py              # Multithreaded scanner, MD5 duplicate verification
│   ├── scan_store.py           # SQLite index of the scan
│   ├── risk_detector.py        # Post-scan risk analysis
│   ├── temp_files.py           # Temp folders, per-file cleanup, open browsers
│   ├── system_info.py          # Hardware, disks and processes (WMI/psutil)
│   ├── trash.py                # Recycle Bin, protected permanent delete
│   └── linux/                  # Linux equivalents: disks, trash, temp files, system info
├── chatbot/                    # Providers, keys and context sent to the AI
├── assets/icon/                # Icon sources (SVG)
├── utils/                      # Formatting and logger
├── tests/
│
├── app_web.py, api.py          # Previous web interface (1.x), still available
└── frontend/                   # React frontend of the web interface
```

---

## Architecture

```mermaid
flowchart TD
    A[DiskScanner threads] -->|file batches| B[Consumer thread]
    B -->|bulk insert| C[(ScanStore · SQLite)]
    B -->|progress snapshots| D[ScanController]
    C -->|pages of 200| E[FileListModel]
    D -->|properties and signals| F[QML interface]
    E --> F
    F -->|Ctrl+K| G[ChatController]
    G -->|streaming| H[Gemini · Groq · Claude · Ollama · LM Studio · llama.cpp]
```

---

## Previous Web Interface (1.x)

The web interface (FastAPI + React inside pywebview) is still in the repository while the remaining features are moved to the desktop app. Export to CSV/JSON/HTML, scan history, favourites, the folder comparator, treemap/timeline views, Mermaid diagrams and image attachments in the chat are only available there for now.

```bash
cd frontend && npm ci && npm run build && cd ..
.\run_admin.bat
```

---

## Security & Privacy

- **Secure credential storage.** API keys live in the Windows Credential Manager or, on Linux, in the system keyring, never in plain-text files.
- **Protected deletion.** Critical system paths (`C:\`, `C:\Windows`, `System32`…) and their parents are rejected, and symlink targets are checked before deleting.
- **Explicit confirmation.** Permanent delete asks first and can only be confirmed with a click.
- **Safe temp cleanup.**
  - Only known temp folders can be emptied.
  - Links and junctions inside them are removed without following them.
- **The AI sees metadata only.** It receives names, sizes, paths and categories, never file contents.
- **No `shell=True`.** Subprocesses use argument lists, so there is no command-injection risk.
- **Web interface.**
  - CORS is limited to `localhost`.
  - Input validation on every endpoint.
  - Mermaid runs in strict mode and the HTML export is escaped.

---

## License

**Free and Non-Commercial License.**

- **Allowed:** Use, view, modify, and share improvements freely.
- **Forbidden:** Sell, charge for distribution, or integrate into commercial products.
- **Required:** Keep the copyright notice (`Copyright (c) Lizzen`) on any distributed or modified version.

See the `LICENSE` file for full terms.

---
---

<a id="español"></a>
# Disk Analyzer (DKA) — Español

[![Version](https://img.shields.io/badge/version-2.0.0-6366f1.svg)](CHANGELOG.md#español)
[![Python Version](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: Non-Commercial](https://img.shields.io/badge/License-Non_Commercial-red.svg)](#licencia)
[![OS: Windows | Linux](https://img.shields.io/badge/OS-Windows%2010%2F11%20%7C%20Linux-lightgrey.svg)]()

Analizador de espacio en disco para Windows y Linux con **asistente de IA integrado**. Analiza una unidad, mira qué ocupa espacio, límpiala con seguridad y pregunta al asistente qué hacer.

> ### 🆕 Novedades de la 2.0.0
> Disk Analyzer es ahora una **aplicación de escritorio nativa** (PySide6 + Qt Quick) con ventana y lanzador propios. Ya no usa navegador ni servidor web local.
> - Nuevo mapa de puntos de la unidad y lista de archivos manejable con el teclado.
> - Secciones Carpetas, Duplicados, Limpieza, Riesgos y Sistema.
> - Analizar C: entera es unas 8 veces más rápido: unos 42 s en lugar de 346 s en nuestro equipo de pruebas.
> - El chat permite cambiar de modelo y editar y reenviar mensajes.
> - Menú del clic derecho en los archivos y 19 temas.
>
> **Lista completa de cambios en el [Changelog](CHANGELOG.md#español).**

---

## ⬇️ Descarga

Descarga la última versión publicada desde la **[página de Releases](https://github.com/Lizzen/disk_analyzer/releases/latest)**.

> La versión 2.0.0 aún no está publicada. Hasta entonces, Releases ofrece la versión 1.x (interfaz web). Para probar la 2.0.0 ya, [ejecútala desde el código](#ejecutar-desde-el-código-fuente).

Windows pide permisos de administrador al abrir la app. Hacen falta para analizar todas las carpetas del disco.

En **Linux**, descarga `DiskAnalyzer-<versión>-x86_64.AppImage`, dale permiso de ejecución y ábrelo. Más detalles en [Linux](#-linux-1).

---

## 🐧 Linux

La versión de Linux es la misma app: la misma ventana, secciones, atajos, temas y asistente de IA. Solo cambia lo que depende del sistema operativo, que usa su equivalente en Linux.

Requisitos: una distribución de 64 bits de 2022 o posterior (Ubuntu 22.04, Debian 12, Fedora 39 o más recientes), con X11 o Wayland.

```bash
chmod +x DiskAnalyzer-*-x86_64.AppImage
./DiskAnalyzer-*-x86_64.AppImage                     # abre la app
./DiskAnalyzer-*-x86_64.AppImage --install-desktop   # la añade al menú de aplicaciones
```

`--uninstall-desktop` quita la entrada del menú. Ninguna de las dos necesita root.

| En Windows | En Linux |
|---|---|
| Unidades `C:`, `D:` | Discos montados: `/`, `/home`, memorias USB… Un análisis nunca entra en otro disco, ni en `/proc` o `/sys`. |
| Pide permisos de administrador | Se ejecuta con tu usuario (en Linux las apps de escritorio no se ejecutan como root). Las carpetas que no puedes leer cuentan como «Sistema y sin acceso». |
| Papelera de reciclaje | La papelera del escritorio: se puede restaurar desde Archivos, Dolphin… |
| Abrir en el Explorador | Abre tu gestor de archivos con el archivo seleccionado. |
| Temporales de Windows y cachés de navegadores | Cachés de Chrome, Chromium, Edge, Brave y Firefox (también snap y flatpak) y miniaturas. En `/tmp` y `/var/tmp` solo se borran tus archivos de más de un día y de antes del último arranque, porque Linux no bloquea los archivos en uso. |
| Administrador de credenciales de Windows | El llavero del sistema (GNOME Keyring o KWallet). |
| `%APPDATA%\DiskAnalyzer` | `~/.config/DiskAnalyzer` (ajustes), `~/.cache/DiskAnalyzer` (índice del análisis), `~/.local/state/DiskAnalyzer/logs` |
| Sección Sistema (PowerShell) | Los mismos datos sin root: `/sys`, `lsblk`, UDisks (SMART), udev (módulos de RAM), `lspci`, `nvidia-smi`. |

Desde el código fuente, `./run.sh` crea el entorno virtual la primera vez y abre la app. Necesita `python3-venv`, y `libxcb-cursor0` en X11:

```bash
sudo apt install python3-venv libxcb-cursor0   # Ubuntu/Debian
./run.sh
```

Para generar el AppImage y un `.tar.gz` (tests, PyInstaller, comprobación de dependencias y empaquetado):

```bash
./build_linux.sh                # descarga appimagetool 1.9.0 la primera vez
./build_linux.sh --no-appimage  # solo dist/DiskAnalyzer-Linux y el .tar.gz
```

Compila en la distribución más antigua que quieras soportar: el AppImage funciona en las posteriores, no en las anteriores. El workflow de GitHub (`.github/workflows/ci.yml`) lo genera en Ubuntu 22.04 con cada etiqueta `v*`.

---

## Características principales

### Análisis
- **Análisis multihilo rápido.** Los resultados aparecen en directo. Los archivos se guardan en un índice SQLite local, así que listas de más de 1 millón de archivos siguen yendo fluidas.
- **Mapa de puntos de la unidad.** Cada punto es una cantidad fija de espacio, coloreada por tipo de archivo. Pasa el ratón para ver el detalle y pulsa para filtrar; se puede plegar a una barra.
- **Archivos.** Los más grandes, con filtros por nombre, tipo, carpeta o «sin abrir en 6 meses».
- **Carpetas.** Navegación por niveles para ver cuánto ocupa cada subcarpeta.

### Limpieza
- **Duplicados.** Mismo nombre y tamaño, verificados por contenido bajo demanda: un grupo solo se marca como idéntico si todos sus archivos coinciden. Los grupos de programas y AppData se ocultan y se protegen.
- **Limpieza.**
  - Los temporales de Windows y las cachés de Chrome/Edge/Firefox se borran para siempre; lo que está en uso se salta.
  - Las dependencias de proyectos que se pueden regenerar (`node_modules`, `venv`, `__pycache__`, `.next`…) van a la papelera.
- **Menú del clic derecho.** Abrir ubicación, preguntar a la IA, copiar ruta, ver solo esa carpeta, filtrar por tipo, mover a la papelera y eliminar para siempre.
- **Riesgos.** Alertas tras el análisis, como ejecutables en TEMP, archivos enormes sin extensión, carpetas anómalas o espacio perdido en duplicados.

### Sistema
- **Sistema.** Equipo, CPU, RAM, GPU, discos físicos con su estado de salud y procesos en vivo. Carga en unos 2 segundos y se precarga en segundo plano poco después de abrir la app.

### Interfaz
- **Pensada para el teclado.** Cada acción tiene su atajo (ver [Atajos de teclado](#atajos-de-teclado)).
- **19 temas.**
  - **Grafito** (por defecto), **Negro** y **Perlado oscuro**.
  - Dark Void, Midnight Blue, Forest Dark, Dark Premium, Profile Neon, Crystal Dark, Crystal Dusk, Dracula, Nord, Tokyo Night, Catppuccin Mocha y GitHub Dark.
  - Temas claros: Perlado claro, Light Vanilla, Profile Pastel y Crystal Mist.
- **Paneles plegables.** Menú izquierdo (Ctrl+B), panel derecho (Ctrl+J) y el mapa.
- **Documentación integrada.** En Ajustes › Documentación.

---

## Asistente de IA

Se abre con **Ctrl+K**. Conoce tu último análisis: carpetas, archivos más grandes, categorías y duplicados. Pregúntale cosas como:

- *«¿Qué puedo borrar sin riesgo?»*
- *«¿Qué es lo que más ocupa?»*
- *«¿Los duplicados son seguros de borrar?»*

El asistente también se puede usar así:

- **Pregunta por un archivo o una alerta.** Clic derecho en un archivo › *Preguntar a la IA*, o el botón de cualquier alerta de riesgo.
- **Elige proveedor y modelo** desde las etiquetas de la parte superior del chat.
- **Edita y reenvía** una pregunta, o **regenera** una respuesta. Pasa el ratón por el mensaje para ver los botones; con la caja vacía, ↑ edita tu última pregunta.

### Proveedores soportados

| Proveedor | Modelos | Tier gratuito | Requiere key |
|---|---|---|---|
| **Google Gemini** | gemini-3.5-flash-lite (por defecto), gemini-3.6-flash, gemini-3.8-flash, gemini-4-hydrogen; de pago: gemini-4-argon/carbon/neon… | ✓ Tier gratuito | Sí — [aistudio.google.com](https://aistudio.google.com/app/apikey) |
| **Groq** | openai/gpt-oss-120b (por defecto), openai/gpt-oss-20b; preview: qwen/qwen3.8-27b, minimaxai/minimax-m2.7 | ✓ Tier gratuito | Sí — [console.groq.com](https://console.groq.com/keys) |
| **Claude (Anthropic)** | claude-haiku-5-5 (por defecto), claude-sonnet-5-5, claude-opus-5-5, claude-fable-5-2… | Créditos trial | Sí — [platform.claude.com](https://platform.claude.com/settings/keys) |
| **Ollama (local)** | Detectado automáticamente | ✓ Sin límite | No — requiere [Ollama](https://ollama.com) |
| **LM Studio (local)** | Detectado automáticamente desde el servidor local | ✓ Sin límite | No — requiere [LM Studio](https://lmstudio.ai) |
| **llama.cpp (local)** | El modelo cargado en `llama-server` («Automático») o uno de `/v1/models` | ✓ Sin límite | No — requiere [llama.cpp](https://github.com/ggml-org/llama.cpp) |

### Configurar la IA

1. Abre **Ajustes › Asistente de IA** (Ctrl+,), o *Configurar claves y modelos…* desde el menú de proveedor del chat.
2. Despliega un proveedor y pega su clave de API. Se guarda en el Administrador de credenciales de Windows (en Linux, en el llavero del sistema).
3. Elige un modelo. *Consultar API* muestra los modelos disponibles para tu clave, y *Buscar en el servidor* lista los modelos locales de Ollama, LM Studio y llama.cpp.
4. Pulsa **Probar conexión** para hacer una llamada real mínima y luego **Usar en el chat**.

Direcciones de los servidores locales:

- **Ollama** usa `http://127.0.0.1:11434`. Se cambia con `OLLAMA_HOST`.
- **LM Studio** usa `http://127.0.0.1:1234/v1`. Se cambia con `LM_STUDIO_URL`.
- **llama.cpp** usa `llama-server` en `http://127.0.0.1:9931`, y la app también prueba el antiguo puerto `8080`.
  - Cambia la dirección en su fila de ajustes o con `LLAMACPP_URL`.
  - Si el servidor usa `--api-key`, define `LLAMACPP_API_KEY`.

La temperatura y la longitud máxima de respuesta están en **Ajustes › Parámetros del chat**.

### Validación manual de proveedores locales

Con el servidor correspondiente activo o detenido:

```powershell
python scripts/validate_local_providers.py ollama --model qwen3.5:4b --expect up --send
python scripts/validate_local_providers.py lmstudio --expect up --send
python scripts/validate_local_providers.py ollama --expect down
python scripts/validate_local_providers.py lmstudio --expect down
python scripts/validate_local_providers.py llamacpp --expect up --send
```

---

## Atajos de teclado

| Tecla | Acción |
|---|---|
| `1` … `6` | Archivos, Carpetas, Duplicados, Limpieza, Riesgos, Sistema |
| `Ctrl+K` | Abrir o cerrar el asistente |
| `Ctrl+,` | Ajustes |
| `Ctrl+B` / `Ctrl+J` | Plegar el menú izquierdo / el panel derecho |
| `F5` | Volver a analizar la unidad |
| `/` | Filtrar la lista por nombre o ruta |
| `↑` `↓` | Moverse por la lista |
| `Espacio` | Marcar o desmarcar el archivo |
| `Intro` | Abrir su carpeta en el Explorador |
| `Supr` | Mover a la papelera los marcados (o el actual) |
| `Mayús+Supr` | Eliminar para siempre (pide confirmación) |
| `Menú` / `Mayús+F10` | Opciones del archivo (también clic derecho) |
| `Esc` | Quitar marcas y filtros |
| `F1` | Ver todos los atajos |

---

## Capturas de pantalla

*(Añade aquí capturas de la aplicación)*

---

## Ejecutar desde el código fuente

Requisitos: **Windows 10/11** y **Python 3.11+**. La app de escritorio no necesita Node.js.

```bash
git clone https://github.com/Lizzen/disk_analyzer.git
cd disk_analyzer
pip install -r requirements.txt

# Lanzar (pide permisos de administrador)
python run_desktop.py
```

### Compilar el ejecutable

```bash
# Un solo archivo para GitHub Releases (unos 58 MB)
pyinstaller disk_analyzer_desktop_onefile.spec --noconfirm --distpath dist
elease
# Resultado: dist
elease\DiskAnalyzer.exe

# Versión en carpeta para desarrollo (arranca antes, no descomprime nada)
pyinstaller disk_analyzer_desktop.spec --noconfirm
# Resultado: dist\DiskAnalyzer-Desktop\DiskAnalyzer.exe
```

Las dos quitan los estilos de Qt, módulos y paquetes que la app no usa (`scripts/pyinstaller_trim.py`).

Para regenerar el icono (`icon.ico` y PNG) desde `assets/icon/*.svg`, ejecuta `python scripts/build_icon.py`.

### Tests

```bash
python -m pytest
```

---

## Estructura del proyecto

```text
disk_analyzer/
├── run_desktop.py              # Lanzador de escritorio (pide permisos de administrador)
├── disk_analyzer_desktop.spec  # Compilación PyInstaller (carpeta, para desarrollo)
├── disk_analyzer_desktop_onefile.spec  # Compilación PyInstaller (un solo .exe para Releases)
├── run.sh, build_linux.sh      # Linux: ejecutar desde el código; generar AppImage y .tar.gz
├── disk_analyzer_linux.spec    # Compilación PyInstaller para Linux
├── packaging/linux/            # Entrada del menú de aplicaciones de Linux (.desktop)
├── desktop/                    # Interfaz nativa (PySide6 + QML)
│   ├── app.py                  # Ventana, motor y puentes con QML
│   ├── scan_controller.py      # Análisis, índice, totales, borrado y limpieza
│   ├── file_model.py           # Lista paginada de archivos (filtros, orden, marcas)
│   ├── analysis.py             # Carpetas, duplicados y dependencias regenerables
│   ├── chat_controller.py      # Asistente de IA (proveedores, modelos, historial)
│   ├── system_controller.py    # Información del sistema y procesos
│   ├── theme.py                # 19 temas con colores de contraste comprobado
│   └── qml/                    # Pantallas y componentes
├── core/
│   ├── scanner.py              # Analizador multihilo, verificación MD5 de duplicados
│   ├── scan_store.py           # Índice SQLite del análisis
│   ├── risk_detector.py        # Análisis de riesgos
│   ├── temp_files.py           # Carpetas temporales, limpieza archivo a archivo, navegadores abiertos
│   ├── system_info.py          # Hardware, discos y procesos (WMI/psutil)
│   ├── trash.py                # Papelera y borrado permanente protegido
│   └── linux/                  # Equivalentes de Linux: discos, papelera, temporales, sistema
├── chatbot/                    # Proveedores, claves y contexto que recibe la IA
├── assets/icon/                # Fuentes del icono (SVG)
├── utils/                      # Formato y registro
├── tests/
│
├── app_web.py, api.py          # Interfaz web anterior (1.x), todavía disponible
└── frontend/                   # Frontend React de la interfaz web
```

---

## Arquitectura

```mermaid
flowchart TD
    A[Hilos de DiskScanner] -->|lotes de archivos| B[Hilo consumidor]
    B -->|inserción masiva| C[(ScanStore · SQLite)]
    B -->|progreso| D[ScanController]
    C -->|páginas de 200| E[FileListModel]
    D -->|propiedades y señales| F[Interfaz QML]
    E --> F
    F -->|Ctrl+K| G[ChatController]
    G -->|streaming| H[Gemini · Groq · Claude · Ollama · LM Studio · llama.cpp]
```

---

## Categorías de archivos

| Categoría | Extensiones |
|---|---|
| Vídeos | `.mp4`, `.mkv`, `.avi`, `.mov`, `.wmv`, `.ts`… |
| Imágenes | `.jpg`, `.png`, `.gif`, `.raw`, `.psd`, `.heic`… |
| Audio | `.mp3`, `.flac`, `.wav`, `.aac`, `.opus`… |
| Documentos | `.pdf`, `.docx`, `.xlsx`, `.txt`, `.epub`… |
| Instaladores e ISO | `.iso`, `.exe`, `.msi`, `.zip`, `.7z`, `.rar`… |
| Temporales y caché | `.tmp`, `.temp`, `.log`, `.bak`, `.dmp`… |
| Desarrollo | `.pyc`, `.class`, `.obj`, `.pdb`… |
| Bases de datos | `.db`, `.sqlite`, `.mdf`… |

---

## Interfaz web anterior (1.x)

La interfaz web (FastAPI + React dentro de pywebview) sigue en el repositorio mientras se pasan a la app de escritorio las funciones que faltan. Por ahora solo están allí la exportación a CSV/JSON/HTML, el historial de análisis, los favoritos, el comparador de carpetas, las vistas de treemap y línea de tiempo, y los diagramas Mermaid e imágenes adjuntas en el chat.

```bash
cd frontend && npm ci && npm run build && cd ..
.\run_admin.bat
```

---

## Seguridad y privacidad

- **Credenciales seguras.** Las claves de API se guardan en el Administrador de credenciales de Windows o, en Linux, en el llavero del sistema, nunca en texto plano.
- **Borrado protegido.** Se rechazan las rutas críticas del sistema (`C:\`, `C:\Windows`, `System32`…) y sus carpetas padre, y se comprueba el destino real de los enlaces simbólicos antes de borrar.
- **Confirmación explícita.** El borrado permanente pregunta antes y solo se confirma con un clic.
- **Limpieza segura.**
  - Solo se pueden vaciar carpetas temporales conocidas.
  - Los enlaces y uniones (junctions) que contienen se quitan sin entrar en ellos.
- **La IA solo ve metadatos.** Recibe nombres, tamaños, rutas y categorías, nunca el contenido de los archivos.
- **Sin `shell=True`.** Los subprocesos usan listas de argumentos, así que no hay riesgo de inyección de comandos.
- **Interfaz web.**
  - CORS limitado a `localhost`.
  - Validación de entrada en todos los endpoints.
  - Mermaid en modo estricto y exportación HTML escapada.

---

## Licencia

**Licencia libre y no comercial.**

- **Permitido:** Usar, ver, modificar y compartir mejoras libremente.
- **Prohibido:** Vender, cobrar por distribución o integrar en productos comerciales.
- **Obligatorio:** Mantener el aviso de copyright (`Copyright (c) Lizzen`) en cualquier versión distribuida o modificada.

Ver el archivo `LICENSE` para los términos completos.
