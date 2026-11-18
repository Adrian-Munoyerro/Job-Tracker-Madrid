
# Job-Tracker-Madrid

**Personal Job Search Automation Tool**

Herramienta desarrollada en Python para automatizar la recopilación, organización y seguimiento de ofertas de empleo.

## Objetivo

Reducir el tiempo dedicado a buscar y organizar ofertas laborales mediante la automatización de tareas repetitivas.

El proyecto nace de una necesidad real: optimizar mi propia búsqueda de empleo en el sector IT.

## Funcionalidades previstas

- Importación de ofertas desde archivos JSON y CSV.
- Integración con fuentes de datos y APIs autorizadas.
- Normalización de información.
- Filtrado por puesto, ubicación y tecnologías.
- Detección de ofertas duplicadas.
- Registro de oportunidades detectadas.
- Seguimiento independiente de candidaturas enviadas.
- Actualización de Excel y generación de copias de seguridad.

## Tecnologías

- Python
- REST APIs / HTTP
- JSON y CSV
- openpyxl
- Git y GitHub
- Visual Studio Code
- Codex / Claude Code como asistentes de desarrollo

## Arquitectura

El proyecto registra adaptadores independientes por fuente. `scripts/fuentes/orquestador.py`
ejecuta solo las fuentes seleccionadas y recoge ofertas normalizadas y resultados individuales.
`scripts/servicios/busqueda.py` coordina el caso de uso completo sin depender de una interfaz:
carga configuración, ejecuta las fuentes solicitadas, persiste una vez, filtra y exporta si se pide.
Devuelve un `ResultadoBusqueda` estructurado y no imprime ni termina el proceso. `scripts/main.py`
es la interfaz CLI que interpreta argumentos y presenta ese resultado. Una futura interfaz NiceGUI
podrá llamar al mismo servicio sin duplicar el pipeline.

## Instalación

Las instrucciones de instalación se completarán conforme se desarrolle la primera versión funcional.

## Uso

El flujo JSON sigue siendo el modo predeterminado. La exportación Excel es opcional: indica
ambas rutas para crear o actualizar una copia de trabajo. La ruta original nunca se modifica.
Si la salida ya existe, se crea una copia de seguridad antes de reemplazarla. Los argumentos
deben proporcionarse juntos.

```powershell
.\.venv\Scripts\python.exe -m scripts.main
.\.venv\Scripts\python.exe -m scripts.main `
  --excel-original "C:\ruta\libro_original.xlsx" `
  --excel-salida "salida\Seguimiento.xlsx"
```

Las fuentes implementadas son `json`, `infojobs` y `tecnoempleo`. Se pueden seleccionar varias con
`--fuentes`; si se omite, se conserva JSON como valor predeterminado. `--ofertas` solo se
permite si se selecciona JSON:

```powershell
.\.venv\Scripts\python.exe -m scripts.main --fuentes json
.\.venv\Scripts\python.exe -m scripts.main --fuentes json,infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes json,tecnoempleo --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes tecnoempleo --confirm-run
```

InfoJobs y Tecnoempleo utilizan Actors de Apify que pueden generar cargos. Solo se ejecutan
cuando se seleccionan y se proporciona `--confirm-run`; registrar una fuente no la ejecuta.
JSON local no consume una plaza del límite de cinco conectores externos. `--source json` y
`--source apify-infojobs` continúan disponibles temporalmente para compatibilidad, pero no se
pueden combinar con `--fuentes`.

Tecnoempleo usa `blackfalcondata/tecnoempleo-scraper`. Su configuración se carga desde
`config/tecnoempleo.json`, si existe; de lo contrario se usa la plantilla
`config/tecnoempleo.example.json`. Copia la plantilla al archivo local para cambiar consulta,
provincia, categoría y opciones sin editar el adaptador. La validación limita esta primera versión
a un máximo de diez resultados por ejecución. La configuración personal está ignorada por Git.
En PowerShell se puede crear con `Copy-Item config/tecnoempleo.example.json config/tecnoempleo.json`.
El token Apify disponible para este proyecto tiene permisos restringidos a InfoJobs, así que
Tecnoempleo no podrá ejecutarse hasta que se autorice expresamente ese Actor en Apify.

`--configuracion` selecciona el archivo de preferencias, `--ofertas` selecciona el JSON de
entrada cuando JSON está entre las fuentes y `--almacenamiento` permite elegir el archivo de
historial persistente. Si se omite, se usa la ruta predeterminada del proyecto.

Las fuentes se ejecutan secuencialmente. Si una falla, el programa procesa y persiste las
ofertas válidas de las demás, muestra el error identificado por fuente y termina con código 1.
Si todas fallan, no inicia persistencia, filtrado ni exportación. Los resultados por fuente
incluyen estado, cantidad de ofertas y duración.

También se pueden combinar con una entrada JSON y una configuración concretas:

```powershell
.\.venv\Scripts\python.exe -m scripts.main `
  --ofertas "entrada\ofertas.json" `
  --configuracion "config\preferencias.json" `
  --excel-original "C:\ruta\libro_original.xlsx" `
  --excel-salida "salida\Seguimiento.xlsx"
```

Para usar InfoJobs mediante Apify, la ejecución requiere confirmación explícita con
`--confirm-run`; los argumentos Excel se añaden de la misma forma:

```powershell
.\.venv\Scripts\python.exe -m scripts.main `
  --source apify-infojobs --confirm-run `
  --excel-original "C:\ruta\libro_original.xlsx" `
  --excel-salida "salida\Seguimiento.xlsx"
```

La persistencia JSON se completa antes de exportar. Si falla la exportación, el programa informa
del error y conserva los datos ya persistidos. La carpeta `salida/` está excluida de Git.

## Interfaz web

La aplicación NiceGUI consulta el almacenamiento persistente y utiliza el servicio común
`scripts.servicios.busqueda.ejecutar_busqueda()` para iniciar búsquedas. Dashboard y Ofertas
muestran las ofertas guardadas y su clasificación según la configuración vigente. Fuentes muestra
los adaptadores realmente registrados; se seleccionan de forma independiente y solo se ejecutan
los marcados. La búsqueda se ejecuta en un hilo de I/O para mantener la interfaz disponible.

InfoJobs y Tecnoempleo mediante Apify pueden generar costes. Al seleccionar cualquiera, la interfaz
requiere confirmación explícita en un diálogo que informa del uso externo y de los posibles cargos.
Cancelar no llama a ninguna fuente. JSON local no requiere esa confirmación. La interfaz no modifica Excel salvo que
se conecten expresamente las rutas Excel al servicio; esta página no ofrece esa opción.

El modo normal no usa estadísticas ficticias. Si el almacenamiento aún no tiene ofertas, se muestra
un estado vacío. La vista de muestra solo aparece al elegir **Vista demo** (`/demo`) desde el
dashboard.

La aplicación escucha únicamente en `http://127.0.0.1:8080`, sin recarga automática:

```powershell
.\.venv\Scripts\python.exe app.py
```

`scripts/consultar_ofertas.py` lee el esquema persistente de ofertas sin modificarlo.
`scripts/historial_ejecuciones.py` guarda cada búsqueda terminada —también las parciales, fallidas
y las que no obtienen ofertas— en `data/historial_ejecuciones.json`. El panel Historial vuelve a
consultar ese archivo al abrirse, por lo que conserva las ejecuciones después de reiniciar la app.
El registro contiene conteos y resultados por fuente, no ofertas completas, notas personales ni
rutas de archivos. Las escrituras son atómicas; un historial corrupto no se sobrescribe.
`requirements.txt` fija NiceGUI 4.0.0.

### Explorador de ofertas

La página **Ofertas** lee exclusivamente las ofertas persistidas y calcula su clasificación automática
con la configuración vigente. Permite buscar por puesto, empresa, ubicación y requisitos, combinar
filtros por fuente, clasificación, modalidad y decisión personal, y ordenar por puntuación, fecha de
detección o empresa. Al seleccionar una fila se abre su ficha, con requisitos y enlace original
validado para abrir en otra pestaña.

Las decisiones (Sin revisar, Interesante, En seguimiento y Descartada) y las notas se guardan aparte
en `data/decisiones_personales.json`, no dentro del historial de detecciones. La identidad usa
`source` + `source_id`, con URL HTTP(S) normalizada como alternativa. El guardado es atómico; las
actualizaciones de ofertas no reemplazan el archivo de decisiones ni modifican sus anotaciones.

## Privacidad y seguridad

- Las credenciales se almacenarán localmente mediante variables de entorno.
- Los datos personales y candidaturas reales no se publicarán.
- Las fuentes de información deberán respetar sus condiciones de uso.
- El proyecto no realizará solicitudes de empleo automáticamente.

## Estado del proyecto

En desarrollo: construcción del MVP (Minimum Viable Product).

## Objetivo de futuro

Crear una herramienta reproducible que cualquier persona pueda configurar y utilizar para optimizar su búsqueda de empleo.

---

Proyecto personal de aprendizaje y automatización.
