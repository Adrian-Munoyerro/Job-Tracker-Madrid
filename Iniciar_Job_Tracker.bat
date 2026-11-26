@echo off
setlocal

set "PROJECT_DIR=%~dp0"
set "VENV_DIR=%PROJECT_DIR%.venv"
set "PYTHON_EXE=%VENV_DIR%\Scripts\python.exe"
set "REQUIREMENTS=%PROJECT_DIR%requirements.txt"

cd /d "%PROJECT_DIR%"
if errorlevel 1 goto error_project
if not exist "%PROJECT_DIR%app.py" goto error_app
if not exist "%REQUIREMENTS%" goto error_requirements

if exist "%PYTHON_EXE%" goto check_python

where py >nul 2>&1
if errorlevel 1 goto try_python314
py -3.14 -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 14) else 1)" >nul 2>&1
if errorlevel 1 goto try_python314
echo Creando el entorno virtual con Python 3.14...
py -3.14 -m venv "%VENV_DIR%"
if errorlevel 1 goto error_venv
goto check_python

:try_python314
where python3.14 >nul 2>&1
if errorlevel 1 goto error_python
python3.14 -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 14) else 1)" >nul 2>&1
if errorlevel 1 goto error_python
echo Creando el entorno virtual con Python 3.14...
python3.14 -m venv "%VENV_DIR%"
if errorlevel 1 goto error_venv
if not exist "%PYTHON_EXE%" goto error_venv

:check_python
"%PYTHON_EXE%" -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 14) else 1)" >nul 2>&1
if errorlevel 1 goto error_venv_version

"%PYTHON_EXE%" -c "import sys,hashlib,pathlib,importlib.util,subprocess; p=pathlib.Path(sys.argv[1]); marker=p.parent/'.venv'/'.requirements.sha256'; digest=hashlib.sha256(p.read_bytes()).hexdigest(); req=[x.strip().split('==',1) for x in p.read_text(encoding='utf-8').splitlines() if x.strip() and not x.lstrip().startswith('#') and '==' in x]; freeze=subprocess.check_output([sys.executable,'-m','pip','freeze'],text=True); installed={n.lower().replace('_','-'):v for n,v in (line.split('==',1) for line in freeze.splitlines() if '==' in line)}; ok=all(installed.get(n.lower().replace('_','-'))==v for n,v in req) and all(importlib.util.find_spec(m) is not None for m in ('apify_client','dotenv','keyring','openpyxl','nicegui')); sys.exit(0 if marker.is_file() and marker.read_text(encoding='ascii').strip()==digest and ok else 1)" "%REQUIREMENTS%" >nul 2>&1
if not errorlevel 1 goto launch_app

echo Instalando o actualizando las dependencias del proyecto...
"%PYTHON_EXE%" -m pip install -r "%REQUIREMENTS%"
if errorlevel 1 goto error_install
"%PYTHON_EXE%" -m pip check
if errorlevel 1 goto error_install
"%PYTHON_EXE%" -c "import hashlib,pathlib,sys; p=pathlib.Path(sys.argv[1]); (p.parent/'.venv'/'.requirements.sha256').write_text(hashlib.sha256(p.read_bytes()).hexdigest(),encoding='ascii')" "%REQUIREMENTS%"
if errorlevel 1 goto error_marker

:launch_app
echo Iniciando Job-Tracker-Madrid en http://127.0.0.1:8080...
echo NiceGUI abrira el navegador cuando el servidor este disponible.
echo Para detener la aplicacion, pulsa Ctrl+C.
echo.
"%PYTHON_EXE%" "%PROJECT_DIR%app.py"
set "APP_EXIT_CODE=%ERRORLEVEL%"
echo.
echo Job-Tracker-Madrid se ha detenido con codigo %APP_EXIT_CODE%.
pause
endlocal & exit /b %APP_EXIT_CODE%

:error_project
echo ERROR: No se pudo acceder a la carpeta del proyecto.
goto error_pause
:error_app
echo ERROR: No se encontro app.py junto al lanzador.
goto error_pause
:error_requirements
echo ERROR: No se encontro requirements.txt en la raiz del proyecto.
goto error_pause
:error_python
echo ERROR: Python 3.14 no esta disponible. Instala Python 3.14 y vuelve a intentarlo.
goto error_pause
:error_venv
echo ERROR: No se pudo crear .venv. Comprueba la instalacion de Python 3.14.
goto error_pause
:error_venv_version
echo ERROR: .venv no utiliza Python 3.14. No se modifico el entorno existente.
goto error_pause
:error_install
echo ERROR: No se pudieron instalar las dependencias. Comprueba la conexion y requirements.txt.
goto error_pause
:error_marker
echo ERROR: Las dependencias se instalaron, pero no se pudo guardar la marca local del entorno.
goto error_pause
:error_pause
echo.
pause
endlocal & exit /b 1
