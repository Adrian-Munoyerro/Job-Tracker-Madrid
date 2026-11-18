"""Normalización pura de registros documentados del Actor de LinkedIn."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from scripts.importar_ofertas import ErrorDatosOfertas, validar_ofertas


SOURCE_ACTOR = "valig/linkedin-jobs-scraper"


class LinkedInDataError(ValueError):
    """Indica que un registro LinkedIn o sus metadatos no son válidos."""


def _texto(valor: object) -> str | None:
    if not isinstance(valor, str):
        return None
    return valor.strip() or None


def _validar_metadatos(metadatos: object) -> tuple[str, str]:
    if not isinstance(metadatos, dict):
        raise LinkedInDataError("Los metadatos de ejecución deben ser un objeto.")
    run_id = _texto(metadatos.get("run_id"))
    captured_at = _texto(metadatos.get("captured_at"))
    if run_id is None or captured_at is None:
        raise LinkedInDataError("Los metadatos requieren run_id y captured_at.")
    try:
        fecha = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise LinkedInDataError("captured_at debe ser ISO 8601 con zona UTC.") from error
    if fecha.tzinfo is None or fecha.utcoffset() != timedelta(0):
        raise LinkedInDataError("captured_at debe incluir zona horaria UTC.")
    return run_id, captured_at


def normalizar_ofertas_linkedin(
    registros: list[dict[str, Any]], metadatos_ejecucion: dict[str, Any]
) -> list[dict[str, Any]]:
    """Mapea registros de LinkedIn al contrato común y conserva extras útiles.

    ``workType`` se conserva como ``work_type``: la documentación del Actor lo
    describe como sector/categoría y no como modalidad remota o presencial.
    No se recopilan datos del recruiter.
    """
    if not isinstance(registros, list):
        raise LinkedInDataError("La respuesta de LinkedIn debe ser una lista.")
    run_id, captured_at = _validar_metadatos(metadatos_ejecucion)
    ofertas: list[dict[str, Any]] = []
    for indice, registro in enumerate(registros):
        if not isinstance(registro, dict):
            raise LinkedInDataError(f"El registro {indice} no es un objeto JSON.")
        source_id = registro.get("id")
        if not isinstance(source_id, (str, int)) or isinstance(source_id, bool) or not str(source_id).strip():
            raise LinkedInDataError(f"Registro {indice}: falta el identificador estable 'id'.")
        oferta: dict[str, Any] = {
            "source": "linkedin",
            "source_id": str(source_id),
            "title": registro.get("title"),
            "company": registro.get("companyName"),
            "location": registro.get("location"),
            "url": registro.get("url"),
            "published": registro.get("postedDate"),
            "experience": _texto(registro.get("experienceLevel")),
            "contract_type": _texto(registro.get("contractType")),
            "salary": _texto(registro.get("salary")),
            "description": _texto(registro.get("description")),
            "work_type": _texto(registro.get("workType")),
            "company_url": _texto(registro.get("companyUrl")),
            "description_html": _texto(registro.get("descriptionHtml")),
            "posted_time_ago": _texto(registro.get("postedTimeAgo")),
            "applications_count": _texto(registro.get("applicationsCount")),
            "source_actor": SOURCE_ACTOR,
            "source_run_id": run_id,
            "extraction_method": "apify_actor",
            "captured_at": captured_at,
        }
        # Omit optional keys whose source fields were absent or blank.
        oferta = {campo: valor for campo, valor in oferta.items() if valor is not None}
        try:
            validar_ofertas([oferta])
        except ErrorDatosOfertas as error:
            raise LinkedInDataError(f"Registro {indice}: {error}") from error
        ofertas.append(oferta)
    return ofertas
