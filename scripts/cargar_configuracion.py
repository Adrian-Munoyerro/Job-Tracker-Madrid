"""Carga y valida las preferencias de filtrado desde un archivo JSON."""

import json
from pathlib import Path
from typing import Any


class ConfiguracionError(ValueError):
    """Indica que no se pudo cargar o validar la configuración."""


_DIRECTORIO_CONFIG = Path(__file__).resolve().parent.parent / "config"
_CLAVES_LISTA = ("locations", "job_titles", "technologies", "modalities")
_CLAVES_REQUERIDAS = {
    *_CLAVES_LISTA,
    "minimum_score",
    "max_experience_years",
    "max_publication_age_days",
}


def _resolver_ruta(ruta: str | Path | None) -> Path:
    """Resuelve la ruta indicada o el archivo de configuración predeterminado."""
    if ruta is not None:
        return Path(ruta)

    configuracion_personal = _DIRECTORIO_CONFIG / "config.json"
    if configuracion_personal.exists():
        return configuracion_personal
    return _DIRECTORIO_CONFIG / "config.example.json"


def _validar_configuracion(datos: Any) -> dict[str, Any]:
    """Comprueba claves, tipos y valores sin alterar el objeto cargado."""
    if not isinstance(datos, dict):
        raise ConfiguracionError("La raíz del JSON debe ser un objeto.")

    claves_ausentes = _CLAVES_REQUERIDAS - datos.keys()
    if claves_ausentes:
        nombres = ", ".join(sorted(claves_ausentes))
        raise ConfiguracionError(f"Faltan claves obligatorias: {nombres}.")

    claves_desconocidas = datos.keys() - _CLAVES_REQUERIDAS
    if claves_desconocidas:
        nombres = ", ".join(sorted(claves_desconocidas))
        raise ConfiguracionError(f"Hay claves desconocidas: {nombres}.")

    for clave in _CLAVES_LISTA:
        valores = datos[clave]
        if not isinstance(valores, list):
            raise ConfiguracionError(f"La clave '{clave}' debe contener una lista de textos.")
        for indice, valor in enumerate(valores, start=1):
            if not isinstance(valor, str):
                raise ConfiguracionError(
                    f"El elemento {indice} de '{clave}' debe ser texto."
                )
            if not valor.strip():
                raise ConfiguracionError(
                    f"El elemento {indice} de '{clave}' no puede estar vacío."
                )

    puntuacion_minima = datos["minimum_score"]
    if (
        not isinstance(puntuacion_minima, int)
        or isinstance(puntuacion_minima, bool)
        or puntuacion_minima <= 0
    ):
        raise ConfiguracionError("'minimum_score' debe ser un entero positivo.")

    max_experiencia = datos["max_experience_years"]
    if max_experiencia is not None and (
        not isinstance(max_experiencia, int)
        or isinstance(max_experiencia, bool)
        or max_experiencia < 0
    ):
        raise ConfiguracionError(
            "'max_experience_years' debe ser un entero igual o superior a cero o null."
        )

    max_antiguedad_publicacion = datos["max_publication_age_days"]
    if max_antiguedad_publicacion is not None and (
        not isinstance(max_antiguedad_publicacion, int)
        or isinstance(max_antiguedad_publicacion, bool)
        or max_antiguedad_publicacion < 0
    ):
        raise ConfiguracionError(
            "'max_publication_age_days' debe ser un entero igual o superior a cero o null."
        )

    return datos


def cargar_configuracion(ruta: str | Path | None = None) -> dict[str, Any]:
    """Lee y valida configuración JSON para usarla con ``filtrar_ofertas``.

    Si no se indica ruta, usa ``config/config.json`` cuando existe y, en caso
    contrario, ``config/config.example.json``. Una ruta personalizada relativa
    se interpreta desde el directorio de trabajo actual.
    """
    ruta_archivo = _resolver_ruta(ruta)

    try:
        with ruta_archivo.open("r", encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError as error:
        raise ConfiguracionError(
            f"No se encontró el archivo de configuración: {ruta_archivo}"
        ) from error
    except json.JSONDecodeError as error:
        raise ConfiguracionError(
            "El archivo de configuración no contiene JSON válido "
            f"(línea {error.lineno}, columna {error.colno})."
        ) from error
    except UnicodeDecodeError as error:
        raise ConfiguracionError(
            f"El archivo de configuración no está codificado en UTF-8: {ruta_archivo}"
        ) from error
    except OSError as error:
        raise ConfiguracionError(
            f"No se pudo leer la configuración '{ruta_archivo}': {error}"
        ) from error

    return _validar_configuracion(datos)
