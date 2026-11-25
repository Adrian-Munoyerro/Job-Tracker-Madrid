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
ESTADOS_CANDIDATURA = (
    "no_iniciada", "preparando", "enviada", "entrevista", "oferta", "rechazada", "retirada",
)
INTENCIONES_EXCEL = ("preserve", "set", "clear")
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


def _intencion_guardada(registro: dict[str, Any], campo: str, valor: str) -> str:
    """Infere compatiblemente el intent antiguo; vacío significa preserve, nunca clear."""
    clave = f"{campo}_intencion"
    intencion = registro.get(clave)
    if intencion in INTENCIONES_EXCEL:
        return intencion
    return "set" if valor else "preserve"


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
        or not isinstance(datos.get("excel_sync_pending_all", False), bool)
    ):
        raise DecisionesOfertasError("El archivo de decisiones tiene una estructura no válida.")
    for clave, decision in datos["decisions"].items():
        if (
            not isinstance(clave, str)
            or not isinstance(decision, dict)
            or decision.get("decision") not in ESTADOS_DECISION
            or not isinstance(decision.get("notes", ""), str)
            or decision.get("estado_candidatura", "") not in ("", *ESTADOS_CANDIDATURA)
            or decision.get("estado_candidatura_intencion", "preserve") not in INTENCIONES_EXCEL
            or decision.get("notas_intencion", "preserve") not in INTENCIONES_EXCEL
            # En el esquema v1 antiguo, la presencia de una entrada implica
            # que la persona ya la guardó explícitamente.
            or not isinstance(decision.get("decision_definida", True), bool)
            or not isinstance(decision.get("excel_sync_pending", False), bool)
            or (decision.get("url_key") is not None and not isinstance(decision["url_key"], str))
        ):
            raise DecisionesOfertasError("Hay una decisión personal con formato no válido.")
    return datos


def buscar_decision(
    oferta: dict[str, Any], decisiones: dict[str, Any]
) -> dict[str, Any]:
    """Busca por identidad primaria o por la URL normalizada guardada como alias."""
    identidad = clave_identidad_oferta(oferta)
    if identidad is None:
        return {
            "decision": "sin_revisar", "notes": "", "estado_candidatura": "",
            "decision_definida": False, "excel_sync_pending": False,
            "estado_candidatura_intencion": "preserve", "notas_intencion": "preserve",
        }
    clave, url_key = identidad
    almacenadas = decisiones.get("decisions", {})
    entrada = almacenadas.get(clave)
    if entrada is None and url_key is not None:
        entrada = next(
            (valor for valor in almacenadas.values() if valor.get("url_key") == url_key),
            None,
        )
    if entrada is None:
        return {
            "decision": "sin_revisar", "notes": "", "estado_candidatura": "",
            "decision_definida": False, "excel_sync_pending": False,
            "estado_candidatura_intencion": "preserve", "notas_intencion": "preserve",
        }
    return {
        "decision": entrada["decision"],
        "notes": entrada.get("notes", ""),
        "estado_candidatura": entrada.get("estado_candidatura", ""),
        "estado_candidatura_intencion": _intencion_guardada(
            entrada, "estado_candidatura", entrada.get("estado_candidatura", "")
        ),
        "notas_intencion": _intencion_guardada(entrada, "notas", entrada.get("notes", "")),
        "decision_definida": entrada.get("decision_definida", True),
        "excel_sync_pending": (
            entrada.get("excel_sync_pending", False)
            or decisiones.get("excel_sync_pending_all", False)
        ),
    }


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
    *,
    estado_candidatura: str = "",
    estado_candidatura_intencion: str | None = None,
    notas_intencion: str | None = None,
) -> dict[str, Any]:
    """Guarda la decisión y las notas sin tocar el almacenamiento de ofertas."""
    if not isinstance(oferta, dict):
        raise DecisionesOfertasError("La oferta debe ser un diccionario.")
    if decision not in ESTADOS_DECISION:
        raise DecisionesOfertasError("La decisión personal seleccionada no es válida.")
    if not isinstance(notes, str):
        raise DecisionesOfertasError("Las notas personales deben ser texto.")
    if estado_candidatura not in ("", *ESTADOS_CANDIDATURA):
        raise DecisionesOfertasError("El estado de candidatura seleccionado no es válido.")
    if estado_candidatura_intencion is not None and estado_candidatura_intencion not in INTENCIONES_EXCEL:
        raise DecisionesOfertasError("La intención del estado de candidatura no es válida.")
    if notas_intencion is not None and notas_intencion not in INTENCIONES_EXCEL:
        raise DecisionesOfertasError("La intención de las notas personales no es válida.")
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
        previo = almacenadas.get(clave_final, {})
        estado_intencion = estado_candidatura_intencion or (
            "set" if estado_candidatura else "preserve"
        )
        notas_intencion_final = notas_intencion or ("set" if notes else "preserve")
        estado_anterior = previo.get("estado_candidatura", "")
        notas_anteriores = previo.get("notes", "")
        if estado_intencion == "preserve":
            estado_candidatura = estado_anterior
        elif estado_intencion == "clear":
            estado_candidatura = ""
        elif not estado_candidatura:
            raise DecisionesOfertasError("Para establecer un estado de candidatura, selecciona un valor.")
        if notas_intencion_final == "preserve":
            notes = notas_anteriores
        elif notas_intencion_final == "clear":
            notes = ""
        elif not notes.strip():
            raise DecisionesOfertasError("Para establecer una nota, escribe un valor o selecciona 'clear'.")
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
            "estado_candidatura": estado_candidatura,
            "estado_candidatura_intencion": estado_intencion,
            "notas_intencion": notas_intencion_final,
            "decision_definida": True,
            "excel_sync_pending": previo.get("excel_sync_pending", False),
        }
        _escribir_atomico(_ruta(ruta), datos)
        return {
            "decision": decision,
            "notes": notes,
            "estado_candidatura": estado_candidatura,
            "estado_candidatura_intencion": estado_intencion,
            "notas_intencion": notas_intencion_final,
            "decision_definida": True,
            "excel_sync_pending": previo.get("excel_sync_pending", False),
        }


def marcar_sincronizacion_excel_pendiente(
    oferta: dict[str, Any], pendiente: bool, ruta: str | Path | None = None
) -> None:
    """Registra únicamente el estado de reintento, sin guardar errores sensibles."""
    if not isinstance(pendiente, bool):
        raise DecisionesOfertasError("El estado de sincronización debe ser booleano.")
    identidad = clave_identidad_oferta(oferta)
    if identidad is None:
        raise DecisionesOfertasError("La oferta no tiene identidad válida para registrar sincronización.")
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
        registro = almacenadas.get(clave_final)
        if registro is None:
            source_id = oferta.get("source_id")
            source_id_valido = (
                isinstance(source_id, (str, int))
                and not isinstance(source_id, bool)
                and bool(str(source_id).strip())
            )
            registro = {
                "source": oferta.get("source") if isinstance(oferta.get("source"), str) else None,
                "source_id": str(source_id) if source_id_valido else None,
                "url_key": url_key,
                "decision": "sin_revisar",
                "notes": "",
                "estado_candidatura": "",
                "estado_candidatura_intencion": "preserve",
                "notas_intencion": "preserve",
                "decision_definida": False,
            }
            almacenadas[clave_final] = registro
        registro["excel_sync_pending"] = pendiente
        _escribir_atomico(_ruta(ruta), datos)


def marcar_sincronizacion_excel_global(pendiente: bool, ruta: str | Path | None = None) -> None:
    """Marca el libro completo como pendiente, por ejemplo tras una búsqueda."""
    if not isinstance(pendiente, bool):
        raise DecisionesOfertasError("El estado de sincronización debe ser booleano.")
    with _LOCK:
        datos = leer_decisiones(ruta)
        datos["excel_sync_pending_all"] = pendiente
        if not pendiente:
            for decision in datos["decisions"].values():
                decision["excel_sync_pending"] = False
        _escribir_atomico(_ruta(ruta), datos)
