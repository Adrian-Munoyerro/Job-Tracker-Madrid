"""Validación de parámetros exclusivos del Actor LinkedIn."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_RAIZ = Path(__file__).resolve().parents[2]
_LOCAL = _RAIZ / "config" / "linkedin.json"
_EJEMPLO = _RAIZ / "config" / "linkedin.example.json"
_CAMPOS = {"datePosted", "under10Applicants", "autoConvertToAiSearch"}
_OPCIONES_NO_COMPATIBLES = {"easyApply", "titleExclude"}


class ConfiguracionLinkedInError(ValueError):
    """Error de lectura o validación de configuración LinkedIn."""


def validar_configuracion_linkedin(datos: object) -> dict[str, Any]:
    if not isinstance(datos, dict):
        raise ConfiguracionLinkedInError("La configuración de LinkedIn debe ser un objeto.")
    no_compatibles = set(datos) & _OPCIONES_NO_COMPATIBLES
    if no_compatibles:
        raise ConfiguracionLinkedInError(
            "Opciones no compatibles con el Actor actual de LinkedIn: "
            f"{', '.join(sorted(no_compatibles))}. Elimínalas de la configuración local."
        )
    desconocidos = set(datos) - _CAMPOS
    if desconocidos:
        raise ConfiguracionLinkedInError(
            f"Claves LinkedIn desconocidas: {', '.join(sorted(desconocidos))}."
        )
    resultado = dict(datos)
    fecha = resultado.get("datePosted", "r604800")
    if not isinstance(fecha, str) or fecha not in {"r86400", "r604800", "r2592000"}:
        raise ConfiguracionLinkedInError("'datePosted' debe ser r86400, r604800 o r2592000.")
    resultado["datePosted"] = fecha
    for campo in ("under10Applicants", "autoConvertToAiSearch"):
        if campo in resultado and not isinstance(resultado[campo], bool):
            raise ConfiguracionLinkedInError(f"'{campo}' debe ser booleano.")
    resultado.setdefault("autoConvertToAiSearch", True)
    return resultado


def cargar_configuracion_linkedin(ruta: str | Path | None = None) -> dict[str, Any]:
    archivo = Path(ruta) if ruta is not None else (_LOCAL if _LOCAL.exists() else _EJEMPLO)
    try:
        with archivo.open("r", encoding="utf-8") as entrada:
            datos = json.load(entrada)
    except FileNotFoundError as error:
        raise ConfiguracionLinkedInError("No se encontró la configuración de LinkedIn.") from error
    except json.JSONDecodeError as error:
        raise ConfiguracionLinkedInError("La configuración de LinkedIn contiene JSON inválido.") from error
    except OSError as error:
        raise ConfiguracionLinkedInError("No se pudo leer la configuración de LinkedIn.") from error
    return validar_configuracion_linkedin(datos)
