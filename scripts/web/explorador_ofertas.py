"""Preparación, filtrado y ordenación de filas del explorador de ofertas."""

from typing import Any
import unicodedata

from scripts.decisiones_ofertas import buscar_decision, clave_identidad_oferta
from scripts.filtrar_ofertas import filtrar_ofertas


CLASIFICACIONES = {
    "relevantes": "Relevante",
    "pendientes_revision": "Pendiente de revisión",
    "descartadas": "Descartada",
}
DECISIONES = {
    "sin_revisar": "Sin revisar",
    "interesante": "Interesante",
    "en_seguimiento": "En seguimiento",
    "descartada": "Descartada",
}
ESTADOS_CANDIDATURA = {
    "": "Sin indicar",
    "no_iniciada": "No iniciada",
    "preparando": "Preparando candidatura",
    "enviada": "Candidatura enviada",
    "entrevista": "Entrevista",
    "oferta": "Oferta recibida",
    "rechazada": "Rechazada",
    "retirada": "Retirada",
}


def _normalizar_busqueda(valor: str) -> str:
    descompuesto = unicodedata.normalize("NFD", valor)
    sin_acentos = "".join(
        caracter for caracter in descompuesto
        if unicodedata.category(caracter) != "Mn"
    )
    return " ".join(sin_acentos.casefold().split())


def validar_enlace_externo(url: Any) -> str | None:
    """Acepta enlaces HTTP(S) con host y puerto válido; devuelve el original."""
    from urllib.parse import urlsplit

    if not isinstance(url, str) or not url or "\\" in url or any(caracter.isspace() for caracter in url):
        return None
    try:
        partes = urlsplit(url)
        hostname = partes.hostname
        _ = partes.port
    except ValueError:
        return None
    if (
        partes.scheme.casefold() not in {"http", "https"}
        or not hostname
        or partes.username is not None
        or partes.password is not None
        or partes.netloc.endswith(":")
    ):
        return None
    return url


def construir_filas_explorador(
    ofertas: list[dict[str, Any]],
    configuracion: dict[str, Any],
    decisiones: dict[str, Any],
) -> list[dict[str, Any]]:
    """Añade clasificación y decisión personal a copias de las ofertas reales."""
    clasificacion = filtrar_ofertas(ofertas, configuracion)
    filas: list[dict[str, Any]] = []
    for categoria, registros in clasificacion.items():
        for registro in registros:
            oferta = registro["oferta"]
            identidad = clave_identidad_oferta(oferta)
            if identidad is None:
                identidad_texto = f"sin-identidad:{len(filas)}"
            else:
                identidad_texto = identidad[0]
            decision = buscar_decision(oferta, decisiones)
            requirements = oferta.get("requirements") or oferta.get("requirementMin") or ""
            if isinstance(requirements, list):
                requirements = " ".join(str(item) for item in requirements)
            elif not isinstance(requirements, str):
                requirements = str(requirements) if requirements else ""
            filas.append({
                "id": identidad_texto,
                "title": _texto(oferta.get("title"), "(sin puesto)"),
                "company": _texto(oferta.get("company"), "(sin empresa)"),
                "location": _texto(oferta.get("location"), "(sin ubicación)"),
                "modality": _texto(oferta.get("modality"), "No indicada"),
                "source": _texto(oferta.get("source"), "No indicada"),
                "salary": _texto(oferta.get("salary"), "—"),
                "experience": _texto(oferta.get("experience"), "No indicada"),
                "score": registro["puntuacion"],
                "classification": CLASIFICACIONES.get(categoria, categoria),
                "classification_key": categoria,
                "personal_decision": decision["decision"],
                "personal_decision_label": DECISIONES[decision["decision"]],
                "application_status": decision.get("estado_candidatura", ""),
                "application_status_label": ESTADOS_CANDIDATURA.get(
                    decision.get("estado_candidatura", ""), "Sin indicar"
                ),
                "application_status_intent": decision.get("estado_candidatura_intencion", "preserve"),
                "notes": decision["notes"],
                "notes_intent": decision.get("notas_intencion", "preserve"),
                "excel_sync_pending": decision.get("excel_sync_pending", False),
                "requirements": requirements,
                "url": oferta.get("url"),
                "safe_url": validar_enlace_externo(oferta.get("url")),
                "first_seen_at": oferta.get("first_seen_at"),
                "last_seen_at": oferta.get("last_seen_at"),
                "offer": dict(oferta),
            })
    return filas


def _texto(valor: Any, por_defecto: str) -> str:
    return valor.strip() if isinstance(valor, str) and valor.strip() else por_defecto


def filtrar_y_ordenar_ofertas(
    filas: list[dict[str, Any]],
    *,
    texto: str = "",
    fuente: str = "",
    clasificacion: str = "",
    modalidad: str = "",
    decision: str = "",
    orden: str = "puntuacion",
) -> list[dict[str, Any]]:
    """Combina filtros seleccionados y aplica un orden determinista."""
    consulta = _normalizar_busqueda(texto)
    resultado = []
    for fila in filas:
        if consulta:
            campos = (
                fila.get("title", ""), fila.get("company", ""),
                fila.get("location", ""), fila.get("requirements", ""),
            )
            texto_oferta = _normalizar_busqueda(" ".join(str(campo) for campo in campos))
            if consulta not in texto_oferta:
                continue
        if fuente and fila.get("source") != fuente:
            continue
        if clasificacion and fila.get("classification_key") != clasificacion:
            continue
        if modalidad and fila.get("modality") != modalidad:
            continue
        if decision and fila.get("personal_decision") != decision:
            continue
        resultado.append(fila)

    if orden == "puntuacion":
        resultado.sort(key=lambda item: (-int(item.get("score") or 0), str(item.get("company", "")).casefold()))
    elif orden == "fecha_deteccion":
        resultado.sort(key=lambda item: (str(item.get("last_seen_at") or ""), str(item.get("company", "")).casefold()), reverse=True)
    elif orden == "empresa":
        resultado.sort(key=lambda item: (str(item.get("company", "")).casefold(), str(item.get("title", "")).casefold()))
    else:
        raise ValueError("Orden no válido: puntuacion, fecha_deteccion o empresa.")
    return resultado


def opciones_filtro(filas: list[dict[str, Any]], campo: str) -> list[str]:
    """Devuelve valores existentes para llenar filtros sin inventar opciones."""
    return sorted({str(fila[campo]) for fila in filas if fila.get(campo)}, key=str.casefold)
