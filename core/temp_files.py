"""Detección de carpetas de archivos temporales y cachés de navegador (Windows)."""

import os


def get_temp_roots() -> list[tuple[str, str]]:
    """Devuelve lista de (label, path) para carpetas de archivos temporales."""
    roots = []
    localappdata = os.environ.get("LOCALAPPDATA", "")
    appdata      = os.environ.get("APPDATA", "")

    # %TEMP% / %TMP%
    seen = set()
    for var in ("TEMP", "TMP"):
        p = os.environ.get(var, "")
        if p and os.path.isdir(p) and p not in seen:
            roots.append(("Windows Temp (%TEMP%)", p))
            seen.add(p)

    # AppData\Local\Temp (puede diferir de %TEMP%)
    if localappdata:
        p = os.path.join(localappdata, "Temp")
        if os.path.isdir(p) and p not in seen:
            roots.append(("AppData Local Temp", p))
            seen.add(p)

    # Cachés de navegadores
    browser_paths = []
    if localappdata:
        browser_paths += [
            ("Chrome Cache",     os.path.join(localappdata, "Google", "Chrome", "User Data", "Default", "Cache")),
            ("Chrome GPU Cache", os.path.join(localappdata, "Google", "Chrome", "User Data", "Default", "GPUCache")),
            ("Chrome Code Cache",os.path.join(localappdata, "Google", "Chrome", "User Data", "Default", "Code Cache")),
            ("Edge Cache",       os.path.join(localappdata, "Microsoft", "Edge", "User Data", "Default", "Cache")),
            ("Edge GPU Cache",   os.path.join(localappdata, "Microsoft", "Edge", "User Data", "Default", "GPUCache")),
        ]
    if appdata:
        # Firefox: perfiles en %APPDATA%\Mozilla\Firefox\Profiles\*\cache2
        ff_profiles = os.path.join(appdata, "Mozilla", "Firefox", "Profiles")
        if os.path.isdir(ff_profiles):
            try:
                for entry in os.scandir(ff_profiles):
                    if entry.is_dir(follow_symlinks=False):
                        c = os.path.join(entry.path, "cache2")
                        if os.path.isdir(c):
                            browser_paths.append((f"Firefox Cache ({entry.name[:12]})", c))
            except OSError:
                pass

    for label, p in browser_paths:
        if os.path.isdir(p) and p not in seen:
            roots.append((label, p))
            seen.add(p)

    # Thumbnails de Windows
    if localappdata:
        p = os.path.join(localappdata, "Microsoft", "Windows", "Explorer")
        if os.path.isdir(p) and p not in seen:
            roots.append(("Windows Thumbnails", p))
            seen.add(p)

    return roots


def scan_temp_dir(label: str, path: str, max_files: int = 3000) -> dict:
    """Escanea un directorio temporal de forma superficial (2 niveles)."""
    files = []
    total = 0
    try:
        stack = [(path, 0)]
        while stack and len(files) < max_files:
            dirpath, depth = stack.pop()
            try:
                with os.scandir(dirpath) as it:
                    for e in it:
                        if len(files) >= max_files:
                            break
                        try:
                            if e.is_dir(follow_symlinks=False) and depth < 2:
                                stack.append((e.path, depth + 1))
                            elif e.is_file(follow_symlinks=False):
                                st = e.stat(follow_symlinks=False)
                                files.append({"path": e.path, "name": e.name, "size": st.st_size})
                                total += st.st_size
                        except OSError:
                            pass
            except OSError:
                pass
    except OSError:
        pass
    files.sort(key=lambda f: f["size"], reverse=True)
    return {"label": label, "path": path, "files": files[:500], "total_size": total, "total_files": len(files)}
