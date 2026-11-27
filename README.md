# Job-Tracker-Madrid

Aplicación local en Python para reunir, filtrar y hacer seguimiento de ofertas de empleo en Madrid, sin perder el rastro de a qué has aplicado.

> **English:** Local Python app (NiceGUI) that collects, deduplicates, filters and tracks job offers in Madrid. It runs only on `127.0.0.1` and stores credentials in the operating system keyring.

<!-- Descomenta esta línea cuando el workflow de GitHub Actions funcione:
[![Tests](https://github.com/Adrian-Munoyerro/Job-Tracker-Madrid/actions/workflows/tests.yml/badge.svg)](https://github.com/Adrian-Munoyerro/Job-Tracker-Madrid/actions/workflows/tests.yml)
-->

## ¿Qué problema resuelve?

Buscar empleo implica abrir muchas pestañas, repetir los mismos filtros y olvidar qué ofertas has visto o enviado. Job-Tracker-Madrid reúne ofertas de varias fuentes, las normaliza, elimina duplicados, las puntúa con filtros que defines tú y guarda en tu equipo el estado de cada candidatura, tus decisiones y tus notas.

## Qué hace

- Busca en varias fuentes mediante Actors de Apify, con confirmación explícita antes de ejecutar cada fuente externa.
- Normaliza, deduplica y clasifica las ofertas (`relevantes`, `descartadas`, `pendientes de revisión`) con filtros configurables.
- Mantiene separadas las **ofertas detectadas** y las **candidaturas enviadas**: nunca marca una candidatura como enviada sin que lo confirmes.
- Guarda todo en JSON local y, opcionalmente, sincroniza un Excel de seguimiento.
- Ofrece una interfaz web local (NiceGUI) con panel, explorador de ofertas, configuración de fuentes e historial de ejecuciones.

## Capturas

![Dashboard](docs/screenshots/dashboard.png)

![Explorador de ofertas](docs/screenshots/ofertas.png)

![Configuración de fuentes](docs/screenshots/fuentes.png)

![Historial de ejecuciones](docs/screenshots/historial.png)

## Cómo funciona

```mermaid
flowchart LR
    A[Fuentes<br/>JSON local · Actors de Apify] --> B[Normalización]
    B --> C[Deduplicación]
    C --> D[Persistencia JSON<br/>escritura atómica + backup]
    D --> E[Filtrado y puntuación]
    E --> F[Interfaz NiceGUI]
    E --> G[Excel opcional]
```

Estructura principal:

```
app.py                 Punto de entrada de la interfaz web
scripts/
  fuentes/             Un adaptador por fuente + contrato común y registro
  servicios/           Servicio de búsqueda independiente de CLI y UI
  web/                 Interfaz NiceGUI
  main.py              CLI sobre el mismo servicio
config/                Plantillas *.example.json (la configuración real es local)
tests/                 Pruebas con unittest
docs/screenshots/      Capturas
```

## Decisiones de diseño

- **Los datos no se pierden.** Las escrituras de JSON son atómicas y se hace backup antes de reemplazar un archivo. El Excel original es de solo lectura: la aplicación trabaja sobre una copia.
- **Las credenciales no se guardan en texto plano.** El token de Apify va al almacén seguro del sistema; si no hay un backend nativo, la aplicación no lo guarda.
- **El coste se controla.** Cada fuente externa requiere selección y confirmación explícitas, y en las fuentes que lo admiten hay un tope máximo de gasto por ejecución.
- **Todo es local.** La aplicación escucha solo en `127.0.0.1`, y tus ofertas, notas y decisiones no salen de tu equipo.
- **Añadir una fuente no obliga a tocar la interfaz.** Cada fuente es un adaptador con un contrato común, y el registro las descubre dinámicamente.

## Fuentes

| Fuente | Actor de Apify | Estado de validación |
|---|---|---|
| InfoJobs | `igolaizola/infojobs-scraper` | Ejecuciones correctas anteriores, sin reverificar |
| Tecnoempleo | `blackfalcondata/tecnoempleo-scraper` | Sin ejecución real validada |
| LinkedIn | `curious_coder/linkedin-jobs-scraper` | Validada el 26-nov-2026 (1 resultado) |
| Indeed | `kaix/indeed-scraper` | Sin ejecución real documentada |
| Spain Jobs | `bibian/spain-jobs-scraper` | Validada el 26-nov-2026 (1 resultado) |
| JSON local | — | Sin credenciales ni coste |

Spain Jobs consulta Infoempleo, Empléate, Trabajos.com y Ticjob. Que una ejecución haya funcionado no garantiza que el Actor siga disponible.

### Aviso sobre condiciones de uso y costes

Los Actors son servicios de terceros y los ejecutas con tu propia cuenta de Apify, que puede generar cargos. Las condiciones de uso de algunas plataformas restringen la extracción automatizada de datos: revisa las de cada fuente antes de activarla. Eres responsable del uso que hagas de esta herramienta.

## Instalación y arranque

Se necesita Python 3.14. La primera instalación requiere conexión a Internet. Los lanzadores crean `.venv` e instalan las dependencias cuando hace falta.

Desarrollado y probado en Windows. Los lanzadores de Linux y macOS están incluidos, pero aún no se han probado en esos sistemas.

**Windows 10/11:** doble clic en `Iniciar_Job_Tracker.bat`.

**Linux** (necesita Python 3.14 y el módulo `venv`):

```bash
chmod +x iniciar_job_tracker.sh
./iniciar_job_tracker.sh
```

**macOS** (necesita Python 3.14):

```bash
chmod +x Iniciar_Job_Tracker.command
./Iniciar_Job_Tracker.command
```

NiceGUI abre el navegador en `http://127.0.0.1:8080`. `Ctrl+C` detiene la aplicación.

## Configuración

### Conectar una cuenta de Apify

La aplicación no depende de ningún asistente de IA para funcionar. Cada usuario usa su propio token de [Apify](https://apify.com/):

1. Crea una cuenta en Apify o inicia sesión.
2. En **Settings → API & Integrations**, crea un **Personal API token** y guárdalo como una contraseña.
3. En la aplicación, abre **Fuentes → Credencial de Apify**, pega el token y guárdalo. No se vuelve a mostrar.
4. Selecciona las fuentes que quieras ejecutar y confirma la búsqueda.

También se admite `APIFY_TOKEN` como variable de entorno o, por compatibilidad, en un `.env` local. Precedencia: variable de entorno, almacén seguro y `.env`. En Linux hace falta un backend de Secret Service o KWallet para guardar el token desde la interfaz.

### Límite de resultados

| Ajuste | Valor |
|---|---|
| Resultados por fuente (desde **Fuentes**) | 5 (por defecto) o 10 |
| Máximo teórico con 5 fuentes externas | 25 o 50 |
| Se guarda en | `config/busqueda.json` (local, fuera de Git) |

El límite es por fuente, no global. Los resultados reales pueden ser menores por filtros, duplicados o la disponibilidad de cada Actor, y un límite mayor puede aumentar el consumo de Apify.

### Excel (opcional)

Desde **Fuentes** configura el libro original (solo lectura) y la ruta de salida. La aplicación trabaja sobre una copia y crea una copia de seguridad antes de reemplazar una salida existente.

## Pruebas

```bash
python -m unittest discover -s tests -v
```

Las pruebas usan datos ficticios y *mocks*: no ejecutan Actors ni llaman a Apify. En la última ejecución registrada (26-nov-2026) pasaron 462 pruebas.

## Privacidad

Las ofertas, notas, decisiones, configuraciones locales, backups y libros de trabajo deben mantenerse fuera de Git (el `.gitignore` ya los excluye). No incluyas credenciales ni datos personales en incidencias, capturas o publicaciones.

## Desarrollo asistido por IA

Este proyecto se ha desarrollado con asistencia de IA (Codex) siguiendo las reglas de [`AGENTS.md`](AGENTS.md). Yo defino los requisitos y los límites, y reviso y pruebo los cambios.

## Limitaciones conocidas

- **Un solo escritor.** La persistencia JSON no usa bloqueo entre procesos: si la interfaz y la CLI guardan a la vez, podrían competir. Está pensado para uso local por una persona.
- **Los backups no caducan.** Se crea una copia en `backups/` en cada guardado y no se borran automáticamente.
- Los posibles duplicados son orientativos. Se detectan por empresa, título y ubicación (se ignoran las empresas no publicadas) y nunca se fusionan solos.
- **La disponibilidad depende de terceros.** Los Actors de Apify pueden cambiar o desaparecer.

## Estado y próximos pasos

- Validar la deduplicación entre ejecuciones consecutivas antes de aumentar el límite por fuente.
- Validar con una ejecución real las fuentes que aún no se han probado (Tecnoempleo e Indeed).
- Valorar el arranque automático de la interfaz en Windows.

## Licencia

[MIT](LICENSE)
