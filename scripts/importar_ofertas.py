"""Carga y valida ofertas de empleo guardadas en un archivo JSON."""

import argparse
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


class ErrorDatosOfertas(ValueError):
    """Indica que el JSON no contiene ofertas válidas."""


def validar_url(url: str, indice_oferta: int) -> None:
    """Comprueba que una URL tenga esquema HTTP(S), hostname y puerto válido."""
    mensaje_error = (
        f"La URL de la oferta {indice_oferta} debe ser una URL HTTP o HTTPS válida "
        "con hostname y sin espacios."
    )

    if any(caracter.isspace() for caracter in url) or "\\" in url:
        raise ErrorDatosOfertas(mensaje_error)

    try:
        partes = urlsplit(url)
        hostname = partes.hostname
        # Acceder a .port valida que el puerto sea numérico y esté en rango.
        partes.port
    except ValueError as error:
        raise ErrorDatosOfertas(mensaje_error) from error

    if partes.scheme.lower() not in ("http", "https") or not hostname:
        raise ErrorDatosOfertas(mensaje_error)


def validar_ofertas(datos: Any) -> list[dict[str, Any]]:
    """Valida la lista de ofertas y devuelve sus diccionarios."""
    if not isinstance(datos, list):
        raise ErrorDatosOfertas("El contenido JSON debe ser una lista de ofertas.")

    campos_obligatorios = ("company", "title", "location", "url")

    for indice, oferta in enumerate(datos, start=1):
        if not isinstance(oferta, dict):
            raise ErrorDatosOfertas(f"La oferta {indice} debe ser un objeto JSON.")

        for campo in campos_obligatorios:
            valor = oferta.get(campo)
            if not isinstance(valor, str) or not valor.strip():
                raise ErrorDatosOfertas(
                    f"La oferta {indice} debe incluir el campo '{campo}' con un valor no vacío."
                )

        validar_url(oferta["url"], indice)

    return datos


def cargar_ofertas(ruta: str | Path) -> list[dict[str, Any]]:
    """Lee un archivo JSON y devuelve sus ofertas validadas."""
    ruta_archivo = Path(ruta)

    try:
        with ruta_archivo.open("r", encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError as error:
        raise FileNotFoundError(f"No se encontró el archivo: {ruta_archivo}") from error
    except json.JSONDecodeError as error:
        raise ErrorDatosOfertas(
            f"El archivo no contiene JSON válido (línea {error.lineno}, columna {error.colno})."
        ) from error
    except OSError as error:
        raise OSError(f"No se pudo leer el archivo '{ruta_archivo}': {error}") from error

    return validar_ofertas(datos)


def mostrar_ofertas(ofertas: list[dict[str, Any]]) -> None:
    """Muestra el total y los datos principales de cada oferta."""
    print(f"Ofertas importadas: {len(ofertas)}")
    for indice, oferta in enumerate(ofertas, start=1):
        print(
            f"{indice}. {oferta['title']} | {oferta['company']} | "
            f"{oferta['location']} | {oferta['url']}"
        )


def main() -> int:
    """Procesa los argumentos de línea de comandos y ejecuta la importación."""
    parser = argparse.ArgumentParser(description="Importa ofertas desde un archivo JSON.")
    parser.add_argument(
        "ruta",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "entrada" / "ofertas_demo.json",
        help=(
            "ruta del JSON de ofertas; por defecto se usa entrada/ofertas_demo.json "
            "en la raíz del proyecto. Las rutas personalizadas relativas se resuelven "
            "desde el directorio actual."
        ),
    )
    argumentos = parser.parse_args()

    try:
        ofertas = cargar_ofertas(argumentos.ruta)
    except (FileNotFoundError, ErrorDatosOfertas, OSError) as error:
        parser.exit(status=1, message=f"Error al importar ofertas: {error}\n")

    mostrar_ofertas(ofertas)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
