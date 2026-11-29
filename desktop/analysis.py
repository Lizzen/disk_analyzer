"""Resultados derivados de un escaneo, sin dependencias de Qt (probados con pytest).

- FolderIndex: árbol de carpetas con tamaño recursivo, hijos ordenados y
  actualización tras borrar.
- regenerable_folders: carpetas de dependencias/cachés que se pueden borrar y
  volver a generar (node_modules, venv...).
- duplicate_groups: grupos de posibles duplicados ordenados por espacio perdido.
"""

from __future__ import annotations

import os

from core.models import FolderNode

# Carpetas que se regeneran solas o con un comando (npm install, pip install...).
# Se excluyen nombres ambiguos del escáner (.git, dist, build, env): pueden
# contener trabajo que no se recupera.
REGENERABLE_NAMES: dict[str, str] = {
    "node_modules": "Se reinstala con npm install",
    "__pycache__": "Python lo vuelve a crear al ejecutar",
    ".next": "Se regenera al compilar el proyecto",
    ".nuxt": "Se regenera al compilar el proyecto",
    "venv": "Se recrea con python -m venv",
    ".venv": "Se recrea con python -m venv",
    ".cache": "Caché de herramientas, se vuelve a llenar sola",
}

_IS_POSIX = os.sep == "/"


def _is_app_cache_dir(path: str) -> bool:
    """Linux: ~/.cache es la caché general de todas las aplicaciones (y la de
    esta app, con sus índices), no la de un proyecto. Igual la .cache de cada
    app snap (~/snap/firefox/common/.cache). Mandarlas a la papelera no es
    «borrar dependencias regenerables»."""
    home = os.path.expanduser("~")
    path = os.path.normpath(path)
    xdg = os.environ.get("XDG_CACHE_HOME", "")
    xdg = os.path.normpath(xdg if os.path.isabs(xdg) else os.path.join(home, ".cache"))
    if path == xdg:
        return True
    parent = os.path.dirname(path)
    if parent.startswith(os.path.join(home, "snap") + os.sep):
        return True
    # carpeta personal de cualquier usuario: /home/ana/.cache, /root/.cache
    return os.path.dirname(parent) == "/home" or parent == "/root"


def _key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


class FolderIndex:
    """Carpetas del escaneo: tamaño recursivo, nº de archivos y padre."""

    def __init__(self, root: str):
        self.root = os.path.normpath(root)
        self._root_key = _key(self.root)
        self._nodes: dict[str, list] = {}       # key -> [path, size, files, parent_key]
        self._children: dict[str, list[str]] | None = None
        # Archivos sueltos en la raíz (el escáner no manda un mensaje "folder" para ella)
        self._root_files = [0, 0]               # [bytes, archivos]

    def __len__(self) -> int:
        return len(self._nodes)

    def add(self, path: str, parent: str, size: int, files: int) -> None:
        key = _key(path)
        node = self._nodes.get(key)
        if node is None:
            self._nodes[key] = [path, int(size), int(files), _key(parent)]
        else:
            node[1] += int(size)
            node[2] += int(files)
        self._children = None

    def add_root_files(self, size: int, files: int) -> None:
        """Suma archivos que están directamente en la raíz del escaneo."""
        self._root_files[0] += int(size)
        self._root_files[1] += int(files)

    def is_root(self, path: str) -> bool:
        return _key(path) == self._root_key

    def _build_children(self) -> dict[str, list[str]]:
        if self._children is None:
            children: dict[str, list[str]] = {}
            for key, node in self._nodes.items():
                children.setdefault(node[3], []).append(key)
            self._children = children
        return self._children

    def get(self, path: str) -> dict | None:
        node = self._nodes.get(_key(path))
        return None if node is None else self._as_dict(_key(path), node)

    def _as_dict(self, key: str, node: list) -> dict:
        return {
            "path": node[0],
            "name": os.path.basename(node[0]) or node[0],
            "size": float(node[1]),
            "files": int(node[2]),
            "hasChildren": bool(self._build_children().get(key)),
        }

    def children(self, path: str, limit: int = 500) -> list[dict]:
        """Subcarpetas directas de `path`, de mayor a menor."""
        keys = self._build_children().get(_key(path), [])
        items = [self._as_dict(k, self._nodes[k]) for k in keys]
        items.sort(key=lambda d: d["size"], reverse=True)
        return items[:limit]

    def total(self, path: str) -> tuple[float, int]:
        """(bytes, archivos) de `path`; para la raíz, sus hijos más sus archivos sueltos."""
        key = _key(path)
        node = self._nodes.get(key)
        if node is not None:
            return float(node[1]), int(node[2])
        kids = self._build_children().get(key, [])
        size = sum(self._nodes[k][1] for k in kids)
        files = sum(self._nodes[k][2] for k in kids)
        if key == self._root_key:
            size += self._root_files[0]
            files += self._root_files[1]
        return float(size), int(files)

    def forget(self, path: str, size: int, files: int) -> None:
        """Descuenta un borrado: resta de los ancestros y quita la subcarpeta."""
        self.forget_many([(path, size, files)])

    def forget_many(self, items) -> None:
        """Descuenta varios borrados de una vez.

        El mapa de hijos se construye una sola vez y las restas se agrupan por
        carpeta padre, así vaciar miles de temporales no recorre el árbol miles
        de veces.
        """
        children = self._build_children()
        per_parent: dict[str, list[int]] = {}
        for path, size, files in items:
            key = _key(path)
            was_folder = key in self._nodes
            # quitar el subárbol si era una carpeta
            stack = [key] if was_folder else []
            while stack:
                k = stack.pop()
                stack.extend(children.get(k, []))
                self._nodes.pop(k, None)
            parent = _key(os.path.dirname(os.path.normpath(path)))
            if was_folder and parent == self._root_key:
                continue    # el total de la raíz ya no la suma al quitarla de sus hijos
            acc = per_parent.setdefault(parent, [0, 0])
            acc[0] += int(size)
            acc[1] += int(files)
        for parent, (size, files) in per_parent.items():
            self._subtract(parent, size, files)
        self._children = None

    def _subtract(self, parent: str, size: int, files: int) -> None:
        """Resta de `parent` y de sus ancestros conocidos (o de los archivos de la raíz)."""
        seen = set()
        direct = True       # el primer nivel es la carpeta que contenía lo borrado
        while parent and parent not in seen:
            seen.add(parent)
            if parent == self._root_key:
                if direct:  # era un archivo suelto de la raíz
                    self._root_files[0] = max(0, self._root_files[0] - size)
                    self._root_files[1] = max(0, self._root_files[1] - files)
                return      # por encima de la raíz no hay nada que restar
            node = self._nodes.get(parent)
            if node is not None:
                node[1] = max(0, node[1] - size)
                node[2] = max(0, node[2] - files)
                parent = node[3]
            else:
                up = _key(os.path.dirname(parent))
                parent = up if up != parent else ""
            direct = False

    def folder_nodes(self, min_size: int) -> dict[str, FolderNode]:
        """FolderNode de las carpetas grandes (contexto del chat y riesgos)."""
        out = {}
        for node in self._nodes.values():
            if node[1] >= min_size:
                out[node[0]] = FolderNode(
                    path=node[0], name=os.path.basename(node[0]),
                    size=node[1], file_count=node[2],
                )
        return out

    def regenerable(self) -> list[dict]:
        """Carpetas regenerables de nivel superior (no anidadas en otra igual)."""
        found = []
        for key, node in self._nodes.items():
            name = os.path.basename(node[0]).lower()
            if name not in REGENERABLE_NAMES or node[1] <= 0:
                continue
            if _IS_POSIX and name == ".cache" and _is_app_cache_dir(node[0]):
                continue
            # descartar si un ancestro ya es regenerable (p. ej. node_modules anidados)
            parent, nested = node[3], False
            while parent in self._nodes:
                if os.path.basename(self._nodes[parent][0]).lower() in REGENERABLE_NAMES:
                    nested = True
                    break
                parent = self._nodes[parent][3]
            if nested:
                continue
            found.append({
                "path": node[0],
                "name": os.path.basename(node[0]),
                "project": os.path.basename(os.path.dirname(node[0])),
                "size": float(node[1]),
                "files": int(node[2]),
                "hint": REGENERABLE_NAMES[name],
            })
        found.sort(key=lambda d: d["size"], reverse=True)
        return found


# Archivos que forman parte de programas: aunque estén repetidos (cada aplicación
# trae su copia de una DLL), borrar uno rompe el programa que lo usa.
PROGRAM_EXTS = frozenset({
    ".dll", ".exe", ".sys", ".pyd", ".lib", ".so", ".node", ".ocx", ".drv",
    ".mui", ".cat", ".winmd", ".jar", ".pak", ".asar", ".bin", ".dat",
    ".a", ".o", ".obj", ".pdb",
})
# AppData entera: datos internos de aplicaciones (cachés, historial del navegador...).
PROGRAM_DIRS = (
    "\\program files", "\\programdata\\", "\\windows\\", "\\appdata\\",
    "\\site-packages\\", "\\node_modules\\", "\\.vs\\", "\\.vscode\\",
    "\\steamapps\\", "\\epic games\\", "\\xboxgames\\",
)


# Equivalentes en Linux (escritos con "\\": las rutas se normalizan antes de
# comparar). ~/.config, ~/.cache y ~/.local/share hacen el papel de AppData.
LINUX_PROGRAM_DIRS = (
    "\\usr\\", "\\opt\\", "\\snap\\", "\\var\\lib\\", "\\flatpak\\", "\\.var\\app\\",
    "\\.config\\", "\\.cache\\", "\\.local\\share\\", "\\.local\\lib\\", "\\.mozilla\\",
    "\\.steam\\", "\\.cargo\\", "\\.rustup\\", "\\go\\pkg\\mod\\", "\\.npm\\",
    "\\.gradle\\", "\\.m2\\", "\\.wine\\",
)


def is_program_group(name: str, paths: list[str]) -> bool:
    """True si el grupo son archivos de programas que no conviene borrar."""
    if os.path.splitext(name)[1].lower() in PROGRAM_EXTS:
        return True
    if _IS_POSIX:
        if ".so." in name.lower():       # librería con versión: libfoo.so.6
            return True
        lowered = [p.lower().replace("/", "\\") for p in paths]
        return any(marker in p for p in lowered for marker in PROGRAM_DIRS + LINUX_PROGRAM_DIRS)
    return any(marker in p.lower() for p in paths for marker in PROGRAM_DIRS)


def user_duplicates(duplicates: dict) -> dict:
    """Solo los grupos de archivos del usuario (excluye archivos de programas)."""
    return {k: v for k, v in duplicates.items() if len(v) > 1 and not is_program_group(k[0], v)}


def duplicate_groups(duplicates: dict, limit: int = 400) -> list[dict]:
    """Grupos {(nombre, tamaño): [rutas]} ordenados por espacio desperdiciado.

    Los de archivos de programas van marcados con "program": True.
    """
    groups = []
    for (name, size), paths in duplicates.items():
        if len(paths) < 2:
            continue
        groups.append({
            "program": is_program_group(name, paths),
            "name": os.path.basename(paths[0]) or name,
            "size": float(size),
            "count": len(paths),
            "waste": float(size * (len(paths) - 1)),
            "paths": list(paths),
            "verified": "",   # "", "checking", "same", "partial" o "different"
            "sameSets": [],   # tras comprobar: listas de rutas con contenido idéntico
        })
    groups.sort(key=lambda g: g["waste"], reverse=True)
    return groups[:limit]
