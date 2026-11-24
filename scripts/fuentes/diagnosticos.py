"""Diagnosticos tecnicos seguros para fallos de fuentes externas."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from itertools import islice
import math
import re

from apify_client.errors import ApifyApiError


_ESTADOS_ACTOR = {
    "READY", "RUNNING", "SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTING", "ABORTED"
}
_IDENTIFICADOR_SEGURO = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_TIPO_APIFY_SEGURO = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
_UUID_SEGURO = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-8][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
)
_IMPORTE_SEGURO = re.compile(
    r"^(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?$"
)
_IMPORTE_EN_MENSAJE = re.compile(
    r"(?i)\b(?P<campo>minimalMaxTotalChargeUsd|minimumMaxTotalChargeUsd|"
    r"minTotalChargeUsd|minimumChargeUsd|minChargeUsd|"
    r"receivedMaxTotalChargeUsd|requestedMaxTotalChargeUsd|"
    r"providedMaxTotalChargeUsd|maxTotalChargeUsd|"
    r"minimal_max_total_charge_usd|minimum_max_total_charge_usd|"
    r"min_total_charge_usd|minimum_charge_usd|min_charge_usd|"
    r"received_max_total_charge_usd|requested_max_total_charge_usd|"
    r"provided_max_total_charge_usd|max_total_charge_usd)\b\s*[:=]\s*"
    r"\$?(?P<valor>(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?)"
)
_REQUEST_ID_EN_MENSAJE = re.compile(
    r"(?i)\b(?:requestId|request_id|x-request-id)\b\s*[:=]\s*"
    r"(?P<valor>[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})\b"
)
_CLAVES_MINIMO_USD = {
    "minimalmaxtotalchargeusd", "minimummaxtotalchargeusd", "mintotalchargeusd",
    "minimumchargeusd", "minchargeusd",
}
_CLAVES_TOPE_USD = {
    "maxtotalchargeusd", "receivedmaxtotalchargeusd", "requestedmaxtotalchargeusd",
    "providedmaxtotalchargeusd",
}
_CLAVES_REQUEST_ID = {"requestid", "xrequestid", "apifyrequestid"}
_MAX_EXCEPCIONES_ENCADENADAS = 16


@dataclass(frozen=True)
class DiagnosticoTecnicoFuente:
    """Lista blanca de metadatos; no almacena el texto de la excepcion."""

    fase: str
    tipo_excepcion: str
    codigo_http: int | None = None
    tipo_apify: str | None = None
    minimo_total_usd: str | None = None
    tope_total_usd: str | None = None
    request_id: str | None = None
    estado_actor: str | None = None
    run_id: str | None = None
    tipos_causa: tuple[str, ...] = ()
    errno: int | None = None
    winerror: int | None = None
    intento: int | None = None


def _recorrer_cadena_excepciones(error: BaseException) -> list[BaseException]:
    """Recorre cause/context sin ciclos y con un límite defensivo."""
    pendientes = [error]
    visitadas: set[int] = set()
    resultado: list[BaseException] = []
    while pendientes and len(resultado) < _MAX_EXCEPCIONES_ENCADENADAS:
        actual = pendientes.pop()
        identidad = id(actual)
        if identidad in visitadas:
            continue
        visitadas.add(identidad)
        resultado.append(actual)
        try:
            contexto = actual.__context__
            causa = actual.__cause__
        except Exception:
            continue
        # La causa explícita tiene prioridad; el contexto queda como alternativa.
        if contexto is not None:
            pendientes.append(contexto)
        if causa is not None:
            pendientes.append(causa)
    return resultado


def _codigo_entero_seguro(error: BaseException, atributo: str, *, minimo: int) -> int | None:
    """Lee únicamente códigos enteros acotados, sin aceptar bool."""
    try:
        valor = getattr(error, atributo, None)
    except Exception:
        return None
    if type(valor) is not int or not minimo <= valor <= 2_147_483_647:
        return None
    return valor


def diagnosticar_excepcion(
    error: BaseException,
    fase: str,
    *,
    estado_actor: object = None,
    run_id: object = None,
) -> DiagnosticoTecnicoFuente:
    """Extrae solo atributos tecnicos de tipo y formato conocidos."""
    nombre_tipo = type(error).__name__
    if not _IDENTIFICADOR_SEGURO.fullmatch(nombre_tipo):
        nombre_tipo = "UnknownException"
    codigo_http = getattr(error, "status_code", None)
    if type(codigo_http) is not int or not 100 <= codigo_http <= 599:
        codigo_http = None
    tipo_apify = getattr(error, "type", None) if isinstance(error, ApifyApiError) else None
    if not isinstance(tipo_apify, str) or not _TIPO_APIFY_SEGURO.fullmatch(tipo_apify):
        tipo_apify = None
    minimo_total_usd, tope_total_usd, request_id = _extraer_detalles_apify(error)
    estado_seguro = estado_actor if isinstance(estado_actor, str) and estado_actor in _ESTADOS_ACTOR else None
    run_id_seguro = run_id if isinstance(run_id, str) and _IDENTIFICADOR_SEGURO.fullmatch(run_id) else None
    fase_segura = fase if _IDENTIFICADOR_SEGURO.fullmatch(fase) else "unknown_phase"
    cadena = _recorrer_cadena_excepciones(error)
    tipos_causa = tuple(
        nombre
        for elemento in cadena[1:]
        if (nombre := type(elemento).__name__)
        and _IDENTIFICADOR_SEGURO.fullmatch(nombre)
    )
    errno = next(
        (codigo for elemento in cadena if (codigo := _codigo_entero_seguro(elemento, "errno", minimo=0)) is not None),
        None,
    )
    winerror = next(
        (codigo for elemento in cadena if (codigo := _codigo_entero_seguro(elemento, "winerror", minimo=0)) is not None),
        None,
    )
    intento = next(
        (codigo for elemento in cadena if (codigo := _codigo_entero_seguro(elemento, "attempt", minimo=1)) is not None),
        None,
    )
    return DiagnosticoTecnicoFuente(
        fase=fase_segura,
        tipo_excepcion=nombre_tipo,
        codigo_http=codigo_http,
        tipo_apify=tipo_apify,
        minimo_total_usd=minimo_total_usd,
        tope_total_usd=tope_total_usd,
        request_id=request_id,
        estado_actor=estado_seguro,
        run_id=run_id_seguro,
        tipos_causa=tipos_causa,
        errno=errno,
        winerror=winerror,
        intento=intento,
    )


def _formatear_importe_seguro(valor: object) -> str | None:
    """Acepta solo valores numéricos decimales no negativos y finitos."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, float) and not math.isfinite(valor):
        return None
    if not isinstance(valor, (str, int, float, Decimal)):
        return None
    texto = str(valor)
    if len(texto) > 64 or not _IMPORTE_SEGURO.fullmatch(texto):
        return None
    try:
        numero = Decimal(texto)
    except InvalidOperation:
        return None
    if not numero.is_finite() or numero < 0 or not -12 <= numero.adjusted() <= 12:
        return None
    return format(numero.normalize(), "f")


def _recorrer_campos_apify(valor: object, profundidad: int = 0):
    """Recorre estructuras pequeñas de ``error.data`` sin convertirlas a texto."""
    if profundidad > 4:
        return
    if isinstance(valor, dict):
        for clave, contenido in islice(valor.items(), 100):
            if isinstance(clave, str):
                yield clave.casefold().replace("_", "").replace("-", ""), contenido
            yield from _recorrer_campos_apify(contenido, profundidad + 1)
    elif isinstance(valor, list):
        for contenido in valor[:100]:
            yield from _recorrer_campos_apify(contenido, profundidad + 1)


def _extraer_detalles_apify(error: BaseException) -> tuple[str | None, str | None, str | None]:
    """Extrae únicamente importes y request ID con nombres/campos explícitos."""
    if not isinstance(error, ApifyApiError):
        return None, None, None

    minimo: str | None = None
    tope: str | None = None
    request_id: str | None = None
    for clave, valor in _recorrer_campos_apify(getattr(error, "data", None)):
        importe = _formatear_importe_seguro(valor)
        if minimo is None and clave in _CLAVES_MINIMO_USD:
            minimo = importe
        if tope is None and clave in _CLAVES_TOPE_USD:
            tope = importe
        if request_id is None and clave in _CLAVES_REQUEST_ID:
            if isinstance(valor, str) and _UUID_SEGURO.fullmatch(valor):
                request_id = valor

    mensaje = getattr(error, "message", None)
    if isinstance(mensaje, str):
        for coincidencia in _IMPORTE_EN_MENSAJE.finditer(mensaje):
            importe = _formatear_importe_seguro(coincidencia.group("valor"))
            campo = coincidencia.group("campo").casefold().replace("_", "")
            if minimo is None and ("minimum" in campo or "minimal" in campo or "mintotal" in campo or "mincharge" in campo):
                minimo = importe
            elif tope is None and ("received" in campo or "requested" in campo or "provided" in campo or campo == "maxtotalchargeusd"):
                tope = importe
        if request_id is None:
            coincidencia_id = _REQUEST_ID_EN_MENSAJE.search(mensaje)
            if coincidencia_id:
                request_id = coincidencia_id.group("valor")

    return minimo, tope, request_id


def formatear_diagnostico_fuente(
    fuente_id: str,
    diagnostico: DiagnosticoTecnicoFuente,
) -> str:
    """Formatea el diagnóstico seguro sin mensajes ni datos de entrada."""
    fuente_segura = fuente_id if isinstance(fuente_id, str) and _IDENTIFICADOR_SEGURO.fullmatch(fuente_id) else "unknown_source"
    fase = (
        diagnostico.fase
        if isinstance(diagnostico.fase, str) and _IDENTIFICADOR_SEGURO.fullmatch(diagnostico.fase)
        else "unknown_phase"
    )
    tipo = (
        diagnostico.tipo_excepcion
        if isinstance(diagnostico.tipo_excepcion, str)
        and _IDENTIFICADOR_SEGURO.fullmatch(diagnostico.tipo_excepcion)
        else "UnknownException"
    )
    partes = [f"fuente={fuente_segura}", f"fase={fase}", f"tipo={tipo}"]
    if type(diagnostico.codigo_http) is int and 100 <= diagnostico.codigo_http <= 599:
        partes.append(f"http={diagnostico.codigo_http}")
    if isinstance(diagnostico.tipo_apify, str) and _TIPO_APIFY_SEGURO.fullmatch(diagnostico.tipo_apify):
        partes.append(f"apify_type={diagnostico.tipo_apify}")
    if diagnostico.minimo_total_usd is not None:
        importe = _formatear_importe_seguro(diagnostico.minimo_total_usd)
        if importe is not None:
            partes.append(f"minimum_max_total_charge_usd={importe}")
    if diagnostico.tope_total_usd is not None:
        importe = _formatear_importe_seguro(diagnostico.tope_total_usd)
        if importe is not None:
            partes.append(f"received_max_total_charge_usd={importe}")
    if isinstance(diagnostico.request_id, str) and _UUID_SEGURO.fullmatch(diagnostico.request_id):
        partes.append(f"request_id={diagnostico.request_id}")
    if isinstance(diagnostico.estado_actor, str) and diagnostico.estado_actor in _ESTADOS_ACTOR:
        partes.append(f"estado={diagnostico.estado_actor}")
    if isinstance(diagnostico.run_id, str) and _IDENTIFICADOR_SEGURO.fullmatch(diagnostico.run_id):
        partes.append(f"run_id={diagnostico.run_id}")
    tipos_causa = tuple(
        tipo for tipo in diagnostico.tipos_causa
        if isinstance(tipo, str) and _IDENTIFICADOR_SEGURO.fullmatch(tipo)
    )
    if tipos_causa:
        partes.append(f"causas={'>'.join(tipos_causa[:_MAX_EXCEPCIONES_ENCADENADAS - 1])}")
    for nombre, valor in (
        ("errno", diagnostico.errno),
        ("winerror", diagnostico.winerror),
    ):
        if type(valor) is int and 0 <= valor <= 2_147_483_647:
            partes.append(f"{nombre}={valor}")
    if type(diagnostico.intento) is int and 1 <= diagnostico.intento <= 2_147_483_647:
        partes.append(f"intento={diagnostico.intento}")
    return "Diagnostico Apify: " + "; ".join(partes)
