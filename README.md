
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

Las fuentes implementadas son `json` e `infojobs`. Se pueden seleccionar varias con
`--fuentes`; si se omite, se conserva JSON como valor predeterminado. `--ofertas` solo se
permite si se selecciona JSON:

```powershell
.\.venv\Scripts\python.exe -m scripts.main --fuentes json
.\.venv\Scripts\python.exe -m scripts.main --fuentes json,infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes infojobs --confirm-run
```

InfoJobs utiliza un Actor de Apify que puede generar cargos. Solo se ejecuta al seleccionarlo
y proporcionar `--confirm-run`; registrar una fuente no la ejecuta. `--source json` y
`--source apify-infojobs` continúan disponibles temporalmente para compatibilidad, pero no se
pueden combinar con `--fuentes`.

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
