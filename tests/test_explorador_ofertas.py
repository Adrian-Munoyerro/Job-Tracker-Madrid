"""Pruebas de búsqueda, filtros y presentación del explorador."""

import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from scripts.web.explorador_ofertas import (
    construir_filas_explorador,
    filtrar_y_ordenar_ofertas,
    validar_enlace_externo,
)


def fila(
    empresa, puesto="Soporte", *, location="Madrid", requirements="Windows y Active Directory",
    source="Portal A", modality="Híbrido", score=3, category="relevantes",
    personal="sin_revisar", seen="2026-11-18T10:00:00+00:00",
):
    return {
        "id": empresa + puesto,
        "company": empresa,
        "title": puesto,
        "location": location,
        "requirements": requirements,
        "source": source,
        "modality": modality,
        "score": score,
        "classification_key": category,
        "personal_decision": personal,
        "last_seen_at": seen,
    }


class ExploradorOfertasTests(unittest.TestCase):
    def test_busca_texto_en_puesto_empresa_ubicacion_y_requisitos_sin_acentos(self):
        filas = [fila("Técnica Norte", "Administración", location="Alcalá", requirements="Active Directory")]
        self.assertEqual(len(filtrar_y_ordenar_ofertas(filas, texto="tecnica")), 1)
        self.assertEqual(len(filtrar_y_ordenar_ofertas(filas, texto="active directory")), 1)
        self.assertEqual(len(filtrar_y_ordenar_ofertas(filas, texto="alcala")), 1)
        self.assertEqual(filtrar_y_ordenar_ofertas(filas, texto="no existe"), [])

    def test_combina_fuente_clasificacion_modalidad_y_decision(self):
        filas = [
            fila("A", source="Portal A", category="relevantes", personal="interesante"),
            fila("B", source="Portal B", category="descartadas", personal="descartada", modality="Remoto"),
            fila("C", source="Portal A", category="pendientes_revision", personal="interesante"),
        ]
        filtradas = filtrar_y_ordenar_ofertas(
            filas, fuente="Portal A", clasificacion="pendientes_revision",
            modalidad="Híbrido", decision="interesante",
        )
        self.assertEqual([item["company"] for item in filtradas], ["C"])

    def test_ordena_por_puntuacion_fecha_y_empresa(self):
        filas = [
            fila("Zulu", score=1, seen="2026-11-17T09:00:00+00:00"),
            fila("Alfa", score=8, seen="2026-11-16T09:00:00+00:00"),
            fila("Beta", score=4, seen="2026-11-18T09:00:00+00:00"),
        ]
        self.assertEqual([row["company"] for row in filtrar_y_ordenar_ofertas(filas)], ["Alfa", "Beta", "Zulu"])
        self.assertEqual([row["company"] for row in filtrar_y_ordenar_ofertas(filas, orden="fecha_deteccion")], ["Beta", "Zulu", "Alfa"])
        self.assertEqual([row["company"] for row in filtrar_y_ordenar_ofertas(filas, orden="empresa")], ["Alfa", "Beta", "Zulu"])

    def test_estado_vacio_y_orden_invalido(self):
        self.assertEqual(filtrar_y_ordenar_ofertas([], texto="helpdesk"), [])
        with self.assertRaises(ValueError):
            filtrar_y_ordenar_ofertas([], orden="desconocido")

    def test_filas_proceden_de_ofertas_y_mantienen_clasificacion_separada(self):
        oferta = {
            "company": "Empresa", "title": "Helpdesk", "location": "Madrid",
            "url": "https://jobs.test/1", "source": "portal", "source_id": "1",
            "modality": "Híbrido", "salary": "25.000 EUR", "experience": "Al menos 1 año",
            "requirements": "Windows", "published": "2026-11-17T10:00:00+00:00",
        }
        config = {
            "locations": ["Madrid"], "job_titles": ["Helpdesk"], "technologies": [],
            "modalities": ["Híbrido"], "minimum_score": 3,
            "max_experience_years": 2, "max_publication_age_days": 7,
        }
        instante_fijo = datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc)
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=instante_fijo):
            filas = construir_filas_explorador(
                [oferta], config, {"schema_version": 1, "decisions": {}}
            )
        self.assertEqual(filas[0]["classification"], "Relevante")
        self.assertEqual(filas[0]["personal_decision"], "sin_revisar")
        self.assertEqual(filas[0]["safe_url"], oferta["url"])
        self.assertEqual(filas[0]["offer"], oferta)

    def test_fila_expone_intenciones_personales_para_la_ficha(self):
        oferta = {
            "source": "portal", "source_id": "intent", "url": "https://jobs.test/intent",
            "company": "Empresa", "title": "Helpdesk", "location": "Madrid",
        }
        config = {"locations": [], "job_titles": [], "technologies": [], "modalities": [], "minimum_score": 1}
        personal = {
            "schema_version": 1,
            "decisions": {
                "source:portal:intent": {
                    "decision": "interesante", "notes": "nota ficticia",
                    "estado_candidatura": "preparando",
                    "estado_candidatura_intencion": "set", "notas_intencion": "preserve",
                }
            },
        }
        filas = construir_filas_explorador([oferta], config, personal)
        self.assertEqual(filas[0]["application_status_intent"], "set")
        self.assertEqual(filas[0]["notes_intent"], "preserve")

    def test_validacion_enlaces_externos_http_https_y_rechazo_de_protocolos_inseguros(self):
        self.assertEqual(validar_enlace_externo("https://jobs.test/a"), "https://jobs.test/a")
        self.assertEqual(validar_enlace_externo("http://jobs.test/a"), "http://jobs.test/a")
        for url in ("javascript:alert(1)", "https:///sin-host", "https://jobs.test:bad/", "https://user:pass@jobs.test/", "https://jobs.test/a b"):
            self.assertIsNone(validar_enlace_externo(url))


if __name__ == "__main__":
    unittest.main()
