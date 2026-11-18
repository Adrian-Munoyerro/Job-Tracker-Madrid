"""Almacenamiento independiente de decisiones y notas personales sobre ofertas."""

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import unicodedata


class DecisionesOfertasError(ValueError):
    """Indica que las decisiones personales no se pueden leer o guardar."""


ESTADOS_DECISION = ("sin_revisar", "interesante", "en_seguimiento", "descartada")
_SCHEMA_VERSION = 1
_RUTA_PREDETERMINADA = (
    Path(__file__).resolve().parent.parent / "data" / "decisiones_personales.json"
)
_LOCK = threading.RLock()
_PARAMETROS_SEGUIMIENTO = {"fbclid", "gclid", "ref", "refid", "trk", "trackingid"}


def _texto_normalizado(valor: str) -> str:
    descompuesto = unicodedata.normalize("NFD", valor)
    sin_acentos = "".join(
        caracter for caracter in descompuesto
        if unicodedata.category(caracter) != "Mn"
    )
    return " ".join(sin_acentos.casefold().split())


def normalizar_url_oferta(url: Any) -> str | None:
    """Devuelve una clave estable HTTP(S), ignorando fragmentos y seguimiento."""
    if not isinstance(url, str) or not url or any(char.isspace() for char in url):
        return None
    try:
        partes = urlsplit(url)
        hostname = partes.hostname
        puerto = partes.port
    except ValueError:
        return None
    esquema = partes.scheme.casefold()
    if esquema not in {"http", "https"} or not hostname or partes.username or partes.password:
        return None
    if partes.netloc.endswith(":"):
        return None
    puerto_default = 80 if esquema == "http" else 443
    puerto_normalizado = None if puerto in (None, puerto_default) else puerto
    autoridad = hostname.casefold()
    if puerto_normalizado is not None:
        autoridad = f"{autoridad}:{puerto_normalizado}"
    ruta = partes.path.rstrip("/") or "/"
    consulta = sorted(
        (nombre, valor)
        for nombre, valor in parse_qsl(partes.query, keep_blank_values=True)
        if not nombre.casefold().replace("-", "_").startswith("utm_")
        and nombre.casefold().replace("_", "").replace("-", "") not in _PARAMETROS_SEGUIMIENTO
    )
    esquema_clave = "http+https" if puerto_normalizado is None else esquema
    return urlunsplit((esquema_clave, autoridad, ruta, urlencode(consulta), ""))


def clave_identidad_oferta(oferta: dict[str, Any]) -> tuple[str, str | None] | None:
    """Usa source/source_id primero y una URL normalizada como identidad alternativa."""
    source = oferta.get("source")
    source_id = oferta.get("source_id")
    url_key = normalizar_url_oferta(oferta.get("url"))
    if (
        isinstance(source, str) and source.strip()
        and not isinstance(source_id, bool)
        and isinstance(source_id, (str, int))
        and str(source_id).strip()
    ):
        return f"source:{_texto_normalizado(source)}:{str(source_id).strip()}", url_key
    if url_key is not None:
        return f"url:{url_key}", url_key
    return None


def _ruta(ruta: str | Path | None) -> Path:
    return Path(ruta) if ruta is not None else _RUTA_PREDETERMINADA


def leer_decisiones(ruta: str | Path | None = None) -> dict[str, Any]:
    """Lee decisiones personales; un archivo corrupto nunca se reemplaza."""
    archivo = _ruta(ruta)
    if not archivo.exists():
        return {"schema_version": _SCHEMA_VERSION, "decisions": {}}
    try:
        with archivo.open("r", encoding="utf-8") as stream:
            datos = json.load(stream)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DecisionesOfertasError(
            f"No se pudieron leer las decisiones personales ({type(error).__name__})."
        ) from error
    if (
        not isinstance(datos, dict)
        or type(datos.get("schema_version")) is not int
        or datos["schema_version"] != _SCHEMA_VERSION
        or not isinstance(datos.get("decisions"), dict)
    ):
        raise DecisionesOfertasError("El archivo de decisiones tiene una estructura no válida.")
    for clave, decision in datos["decisions"].items():
        if (
            not isinstance(clave, str)
            or not isinstance(decision, dict)
            or decision.get("decision") not in ESTADOS_DECISION
            or not isinstance(decision.get("notes", ""), str)
            or (decision.get("url_key") is not None and not isinstance(decision["url_key"], str))
        ):
            raise DecisionesOfertasError("Hay una decisión personal con formato no válido.")
    return datos


def buscar_decision(
    oferta: dict[str, Any], decisiones: dict[str, Any]
) -> dict[str, str]:
    """Busca por identidad primaria o por la URL normalizada guardada como alias."""
    identidad = clave_identidad_oferta(oferta)
    if identidad is None:
        return {"decision": "sin_revisar", "notes": ""}
    clave, url_key = identidad
    almacenadas = decisiones.get("decisions", {})
    entrada = almacenadas.get(clave)
    if entrada is None and url_key is not None:
        entrada = next(
            (valor for valor in almacenadas.values() if valor.get("url_key") == url_key),
            None,
        )
    if entrada is None:
        return {"decision": "sin_revisar", "notes": ""}
    return {"decision": entrada["decision"], "notes": entrada.get("notes", "")}


def _escribir_atomico(archivo: Path, datos: dict[str, Any]) -> None:
    temporal: str | None = None
    try:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", prefix=f".{archivo.name}.",
            suffix=".tmp", dir=archivo.parent, delete=False,
        ) as stream:
            temporal = stream.name
            json.dump(datos, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporal, archivo)
    except (OSError, TypeError, ValueError) as error:
        raise DecisionesOfertasError("No se pudieron guardar las decisiones personales.") from error
    finally:
        if temporal is not None and os.path.exists(temporal):
            try:
                os.unlink(temporal)
            except OSError:
                pass


def guardar_decision(
    oferta: dict[str, Any],
    decision: str,
    notes: str = "",
    ruta: str | Path | None = None,
) -> dict[str, str]:
    """Guarda la decisión y las notas sin tocar el almacenamiento de ofertas."""
    if not isinstance(oferta, dict):
        raise DecisionesOfertasError("La oferta debe ser un diccionario.")
    if decision not in ESTADOS_DECISION:
        raise DecisionesOfertasError("La decisión personal seleccionada no es válida.")
    if not isinstance(notes, str):
        raise DecisionesOfertasError("Las notas personales deben ser texto.")
    identidad = clave_identidad_oferta(oferta)
    if identidad is None:
        raise DecisionesOfertasError("La oferta no tiene source/source_id ni URL válida para identificarla.")

    with _LOCK:
        datos = leer_decisiones(ruta)
        clave, url_key = identidad
        almacenadas = datos["decisions"]
        clave_existente = clave if clave in almacenadas else None
        if clave_existente is None and url_key is not None:
            clave_existente = next(
                (actual for actual, valor in almacenadas.items() if valor.get("url_key") == url_key),
                None,
            )
        clave_final = clave_existente or clave
        source_id = oferta.get("source_id")
        source_id_valido = (
            isinstance(source_id, (str, int))
            and not isinstance(source_id, bool)
            and bool(str(source_id).strip())
        )
        almacenadas[clave_final] = {
            "source": oferta.get("source") if isinstance(oferta.get("source"), str) else None,
            "source_id": str(source_id) if source_id_valido else None,
            "url_key": url_key,
            "decision": decision,
            "notes": notes,
        }
        _escribir_atomico(_ruta(ruta), datos)
        return {"decision": decision, "notes": notes}
