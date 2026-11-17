"""Normalización de registros del Actor de InfoJobs al formato del proyecto.

El módulo no realiza lecturas, llamadas de red ni consultas a Apify. Para que
la función sea reproducible, la ejecución debe proporcionar su identificador
y la fecha de captura UTC mediante ``run_id`` y ``captured_at``.
"""

from __future__ import annotations

import unicodedata
from datetime import datetime, timedelta
from typing import Any

from scripts.importar_ofertas import ErrorDatosOfertas, validar_ofertas


SOURCE_ACTOR = "igolaizola/infojobs-scraper"


class InfoJobsDataError(ValueError):
    """Indica que el registro o los metadatos de ejecución no son válidos."""


def _texto_no_vacio(valor: object) -> str | None:
    """Devuelve un texto no vacío recortado; otros tipos se consideran ausentes."""
    if not isinstance(valor, str):
        return None
    texto = valor.strip()
    return texto or None


def _valor_anidado(registro: dict[str, Any], campo: str) -> object:
    """Obtiene ``.value`` de un objeto JSON anidado sin asumir su tipo."""
    objeto = registro.get(campo)
    valor = objeto.get("value") if isinstance(objeto, dict) else None
    return _texto_no_vacio(valor) if isinstance(valor, str) else valor


def _normalizar_salario(valor: object) -> str | None:
    """Omite marcadores de salario ausente y preserva el texto salarial real."""
    if not isinstance(valor, str):
        return None
    if not valor.strip() or valor.strip().casefold() == "salario no disponible":
        return None
    return valor


def _normalizar_nombre(texto: str) -> str:
    """Normaliza un nombre para comparar ciudad y provincia sin acentos."""
    sin_acentos = "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", texto)
        if unicodedata.category(caracter) != "Mn"
    )
    return " ".join(sin_acentos.casefold().split())


def _crear_ubicacion(registro: dict[str, Any]) -> str | None:
    ciudad = _texto_no_vacio(registro.get("city"))
    provincia = _texto_no_vacio(_valor_anidado(registro, "province"))

    if ciudad is None:
        return provincia
    if provincia is None or _normalizar_nombre(ciudad) == _normalizar_nombre(provincia):
        return ciudad
    return f"{ciudad}, {provincia}"


def _validar_metadatos(metadatos: dict[str, Any]) -> tuple[str, str]:
    run_id = _texto_no_vacio(metadatos.get("run_id"))
    captured_at = _texto_no_vacio(metadatos.get("captured_at"))
    if run_id is None:
        raise InfoJobsDataError("Los metadatos requieren un run_id no vacío.")
    if captured_at is None:
        raise InfoJobsDataError("Los metadatos requieren captured_at en UTC.")

    try:
        fecha = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise InfoJobsDataError("captured_at debe ser una fecha ISO 8601 en UTC.") from error
    if fecha.tzinfo is None or fecha.utcoffset() != timedelta(0):
        raise InfoJobsDataError("captured_at debe incluir una zona horaria UTC.")
    return run_id, captured_at


def normalizar_ofertas_infojobs(
    registros: list[dict[str, Any]], metadatos_ejecucion: dict[str, Any]
) -> list[dict[str, Any]]:
    """Convierte registros JSON de InfoJobs a ofertas compatibles con el proyecto.

    ``metadatos_ejecucion`` debe incluir ``run_id`` y ``captured_at`` como texto
    ISO 8601 con zona UTC (``Z`` o ``+00:00``). Las ofertas conservan las fechas
    originales de InfoJobs y ``requirements`` contiene solo ``requirementMin``;
    no representa una descripción completa. No se infieren tecnologías.

    Un registro inválido detiene la conversión y genera :class:`InfoJobsDataError`.
    """
    if not isinstance(registros, list):
        raise InfoJobsDataError("La respuesta de InfoJobs debe ser una lista.")
    if not isinstance(metadatos_ejecucion, dict):
        raise InfoJobsDataError("Los metadatos de ejecución deben ser un diccionario.")

    run_id, captured_at = _validar_metadatos(metadatos_ejecucion)
    ofertas: list[dict[str, Any]] = []

    for indice, registro in enumerate(registros):
        if not isinstance(registro, dict):
            raise InfoJobsDataError(f"El registro {indice} no es un objeto JSON.")

        autor = registro.get("author")
        company = _texto_no_vacio(autor.get("name")) if isinstance(autor, dict) else None
        oferta = {
            "company": company,
            "title": registro.get("title"),
            "location": _crear_ubicacion(registro),
            "url": registro.get("link"),
            "source": "InfoJobs",
            "source_id": registro.get("id"),
            "published": registro.get("published"),
            "updated": registro.get("updated"),
            "salary": _normalizar_salario(registro.get("salaryDescription")),
            "experience": _valor_anidado(registro, "experienceMin"),
            "modality": _valor_anidado(registro, "teleworking"),
            "contract_type": _valor_anidado(registro, "contractType"),
            "requirements": _texto_no_vacio(registro.get("requirementMin")),
            "subcategory": _valor_anidado(registro, "subcategory"),
            "source_actor": SOURCE_ACTOR,
            "source_run_id": run_id,
            "extraction_method": "apify_actor",
            "captured_at": captured_at,
        }

        try:
            validar_ofertas([oferta])
        except ErrorDatosOfertas as error:
            raise InfoJobsDataError(f"Registro {indice}: {error}") from error
        ofertas.append(oferta)

    return ofertas
