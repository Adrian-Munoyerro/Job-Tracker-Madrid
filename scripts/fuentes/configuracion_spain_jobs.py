"""Carga y valida opciones de búsqueda del Actor Spain Jobs Scraper."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
_RUTA_LOCAL = _RAIZ_PROYECTO / "config" / "spain_jobs.json"
_RUTA_EJEMPLO = _RAIZ_PROYECTO / "config" / "spain_jobs.example.json"
_FUENTES = {"infoempleo", "empleate", "trabajos", "ticjob"}
_CAMPOS = {
    "keywords", "location", "sources", "publishedWithinDays", "maxItems",
    "remote", "includeDescriptions", "onlyNew",
}


class ConfiguracionSpainJobsError(ValueError):
    """Configuración de búsqueda Spain Jobs ausente o no válida."""


def validar_configuracion_spain_jobs(datos: object) -> dict[str, Any]:
    if not isinstance(datos, dict):
        raise ConfiguracionSpainJobsError("La configuración Spain Jobs debe ser un objeto JSON.")
    desconocidos = set(datos) - _CAMPOS
    ausentes = _CAMPOS - set(datos)
    if desconocidos:
        raise ConfiguracionSpainJobsError(
            f"Claves Spain Jobs desconocidas: {', '.join(sorted(desconocidos))}."
        )
    if ausentes:
        raise ConfiguracionSpainJobsError(
            f"Faltan campos Spain Jobs: {', '.join(sorted(ausentes))}."
        )

    if not isinstance(datos["keywords"], str) or not datos["keywords"].strip():
        raise ConfiguracionSpainJobsError("'keywords' debe ser un único texto no vacío.")
    if not isinstance(datos["location"], str) or not datos["location"].strip():
        raise ConfiguracionSpainJobsError("'location' debe ser texto no vacío.")
    sources = datos["sources"]
    if (
        not isinstance(sources, list)
        or not sources
        or any(not isinstance(source, str) or source not in _FUENTES for source in sources)
        or len(set(sources)) != len(sources)
    ):
        raise ConfiguracionSpainJobsError(
            "'sources' debe ser una lista sin duplicados de portales admitidos."
        )
    dias = datos["publishedWithinDays"]
    if isinstance(dias, bool) or not isinstance(dias, int) or not 1 <= dias <= 365:
        raise ConfiguracionSpainJobsError("'publishedWithinDays' debe ser un entero entre 1 y 365.")
    max_items = datos["maxItems"]
    if isinstance(max_items, bool) or not isinstance(max_items, int) or not 1 <= max_items <= 10:
        raise ConfiguracionSpainJobsError("'maxItems' debe ser un entero entre 1 y 10.")
    remote = datos["remote"]
    if not isinstance(remote, str) or remote not in {"any", "remote", "hybrid", "onsite"}:
        raise ConfiguracionSpainJobsError("'remote' debe ser any, remote, hybrid u onsite.")
    if not isinstance(datos["includeDescriptions"], bool):
        raise ConfiguracionSpainJobsError("'includeDescriptions' debe ser booleano.")
    if datos["onlyNew"] is not False:
        raise ConfiguracionSpainJobsError(
            "'onlyNew' debe permanecer en false; la deduplicación la gestiona el proyecto."
        )
    return {
        **datos,
        "keywords": datos["keywords"].strip(),
        "location": datos["location"].strip(),
        "sources": list(datos["sources"]),
    }


def cargar_configuracion_spain_jobs(
    ruta: str | Path | None = None,
) -> dict[str, Any]:
    """Carga ruta explícita (relativa al cwd) o el local, y después la plantilla."""
    archivo = Path(ruta) if ruta is not None else (
        _RUTA_LOCAL if _RUTA_LOCAL.exists() else _RUTA_EJEMPLO
    )
    try:
        with archivo.open("r", encoding="utf-8") as stream:
            datos = json.load(stream)
    except FileNotFoundError as error:
        raise ConfiguracionSpainJobsError("No se encontró la configuración Spain Jobs.") from error
    except json.JSONDecodeError as error:
        raise ConfiguracionSpainJobsError("La configuración Spain Jobs contiene JSON inválido.") from error
    except OSError as error:
        raise ConfiguracionSpainJobsError("No se pudo leer la configuración Spain Jobs.") from error
    return validar_configuracion_spain_jobs(datos)
