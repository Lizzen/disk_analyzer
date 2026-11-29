#!/usr/bin/env bash
# Disk Analyzer: build reproducible para Linux (equivalente de build_exe.bat).
#
#   ./build_linux.sh                 tests + ejecutable + .tar.gz + AppImage
#   ./build_linux.sh --no-appimage   sin AppImage (no descarga appimagetool)
#   ./build_linux.sh --skip-tests    sin pasar los tests
#
# Resultado en dist/:
#   DiskAnalyzer-Linux/                     carpeta con el ejecutable DiskAnalyzer
#   DiskAnalyzer-<versión>-linux-x86_64.tar.gz
#   DiskAnalyzer-<versión>-x86_64.AppImage
#
# Para que el AppImage funcione en distribuciones más antiguas, compílalo en la
# más antigua que quieras soportar (el workflow de GitHub usa Ubuntu 22.04).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

APPIMAGE=1
TESTS=1
for arg in "$@"; do
    case "$arg" in
        --no-appimage) APPIMAGE=0 ;;
        --skip-tests) TESTS=0 ;;
        *) echo "Opción desconocida: $arg" >&2; exit 2 ;;
    esac
done

APPIMAGETOOL_VERSION="1.9.0"
ARCH="$(uname -m)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' desktop/__init__.py)"
PY=.venv/bin/python

echo "============================================================"
echo " Disk Analyzer ${VERSION} - build para Linux (${ARCH})"
echo "============================================================"

if [ ! -x "$PY" ]; then
    echo "[1/6] Creando entorno virtual..."
    python3 -m venv .venv
fi

echo "[2/6] Instalando dependencias Python fijadas..."
"$PY" -m pip install --disable-pip-version-check -q -r requirements.txt

if [ "$TESTS" = 1 ]; then
    echo "[3/6] Ejecutando tests..."
    QT_QPA_PLATFORM=offscreen "$PY" -m pytest -q
else
    echo "[3/6] Tests omitidos (--skip-tests)"
fi

echo "[4/6] Generando el ejecutable con PyInstaller..."
rm -rf build/disk_analyzer_linux dist/DiskAnalyzer-Linux
"$PY" -m PyInstaller disk_analyzer_linux.spec --noconfirm --clean --log-level WARN
BIN=dist/DiskAnalyzer-Linux/DiskAnalyzer
[ -x "$BIN" ] || { echo "ERROR: no se generó $BIN" >&2; exit 1; }

echo "[5/6] Comprobando que el ejecutable tiene todas sus dependencias..."
REPORT="$(mktemp)"
trap 'rm -f "$REPORT"' EXIT
QT_QPA_PLATFORM=offscreen DKA_CHECK_PROVIDERS="$REPORT" timeout 60 "$BIN"
"$PY" - "$REPORT" <<'EOF'
import json, sys
report = json.load(open(sys.argv[1], encoding="utf-8"))
bad = {k: v for k, v in report.items() if v != "ok"}
if bad:
    sys.exit(f"ERROR: faltan dependencias en el ejecutable: {bad}")
print(f"    {len(report)} módulos y proveedores cargan bien")
EOF

TARBALL="dist/DiskAnalyzer-${VERSION}-linux-${ARCH}.tar.gz"
tar -C dist -czf "$TARBALL" DiskAnalyzer-Linux
echo "    $TARBALL ($(du -h "$TARBALL" | cut -f1))"

if [ "$APPIMAGE" = 0 ]; then
    echo "[6/6] AppImage omitido (--no-appimage)"
    exit 0
fi

echo "[6/6] Generando el AppImage..."
TOOL="${APPIMAGETOOL:-build/tools/appimagetool-${APPIMAGETOOL_VERSION}-${ARCH}.AppImage}"
if [ ! -x "$TOOL" ]; then
    mkdir -p "$(dirname "$TOOL")"
    URL="https://github.com/AppImage/appimagetool/releases/download/${APPIMAGETOOL_VERSION}/appimagetool-${ARCH}.AppImage"
    echo "    Descargando appimagetool ${APPIMAGETOOL_VERSION}..."
    curl -fsSL -o "$TOOL.part" "$URL"
    chmod +x "$TOOL.part"
    mv "$TOOL.part" "$TOOL"
fi

APPDIR=build/AppDir
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a dist/DiskAnalyzer-Linux "$APPDIR/usr/lib/disk-analyzer"
cp packaging/linux/disk-analyzer.desktop "$APPDIR/disk-analyzer.desktop"
cp packaging/linux/disk-analyzer.desktop "$APPDIR/usr/share/applications/"
cp assets/icon/icon-256.png "$APPDIR/disk-analyzer.png"
cp assets/icon/icon-256.png "$APPDIR/usr/share/icons/hicolor/256x256/apps/disk-analyzer.png"
ln -s disk-analyzer.png "$APPDIR/.DirIcon"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/disk-analyzer/DiskAnalyzer" "$@"
EOF
chmod +x "$APPDIR/AppRun"

OUT="dist/DiskAnalyzer-${VERSION}-${ARCH}.AppImage"
rm -f "$OUT"
# Sin FUSE: appimagetool se descomprime y se ejecuta (funciona también en CI y Docker)
APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$ARCH" "$TOOL" --no-appstream "$APPDIR" "$OUT" >/dev/null
echo
echo "BUILD COMPLETADO:"
echo "    $OUT ($(du -h "$OUT" | cut -f1))"
echo "    $TARBALL"
