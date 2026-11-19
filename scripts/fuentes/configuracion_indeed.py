"""Carga y valida los parámetros específicos del Actor de Indeed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


_RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
_RUTA_LOCAL = _RAIZ_PROYECTO / "config" / "indeed.json"
_RUTA_EJEMPLO = _RAIZ_PROYECTO / "config" / "indeed.example.json"
_CAMPOS = {"country", "fromDays", "sort", "searchMode", "radius", "radiusUnit", "proxyConfig"}


class ConfiguracionIndeedError(ValueError):
    """Configuración local de Indeed ausente, ilegible o no válida."""


def validar_configuracion_indeed(datos: object) -> dict[str, Any]:
    if not isinstance(datos, dict):
        raise ConfiguracionIndeedError("La configuración de Indeed debe ser un objeto JSON.")
    desconocidos = set(datos) - _CAMPOS
    if desconocidos:
        raise ConfiguracionIndeedError(
            f"Claves de Indeed desconocidas: {', '.join(sorted(desconocidos))}."
        )

    resultado = dict(datos)
    valores_predeterminados = {
        "country": "ES",
        "fromDays": "7",
        "sort": "date",
        "searchMode": "basic",
        "radius": "25",
        "radiusUnit": "km",
        "proxyConfig": {"useApifyProxy": True},
    }
    for campo, valor in valores_predeterminados.items():
        resultado.setdefault(campo, valor)
    for campo in ("country", "fromDays", "sort", "searchMode", "radius", "radiusUnit"):
        if not isinstance(resultado[campo], str) or not resultado[campo].strip():
            raise ConfiguracionIndeedError(f"'{campo}' debe ser texto no vacío.")
    resultado["country"] = resultado["country"].strip().upper()
    if len(resultado["country"]) != 2 or not resultado["country"].isalpha():
        raise ConfiguracionIndeedError("'country' debe ser un código de país de dos letras.")
    if resultado["fromDays"] not in {"1", "3", "7", "14"}:
        raise ConfiguracionIndeedError("'fromDays' debe ser 1, 3, 7 o 14.")
    if resultado["sort"] not in {"date", "relevance"}:
        raise ConfiguracionIndeedError("'sort' debe ser date o relevance.")
    if resultado["searchMode"] not in {"basic", "detailed"}:
        raise ConfiguracionIndeedError("'searchMode' debe ser basic o detailed.")
    if resultado["radiusUnit"] not in {"km", "miles"}:
        raise ConfiguracionIndeedError("'radiusUnit' debe ser km o miles.")
    try:
        radio = int(resultado["radius"])
    except ValueError as error:
        raise ConfiguracionIndeedError("'radius' debe ser un entero no negativo en texto.") from error
    if radio < 0 or str(radio) != resultado["radius"]:
        raise ConfiguracionIndeedError("'radius' debe ser un entero no negativo en texto.")
    proxy = resultado["proxyConfig"]
    if not isinstance(proxy, dict) or proxy.get("useApifyProxy") is not True:
        raise ConfiguracionIndeedError("'proxyConfig.useApifyProxy' debe mantenerse activado.")
    if set(proxy) != {"useApifyProxy"}:
        raise ConfiguracionIndeedError("'proxyConfig' contiene opciones no admitidas.")
    return resultado


def cargar_configuracion_indeed(ruta: str | Path | None = None) -> dict[str, Any]:
    """Lee ruta explícita (relativa al cwd) o la configuración local/plantilla."""
    archivo = Path(ruta) if ruta is not None else (
        _RUTA_LOCAL if _RUTA_LOCAL.exists() else _RUTA_EJEMPLO
    )
    try:
        with archivo.open("r", encoding="utf-8") as entrada:
            datos = json.load(entrada)
    except FileNotFoundError as error:
        raise ConfiguracionIndeedError("No se encontró la configuración de Indeed.") from error
    except json.JSONDecodeError as error:
        raise ConfiguracionIndeedError("La configuración de Indeed contiene JSON inválido.") from error
    except OSError as error:
        raise ConfiguracionIndeedError("No se pudo leer la configuración de Indeed.") from error
    return validar_configuracion_indeed(datos)
