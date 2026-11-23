"""Diagnosticos tecnicos seguros para fallos de fuentes externas."""

from __future__ import annotations

from dataclasses import dataclass
import re

from apify_client.errors import ApifyApiError


_ESTADOS_ACTOR = {
    "READY", "RUNNING", "SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTING", "ABORTED"
}
_IDENTIFICADOR_SEGURO = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_TIPO_APIFY_SEGURO = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


@dataclass(frozen=True)
class DiagnosticoTecnicoFuente:
    """Lista blanca de metadatos; no almacena el texto de la excepcion."""

    fase: str
    tipo_excepcion: str
    codigo_http: int | None = None
    tipo_apify: str | None = None
    estado_actor: str | None = None
    run_id: str | None = None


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
    estado_seguro = estado_actor if isinstance(estado_actor, str) and estado_actor in _ESTADOS_ACTOR else None
    run_id_seguro = run_id if isinstance(run_id, str) and _IDENTIFICADOR_SEGURO.fullmatch(run_id) else None
    fase_segura = fase if _IDENTIFICADOR_SEGURO.fullmatch(fase) else "unknown_phase"
    return DiagnosticoTecnicoFuente(
        fase=fase_segura,
        tipo_excepcion=nombre_tipo,
        codigo_http=codigo_http,
        tipo_apify=tipo_apify,
        estado_actor=estado_seguro,
        run_id=run_id_seguro,
    )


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
    if isinstance(diagnostico.estado_actor, str) and diagnostico.estado_actor in _ESTADOS_ACTOR:
        partes.append(f"estado={diagnostico.estado_actor}")
    if isinstance(diagnostico.run_id, str) and _IDENTIFICADOR_SEGURO.fullmatch(diagnostico.run_id):
        partes.append(f"run_id={diagnostico.run_id}")
    return "Diagnostico Apify: " + "; ".join(partes)
