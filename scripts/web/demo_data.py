"""Datos inventados que alimentan únicamente la maqueta del dashboard."""

from copy import deepcopy
from typing import Any


DEMO_DASHBOARD: dict[str, Any] = {
    "is_demo": True,
    "notice": "Datos ficticios de demostración · no representan ofertas ni ejecuciones reales.",
    "metrics": [
        {"label": "Ofertas detectadas", "value": "48", "detail": "muestra de ejemplo", "tone": "blue"},
        {"label": "Ofertas relevantes", "value": "12", "detail": "clasificación ficticia", "tone": "cyan"},
        {"label": "Pendientes de revisión", "value": "7", "detail": "fechas o datos por revisar", "tone": "amber"},
        {"label": "Fuentes registradas", "value": "2", "detail": "conectores de ejemplo", "tone": "violet"},
    ],
    "offers": [
        {
            "id": "demo-001", "title": "Técnico/a Helpdesk · Nivel 1", "company": "Nexa Demo",
            "location": "Madrid", "modality": "Híbrido", "source": "JSON de muestra", "score": "94",
        },
        {
            "id": "demo-002", "title": "Junior IT Support Analyst", "company": "Orbit Systems Demo",
            "location": "Madrid", "modality": "Presencial", "source": "InfoJobs · ejemplo", "score": "88",
        },
        {
            "id": "demo-003", "title": "Técnico/a CAU Junior", "company": "Northstar Lab Demo",
            "location": "Alcobendas", "modality": "Híbrido", "source": "JSON de muestra", "score": "82",
        },
        {
            "id": "demo-004", "title": "Junior Systems Administrator", "company": "Cloudline Demo",
            "location": "Madrid", "modality": "Remoto", "source": "InfoJobs · ejemplo", "score": "76",
        },
    ],
    "sources": [
        {"name": "Entrada JSON", "kind": "Local", "state": "Muestra disponible", "accent": "cyan"},
        {"name": "InfoJobs", "kind": "Apify · de pago", "state": "No ejecutado", "accent": "blue"},
    ],
    "runs": [
        {"when": "Hoy · 09:14", "source": "Entrada JSON", "state": "Demostración", "count": "12"},
        {"when": "Ayer · 16:32", "source": "InfoJobs", "state": "Ejemplo ficticio", "count": "5"},
        {"when": "12 nov · 11:08", "source": "Entrada JSON", "state": "Demostración", "count": "8"},
    ],
}


def obtener_datos_demo() -> dict[str, Any]:
    """Devuelve una copia para impedir que una vista altere los datos base."""
    return deepcopy(DEMO_DASHBOARD)
