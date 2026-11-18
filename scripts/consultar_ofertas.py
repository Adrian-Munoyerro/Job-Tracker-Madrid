"""Consultas de solo lectura sobre el almacenamiento persistente de ofertas."""

from copy import deepcopy
import json
from pathlib import Path
from typing import Any


class ConsultaOfertasError(ValueError):
    """Indica que el almacenamiento no puede consultarse con seguridad."""


_RUTA_PREDETERMINADA = (
    Path(__file__).resolve().parent.parent / "data" / "ofertas_detectadas.json"
)


def _leer(ruta: str | Path | None = None) -> dict[str, Any]:
    """Lee el documento persistente y valida su estructura sin modificarlo."""
    archivo = Path(ruta) if ruta is not None else _RUTA_PREDETERMINADA
    if not archivo.exists():
        return {"schema_version": 1, "updated_at": None, "offers": []}
    try:
        with archivo.open("r", encoding="utf-8") as stream:
            datos = json.load(stream)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ConsultaOfertasError(
            f"No se pudo leer el almacenamiento de ofertas: {type(error).__name__}."
        ) from error

    if not isinstance(datos, dict) or datos.get("schema_version") != 1:
        raise ConsultaOfertasError("El almacenamiento tiene una estructura no compatible.")
    registros = datos.get("offers")
    if not isinstance(registros, list):
        raise ConsultaOfertasError("El almacenamiento no contiene una lista de ofertas válida.")
    for indice, registro in enumerate(registros):
        if (
            not isinstance(registro, dict)
            or not isinstance(registro.get("offer"), dict)
            or not isinstance(registro.get("detecciones"), list)
        ):
            raise ConsultaOfertasError(
                f"El registro persistente {indice} tiene una estructura no válida."
            )
    return datos


def consultar_ofertas(ruta: str | Path | None = None) -> list[dict[str, Any]]:
    """Devuelve copias de las ofertas con sus fechas y procedencias persistidas."""
    datos = _leer(ruta)
    ofertas: list[dict[str, Any]] = []
    for registro in datos["offers"]:
        oferta = deepcopy(registro["offer"])
        oferta["first_seen_at"] = registro.get("first_seen_at")
        oferta["last_seen_at"] = registro.get("last_seen_at")
        oferta["detecciones"] = deepcopy(registro["detecciones"])
        ofertas.append(oferta)
    return ofertas


def consultar_detecciones(ruta: str | Path | None = None) -> list[dict[str, Any]]:
    """Devuelve las detecciones guardadas, ordenadas de más recientes a más antiguas."""
    datos = _leer(ruta)
    detecciones: list[dict[str, Any]] = []
    for registro in datos["offers"]:
        for deteccion in registro["detecciones"]:
            detecciones.append(
                {
                    **deepcopy(deteccion),
                    "title": registro["offer"].get("title"),
                }
            )
    return sorted(
        detecciones,
        key=lambda item: str(item.get("detected_at") or ""),
        reverse=True,
    )
