"""Carga y valida el perfil de búsqueda que comparten las fuentes externas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_RAIZ_PROYECTO = Path(__file__).resolve().parents[1]
_RUTA_LOCAL = _RAIZ_PROYECTO / "config" / "busqueda.json"
_RUTA_EJEMPLO = _RAIZ_PROYECTO / "config" / "busqueda.example.json"
_CAMPOS = {"location", "keywords", "max_results_per_source"}
MAX_RESULTADOS_POR_FUENTE = 10


class PerfilBusquedaError(ValueError):
    """Error legible al cargar o validar un perfil de búsqueda."""


def validar_perfil_busqueda(datos: object) -> dict[str, Any]:
    """Devuelve un perfil validado sin aceptar claves no documentadas."""
    if not isinstance(datos, dict):
        raise PerfilBusquedaError("El perfil debe tener un objeto JSON como raíz.")
    desconocidos = set(datos) - _CAMPOS
    ausentes = _CAMPOS - set(datos)
    if desconocidos:
        raise PerfilBusquedaError(
            f"El perfil contiene claves desconocidas: {', '.join(sorted(desconocidos))}."
        )
    if ausentes:
        raise PerfilBusquedaError(
            f"Faltan campos obligatorios: {', '.join(sorted(ausentes))}."
        )

    location = datos["location"]
    if not isinstance(location, str) or not location.strip():
        raise PerfilBusquedaError("'location' debe ser texto no vacío.")

    keywords = datos["keywords"]
    if not isinstance(keywords, list) or any(
        not isinstance(item, str) or not item.strip() for item in keywords
    ):
        raise PerfilBusquedaError("'keywords' debe ser una lista de textos no vacíos.")
    if not keywords:
        raise PerfilBusquedaError("'keywords' debe contener al menos una palabra clave.")

    limit = datos["max_results_per_source"]
    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= MAX_RESULTADOS_POR_FUENTE
    ):
        raise PerfilBusquedaError(
            f"'max_results_per_source' debe ser un entero entre 1 y {MAX_RESULTADOS_POR_FUENTE}."
        )

    return {
        "location": location.strip(),
        "keywords": [item.strip() for item in keywords],
        "max_results_per_source": limit,
    }


def cargar_perfil_busqueda(ruta: str | Path | None = None) -> dict[str, Any]:
    """Carga una ruta explícita o el perfil local, recurriendo al ejemplo.

    Las rutas explícitas relativas se resuelven desde el directorio actual.
    Si el archivo local existe pero es inválido, no se sustituye en silencio.
    """
    archivo = Path(ruta) if ruta is not None else (
        _RUTA_LOCAL if _RUTA_LOCAL.exists() else _RUTA_EJEMPLO
    )
    try:
        with archivo.open("r", encoding="utf-8") as entrada:
            datos = json.load(entrada)
    except FileNotFoundError as error:
        raise PerfilBusquedaError("No se encontró el archivo del perfil de búsqueda.") from error
    except json.JSONDecodeError as error:
        raise PerfilBusquedaError("El perfil de búsqueda contiene JSON inválido.") from error
    except OSError as error:
        raise PerfilBusquedaError("No se pudo leer el perfil de búsqueda.") from error
    return validar_perfil_busqueda(datos)
