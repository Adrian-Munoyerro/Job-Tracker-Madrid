# Job-Tracker-Madrid

Aplicación local para automatizar la búsqueda y el seguimiento de ofertas de empleo en Madrid.

## Funcionalidades

- Búsqueda en varias fuentes mediante Actors de Apify, con confirmación explícita antes de ejecutar fuentes externas.
- Normalización, deduplicación y clasificación de ofertas mediante filtros configurables.
- Seguimiento de candidaturas, decisiones personales y notas.
- Persistencia local en JSON y sincronización opcional con Excel.
- Historial de ejecuciones y resultados por fuente.
- Interfaz web local con NiceGUI para consultar y gestionar ofertas.

## Capturas

![Dashboard](docs/screenshots/dashboard.png)

![Explorador de ofertas](docs/screenshots/ofertas.png)

![Configuración de fuentes](docs/screenshots/fuentes.png)

![Historial de ejecuciones](docs/screenshots/historial.png)

## Tecnologías

- Python 3.14
- [NiceGUI 4.0.0](https://pypi.org/project/nicegui/) para la interfaz local
- [Apify Python Client 3.5.1](https://pypi.org/project/apify-client/) para los Actors seleccionados
- [keyring 25.7.0](https://pypi.org/project/keyring/) para el almacén de credenciales del sistema
- JSON para configuración y persistencia local
- [openpyxl 3.1.5](https://pypi.org/project/openpyxl/) para Excel

Las versiones de las dependencias están fijadas en [`requirements.txt`](requirements.txt).

## Instalación y arranque

Se necesita Python 3.14. La primera instalación también necesita conexión a Internet para descargar las dependencias. Los lanzadores crean `.venv` e instalan los paquetes cuando el entorno no existe o necesita actualizarse; los arranques posteriores comprueban una huella local para evitar reinstalaciones innecesarias.

**Windows 10/11:** ejecuta `Iniciar_Job_Tracker.bat` mediante doble clic.

**Linux:** instala Python 3.14 y el módulo `venv` de tu distribución. Desde la raíz del proyecto:

```bash
chmod +x iniciar_job_tracker.sh
./iniciar_job_tracker.sh
```

**macOS:** instala Python 3.14. Desde la raíz del proyecto:

```bash
chmod +x Iniciar_Job_Tracker.command
./Iniciar_Job_Tracker.command
```

Los lanzadores mantienen visible la salida y permiten detener la aplicación con `Ctrl+C`. NiceGUI abre el navegador cuando está listo y escucha exclusivamente en `http://127.0.0.1:8080`.

## Configuración

### Conectar una cuenta de Apify

La integración con Apify ya forma parte de la aplicación; no requiere configurar MCP, Codex ni otra IA. La IA no proporciona ni solicita el token: cada usuario obtiene uno directamente de [Apify](https://apify.com/) y utiliza su propia cuenta.

1. Crea una cuenta en Apify o inicia sesión.
2. Abre **Settings → API & Integrations** y localiza **Personal API tokens**.
3. Crea un token personal, cópialo y guárdalo como una contraseña.
4. Inicia Job-Tracker-Madrid y abre **Fuentes → Credencial de Apify**.
5. Pega el token y guárdalo. La aplicación lo almacena en el almacén seguro del sistema y no vuelve a mostrarlo.
6. Selecciona las fuentes que quieras ejecutar y confirma la búsqueda.

No compartas el token ni lo publiques en GitHub. La aplicación también admite, por compatibilidad, `APIFY_TOKEN` del entorno y el valor heredado de `.env`. Precedencia: variable de entorno, almacén seguro y `.env`.

En Linux se necesita un backend disponible de Secret Service o KWallet para guardar la credencial desde la interfaz. Puede requerir configurar el servicio de credenciales del escritorio. Si no hay un almacén nativo seguro, la aplicación no utiliza un fallback de texto plano.

Los Actors pueden generar cargos de Apify; los costes, permisos y disponibilidad dependen de la cuenta y de los Actors utilizados. JSON local no requiere credenciales de Apify.

### Límite de resultados

En **Fuentes** puedes elegir **5 o 10 ofertas por fuente**; la selección se guarda localmente en `config/busqueda.json`. Los perfiles anteriores con valores de 1 a 10 siguen siendo válidos; al abrir la página, valores inferiores a 5 se ajustan a 5, el menor valor disponible en el selector. El límite es individual por fuente, no un total global. Si se ejecutan las cinco fuentes externas, el máximo teórico es 25 con 5 o 50 con 10; JSON local no cuenta como Actor externo. Los resultados reales pueden ser inferiores por disponibilidad, filtros, duplicados o respuestas de cada Actor. Aumentar el límite puede incrementar el consumo de Apify; no se estima un coste monetario. Estos máximos no son resultados garantizados.

Excel es opcional. Configura desde **Fuentes** el libro original (solo lectura) y la ruta de salida de trabajo. La aplicación mantiene una copia de trabajo separada y crea una copia de seguridad antes de reemplazar una salida existente.

## Privacidad y límites

La aplicación se ejecuta localmente en `127.0.0.1`; las ofertas, notas, decisiones, configuraciones y libros de trabajo locales deben mantenerse fuera de Git. No incluyas credenciales ni datos personales en incidencias, capturas o publicaciones. La ejecución de una fuente externa requiere selección y confirmación explícitas y puede tener costes.

## Licencia

Este proyecto se distribuye bajo la licencia [MIT](LICENSE).
