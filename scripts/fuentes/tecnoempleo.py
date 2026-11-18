"""Normalización pura de registros Tecnoempleo al contrato común del proyecto."""

from __future__ import annotations

import unicodedata
from datetime import datetime, timedelta
from typing import Any

from scripts.importar_ofertas import ErrorDatosOfertas, validar_ofertas


SOURCE_ACTOR = "blackfalcondata/tecnoempleo-scraper"


class TecnoempleoDataError(ValueError):
    """Indica que un registro o sus metadatos no pueden normalizarse."""


def _texto_no_vacio(valor: object) -> str | None:
    if not isinstance(valor, str):
        return None
    return valor.strip() or None


def _normalizar_comparacion(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFD", texto)
    sin_acentos = "".join(
        caracter for caracter in descompuesto
        if unicodedata.category(caracter) != "Mn"
    )
    return " ".join(sin_acentos.casefold().split())


def _crear_ubicacion(registro: dict[str, Any]) -> str | None:
    lugar = _texto_no_vacio(registro.get("location"))
    provincia = _texto_no_vacio(registro.get("province"))
    if lugar is None:
        return provincia
    if provincia is None:
        return lugar

    lugar_normalizado = _normalizar_comparacion(lugar)
    provincia_normalizada = _normalizar_comparacion(provincia)
    if (
        lugar_normalizado == provincia_normalizada
        or provincia_normalizada.startswith(f"{lugar_normalizado} (")
    ):
        # El Actor documenta valores como "Barcelona (Presencial)" en province;
        # conservar location evita repetir la misma localidad.
        return lugar
    return f"{lugar}, {provincia}"


def _identificador_estable(registro: dict[str, Any]) -> str | None:
    for campo in ("jobId", "jobKey"):
        valor = registro.get(campo)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
        if isinstance(valor, int) and not isinstance(valor, bool):
            return str(valor)
    return None


def _salario(registro: dict[str, Any]) -> str | None:
    salario_explicito = _texto_no_vacio(registro.get("salary"))
    if salario_explicito is not None:
        return salario_explicito

    # El esquema documenta salaryMin/salaryMax/salaryCurrency, no un campo
    # único salary. Se presenta un resumen solo con los valores disponibles.
    minimo = registro.get("salaryMin")
    maximo = registro.get("salaryMax")
    moneda = _texto_no_vacio(registro.get("salaryCurrency"))

    def numero(valor: object) -> str | None:
        if isinstance(valor, bool) or not isinstance(valor, (int, float, str)):
            return None
        texto = str(valor).strip()
        return texto or None

    minimo_texto = numero(minimo)
    maximo_texto = numero(maximo)
    if minimo_texto is None and maximo_texto is None:
        return None
    if minimo_texto is not None and maximo_texto is not None and minimo_texto != maximo_texto:
        resumen = f"{minimo_texto}–{maximo_texto}"
    else:
        resumen = minimo_texto or maximo_texto
    return f"{resumen} {moneda}" if moneda else resumen


def _tecnologias(valor: object, indice: int) -> list[str]:
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise TecnoempleoDataError(
            f"Registro {indice}: 'technologies' debe ser una lista de textos."
        )
    if any(not isinstance(item, str) for item in valor):
        raise TecnoempleoDataError(
            f"Registro {indice}: 'technologies' contiene un valor no textual."
        )
    return [item.strip() for item in valor if item.strip()]


def _metadatos_validos(metadatos: dict[str, Any]) -> tuple[str, str]:
    run_id = _texto_no_vacio(metadatos.get("run_id"))
    captured_at = _texto_no_vacio(metadatos.get("captured_at"))
    if run_id is None:
        raise TecnoempleoDataError("Los metadatos requieren un run_id no vacío.")
    if captured_at is None:
        raise TecnoempleoDataError("Los metadatos requieren captured_at en UTC.")
    try:
        fecha = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise TecnoempleoDataError(
            "captured_at debe ser una fecha ISO 8601 en UTC."
        ) from error
    if fecha.tzinfo is None or fecha.utcoffset() != timedelta(0):
        raise TecnoempleoDataError("captured_at debe incluir una zona horaria UTC.")
    return run_id, captured_at


def normalizar_ofertas_tecnoempleo(
    registros: list[dict[str, Any]],
    metadatos_ejecucion: dict[str, Any],
) -> list[dict[str, Any]]:
    """Normaliza resultados documentados; no lee archivos ni contacta servicios.

    ``publishDateISO`` se conserva en ``published``. Las tecnologías solo salen
    del array estructurado del Actor; nunca se infieren desde la descripción.
    ``descriptionText`` o ``description`` se conserva en ``requirements`` para
    que el filtro y el explorador existentes puedan consultarlo.
    """
    if not isinstance(registros, list):
        raise TecnoempleoDataError("La respuesta de Tecnoempleo debe ser una lista.")
    if not isinstance(metadatos_ejecucion, dict):
        raise TecnoempleoDataError("Los metadatos de ejecución deben ser un diccionario.")
    run_id, captured_at = _metadatos_validos(metadatos_ejecucion)

    ofertas: list[dict[str, Any]] = []
    for indice, registro in enumerate(registros):
        if not isinstance(registro, dict):
            raise TecnoempleoDataError(f"El registro {indice} no es un objeto JSON.")

        source_id = _identificador_estable(registro)
        if source_id is None:
            raise TecnoempleoDataError(
                f"Registro {indice}: falta 'jobId' o 'jobKey' como identificador estable."
            )
        descripcion = _texto_no_vacio(
            registro.get("descriptionText") or registro.get("description")
        )
        salario_min = registro.get("salaryMin")
        salario_max = registro.get("salaryMax")
        moneda = _texto_no_vacio(registro.get("salaryCurrency"))
        oferta = {
            "company": registro.get("company"),
            "title": registro.get("title"),
            "location": _crear_ubicacion(registro),
            "url": registro.get("url"),
            "source": "tecnoempleo",
            "source_id": source_id,
            "published": _texto_no_vacio(registro.get("publishDateISO")),
            "experience": _texto_no_vacio(registro.get("experienceLevel")),
            "technologies": _tecnologias(registro.get("technologies"), indice),
            "contract_type": _texto_no_vacio(
                registro.get("contractType") or registro.get("employmentType")
            ),
            "modality": _texto_no_vacio(registro.get("workArrangement")),
            "salary": _salario(registro),
            "salary_min": salario_min,
            "salary_max": salario_max,
            "salary_currency": moneda,
            "salary_hidden": registro.get("salaryHidden"),
            "requirements": descripcion,
            "source_actor": SOURCE_ACTOR,
            "source_run_id": run_id,
            "extraction_method": "apify_actor",
            "captured_at": captured_at,
        }
        try:
            validar_ofertas([oferta])
        except ErrorDatosOfertas as error:
            raise TecnoempleoDataError(f"Registro {indice}: {error}") from error
        ofertas.append(oferta)

    return ofertas
