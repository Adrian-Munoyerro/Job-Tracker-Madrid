# Estado del proyecto — Job-Tracker-Madrid

Actualizado el 26 de noviembre de 2026. Este documento registra la primera ejecución integral real comunicada y comprobada en la aplicación y la terminal; no acredita disponibilidad externa futura ni el estado actual de la cuenta Apify.

## Objetivo y entorno

Herramienta Python modular para detectar, normalizar, filtrar, deduplicar y organizar ofertas de empleo, manteniendo separadas las ofertas detectadas y las candidaturas enviadas. Entorno: Windows 10/11, Linux o macOS, Python 3.14 y `.venv/`.

Dependencias principales: `apify-client==3.5.1`, `python-dotenv==1.2.4`, `keyring==25.7.0` y `openpyxl==3.1.5`. La exportación Excel ya se puede solicitar desde el flujo principal.

## Arquitectura y funciones implementadas

- `scripts/importar_ofertas.py`: carga JSON y valida ofertas y URLs.
- `scripts/cargar_configuracion.py`: valida estrictamente listas, umbral de puntuación, experiencia y antigüedad de publicación.
- `scripts/fuentes/infojobs.py`: normaliza resultados InfoJobs y añade procedencia.
- `scripts/fuentes/tecnoempleo.py` y `scripts/fuentes/adaptador_tecnoempleo.py`: normalizan el esquema documentado de Tecnoempleo, validan campos y delegan la ejecución al cliente Apify.
- `scripts/fuentes/configuracion_tecnoempleo.py`: carga configuración de búsqueda propia, con una plantilla pública y un override local ignorado por Git; limita `maxResults` a 10.
- `scripts/perfil_busqueda.py`: carga y valida el perfil compartido desde `config/busqueda.json` o su plantilla. La página Fuentes permite seleccionar y guardar 5 o 10 resultados por fuente; el perfil conserva validación compatible con valores de 1 a 10. La selección se transmite por el servicio y contexto compartido a los cinco adaptadores, que mantienen la traducción de sus parámetros propios.
- `scripts/fuentes/linkedin.py`, `configuracion_linkedin.py` y `adaptador_linkedin.py`: normaliza el esquema y conserva la procedencia; el adaptador delega la ejecución en `scripts/fuentes/apify.py`, que invoca el ID interno `hKByXkMQaC5Qt9UMN` correspondiente al Store ID `curious_coder/linkedin-jobs-scraper`. Extrae solo requisitos explícitos e inequívocos de experiencia mínima desde la descripción; no infiere modalidad.
- `scripts/fuentes/apify.py`: crea cliente, comprueba InfoJobs y ejecuta los Actors permitidos con límites y errores sanitizados.
- `scripts/credenciales_apify.py`: resuelve `APIFY_TOKEN` con precedencia variable de entorno, almacén nativo del sistema y `.env` heredado; solo acepta backends Windows Credential Manager, macOS Keychain, Linux Secret Service o KWallet. La UI recibe estado/origen sin el token. Si el backend nativo falta o falla, no se guarda en texto plano.
- `README.md` documenta cómo crear un token personal en Apify y guardarlo desde Fuentes, sin depender de Codex u otra IA. `LICENSE` incorpora la licencia MIT, con copyright de 2026.
- `Iniciar_Job_Tracker.bat`, `iniciar_job_tracker.sh` y `Iniciar_Job_Tracker.command`: lanzadores locales que detectan su raíz, requieren Python 3.14, crean `.venv` cuando falta y verifican la huella/versiones de `requirements.txt` para instalar solo cuando sea necesario. Inician la app sin búsquedas automáticas.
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
- `scripts/configuracion_excel.py`: guarda localmente las rutas original/salida; `config/excel.json` está excluido de Git y las rutas relativas se interpretan desde la raíz.
- `scripts/sincronizar_excel.py`: exporta el conjunto persistido con estado de candidatura, decisión y notas desde el JSON; fallos de Excel conservan el JSON y dejan un indicador de reintento sin almacenar errores sensibles.
- `scripts/web/explorador_ofertas.py`: prepara filas reales, combina búsquedas y filtros, ordena resultados y valida enlaces externos.
- `app.py` y `scripts/web/`: interfaz NiceGUI 4.0.0 conectada al servicio de búsqueda y al almacenamiento. Las fuentes se seleccionan individualmente; los Actors facturables requieren confirmación explícita. Dashboard y Ofertas usan datos persistidos; el Historial lee las ejecuciones completas desde JSON, incluso después de reiniciar. Las notas/decisiones personales permanecen separadas. Vista demo solo en `/demo`. Escucha en `127.0.0.1:8080`, sin recarga automática.
- `scripts/exportar_excel.py`: exporta las categorías a una hoja separada, aplica intenciones `preserve`/`set`/`clear` a estado de candidatura y notas, crea backups y verifica/reemplaza atómicamente la salida sin escribir sobre el original. Al migrar la antigua columna `Estado personal`, archiva sus valores como `Estado personal anterior (sin clasificar)` sin inferir su significado.

Para que Excel reciba las fechas de detección autoritativas, `persistir_ofertas()` conserva sus claves de retorno actuales y añade `nuevas_ofertas_con_metadatos` y `ofertas_actualizadas_con_metadatos`, con `first_seen_at` y `last_seen_at`.

NiceGUI es la interfaz principal de gestión. En Fuentes se configuran las rutas del libro original y de la copia de trabajo. Tras búsquedas persistidas y al cambiar una decisión, estado de candidatura o nota, se sincroniza el almacenamiento de ofertas mediante `scripts/sincronizar_excel.py`; al editar datos personales, JSON se guarda antes que Excel. Los fallos de Excel no revierten JSON: se conserva `excel_sync_pending` y la ficha permite reintentar. Para estado de candidatura y notas se registra la intención `preserve`, `set` o `clear`; un campo vacío por sí solo nunca ordena borrar. Los registros anteriores sin intención se interpretan conservadoramente (vacío como `preserve`, no vacío como `set`). Excel sigue siendo una copia de consulta unidireccional y las sincronizaciones repetidas actualizan filas sin duplicarlas.

Las rutas se guardan en `config/excel.json` (ignorado por Git), basado en la plantilla vacía `config/excel.example.json`. No hay una ruta personal predeterminada. Las rutas relativas parten de la raíz del proyecto y original/salida deben ser distintos. El original se usa solo como fuente de copia. La hoja de salida con el esquema previo conserva su antigua columna `Estado personal` como `Estado personal anterior (sin clasificar)` y deja vacío el nuevo estado de candidatura; no se infiere el significado de anotaciones históricas.

La antigüedad se calcula exclusivamente desde `published`; `updated` no interviene. Los timestamps ISO 8601 con zona se convierten a UTC y se comparan por duración. Las fechas ISO `YYYY-MM-DD`, que no incluyen hora ni zona, se comparan por días de calendario: con un límite de siete días, se admite una fecha de hace exactamente siete días y se descarta una de hace ocho. El límite `max_publication_age_days` descarta publicaciones que exceden el umbral. Un valor `null` desactiva ese descarte, pero una fecha ausente, inválida o un timestamp sin zona permanece en revisión. Las ofertas antiguas y pendientes se persisten antes de clasificarse.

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

Los Actors requieren confirmación explícita. El comando legado independiente de InfoJobs conserva su límite de cinco; el perfil común usa 5 resultados predeterminados por fuente y permite configurar entre 1 y 10:

```powershell
.\.venv\Scripts\python.exe -m scripts.main --source apify-infojobs --confirm-run
.\.venv\Scripts\python.exe -m scripts.main --fuentes tecnoempleo --confirm-run
```

Sin `--confirm-run` no se crea el cliente ni se contacta con Apify. Las pruebas usan mocks y no ejecutan Actors.

## Configuración y privacidad

`config/config.example.json` es la plantilla publicable e incluye `max_experience_years: 2` y `max_publication_age_days: 7`. `config/config.json` es la configuración local ignorada por Git; contiene también el nuevo límite de antigüedad. `max_publication_age_days` y `max_experience_years` aceptan enteros no negativos o `null`.

La configuración de opciones específicas de Tecnoempleo es independiente de los filtros generales y del perfil común. Su plantilla se publica; `config/tecnoempleo.json` queda ignorado. `maxResults` procede del perfil común y se limita a 1–10.

`.env.example` es plantilla sin credenciales; `.env` es local e ignorado. Nunca mostrar sus valores. El almacenamiento vive en `data/ofertas_detectadas.json` y sus backups en `backups/`; ambos deben permanecer fuera de Git.

Actor interno: `HlGZYxGXm8F3553Ji`. Actor Store: `igolaizola/infojobs-scraper`. El cliente usa el ID interno. Se han comunicado ejecuciones históricas correctas de InfoJobs mediante API; esta actualización documental no comprueba el acceso actual.

Los cinco ejecutores Apify separan `ACTOR_ID` interno (usado en `client.actor(...)`) de `ACTOR_STORE_ID` público (documentación y procedencia): InfoJobs `HlGZYxGXm8F3553Ji` / `igolaizola/infojobs-scraper`; Tecnoempleo `KRyguh0t4MhZMUGTQ` / `blackfalcondata/tecnoempleo-scraper`; LinkedIn `hKByXkMQaC5Qt9UMN` / `curious_coder/linkedin-jobs-scraper`; Indeed `BIeK7ZcYUrdxDgOEQ` / `kaix/indeed-scraper`; Spain Jobs `pkRL2Qjbb12CMnyBX` / `bibian/spain-jobs-scraper`. Los adaptadores y normalizadores conservan los Store IDs públicos en los metadatos de procedencia. Los permisos se administran fuera del repositorio; el código no permite confirmar el estado actual de la cuenta.

Tecnoempleo usa `blackfalcondata/tecnoempleo-scraper`, con cobro por ejecución y resultado. El normalizador conserva el esquema estructurado de salario; `descriptionText`/`description` se expone como `requirements` y las tecnologías se copian solo del array estructurado. La búsqueda inicial apunta a Madrid y soporte IT/sistemas con un máximo de diez resultados. No se documenta aquí una ejecución real satisfactoria de Tecnoempleo; el estado de permisos debe comprobarse en Apify Console y no se infiere del código.

Perfil común: `config/busqueda.json` (ignorado por Git), con plantilla `config/busqueda.example.json`. Incluye ubicación, palabras clave y límite por fuente predeterminado en 5, configurable entre 1 y 10. Con cinco fuentes externas seleccionadas, el máximo teórico es 25 con el valor predeterminado y 50 con el límite superior; no son resultados garantizados y el mayor volumen puede incrementar el consumo de Apify. LinkedIn está registrado con ID `linkedin` y usa `curious_coder/linkedin-jobs-scraper` (ID interno `hKByXkMQaC5Qt9UMN`). Envía el primer término como `keywords`, traduce `datePosted` a `past24Hours`, `pastWeek` o `pastMonth`, y envía `limitPerSource` igual a `max_items`; AI search está habilitado por defecto y `under10Applicants` es opcional. Los términos posteriores ya no se aplican como filtros independientes de título; `titleInclude`, `titleExclude` y `easyApply` no se envían. El normalizador adapta `link`, `postedAt`, `descriptionText`, `employmentType`, `salaryInfo` y `applicantsCount` al contrato común. La ejecución histórica documentada obtuvo una oferta con un límite de 1. La configuración específica está en `config/linkedin.example.json`, y el override `config/linkedin.json` también se ignora.

La última ejecución real de LinkedIn comunicada fue satisfactoria: obtuvo y normalizó una oferta, importó una oferta nueva y registró cuatro peticiones con cero fallidas. Esa ejecución transmitió `maxTotalChargeUsd=0.003` como tope máximo de gasto. El tope no demuestra que se cobrara ese importe ni cuál fue el cargo real. Esta evidencia corresponde a esa ejecución; no acredita el estado actual de permisos ni el comportamiento de todos los resultados futuros.

InfoJobs documenta una sola `query` y no documenta OR; el adaptador usa el primer término del perfil en una ejecución. Tecnoempleo documenta `startUrls` como varias tareas de búsqueda dentro del mismo run, fusionadas y deduplicadas; se forman URL con `te` y `prov` desde las cinco frases y se aplica un `maxResults` total. LinkedIn usa el primer término con el Actor `curious_coder/linkedin-jobs-scraper`; no admite los filtros de título anteriores. Ninguna fuente se ejecuta por cada palabra clave. Todos los Actors requieren selección y confirmación explícitas. Una ejecución real satisfactoria de LinkedIn ha sido comunicada, aunque el estado actual de permisos debe verificarse por separado.

## Primera ejecución integral real — 26 de noviembre de 2026

Se ejecutaron secuencialmente LinkedIn y Spain Jobs, con `max_results_per_source = 1`. No se aumentó el límite ni se cambiaron los permisos del token.

- **LinkedIn:** estado `SUCCEEDED`; Run ID `s38wKuQWj8r1E3fUZ`; una oferta obtenida. La búsqueda fue «soporte N1», Madrid, con ventana de publicación de siete días. El Actor informó de 59 resultados duplicados o por encima del límite.
- **Spain Jobs:** estado `SUCCEEDED`; Run ID `h525O2aozO7q4UudA`; una oferta guardada. La búsqueda fue «soporte N1», Madrid, con ventana de publicación de siete días. Se consultaron Infoempleo, Empléate, Trabajos.com y Ticjob. Empléate recopiló tres publicaciones y el Actor guardó una por el máximo configurado; los otros tres portales devolvieron cero publicaciones.

La interfaz NiceGUI reflejó los resultados. Se revisaron visualmente el Historial y la página Ofertas. Las cuatro ofertas anteriores se conservaron y la hoja `Ofertas detectadas` del libro de trabajo quedó con seis ofertas. La sincronización Excel finalizó correctamente y se verificaron las hojas `Resumen`, `Candidaturas`, `Ofertas detectadas`, `Contactos` y `Guía rápida`; la plantilla original no se modificó. La revisión responsive en escritorio, tablet y móvil fue satisfactoria.

Esta ejecución valida el recorrido integrado de esas dos fuentes, persistencia, interfaz y sincronización Excel con el límite actual. No acredita el comportamiento de las otras fuentes ni garantiza disponibilidad futura de los Actors.

## Pruebas y estado Git

Ejecutar desde PowerShell:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

La suite completa ejecutada para esta actualización obtuvo **462 pruebas aprobadas y ninguna fallida**. Incluye los tests del perfil con valor predeterminado y límites actualizados; no ejecutó Actors ni llamadas a Apify.

Commits recientes verificados:

- `4c02410 docs: add project README and application screenshots`
- `9d72077 feat: add secure Apify credentials and cross-platform launchers`

El commit `9d72077` incorporó la gestión segura de credenciales Apify y los lanzadores de Windows, Linux y macOS. Los lanzadores Unix están incluidos, pero no se afirma que se hayan ejecutado realmente en Linux o macOS. El commit `4c02410` incorporó el README y las cuatro capturas de la aplicación.

Se realizó una auditoría de seguridad previa a publicación en modo de solo lectura. En los archivos versionados revisados no se detectaron credenciales de alta confianza ni archivos locales de ofertas, decisiones, configuraciones privadas, backups o libros de trabajo. `.env` no se leyó y no está versionado. La auditoría no acredita disponibilidad actual de servicios externos.

En la revisión previa a esta actualización, el repositorio local estaba limpio. La rama `main` sigue el remoto configurado `origin/main`; la publicación de cambios locales se realiza mediante `push` después de las verificaciones autorizadas.

## Pendiente

1. Validar la deduplicación entre ejecuciones consecutivas antes de aumentar el máximo de resultados.
2. Valorar el arranque automático de la interfaz mediante el Programador de tareas de Windows.
3. Aumentar el límite por fuente únicamente después de validar la deduplicación y con autorización expresa.
4. Verificar en Apify Console los permisos necesarios para las fuentes que aún no se hayan validado; el proyecto no consulta ni cambia permisos automáticamente.
5. Validar la relevancia de la consulta inicial de Tecnoempleo con una ejecución aprobada, porque su semántica aún no se ha comprobado en vivo.

## Instrucciones para nuevas conversaciones

Leer primero `AGENTS.md` y este archivo; revisar `git status` y `git log`, verificar interfaces y ejecutar pruebas antes de cambiar código. Trabajar paso a paso, proteger archivos locales y secretos. No ejecutar Actors sin confirmación explícita.

## Indeed (incorporación actual)

Indeed quedó registrado como cuarto conector externo, antes de incorporar Spain Jobs; JSON no consume plaza externa. Los módulos `adaptador_indeed.py`, `indeed.py` y `configuracion_indeed.py` cargan el perfil común y una plantilla independiente `config/indeed.example.json`. El archivo local opcional `config/indeed.json` está excluido de Git. El adaptador compone una sola consulta avanzada OR de títulos, limita el run y el dataset al límite común (predeterminado 5, máximo 10), requiere `--confirm-run`, delega ejecución/errores al cliente Apify compartido y normaliza con validación del contrato común. El registro dinámico hace que CLI y NiceGUI descubran Indeed sin ramas específicas de interfaz.

El Actor configurado es `kaix/indeed-scraper`. La documentación del proveedor publica precio por resultado y pueden añadirse consumo de plataforma/proxy. No se documenta aquí una ejecución real de Indeed. El estado de permisos se comprueba fuera del repositorio y no se infiere del código. Las pruebas usan fixtures ficticios y mocks.

## Spain Jobs Scraper (quinta fuente externa)

El registro incorpora `spain_jobs` después de InfoJobs, Tecnoempleo, LinkedIn e Indeed. JSON sigue siendo auxiliar y no cuenta dentro de las cinco plazas externas. El Actor es `bibian~spain-jobs-scraper`, un único conector que consulta Infoempleo, Empléate, Trabajos.com y Ticjob. La configuración está separada en plantilla y override local; el archivo `config/spain_jobs.json` está ignorado por Git. El término se entrega como un solo string (`soporte N1` inicialmente), `onlyNew` permanece false y el límite efectivo se toma de `perfil["max_results_per_source"]`, aplicándose tanto a `maxItems` del Actor como a `max_items` del ejecutor. El perfil común usa 5 por fuente como valor predeterminado y permite configurar de 1 a 10. La ejecución histórica documentada utilizó `maxItems=1`; ese valor histórico no cambia el nuevo predeterminado. La UI NiceGUI y el CLI lo descubren desde el registro y exigen confirmación común; el historial recibe el resultado por su formato genérico.

El normalizador conserva `source` (dominio del portal), `sourceId`, el ID compuesto, fechas ISO y campos salariales; URL y campos obligatorios se validan. `remote` solo se convierte para `remote`, `hybrid` y `onsite`; `unknown` se omite. Si Empléate no publica empresa y marca confidencialidad, se usa `Empresa no publicada` y se guarda el indicador. `validThrough` se conserva como dato de origen, sin interpretarlo como caducidad.

La validación funcional real se realizó con el Actor `bibian~spain-jobs-scraper`, ID interno `pkRL2Qjbb12CMnyBX`, Run ID `408TbikRr5j1kucPw` y estado final `SUCCEEDED`. Se envió un límite económico de `0.03 USD` con `maxItems=1`; se recuperó el dataset con un registro y se normalizó una oferta. La importación produjo una oferta nueva y cero actualizadas; el almacenamiento quedó con cuatro ofertas. El filtrado clasificó una oferta como relevante con puntuación 6, cero descartadas y cero posibles duplicados.

La incidencia anterior se observó con `0.01 USD`: Apify aceptó la petición, pero abortó la ejecución al alcanzar el límite económico. Con `0.03 USD`, la ejecución terminó correctamente. Se mantiene `maxItems=1`; no se ha demostrado que sea necesario elevar el límite a `0.05` o `0.10 USD`. `scripts/fuentes/apify.py` define un límite independiente `SPAIN_JOBS_MAX_TOTAL_CHARGE_USD = Decimal("0.03")`, aplicado exclusivamente a Spain Jobs. LinkedIn conserva su límite independiente de `0.003 USD`. El importe de `0.03 USD` es el máximo configurado, no el coste efectivo confirmado; el resultado de la aplicación no informó del cargo real.

Spain Jobs queda validado funcionalmente en esta ejecución, incluida la recuperación del dataset, normalización, importación y clasificación. Este resultado no confirma el coste efectivo ni garantiza futuras ejecuciones o disponibilidad del Actor. El ID interno confirmado desde Apify Console es el que utiliza el ejecutor; el Store ID permanece como referencia pública. No se modificaron permisos. Quedan registradas las cinco plazas externas; añadir otro portal requerirá sustituir o reconfigurar una plaza.
