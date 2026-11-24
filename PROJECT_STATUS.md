# Estado del proyecto — Job-Tracker-Madrid

Actualizado el 19 de noviembre de 2026. Este documento refleja el código y las comprobaciones locales; no acredita disponibilidad externa de Apify.

## Objetivo y entorno

Herramienta Python modular para detectar, normalizar, filtrar, deduplicar y organizar ofertas de empleo, manteniendo separadas las ofertas detectadas y las candidaturas enviadas. Entorno local: Windows, VS Code, Python 3.14 y `.venv/`.

Dependencias principales: `apify-client==3.5.1`, `python-dotenv==1.2.4` y `openpyxl==3.1.5`. La exportación Excel ya se puede solicitar desde el flujo principal.

## Arquitectura y funciones implementadas

- `scripts/importar_ofertas.py`: carga JSON y valida ofertas y URLs.
- `scripts/cargar_configuracion.py`: valida estrictamente listas, umbral de puntuación, experiencia y antigüedad de publicación.
- `scripts/fuentes/infojobs.py`: normaliza resultados InfoJobs y añade procedencia.
- `scripts/fuentes/tecnoempleo.py` y `scripts/fuentes/adaptador_tecnoempleo.py`: normalizan el esquema documentado de Tecnoempleo, validan campos y delegan la ejecución al cliente Apify.
- `scripts/fuentes/configuracion_tecnoempleo.py`: carga configuración de búsqueda propia, con una plantilla pública y un override local ignorado por Git; limita `maxResults` a 10.
- `scripts/perfil_busqueda.py`: carga y valida el perfil compartido desde `config/busqueda.json` o su plantilla, incluyendo ubicación, términos y límite por fuente (1–10).
- `scripts/fuentes/linkedin.py`, `configuracion_linkedin.py` y `adaptador_linkedin.py`: normaliza y ejecuta el Actor de LinkedIn con campos de procedencia; mantiene `workType` separado de modalidad y omite datos del recruiter.
- `scripts/fuentes/apify.py`: crea cliente, comprueba InfoJobs y ejecuta los Actors permitidos con límites y errores sanitizados.
- `scripts/fuentes/contratos.py`: define el contrato de adaptador, contexto y resultados por fuente.
- `scripts/fuentes/registro.py`: registra InfoJobs, Tecnoempleo, LinkedIn, Indeed y Spain Jobs con descripción y políticas de confirmación/coste; admite hasta cinco conectores externos más JSON local, que no consume cupo externo.
- `scripts/fuentes/entrada_json.py` y `scripts/fuentes/adaptador_infojobs.py`: adaptadores finos que reutilizan importador, ejecutor y normalizador.
- `scripts/fuentes/orquestador.py`: ejecuta secuencialmente solo las fuentes seleccionadas, mide duración y aísla fallos.
- `scripts/ejecutar_infojobs.py`: CLI independiente con confirmación explícita.
- `scripts/deduplicar_ofertas.py`: identifica duplicados confirmados y posibles sin fusionar estos últimos.
- `scripts/persistir_ofertas.py`: mantiene historial, fechas y procedencias en JSON con backup y escritura atómica.
- `scripts/filtrar_ofertas.py`: puntúa preferencias y aplica límites de experiencia y fecha publicada. Presenta `relevantes`, `descartadas` y `pendientes_revision`.
- `scripts/servicios/busqueda.py`: servicio independiente de CLI/UI que acepta fuentes, confirmación y rutas, reutiliza registro, orquestador, configuración, persistencia, filtro y exportador, y devuelve un `ResultadoBusqueda` estructurado. Sus dependencias se pueden sustituir en pruebas. No imprime ni llama a `sys.exit`.
- `scripts/main.py`: interfaz CLI ligera sobre el servicio. Mantiene JSON por defecto, `--fuentes`, los alias `--source`, `--confirm-run`, `--ofertas`, `--configuracion`, `--almacenamiento` y exportación Excel opcional. Presenta los resultados y conserva los códigos de salida previos.
- `scripts/consultar_ofertas.py`: consultas de solo lectura del almacenamiento persistente; devuelve ofertas con `first_seen_at`, `last_seen_at` y procedencias, y detecciones ordenadas por fecha. No escribe ni cambia el esquema.
- `scripts/historial_ejecuciones.py`: registra resúmenes de ejecuciones en `data/historial_ejecuciones.json`, con validación, identificadores únicos, orden temporal, bloqueo y reemplazo atómico. No conserva ofertas ni errores sin sanitizar.
- `scripts/decisiones_ofertas.py`: almacena decisiones y notas personales en un JSON independiente, con escritura atómica e identidad por fuente/ID o URL normalizada.
- `scripts/web/explorador_ofertas.py`: prepara filas reales, combina búsquedas y filtros, ordena resultados y valida enlaces externos.
- `app.py` y `scripts/web/`: interfaz NiceGUI 4.0.0 conectada al servicio de búsqueda y al almacenamiento. Las fuentes se seleccionan individualmente; los Actors facturables requieren confirmación explícita. Dashboard y Ofertas usan datos persistidos; el Historial lee las ejecuciones completas desde JSON, incluso después de reiniciar. Las notas/decisiones personales permanecen separadas. Vista demo solo en `/demo`. Escucha en `127.0.0.1:8080`, sin recarga automática.
- `scripts/exportar_excel.py`: exporta las categorías del filtrador a una hoja separada, conserva anotaciones personales y trabaja sobre una salida distinta del original con verificación, backup y reemplazo atómico.

Para que Excel reciba las fechas de detección autoritativas, `persistir_ofertas()` conserva sus claves de retorno actuales y añade `nuevas_ofertas_con_metadatos` y `ofertas_actualizadas_con_metadatos`, con `first_seen_at` y `last_seen_at`.

La antigüedad se calcula exclusivamente desde `published`, interpretando ISO 8601 con zona horaria y convirtiendo a UTC. `updated` no interviene. El límite `max_publication_age_days` descarta publicaciones que exceden el umbral. Un valor `null` desactiva ese descarte, pero una fecha ausente, inválida o sin zona permanece en revisión porque no puede verificarse como reciente. Las ofertas antiguas y pendientes se persisten antes de clasificarse.

En modo Apify, `main.py` muestra Run ID, estado y que el procesamiento está pendiente inmediatamente tras recibir una ejecución exitosa. Si normalización o persistencia falla, esa salida conserva el Run ID y el proceso termina con error.

## Ejecución

JSON, fuente predeterminada:

```powershell
.\.venv\Scripts\python.exe -m scripts.main
.\.venv\Scripts\python.exe -m scripts.main --ofertas ruta\ofertas.json --configuracion ruta\config.json
```

Interfaz web local (datos persistidos; demo explícita en `/demo`):

```powershell
.\.venv\Scripts\python.exe app.py
```

NiceGUI se configura para `http://127.0.0.1:8080`, con `reload=False`. La página Fuentes usa el registro real; el Explorador combina filtros acumulativos y guarda decisiones/notas en `data/decisiones_personales.json`. Las ejecuciones se guardan en `data/historial_ejecuciones.json`; el almacenamiento de ofertas conserva por separado las detecciones por oferta.

Selección multi-fuente (JSON, InfoJobs, Tecnoempleo, LinkedIn, Indeed y Spain Jobs están registrados; las cinco plazas externas son independientes de JSON):

```powershell
.\.venv\Scripts\python.exe -m scripts.main --fuentes json
.\.venv\Scripts\python.exe -m scripts.main --fuentes json,infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes json,tecnoempleo --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes linkedin --confirm-run
```

`--ofertas` solo se acepta cuando se incluye `json`. Por compatibilidad se mantienen
`--source json` y `--source apify-infojobs`; no se pueden combinar con `--fuentes`.
InfoJobs, Tecnoempleo, LinkedIn, Indeed y Spain Jobs requieren selección y `--confirm-run` antes de iniciar cualquier fuente de la orden.
La confirmación no se solicita ni se infiere por el hecho de que el adaptador esté registrado.
Las fuentes se ejecutan secuencialmente y cada resultado informa estado, cantidad y duración.

Excel se activa solo al proporcionar juntas las rutas del libro original y del archivo de salida:

```powershell
.\.venv\Scripts\python.exe -m scripts.main `
  --excel-original "C:\ruta\libro_original.xlsx" `
  --excel-salida "salida\Seguimiento.xlsx"
```

Los argumentos se pueden combinar con `--source apify-infojobs --confirm-run`. El original no se modifica; una salida existente recibe backup antes de actualizarse. La integración se probó con libros ficticios temporales, no con el Excel personal.

Los Actors requieren confirmación explícita. El comando legado independiente de InfoJobs conserva su límite de cinco; el perfil común limita el pipeline a diez resultados por fuente:

```powershell
.\.venv\Scripts\python.exe -m scripts.main --source apify-infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes tecnoempleo --confirm-run
```

Sin `--confirm-run` no se crea el cliente ni se contacta con Apify. Las pruebas usan mocks y no ejecutan Actors.

## Configuración y privacidad

`config/config.example.json` es la plantilla publicable e incluye `max_experience_years: 2` y `max_publication_age_days: 7`. `config/config.json` es la configuración local ignorada por Git; contiene también el nuevo límite de antigüedad. `max_publication_age_days` y `max_experience_years` aceptan enteros no negativos o `null`.

La configuración de opciones específicas de Tecnoempleo es independiente de los filtros generales y del perfil común. Su plantilla se publica; `config/tecnoempleo.json` queda ignorado. `maxResults` procede del perfil común y se limita a 1–10.

`.env.example` es plantilla sin credenciales; `.env` es local e ignorado. Nunca mostrar sus valores. El almacenamiento vive en `data/ofertas_detectadas.json` y sus backups en `backups/`; ambos deben permanecer fuera de Git.

Actor interno: `HlGZYxGXm8F3553Ji`. Actor Store: `igolaizola/infojobs-scraper`. El cliente usa el ID interno. No se ha iniciado una ejecución durante esta revisión.

Los cinco ejecutores Apify separan `ACTOR_ID` interno (usado en `client.actor(...)`) de `ACTOR_STORE_ID` público (documentación y procedencia): InfoJobs `HlGZYxGXm8F3553Ji` / `igolaizola/infojobs-scraper`; Tecnoempleo `KRyguh0t4MhZMUGTQ` / `blackfalcondata/tecnoempleo-scraper`; LinkedIn `hKByXkMQaC5Qt9UMN` / `curious_coder/linkedin-jobs-scraper`; Indeed `BIeK7ZcYUrdxDgOEQ` / `kaix/indeed-scraper`; Spain Jobs `pkRL2Qjbb12CMnyBX` / `bibian/spain-jobs-scraper`. Los adaptadores y normalizadores conservan los Store IDs públicos en los metadatos de procedencia. Esta actualización no cambia permisos ni confirma el estado actual del token.

Tecnoempleo usa `blackfalcondata/tecnoempleo-scraper`, con cobro por ejecución y resultado. El normalizador conserva el esquema estructurado de salario; `descriptionText`/`description` se expone como `requirements` y las tecnologías se copian solo del array estructurado. La búsqueda inicial apunta a Madrid y soporte IT/sistemas con un máximo de diez resultados. No se ejecutó el Actor. El token existente está restringido a InfoJobs, así que Tecnoempleo necesitará autorización explícita antes de poder ejecutarse.

Perfil comun: `config/busqueda.json` (ignorado por Git), con plantilla `config/busqueda.example.json`. Incluye ubicacion, palabras clave y limite total por fuente de 1-10. LinkedIn esta registrado con ID `linkedin` y Actor `curious_coder/linkedin-jobs-scraper`. Envia el primer termino como `keywords`, traduce `datePosted` a `past24Hours`, `pastWeek` o `pastMonth`, y envia `limitPerSource` igual a `max_items`; AI search esta habilitado por defecto y `under10Applicants` es opcional. Los terminos posteriores ya no se aplican como filtros independientes de titulo; `titleInclude`, `titleExclude` y `easyApply` no se envian. El normalizador adapta `link`, `postedAt`, `descriptionText`, `employmentType`, `salaryInfo` y `applicantsCount` al contrato comun. El limite local actual es una oferta. La configuracion especifica esta en `config/linkedin.example.json`, y el override `config/linkedin.json` tambien se ignora. El nuevo Actor no se ha validado mediante una ejecucion real; los tipos efectivos de salida siguen pendientes de confirmacion.

InfoJobs documenta una sola `query` y no documenta OR; el adaptador usa el primer término del perfil en una ejecución. Tecnoempleo documenta `startUrls` como varias tareas de búsqueda dentro del mismo run, fusionadas y deduplicadas; se forman URL con `te` y `prov` desde las cinco frases y se aplica un `maxResults` total. LinkedIn usa el primer término con el Actor `curious_coder/linkedin-jobs-scraper`; no admite los filtros de título anteriores y no se ejecutó durante esta actualización. Ninguna fuente se ejecuta por cada palabra clave. Todos los Actors requieren selección y confirmación explícitas. Antes de una ejecución real habrá que confirmar permisos y validar el comportamiento y el esquema efectivo de salida del nuevo Actor.

## Pruebas y estado Git

Ejecutar desde PowerShell:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Última suite completa: 327 pruebas aprobadas con `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. Las pruebas de fuentes externas usan mocks; no se ejecutó Apify.

Último commit observado antes de la integración del orquestador: `852dc03 feat: add configurable experience filtering`. Los cambios actuales no se han confirmado. `config/config.json` está excluido de Git y se actualizó localmente sin mostrar sus valores.

## Pendiente

1. Validar una extracción real solo con confirmación explícita y revisar sus resultados.
2. Probar deduplicación entre ejecuciones y fuentes con almacenamiento temporal.
3. Si se desea validar con un libro real, hacerlo posteriormente sobre una copia de trabajo indicada por el usuario; esta implementación se verificó solo con libros ficticios y temporales.
4. Añadir cupo actual de cinco conectores externos mediante adaptadores independientes y fuentes autorizadas.
5. Revisar y, si se autoriza, ampliar el alcance del token Apify para Tecnoempleo; nunca cambiar permisos automáticamente.
6. Validar la relevancia de la consulta inicial de Tecnoempleo con una ejecución aprobada, porque su semántica aún no se verificó en vivo.
7. Probar visualmente el Explorador y el historial persistente con ejecuciones de prueba.
8. Completar documentación de instalación y preparar publicación segura en GitHub.

## Instrucciones para nuevas conversaciones

Leer primero `AGENTS.md` y este archivo; revisar `git status` y `git log`, verificar interfaces y ejecutar pruebas antes de cambiar código. Trabajar paso a paso, proteger archivos locales y secretos. No ejecutar Actors sin confirmación explícita.

## Indeed (incorporación actual)

Indeed quedó registrado como cuarto conector externo, antes de incorporar Spain Jobs; JSON no consume plaza externa. Los módulos `adaptador_indeed.py`, `indeed.py` y `configuracion_indeed.py` cargan el perfil común y una plantilla independiente `config/indeed.example.json`. El archivo local opcional `config/indeed.json` está excluido de Git. El adaptador compone una sola consulta avanzada OR de títulos, limita el run y el dataset al máximo del perfil (hasta diez), requiere `--confirm-run`, delega ejecución/errores al cliente Apify compartido y normaliza con validación del contrato común. El registro dinámico hace que CLI y NiceGUI descubran Indeed sin ramas específicas de interfaz.

El Actor configurado es `kaix/indeed-scraper`. La documentación del proveedor publica precio por resultado y pueden añadirse consumo de plataforma/proxy. No se ejecutó el Actor ni se hicieron llamadas API; el token actual puede no tener acceso y no se cambiaron credenciales ni permisos. Las pruebas usan fixtures ficticios y mocks. Suite completa tras la incorporación: 327 pruebas aprobadas.

## Spain Jobs Scraper (quinta fuente externa)

El registro incorpora `spain_jobs` después de InfoJobs, Tecnoempleo, LinkedIn e Indeed. JSON sigue siendo auxiliar y no cuenta dentro de las cinco plazas externas. El Actor es `bibian~spain-jobs-scraper`, un único conector que consulta Infoempleo, Empléate, Trabajos.com y Ticjob. La configuración está separada en plantilla y override local; el archivo `config/spain_jobs.json` está ignorado por Git. El término se entrega como un solo string (`soporte N1` inicialmente), `onlyNew` permanece false y el límite efectivo se toma de `perfil["max_results_per_source"]`, aplicándose tanto a `maxItems` del Actor como a `max_items` del ejecutor. El perfil local actual establece 1; el `maxItems: 10` que conserva `config/spain_jobs.json` no determina el límite de ejecución. La UI NiceGUI y el CLI lo descubren desde el registro y exigen confirmación común; el historial recibe el resultado por su formato genérico.

El normalizador conserva `source` (dominio del portal), `sourceId`, el ID compuesto, fechas ISO y campos salariales; URL y campos obligatorios se validan. `remote` solo se convierte para `remote`, `hybrid` y `onsite`; `unknown` se omite. Si Empléate no publica empresa y marca confidencialidad, se usa `Empresa no publicada` y se guarda el indicador. `validThrough` se conserva como dato de origen, sin interpretarlo como caducidad.

El Actor es comunitario, con poco uso y reciente; no se considera probado en producción. Su precio publicado parte de 0,96 USD por 1.000 anuncios. No se ejecutó ni se consumieron créditos. El ID interno confirmado desde Apify Console está en la tabla anterior y es el que utiliza el ejecutor; el Store ID permanece como referencia pública. No se modificaron permisos. Quedan registradas las cinco plazas externas; añadir otro portal requerirá sustituir o reconfigurar una plaza.

Suite completa tras esta incorporación: 327 pruebas aprobadas.
