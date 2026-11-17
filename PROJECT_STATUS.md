# Estado del proyecto — Job-Tracker-Madrid

Checkpoint revisado el 17 de noviembre de 2026. Describe el código y el estado Git observados en esta revisión; las ejecuciones externas no quedan verificadas por el repositorio.

## 1. Objetivo

Herramienta Python modular para importar, normalizar, filtrar, deduplicar y organizar ofertas de empleo, con el fin de reducir el trabajo repetitivo de una búsqueda laboral. Las ofertas detectadas deben mantenerse separadas de las candidaturas realmente enviadas; el programa no solicita empleos automáticamente.

## 2. Entorno

- Windows, VS Code y Python 3.14; el entorno virtual del proyecto está en `.venv/`.
- Dependencias principales fijadas en `requirements.txt`: `apify-client==3.5.1`, `python-dotenv==1.2.4`, `openpyxl==3.1.5` y sus dependencias transitivas.
- Los módulos de importación, normalización, filtro y persistencia usan principalmente la biblioteca estándar.

## 3. Arquitectura actual

- `scripts/importar_ofertas.py`: carga JSON, valida lista de ofertas, campos `company`, `title`, `location`, `url` y URL HTTP(S).
- `scripts/cargar_configuracion.py`: localiza y valida configuración JSON; usa `config.json` si existe y `config.example.json` en caso contrario.
- `scripts/filtrar_ofertas.py`: normaliza texto para comparar preferencias sin distinguir mayúsculas ni acentos; puntúa puesto, ubicación, modalidad y tecnologías, y aplica el límite de experiencia.
- `scripts/deduplicar_ofertas.py`: confirma duplicados por origen/ID o URL normalizada; marca coincidencias por empresa, puesto y ubicación como posibles, sin eliminarlas.
- `scripts/persistir_ofertas.py`: mantiene `data/ofertas_detectadas.json`, con fechas y procedencias; crea backup antes de reemplazar y escribe de forma atómica.
- `scripts/main.py`: coordina importación JSON, configuración, persistencia y filtrado de ofertas nuevas. Aún no invoca Apify.
- `scripts/fuentes/infojobs.py`: normaliza registros del Actor al formato común y añade procedencia. No hace llamadas de red.
- `scripts/fuentes/apify.py`: crea el cliente oficial desde `.env`, consulta metadatos, ejecuta el Actor con límites y lee su dataset.
- `scripts/comprobar_apify.py`: comprobación de lectura del Actor.
- `scripts/ejecutar_infojobs.py`: extracción limitada independiente, con confirmación `--confirm-run`, normalización y resumen. No persiste los resultados.

## 4. Funcionalidades y límites

- **Importación JSON:** implementada y validada.
- **Configuración:** esquema estricto; las claves de listas, `minimum_score` y `max_experience_years` son requeridas. El límite acepta entero no negativo o `null`.
- **Filtrado:** puesto (+3), ubicación (+2), modalidad (+1), tecnologías (+1 por coincidencia) y descarte por experiencia superior al máximo. Experiencia ausente o ambigua queda pendiente y no descarta por sí sola.
- **Experiencia:** reconoce “No requerida”, “Sin experiencia”, “No se requiere experiencia”, “Al menos N años” y “Más de N años”. “Más de N” se interpreta como mínimo N+1. Otros formatos quedan pendientes de revisión.
- **Deduplicación y persistencia:** implementadas y cubiertas por pruebas. Los posibles duplicados se conservan separados.
- **Apify e InfoJobs:** cliente, consulta de metadatos, ejecución limitada, lectura del dataset y normalizador están implementados. La CLI de extracción es independiente de `main.py`.
- **Ejecución real:** el código contempla `max_items=5`, límite `maxItems=5`, timeout de ejecución de 4 minutos y espera máxima de 5 minutos. Esta revisión no inició ningún Actor ni verificó una extracción externa. Una extracción de cinco resultados fue reportada anteriormente, pero no se puede confirmar con los archivos revisados.
- **Excel:** `openpyxl` está instalado, pero aún no hay integración de actualización/seguimiento comprobada en el flujo principal.

## 5. Integración Apify

- ID interno usado por el cliente: `HlGZYxGXm8F3553Ji` (`ACTOR_ID`).
- Identificador de Store: `igolaizola/infojobs-scraper` (`ACTOR_STORE_ID`). La identidad del Actor se valida con `username` y `name`, no comparando el ID interno con el ID de Store.
- `crear_cliente_apify()` carga `.env` desde la raíz y obtiene `APIFY_TOKEN`; los mensajes de error no incluyen el token.
- `ejecutar_actor_infojobs()` exige ejecución `SUCCEEDED` y dataset disponible; pide hasta `max_items` elementos y resume errores sin mostrar respuestas completas.
- Para iniciar una extracción, la CLI exige confirmación explícita. Las pruebas no usan credenciales ni llaman a la API.

## 6. Pruebas

- Suite observada en esta revisión: **130 pruebas aprobadas**.
- Comando desde la raíz (PowerShell):

  ```powershell
  .\.venv\Scripts\python.exe -m unittest discover -s tests -v
  ```

- Las pruebas de Apify y extracción usan mocks; no verifican conectividad real, permisos actuales del token ni cambios externos del Actor.

## 7. Configuración y privacidad

- `config/config.example.json` es la plantilla de configuración publicable; actualmente incluye `max_experience_years: 2`.
- `config/config.json` contiene la configuración local y está excluido de Git. No copiar sus preferencias personales a documentación pública.
- `.env.example` es la plantilla sin credenciales reales. `.env` es local y contiene la variable de token; nunca mostrar ni publicar su contenido.
- `.gitignore` incluye `.env`, `.env.*`, `!.env.example`, `config/config.json`, `data/` y `backups/`. `data/` y `backups/` no se inspeccionaron en esta revisión.

## 8. Decisiones que conviene conservar

- Mantener separadas importación, normalización, filtrado, deduplicación, persistencia y presentación.
- Apify se integra mediante el cliente oficial; no implementar scraping que eluda protecciones ni asumir permisos distintos a los autorizados.
- Las ofertas con experiencia desconocida pasan al filtrado normal con una nota de revisión; no inferir años.
- Los posibles duplicados no se fusionan automáticamente.
- La extracción independiente no guarda resultados. Integrarla con `main.py` requiere una decisión y pruebas específicas.
- Antes de modificar Excel, crear backup, preservar hojas, formatos, fórmulas y validaciones, y verificar el archivo guardado.
- No marcar candidaturas como enviadas sin confirmación del usuario.

## 9. Estado Git

Comprobado antes de crear este checkpoint:

- Último commit: `8496b00 feat: add controlled InfoJobs extraction`.
- Cambios pendientes observados: `config/config.example.json`, `scripts/cargar_configuracion.py`, `scripts/filtrar_ofertas.py`, `tests/test_cargar_configuracion.py`, `tests/test_filtrar_ofertas.py` y `tests/test_main.py`. Corresponden a la incorporación del límite de experiencia máxima y aún no están confirmados.
- `.env`, `config/config.json`, `data/` y `backups/` no aparecen como cambios porque están ignorados por Git.
- Este `PROJECT_STATUS.md` se añade después de esa captura y también queda pendiente hasta que se confirme.

## 10. Siguientes fases

1. Revisar y confirmar por separado los cambios pendientes de experiencia.
2. Integrar la extracción controlada en el orquestador, conservando confirmación explícita y límites.
3. Persistir ofertas obtenidas y probar deduplicación entre ejecuciones y fuentes.
4. Integrar Excel con backup y verificación de formatos, fórmulas y datos.
5. Incorporar otros portales mediante adaptadores independientes y fuentes autorizadas.
6. Añadir automatización segura y, más adelante, una interfaz web.
7. Completar instalación/documentación y preparar publicación segura en GitHub.

## 11. Instrucciones para nuevas conversaciones de Codex

Leer primero `AGENTS.md` y `PROJECT_STATUS.md`; revisar `git status` y `git log` antes de cambiar archivos. Ejecutar la suite existente y comunicar el resultado real. Trabajar paso a paso, respetar la arquitectura y los archivos ignorados, no revelar secretos ni datos personales, y no ejecutar Actors sin confirmación explícita del usuario.
