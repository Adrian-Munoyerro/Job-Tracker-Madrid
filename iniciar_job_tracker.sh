#!/usr/bin/env bash

ROOT="$(CDPATH= cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$ROOT/.venv"
PYTHON="$VENV/bin/python"
REQUIREMENTS="$ROOT/requirements.txt"

wait_before_exit() {
    if [ -t 0 ]; then
        printf '\nPulsa Enter para cerrar esta ventana. '
        read -r _
    fi
}

fail() {
    printf 'ERROR: %s\n' "$1" >&2
    wait_before_exit
    exit 1
}

if [ ! -f "$ROOT/app.py" ]; then
    fail "No se encontró app.py junto al lanzador."
fi
if [ ! -f "$REQUIREMENTS" ]; then
    fail "No se encontró requirements.txt en la raíz del proyecto."
fi

if [ ! -x "$PYTHON" ]; then
    if ! command -v python3.14 >/dev/null 2>&1; then
        fail "Python 3.14 no está disponible. Instálalo y vuelve a intentarlo."
    fi
    if ! python3.14 -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 14) else 1)' >/dev/null 2>&1; then
        fail "El comando python3.14 no apunta a Python 3.14."
    fi
    printf 'Creando el entorno virtual con Python 3.14...\n'
    if ! python3.14 -m venv "$VENV"; then
        fail "No se pudo crear .venv. Comprueba la instalación de Python 3.14."
    fi
fi

if ! "$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 14) else 1)' >/dev/null 2>&1; then
    fail ".venv no utiliza Python 3.14. El entorno existente se dejó intacto."
fi

DEPENDENCY_CHECK='import sys,hashlib,pathlib,importlib.util,subprocess; p=pathlib.Path(sys.argv[1]); marker=p.parent/".venv"/".requirements.sha256"; digest=hashlib.sha256(p.read_bytes()).hexdigest(); req=[x.strip().split("==",1) for x in p.read_text(encoding="utf-8").splitlines() if x.strip() and not x.lstrip().startswith("#") and "==" in x]; freeze=subprocess.check_output([sys.executable,"-m","pip","freeze"],text=True); installed={n.lower().replace("_","-"):v for n,v in (line.split("==",1) for line in freeze.splitlines() if "==" in line)}; ok=all(installed.get(n.lower().replace("_","-"))==v for n,v in req) and all(importlib.util.find_spec(m) is not None for m in ("apify_client","dotenv","keyring","openpyxl","nicegui")); sys.exit(0 if marker.is_file() and marker.read_text(encoding="ascii").strip()==digest and ok else 1)'
if ! "$PYTHON" -c "$DEPENDENCY_CHECK" "$REQUIREMENTS" >/dev/null 2>&1; then
    printf 'Instalando o actualizando las dependencias del proyecto...\n'
    if ! "$PYTHON" -m pip install -r "$REQUIREMENTS"; then
        fail "Falló la instalación de dependencias. Comprueba la conexión y requirements.txt."
    fi
    if ! "$PYTHON" -m pip check; then
        fail "La instalación terminó, pero pip check detectó dependencias incompatibles."
    fi
    if ! "$PYTHON" -c 'import hashlib,pathlib,sys; p=pathlib.Path(sys.argv[1]); (p.parent/".venv"/".requirements.sha256").write_text(hashlib.sha256(p.read_bytes()).hexdigest(),encoding="ascii")' "$REQUIREMENTS"; then
        fail "No se pudo guardar la marca local de dependencias."
    fi
fi

cd "$ROOT" || fail "No se pudo acceder a la carpeta del proyecto."
printf 'Iniciando Job-Tracker-Madrid en http://127.0.0.1:8080...\n'
printf 'NiceGUI abrirá el navegador cuando el servidor esté disponible. Ctrl+C detiene la aplicación.\n\n'
"$PYTHON" "$ROOT/app.py"
APP_EXIT_CODE=$?
printf '\nJob-Tracker-Madrid se ha detenido con código %s.\n' "$APP_EXIT_CODE"
wait_before_exit
exit "$APP_EXIT_CODE"
