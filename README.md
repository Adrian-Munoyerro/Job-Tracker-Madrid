
# Job-Tracker-Madrid

**Personal Job Search Automation Tool**

Herramienta desarrollada en Python para automatizar la recopilación, organización y seguimiento de ofertas de empleo.

## Objetivo

Reducir el tiempo dedicado a buscar y organizar ofertas laborales mediante la automatización de tareas repetitivas.

El proyecto nace de una necesidad real: optimizar mi propia búsqueda de empleo en el sector IT.

## Funcionalidades disponibles

- Importación y validación de ofertas desde JSON. La fuente JSON usa `entrada/ofertas_demo.json` si no se indica otro archivo.
- Conectores registrados para InfoJobs, Tecnoempleo, LinkedIn, Indeed y Spain Jobs mediante Apify.
- Normalización y validación de ofertas, con procedencia de su fuente.
- Puntuación por preferencias y filtros de experiencia y antigüedad. Las fechas `YYYY-MM-DD` se comparan por días de calendario; los timestamps con zona horaria se comparan en UTC.
- Deduplicación, almacenamiento persistente en JSON, historial de ejecuciones y decisiones/notas personales separadas.
- Interfaz NiceGUI local para consultar ofertas y ejecuciones, seleccionar fuentes y usar una vista demo explícita.
- Exportación opcional a Excel en un archivo de salida separado, con backup y verificación.

Las fuentes externas requieren selección y confirmación explícitas. Sus ejecuciones pueden generar cargos; los permisos y el acceso efectivo dependen de la cuenta Apify y no se verifican por el registro local.

### Validaciones pendientes

- Revisar la relevancia de la consulta inicial de Tecnoempleo en una ejecución autorizada.
- Completar pruebas visuales de la interfaz y validar la exportación sobre una copia de un libro real antes de usarla con datos personales.
- Completar el empaquetado y la documentación de publicación del proyecto.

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
`scripts/servicios/busqueda.py` coordina el caso de uso sin depender de una interfaz: carga la
configuración, ejecuta las fuentes solicitadas, persiste una vez, filtra y exporta si se pide.
Devuelve un `ResultadoBusqueda` estructurado; la CLI (`scripts/main.py`) y la interfaz web consumen
ese servicio. La exportación Excel está aislada en `scripts/exportar_excel.py`.

`app.py` inicia NiceGUI y `scripts/web/app.py` registra las páginas: Dashboard (`/`), demostración
ficticia (`/demo`), Ofertas (`/ofertas`), Fuentes (`/fuentes`) e Historial (`/historial`). Dashboard
y Ofertas muestran datos persistidos; Fuentes permite elegir adaptadores individualmente; Historial
muestra ejecuciones guardadas. El Explorador combina búsqueda y filtros y permite guardar decisiones
y notas personales por separado. La aplicación escucha en `127.0.0.1:8080` sin recarga automática.

## Instalación

Requisitos: Python 3.14. Los lanzadores crean `.venv` e instalan o actualizan dependencias cuando
el entorno no existe, cambian las versiones fijadas en `requirements.txt` o falta algún paquete.
Guardan una huella local dentro de `.venv` para omitir esa comprobación de instalación en los
arranques posteriores. La primera instalación requiere conexión a los índices de paquetes Python.

En Windows 10/11, ejecuta `Iniciar_Job_Tracker.bat` mediante doble clic. También puedes preparar
el entorno manualmente desde PowerShell:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Las plantillas `config/config.example.json`, `config/busqueda.example.json` y las plantillas por
fuente se usan automáticamente cuando no existen sus overrides locales. Para ejecutar fuentes de
Apify, introduce el token en **Fuentes → Credencial de Apify**. La aplicación lo guarda en el
almacén seguro nativo del sistema; después de guardarlo, el campo se limpia y la interfaz solo
muestra si existe una credencial y su origen. No se escribe automáticamente el token en archivos.
Las instalaciones existentes siguen admitiendo `APIFY_TOKEN` del entorno y el `.env` legado,
ambos excluidos de Git. JSON local no necesita token.

En Linux, instala Python 3.14 y el módulo `venv` de la distribución (en algunas distribuciones
se instala por separado como `python3.14-venv`), marca el lanzador como ejecutable una vez y
ejecútalo desde la terminal:

```bash
chmod +x iniciar_job_tracker.sh
./iniciar_job_tracker.sh
```

En macOS, instala Python 3.14, marca el comando como ejecutable una vez y ábrelo desde Finder o
Terminal:

```bash
chmod +x Iniciar_Job_Tracker.command
./Iniciar_Job_Tracker.command
```

Los lanzadores mantienen la salida visible; `Ctrl+C` detiene la aplicación. NiceGUI abre el
navegador cuando el servidor local está preparado y escucha solo en `127.0.0.1:8080`. El entorno
debe poder crear venvs e instalar los paquetes fijados. Linux necesita además un almacén de
credenciales compatible (Secret Service o KWallet) para guardar un token desde la UI; esos
servicios y dependencias del sistema pueden requerir instalación/configuración propia. En Windows
y macOS se usan los almacenes nativos del sistema.

Para iniciar la CLI con la entrada JSON de ejemplo o la interfaz local:

```powershell
.\.venv\Scripts\python.exe -m scripts.main
.\.venv\Scripts\python.exe app.py
```

La primera orden usa `entrada/ofertas_demo.json` por defecto. La segunda inicia la interfaz en
`http://127.0.0.1:8080`. Para ejecutar fuentes Apify, selecciónalas con `--fuentes` y añade
`--confirm-run`; la interfaz web también solicita confirmación antes de iniciar fuentes externas.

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

Las fuentes implementadas son `json`, `infojobs`, `tecnoempleo`, `linkedin`, `indeed` y `spain_jobs`. Se pueden seleccionar varias con
`--fuentes`; si se omite, se conserva JSON como valor predeterminado. `--ofertas` solo se
permite si se selecciona JSON:

```powershell
.\.venv\Scripts\python.exe -m scripts.main --fuentes json
.\.venv\Scripts\python.exe -m scripts.main --fuentes json,infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes json,tecnoempleo --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes tecnoempleo --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes linkedin --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes indeed --confirm-run
```

InfoJobs, Tecnoempleo, LinkedIn, Indeed y Spain Jobs utilizan Actors de Apify que pueden generar cargos. Solo se ejecutan
cuando se seleccionan y se proporciona `--confirm-run`; registrar una fuente no la ejecuta.
JSON local no consume una plaza del límite de cinco conectores externos. `--source json` y
`--source apify-infojobs` continúan disponibles temporalmente para compatibilidad, pero no se
pueden combinar con `--fuentes`.

Tecnoempleo usa `blackfalcondata/tecnoempleo-scraper`. `config/tecnoempleo.example.json` contiene
solo opciones propias del proveedor; la ubicación, el término de búsqueda y el máximo se toman del
perfil común. Las opciones locales de Tecnoempleo se guardan en `config/tecnoempleo.json`, ignorado
por Git. El proyecto no consulta ni cambia permisos de Apify. Comprueba en Apify Console los
permisos necesarios para cada Actor antes de ejecutarlo; su estado no se deduce de que esté registrado.

### Identificadores Apify

Las llamadas de ejecución usan los IDs internos confirmados en Apify Console; los Store IDs se
reservan para documentación y procedencia. JSON no utiliza Apify:

| Fuente | ACTOR_ID interno | ACTOR_STORE_ID público |
| --- | --- | --- |
| InfoJobs | `HlGZYxGXm8F3553Ji` | `igolaizola/infojobs-scraper` |
| Tecnoempleo | `KRyguh0t4MhZMUGTQ` | `blackfalcondata/tecnoempleo-scraper` |
| LinkedIn | `hKByXkMQaC5Qt9UMN` | `curious_coder/linkedin-jobs-scraper` |
| Indeed | `BIeK7ZcYUrdxDgOEQ` | `kaix/indeed-scraper` |
| Spain Jobs | `pkRL2Qjbb12CMnyBX` | `bibian/spain-jobs-scraper` |

La asignación de IDs no cambia los permisos del token. Verifica y limita manualmente los permisos
por Actor en Apify Console antes de ejecutar las fuentes externas correspondientes.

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

### Perfil de búsqueda común y LinkedIn

Las fuentes externas comparten `config/busqueda.json`; la plantilla publicable es
`config/busqueda.example.json`. Si el archivo local no existe, se carga el ejemplo. Puede
editarse para cambiar ubicación, palabras clave y límite global por fuente (1–10), sin repetir
listas en las configuraciones de cada Actor. JSON continúa como entrada auxiliar independiente.

LinkedIn se selecciona con ID estable `linkedin` y requiere `--confirm-run`. Usa el Actor
`curious_coder/linkedin-jobs-scraper` (ID interno `hKByXkMQaC5Qt9UMN`). Su configuración específica
opcional está en `config/linkedin.example.json`; `config/linkedin.json` queda excluido de Git. El
adaptador envía el primer término del perfil como `keywords`, la ubicación, `datePosted` traducido,
`limitPerSource` y `autoConvertToAiSearch` (por defecto `true`). `r86400`, `r604800` y `r2592000`
se traducen a `past24Hours`, `pastWeek` y `pastMonth`. El máximo coincide con
`max_results_per_source` y con `max_items`; el perfil actual limita a una oferta. Los términos
adicionales ya no se aplican como filtros independientes de título. El Actor no documenta
`titleInclude`, `titleExclude` ni `easyApply`, que no se envían. `under10Applicants` se conserva
cuando está configurado. La salida adapta `link`, `postedAt`, `descriptionText`, `employmentType`,
`salaryInfo` y `applicantsCount` al contrato común. Se ha comunicado una ejecución real satisfactoria:
una oferta obtenida y normalizada, una nueva importada, cuatro peticiones y cero fallidas. En esa
ejecución se configuró `maxTotalChargeUsd=0.003` como tope máximo de gasto; ese límite no indica que
se cobrara dicho importe ni cuál fue el coste final. La observación confirma esa ejecución y no garantiza
que todos los resultados futuros tengan los mismos valores o tipos.

InfoJobs documenta un único campo `query` y no documenta operadores OR, por lo que usa el primer
término del perfil, ubicación y límite en una sola ejecución. Tecnoempleo documenta `startUrls`:
cada URL es una tarea de búsqueda dentro del mismo run y el Actor fusiona/deduplica los resultados.
El adaptador genera una URL documentada por cada frase usando los parámetros `te` y `prov`, y
mantiene `maxResults` como límite total del run. LinkedIn usa el primer término del perfil;
el Actor nuevo no ofrece filtros independientes de título. No se lanzan ejecuciones por cada palabra clave.
La plantilla Tecnoempleo conserva solo opciones propias del proveedor; los términos,
ubicación y máximo se toman del perfil común.

Para seleccionar las cinco fuentes externas:

```powershell
.\.venv\Scripts\python.exe -m scripts.main --fuentes infojobs,tecnoempleo,linkedin,indeed,spain_jobs --confirm-run
```

El proyecto no comprueba ni modifica permisos de la cuenta Apify. La ejecución real satisfactoria
comunicada para LinkedIn no demuestra el estado actual de permisos de los demás Actors; compruébalo
en Apify Console antes de seleccionarlos.

## Interfaz web

La aplicación NiceGUI consulta el almacenamiento persistente y utiliza el servicio común
`scripts.servicios.busqueda.ejecutar_busqueda()` para iniciar búsquedas. Dashboard y Ofertas
muestran las ofertas guardadas y su clasificación según la configuración vigente. Fuentes muestra
los adaptadores realmente registrados; se seleccionan de forma independiente y solo se ejecutan
los marcados. La búsqueda se ejecuta en un hilo de I/O para mantener la interfaz disponible.
Cuando una fuente falla, la interfaz muestra el error y escribe inmediatamente en `stderr` un
diagnóstico técnico con fuente, fase, tipo de excepción y, si están disponibles, código HTTP,
estado del Actor y Run ID. Ese registro excluye mensajes de excepción, credenciales, cabeceras,
cuerpos HTTP y entradas de búsqueda; el historial persistente conserva su error genérico.

InfoJobs, Tecnoempleo, LinkedIn, Indeed y Spain Jobs mediante Apify pueden generar costes. Al seleccionar cualquiera, la interfaz
requiere confirmación explícita en un diálogo que informa del uso externo y de los posibles cargos.
Cancelar no llama a ninguna fuente. JSON local no requiere esa confirmación.

En **Fuentes** se configuran las rutas del libro original (solo lectura) y de la copia de trabajo
Excel. Al guardar una decisión, estado de candidatura o nota en la ficha de una oferta, la
aplicación escribe primero `data/decisiones_personales.json` y luego sincroniza el almacenamiento
persistente completo hacia la copia mediante el exportador existente. También se sincroniza después
de cada búsqueda que termina con persistencia correcta, si las rutas están configuradas. Si Excel no está configurado
o falla (por ejemplo, porque la copia está abierta), los cambios JSON se conservan, se marca la
sincronización como pendiente y se puede reintentar desde la ficha. Los mensajes no incluyen rutas
ni errores internos; una salida existente recibe backup antes del reemplazo.

Las rutas se guardan en `config/excel.json`, excluido de Git. La plantilla publicable
`config/excel.example.json` no contiene rutas personales. Las rutas relativas se resuelven desde la
raíz del proyecto; deja ambas vacías para desactivar la sincronización. El original y la salida
deben ser rutas distintas y el original nunca se modifica. Para estado de candidatura y notas, la
ficha permite elegir explícitamente `preserve`, `set` o `clear`: un campo vacío por sí solo conserva
Excel y solo `clear` borra la celda. En registros antiguos sin intención guardada, el valor vacío se
interpreta como `preserve` y el no vacío como `set`. La UI indica cuántos campos se conservaron.
Las sincronizaciones repetidas actualizan la fila por la identidad existente.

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

Las decisiones (Sin revisar, Interesante, En seguimiento y Descartada), el estado de candidatura y
las notas se guardan aparte en `data/decisiones_personales.json`, no dentro del historial de
detecciones. Una candidatura solo pasa a enviada cuando el usuario selecciona expresamente ese
estado. La identidad usa
`source` + `source_id`, con URL HTTP(S) normalizada como alternativa. El guardado es atómico; las
actualizaciones de ofertas no reemplazan el archivo de decisiones ni modifican sus anotaciones.
La sincronización Excel es unidireccional (JSON hacia la copia): Excel sirve como libro de consulta
y seguimiento, no como segundo origen de escritura. Al migrar la antigua columna `Estado personal`,
sus valores se conservan en `Estado personal anterior (sin clasificar)`; el programa no los interpreta
automáticamente como estados de candidatura. Las notas históricas también se mantienen.

## Privacidad y seguridad

- Las credenciales nuevas se almacenan localmente mediante el almacén nativo del sistema: Windows
  Credential Manager, macOS Keychain o, en Linux, Secret Service/KWallet.
- Precedencia de autenticación: variable de entorno `APIFY_TOKEN`, almacén seguro del sistema y,
  por último, valor heredado en `.env`. La UI puede gestionar solo la entrada del almacén seguro;
  no elimina variables de entorno ni modifica `.env`.
- Si no hay un backend nativo seguro, la aplicación rechaza guardar el token en keyring y no usa
  almacenamiento de texto plano como alternativa. En Linux puede ser necesario instalar/configurar
  Secret Service o KWallet en el escritorio; entornos headless pueden no tener un almacén disponible.
- Los datos personales y candidaturas reales no se publicarán.
- Las fuentes de información deberán respetar sus condiciones de uso.
- El proyecto no realizará solicitudes de empleo automáticamente.

## Estado del proyecto

En desarrollo: construcción del MVP (Minimum Viable Product).

## Objetivo de futuro

Crear una herramienta reproducible que cualquier persona pueda configurar y utilizar para optimizar su búsqueda de empleo.

---

Proyecto personal de aprendizaje y automatización.

### Indeed

Indeed se registra con el ID `indeed` y utiliza exclusivamente el Actor [`kaix/indeed-scraper`](https://apify.com/kaix/indeed-scraper). Ejemplo de ejecución, que requiere confirmación explícita y puede generar cargos:

```powershell
.\.venv\Scripts\python.exe -m scripts.main --fuentes indeed --confirm-run
```

La consulta avanzada `title:("..." or "...")` se construye a partir de las palabras clave del perfil común en un único run; ubicación y máximo también proceden de ese perfil. `config/indeed.example.json` contiene las opciones específicas del proveedor (España, siete días, orden por fecha, modo básico, radio de 25 km y proxy Apify activado). `config/indeed.json` permite un override local y está excluido de Git. El máximo de diez resultados es global por ejecución.

La documentación del Actor indica un precio por resultado; el coste final puede incluir además el consumo de plataforma y el proxy. Revisa la [página del Actor](https://apify.com/kaix/indeed-scraper) antes de autorizar una ejecución. El adaptador mapea solo campos estructurados y conserva los detalles salariales sin inferir modalidad cuando el resultado no la especifica.

### Spain Jobs Scraper (cinco fuentes externas)

Spain Jobs Scraper se selecciona con el ID `spain_jobs` y usa exclusivamente el Actor `bibian~spain-jobs-scraper` mediante Apify. Se solicita desde CLI con confirmación explícita:

```powershell
.\.venv\Scripts\python.exe -m scripts.main --fuentes spain_jobs --confirm-run
```

NiceGUI lo muestra automáticamente en **Fuentes**; al seleccionarlo, su confirmación genérica de servicio externo debe aceptarse antes de iniciar. La configuración de búsqueda está en `config/spain_jobs.example.json`; `config/spain_jobs.json` es el override local ignorado por Git. El término inicial (`soporte N1`) es un único texto editable; el Actor no documenta una búsqueda OR o varias consultas equivalentes. No se generan cuatro ejecuciones por portal. El límite efectivo procede de `max_results_per_source` en el perfil común: actualmente es 1, por lo que el Actor recibe `maxItems=1` y el ejecutor usa `max_items=1`. Aunque `config/spain_jobs.json` conserva `maxItems=10`, ese valor local no determina el límite efectivo. La deduplicación interna del Actor no sustituye la persistencia y deduplicación del proyecto; se conserva el dominio de origen de cada anuncio.

Durante el desarrollo se realizó una ejecución real satisfactoria de Spain Jobs. Esa validación histórica no garantiza que el servicio esté disponible actualmente ni valida el resto de las fuentes; la primera ejecución controlada del conjunto actual de fuentes sigue pendiente. Su ID interno y Store ID están documentados en la tabla anterior. La actualización de identificadores no cambia permisos ni implica que el token ya esté autorizado.
