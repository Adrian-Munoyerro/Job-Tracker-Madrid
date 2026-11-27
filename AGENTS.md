
# AGENTS.md — Job-Tracker-Madrid

## 1. Objetivo del proyecto

Desarrollar una herramienta Python reproducible para importar, filtrar, organizar y realizar el seguimiento de ofertas de empleo.

El objetivo principal es ahorrar tiempo en la búsqueda de empleo.

## 2. Perfil del desarrollador

El propietario del proyecto está aprendiendo Python.

Por tanto:
- Explicar el propósito de cada funcionalidad.
- Escribir código legible y modular.
- Evitar soluciones innecesariamente complejas.
- Explicar las dependencias introducidas.
- No generar grandes cantidades de código sin justificar su estructura.

## 3. Tecnologías

- Python 3.14
- VS Code
- Git y GitHub
- JSON y CSV
- Excel mediante openpyxl
- APIs REST autorizadas
- Apify cuando la fuente y el uso estén permitidos.

## 4. Arquitectura

Separar las responsabilidades:
- Importación de ofertas.
- Normalización de datos.
- Filtrado.
- Deduplicación.
- Gestión de ofertas.
- Registro de candidaturas.
- Actualización de Excel.

## 5. Protección de datos

Nunca:
- Publicar credenciales o tokens.
- Publicar candidaturas personales.
- Subir archivos Excel privados.
- Subir datos personales de terceros.
- Incluir secretos en el código o en los logs.

Utilizar variables de entorno para las credenciales.

## 6. Integridad de los datos

Mantener diferenciadas:
- Ofertas detectadas.
- Candidaturas realmente enviadas.

Nunca marcar una candidatura como enviada sin confirmación del usuario.

Antes de modificar un Excel:
- Crear una copia de seguridad.
- Conservar las hojas y formatos existentes.
- Respetar las fórmulas y validaciones.
- Verificar el resultado después de guardar.

## 7. Fuentes de información

Las fuentes externas se consultan mediante Actors de Apify de terceros, con selección y confirmación explícitas. El usuario es responsable de revisar y respetar las condiciones de uso de cada plataforma. No implementar mecanismos para eludir protecciones de acceso ni usar credenciales o cookies de cuentas personales de las plataformas.

## 8. Calidad del código

- Utilizar nombres descriptivos.
- Incorporar manejo de errores.
- Validar los datos de entrada.
- Evitar duplicación de código.
- Mantener las dependencias justificadas.
- Crear pruebas para las funcionalidades principales.

## 9. Git y documentación

- Mantener commits pequeños y descriptivos.
- Actualizar README.md cuando cambie el funcionamiento.
- No incluir archivos privados.
- Mantener instrucciones de instalación reproducibles.

## 10. Forma de trabajar

Antes de realizar cambios importantes:
1. Explicar qué se va a modificar.
2. Identificar posibles riesgos.
3. Proponer una solución sencilla.
4. Esperar autorización cuando una operación pueda sobrescribir datos.

Al terminar:
- Explicar los cambios.
- Indicar cómo probarlos.
- Comunicar errores o limitaciones.
