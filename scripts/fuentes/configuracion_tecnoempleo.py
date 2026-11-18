"""Carga y valida parámetros de búsqueda para el Actor de Tecnoempleo."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
_RUTA_PERSONAL = _RAIZ_PROYECTO / "config" / "tecnoempleo.json"
_RUTA_EJEMPLO = _RAIZ_PROYECTO / "config" / "tecnoempleo.example.json"
MAX_RESULTADOS_TECNOEMPLEO = 10
_CAMPOS_PERMITIDOS = {
    "query", "province", "professionalSkill", "maxResults",
    "includeDetails", "descriptionMaxLength",
}


class ConfiguracionTecnoempleoError(ValueError):
    """Indica que la configuración de búsqueda de Tecnoempleo no es válida."""


def _validar_configuracion(datos: object) -> dict[str, Any]:
    if not isinstance(datos, dict):
        raise ConfiguracionTecnoempleoError(
            "La configuración de Tecnoempleo debe tener un objeto JSON como raíz."
        )
    datos = dict(datos)
    datos.setdefault("descriptionMaxLength", 3000)

    desconocidos = set(datos) - _CAMPOS_PERMITIDOS
    if desconocidos:
        raise ConfiguracionTecnoempleoError(
            f"La configuración contiene campos no admitidos: {', '.join(sorted(desconocidos))}."
        )

    for campo in ("query", "province"):
        valor = datos.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            raise ConfiguracionTecnoempleoError(
                f"El campo '{campo}' debe ser texto no vacío."
            )

    skill = datos.get("professionalSkill")
    if skill is not None and (not isinstance(skill, str) or not skill.strip()):
        raise ConfiguracionTecnoempleoError(
            "El campo 'professionalSkill' debe ser texto no vacío cuando se indique."
        )

    max_results = datos.get("maxResults")
    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= MAX_RESULTADOS_TECNOEMPLEO
    ):
        raise ConfiguracionTecnoempleoError(
            f"'maxResults' debe ser un entero entre 1 y {MAX_RESULTADOS_TECNOEMPLEO}."
        )

    include_details = datos.get("includeDetails")
    if not isinstance(include_details, bool):
        raise ConfiguracionTecnoempleoError("'includeDetails' debe ser booleano.")

    description_max_length = datos.get("descriptionMaxLength")
    if (
        isinstance(description_max_length, bool)
        or not isinstance(description_max_length, int)
        or description_max_length < 0
    ):
        raise ConfiguracionTecnoempleoError(
            "'descriptionMaxLength' debe ser un entero no negativo."
        )

    return dict(datos)


def cargar_configuracion_tecnoempleo(
    ruta: str | Path | None = None,
) -> dict[str, Any]:
    """Devuelve parámetros validados para enviarlos directamente al Actor.

    Sin ruta explícita, usa ``config/tecnoempleo.json`` si existe y, en caso
    contrario, carga la plantilla publicable ``config/tecnoempleo.example.json``.
    Las rutas personalizadas relativas se resuelven desde el directorio actual.
    """
    archivo = Path(ruta) if ruta is not None else (
        _RUTA_PERSONAL if _RUTA_PERSONAL.exists() else _RUTA_EJEMPLO
    )
    try:
        with archivo.open("r", encoding="utf-8") as entrada:
            datos = json.load(entrada)
    except FileNotFoundError as error:
        raise ConfiguracionTecnoempleoError(
            "No se encontró el archivo de configuración de Tecnoempleo."
        ) from error
    except json.JSONDecodeError as error:
        raise ConfiguracionTecnoempleoError(
            "El archivo de configuración de Tecnoempleo contiene JSON inválido."
        ) from error
    except OSError as error:
        raise ConfiguracionTecnoempleoError(
            "No se pudo leer el archivo de configuración de Tecnoempleo."
        ) from error
    return _validar_configuracion(datos)
