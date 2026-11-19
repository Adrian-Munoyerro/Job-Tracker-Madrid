"""Normalización pura del resultado documentado del Actor de Indeed."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from scripts.importar_ofertas import ErrorDatosOfertas, validar_ofertas


SOURCE_ACTOR = "kaix/indeed-scraper"


class IndeedDataError(ValueError):
    """Registro de Indeed incompatible con el contrato común de ofertas."""


def _texto(valor: object) -> str | None:
    return valor.strip() or None if isinstance(valor, str) else None


def _anidado(registro: dict[str, Any], *campos: str) -> object:
    actual: object = registro
    for campo in campos:
        if not isinstance(actual, dict):
            return None
        actual = actual.get(campo)
    return actual


def _ubicacion(registro: dict[str, Any]) -> str | None:
    for campo in ("formatted", "formattedShort", "fullAddress"):
        valor = _texto(_anidado(registro, "location", campo))
        if valor:
            return valor
    partes = [
        _texto(_anidado(registro, "location", campo))
        for campo in ("city", "state", "postalCode")
    ]
    return ", ".join(parte for parte in partes if parte) or None


def _lista_textos(valor: object, nombre: str, indice: int) -> list[str]:
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise IndeedDataError(f"Registro {indice}: '{nombre}' debe ser una lista.")
    textos: list[str] = []
    for item in valor:
        texto = _texto(item)
        if texto is not None:
            textos.append(texto)
    return textos


def _modalidad(registro: dict[str, Any]) -> str | None:
    work = registro.get("workArrangement")
    if not isinstance(work, dict):
        return None
    tipo = _texto(work.get("locationType"))
    if tipo:
        normalizado = tipo.casefold().replace("-", " ").replace("_", " ")
        valores = {
            "remote": "Remoto", "remote only": "Remoto", "remoto": "Remoto",
            "hybrid": "Híbrido", "hybrid remote": "Híbrido", "híbrido": "Híbrido",
            "on site": "Presencial", "onsite": "Presencial", "presencial": "Presencial",
        }
        if normalizado in valores:
            return valores[normalizado]
    if work.get("isRemote") is True:
        return "Remoto"
    return None


def _metadatos(datos: object) -> tuple[str, str]:
    if not isinstance(datos, dict):
        raise IndeedDataError("Los metadatos de ejecución deben ser un objeto.")
    run_id = _texto(datos.get("run_id"))
    captured_at = _texto(datos.get("captured_at"))
    if run_id is None or captured_at is None:
        raise IndeedDataError("Los metadatos requieren run_id y captured_at.")
    try:
        fecha = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise IndeedDataError("captured_at debe ser ISO 8601 con zona UTC.") from error
    if fecha.tzinfo is None or fecha.utcoffset() != timedelta(0):
        raise IndeedDataError("captured_at debe incluir una zona horaria UTC.")
    return run_id, captured_at


def normalizar_ofertas_indeed(
    registros: list[dict[str, Any]], metadatos_ejecucion: dict[str, Any]
) -> list[dict[str, Any]]:
    """Mapea campos del esquema del Actor; no deduce atributos desde texto libre."""
    if not isinstance(registros, list):
        raise IndeedDataError("La respuesta de Indeed debe ser una lista.")
    run_id, captured_at = _metadatos(metadatos_ejecucion)
    ofertas = []
    for indice, registro in enumerate(registros):
        if not isinstance(registro, dict):
            raise IndeedDataError(f"El registro {indice} no es un objeto JSON.")
        source_id = registro.get("id")
        if not isinstance(source_id, (str, int)) or isinstance(source_id, bool) or not str(source_id).strip():
            raise IndeedDataError(f"Registro {indice}: falta el identificador estable 'id'.")

        skills = _anidado(registro, "classification", "skills")
        if skills is None:
            technologies: list[str] = []
        elif not isinstance(skills, list):
            raise IndeedDataError(f"Registro {indice}: 'classification.skills' debe ser una lista.")
        else:
            technologies = [
                label for item in skills
                if isinstance(item, dict) and (label := _texto(item.get("label"))) is not None
            ]
        job_types_raw = _anidado(registro, "classification", "jobType")
        job_types = (
            _lista_textos(job_types_raw, "classification.jobType", indice)
            if isinstance(job_types_raw, list) else
            ([texto] if (texto := _texto(job_types_raw)) else [])
        )
        requisitos = []
        for campo in ("qualifications", "certifications"):
            requisitos.extend(_lista_textos(_anidado(registro, "requirements", campo), f"requirements.{campo}", indice))
        salary = registro.get("salary")
        salary_text = _texto(_anidado(registro, "salary", "text"))
        description = _texto(_anidado(registro, "description", "text"))
        oferta = {
            "source": "indeed",
            "source_id": str(source_id).strip(),
            "source_actor": SOURCE_ACTOR,
            "source_run_id": run_id,
            "extraction_method": "apify_actor",
            "captured_at": captured_at,
            "title": _texto(_anidado(registro, "title", "text")),
            "company": _texto(_anidado(registro, "company", "name")),
            "location": _ubicacion(registro),
            "url": _texto(_anidado(registro, "urls", "indeed")),
            "published": _texto(_anidado(registro, "dates", "posted")),
            "experience": _texto(_anidado(registro, "requirements", "experienceLevel")),
            "technologies": technologies,
            "contract_type": ", ".join(job_types) if job_types else None,
            "job_types": job_types,
            "modality": _modalidad(registro),
            "salary": salary_text,
            "salary_details": dict(salary) if isinstance(salary, dict) else None,
            "description": description,
            "requirements": "; ".join(requisitos) if requisitos else None,
            "requirements_items": requisitos,
        }
        oferta = {key: value for key, value in oferta.items() if value is not None}
        try:
            validar_ofertas([oferta])
        except ErrorDatosOfertas as error:
            raise IndeedDataError(f"Registro {indice}: {error}") from error
        ofertas.append(oferta)
    return ofertas
