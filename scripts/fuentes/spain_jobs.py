"""Normalización pura del esquema unificado de Spain Jobs Scraper."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from scripts.importar_ofertas import ErrorDatosOfertas, validar_ofertas


SOURCE_ACTOR = "bibian/spain-jobs-scraper"
EMPRESA_NO_PUBLICADA = "Empresa no publicada"


class SpainJobsDataError(ValueError):
    """Registro del Actor incompatible con el contrato común del proyecto."""


def _texto(valor: object) -> str | None:
    return valor.strip() or None if isinstance(valor, str) else None


def _ubicacion(registro: dict[str, Any]) -> str | None:
    etiqueta = _texto(registro.get("locationLabel"))
    if etiqueta:
        return etiqueta
    ciudad = _texto(registro.get("city"))
    region = _texto(registro.get("region"))
    if ciudad and region:
        return ciudad if ciudad.casefold() == region.casefold() else f"{ciudad}, {region}"
    return ciudad or region


def _identidad(registro: dict[str, Any], indice: int) -> tuple[str, str]:
    origen = _texto(registro.get("source"))
    if origen is None:
        raise SpainJobsDataError(f"Registro {indice}: falta 'source' del portal de origen.")
    source_id = _texto(registro.get("sourceId"))
    record_id = _texto(registro.get("id"))
    if source_id is None and record_id and ":" in record_id:
        prefijo, _, nativo = record_id.partition(":")
        if prefijo.casefold() == origen.casefold():
            source_id = _texto(nativo)
    if source_id is None:
        raise SpainJobsDataError(f"Registro {indice}: falta un identificador nativo estable 'sourceId'.")
    return origen, source_id


def _salario(registro: dict[str, Any]) -> str | None:
    minimo = registro.get("salaryMin")
    maximo = registro.get("salaryMax")
    importes: list[str] = []
    for valor in (minimo, maximo):
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            importes.append(str(valor))
        else:
            importes.append("")
    if not any(importes):
        return None
    if importes[0] and importes[1] and importes[0] != importes[1]:
        importe = f"{importes[0]}–{importes[1]}"
    else:
        importe = importes[0] or importes[1]
    moneda = _texto(registro.get("salaryCurrency"))
    periodo = _texto(registro.get("salaryPeriod"))
    resumen = " ".join(parte for parte in (importe, moneda) if parte)
    if periodo:
        resumen = f"{resumen}/{periodo}" if moneda else f"{resumen} por {periodo}"
    return resumen


def _modalidad(valor: object) -> str | None:
    texto = _texto(valor)
    if texto is None:
        return None
    modalidades = {
        "remote": "Remoto",
        "hybrid": "Híbrido",
        "onsite": "Presencial",
    }
    normalizado = texto.casefold()
    if normalizado == "unknown":
        return None
    return modalidades.get(normalizado)


def _lista_tecnologias(valor: object, indice: int) -> list[str]:
    if valor is None:
        return []
    if not isinstance(valor, list) or any(not isinstance(item, str) for item in valor):
        raise SpainJobsDataError(f"Registro {indice}: 'skills' debe ser una lista de textos.")
    return [texto for item in valor if (texto := _texto(item)) is not None]


def _metadatos(datos: object) -> tuple[str, str]:
    if not isinstance(datos, dict):
        raise SpainJobsDataError("Los metadatos de ejecución deben ser un objeto.")
    run_id = _texto(datos.get("run_id"))
    captured_at = _texto(datos.get("captured_at"))
    if run_id is None or captured_at is None:
        raise SpainJobsDataError("Los metadatos requieren run_id y captured_at.")
    try:
        fecha = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise SpainJobsDataError("captured_at debe ser ISO 8601 con zona UTC.") from error
    if fecha.tzinfo is None or fecha.utcoffset() != timedelta(0):
        raise SpainJobsDataError("captured_at debe incluir una zona horaria UTC.")
    return run_id, captured_at


def normalizar_ofertas_spain_jobs(
    registros: list[dict[str, Any]], metadatos_ejecucion: dict[str, Any]
) -> list[dict[str, Any]]:
    """Convierte filas de los cuatro portales sin perder su identidad de origen."""
    if not isinstance(registros, list):
        raise SpainJobsDataError("La respuesta Spain Jobs debe ser una lista.")
    run_id, captured_at = _metadatos(metadatos_ejecucion)
    ofertas: list[dict[str, Any]] = []
    for indice, registro in enumerate(registros):
        if not isinstance(registro, dict):
            raise SpainJobsDataError(f"El registro {indice} no es un objeto JSON.")
        origen, source_id = _identidad(registro, indice)
        empresa = _texto(registro.get("companyName"))
        confidencial = registro.get("confidentialCompany", False)
        if not isinstance(confidencial, bool):
            raise SpainJobsDataError(f"Registro {indice}: 'confidentialCompany' debe ser booleano.")
        if empresa is None:
            if confidencial:
                empresa = EMPRESA_NO_PUBLICADA
            else:
                raise SpainJobsDataError(f"Registro {indice}: falta 'companyName'.")

        salary_min = registro.get("salaryMin")
        salary_max = registro.get("salaryMax")
        salary_currency = _texto(registro.get("salaryCurrency"))
        salary_period = _texto(registro.get("salaryPeriod"))
        if salary_min is not None and (isinstance(salary_min, bool) or not isinstance(salary_min, (int, float))):
            raise SpainJobsDataError(f"Registro {indice}: 'salaryMin' debe ser numérico o null.")
        if salary_max is not None and (isinstance(salary_max, bool) or not isinstance(salary_max, (int, float))):
            raise SpainJobsDataError(f"Registro {indice}: 'salaryMax' debe ser numérico o null.")

        oferta: dict[str, Any] = {
            "source": origen,
            "source_id": source_id,
            "source_record_id": _texto(registro.get("id")),
            "source_actor": SOURCE_ACTOR,
            "source_run_id": run_id,
            "extraction_method": "apify_actor",
            "captured_at": captured_at,
            "title": _texto(registro.get("title")),
            "company": empresa,
            "confidential_company": confidencial,
            "location": _ubicacion(registro),
            "url": _texto(registro.get("url")),
            "published": _texto(registro.get("datePosted")),
            "valid_through": _texto(registro.get("validThrough")),
            "experience": _texto(registro.get("experienceLevel")),
            "technologies": _lista_tecnologias(registro.get("skills"), indice),
            "contract_type": _texto(registro.get("employmentType")),
            "modality": _modalidad(registro.get("remote")),
            "salary": _salario(registro),
            "salary_min": salary_min,
            "salary_max": salary_max,
            "salary_currency": salary_currency,
            "salary_period": salary_period,
            "description": _texto(registro.get("description")),
            "industry": _texto(registro.get("industry")),
            "city": _texto(registro.get("city")),
            "region": _texto(registro.get("region")),
            "postal_code": _texto(registro.get("postalCode")),
            "country": _texto(registro.get("country")),
            "scraped_at": _texto(registro.get("scrapedAt")),
        }
        oferta = {clave: valor for clave, valor in oferta.items() if valor is not None}
        try:
            validar_ofertas([oferta])
        except ErrorDatosOfertas as error:
            raise SpainJobsDataError(f"Registro {indice}: {error}") from error
        ofertas.append(oferta)
    return ofertas
