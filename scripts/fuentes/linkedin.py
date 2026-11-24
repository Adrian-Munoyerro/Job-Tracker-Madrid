"""Normalización pura de registros documentados del Actor de LinkedIn."""

from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import Any

from scripts.importar_ofertas import ErrorDatosOfertas, validar_ofertas


SOURCE_ACTOR = "curious_coder/linkedin-jobs-scraper"
_FECHA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EXPERIENCIA_MINIMA = re.compile(
    r"\bexperiencia\s+m[ií]nima\s+de\s+(\d+)\s+a(?:ñ|n)os?\b",
    re.IGNORECASE,
)


class LinkedInDataError(ValueError):
    """Indica que un registro LinkedIn o sus metadatos no son válidos."""


def _texto(valor: object) -> str | None:
    if not isinstance(valor, str):
        return None
    return valor.strip() or None


def _salario(valor: object, indice: int) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, str):
        return _texto(valor)
    if isinstance(valor, list) and all(isinstance(item, str) for item in valor):
        partes = [item.strip() for item in valor if item.strip()]
        return "; ".join(partes) or None
    raise LinkedInDataError(
        f"Registro {indice}: 'salaryInfo' debe ser texto, lista de textos o null."
    )


def _solicitantes(valor: object, indice: int) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (str, int)):
        raise LinkedInDataError(
            f"Registro {indice}: 'applicantsCount' debe ser texto numérico, entero o null."
        )
    texto = str(valor).strip()
    if not texto or not texto.isascii() or not texto.isdecimal():
        raise LinkedInDataError(
            f"Registro {indice}: 'applicantsCount' debe contener un entero no negativo."
        )
    return texto


def _fecha_publicacion(valor: object, indice: int) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise LinkedInDataError(f"Registro {indice}: 'postedAt' debe ser texto o null.")
    texto = valor.strip()
    try:
        if _FECHA_ISO.fullmatch(texto):
            datetime.strptime(texto, "%Y-%m-%d")
        else:
            fecha = datetime.fromisoformat(texto.replace("Z", "+00:00"))
            if "T" not in texto and " " not in texto:
                raise ValueError
    except ValueError as error:
        raise LinkedInDataError(
            f"Registro {indice}: 'postedAt' debe ser una fecha ISO 8601 válida."
        ) from error
    return texto


def _experiencia_minima_descripcion(descripcion: str | None) -> str | None:
    """Extrae una experiencia mínima solo si la descripción es inequívoca."""
    if descripcion is None:
        return None
    coincidencias = {
        int(coincidencia.group(1))
        for coincidencia in _EXPERIENCIA_MINIMA.finditer(descripcion)
    }
    if len(coincidencias) != 1:
        return None
    anios = coincidencias.pop()
    unidad = "año" if anios == 1 else "años"
    return f"Al menos {anios} {unidad}"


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

    Los campos se adaptan al contrato común sin inferir fechas ni modalidad.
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
        link = registro.get("link")
        if not isinstance(link, str) or not link.strip():
            raise LinkedInDataError(f"Registro {indice}: falta el enlace 'link'.")
        descripcion = _texto(registro.get("descriptionText"))
        oferta: dict[str, Any] = {
            "source": "linkedin",
            "source_id": str(source_id),
            "title": registro.get("title"),
            "company": registro.get("companyName"),
            "location": registro.get("location"),
            "url": link.strip(),
            "published": _fecha_publicacion(registro.get("postedAt"), indice),
            "contract_type": _texto(registro.get("employmentType")),
            "salary": _salario(registro.get("salaryInfo"), indice),
            "description": descripcion,
            "experience": _experiencia_minima_descripcion(descripcion),
            "applications_count": _solicitantes(registro.get("applicantsCount"), indice),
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
