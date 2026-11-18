"""Pruebas del almacén independiente de decisiones personales."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.consultar_ofertas import consultar_ofertas
from scripts.decisiones_ofertas import (
    DecisionesOfertasError,
    buscar_decision,
    clave_identidad_oferta,
    guardar_decision,
    leer_decisiones,
)
from scripts.persistir_ofertas import persistir_ofertas


class DecisionesOfertasTests(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.raiz = Path(self.temporal.name)
        self.ruta = self.raiz / "data" / "decisiones.json"

    def test_estado_predeterminado_es_sin_revisar(self):
        oferta = {"source": "InfoJobs", "source_id": "A-1", "url": "https://jobs.test/a"}
        self.assertEqual(buscar_decision(oferta, leer_decisiones(self.ruta)), {
            "decision": "sin_revisar", "notes": "",
        })

    def test_guarda_y_recupera_decision_y_notas_tras_relectura(self):
        oferta = {"source": "InfoJobs", "source_id": "A-1", "url": "https://jobs.test/a"}
        guardar_decision(oferta, "interesante", "Revisar requisitos", self.ruta)
        decisiones_releidas = leer_decisiones(self.ruta)
        self.assertEqual(buscar_decision(oferta, decisiones_releidas), {
            "decision": "interesante", "notes": "Revisar requisitos",
        })

    def test_identifica_por_source_y_source_id(self):
        clave, url_key = clave_identidad_oferta({
            "source": " InfoJobs ", "source_id": 45, "url": "https://jobs.test/45",
        })
        self.assertEqual(clave, "source:infojobs:45")
        self.assertTrue(url_key.startswith("http+https://jobs.test/45"))

    def test_url_normalizada_es_alternativa_si_falta_id(self):
        oferta_guardada = {"url": "https://jobs.test/oferta/1/?utm_source=mail#aplicar"}
        oferta_releida = {"url": "http://JOBS.test/oferta/1"}
        guardar_decision(oferta_guardada, "en_seguimiento", "Esperar respuesta", self.ruta)
        self.assertEqual(
            buscar_decision(oferta_releida, leer_decisiones(self.ruta)),
            {"decision": "en_seguimiento", "notes": "Esperar respuesta"},
        )

    def test_actualizar_oferta_no_pierde_la_decision_personal(self):
        almacenamiento = self.raiz / "data" / "ofertas.json"
        oferta = {
            "source": "portal", "source_id": "77", "url": "https://jobs.test/77",
            "company": "Empresa", "title": "Soporte", "location": "Madrid",
        }
        with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.raiz):
            persistir_ofertas([oferta], almacenamiento)
            guardado = consultar_ofertas(almacenamiento)[0]
            decision_ruta = self.raiz / "data" / "decisiones.json"
            guardar_decision(guardado, "interesante", "Contactar el viernes", decision_ruta)
            actualizada = {**oferta, "title": "Soporte IT", "modality": "Híbrido"}
            persistir_ofertas([actualizada], almacenamiento)

        oferta_actualizada = consultar_ofertas(almacenamiento)[0]
        self.assertEqual(buscar_decision(oferta_actualizada, leer_decisiones(decision_ruta)), {
            "decision": "interesante", "notes": "Contactar el viernes",
        })
        self.assertEqual(buscar_decision(actualizada, leer_decisiones(decision_ruta)), {
            "decision": "interesante", "notes": "Contactar el viernes",
        })

    def test_guardar_decision_no_altera_fechas_ni_detecciones(self):
        almacenamiento = self.raiz / "data" / "ofertas.json"
        oferta = {
            "source": "portal", "source_id": "88", "url": "https://jobs.test/88",
            "company": "Empresa", "title": "Técnico", "location": "Madrid",
        }
        with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.raiz):
            persistir_ofertas([oferta], almacenamiento)
        before = json.loads(almacenamiento.read_text(encoding="utf-8"))
        guardar_decision(consultar_ofertas(almacenamiento)[0], "descartada", "Fuera de alcance", self.ruta)
        after = json.loads(almacenamiento.read_text(encoding="utf-8"))
        self.assertEqual(before["updated_at"], after["updated_at"])
        self.assertEqual(before["offers"][0]["first_seen_at"], after["offers"][0]["first_seen_at"])
        self.assertEqual(before["offers"][0]["last_seen_at"], after["offers"][0]["last_seen_at"])
        self.assertEqual(before["offers"][0]["detecciones"], after["offers"][0]["detecciones"])

    def test_archivo_corrupto_no_se_sobrescribe(self):
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text("{invalid", encoding="utf-8")
        with self.assertRaises(DecisionesOfertasError):
            guardar_decision({"url": "https://jobs.test/1"}, "interesante", "nota", self.ruta)
        self.assertEqual(self.ruta.read_text(encoding="utf-8"), "{invalid")

    def test_rechaza_estado_y_oferta_sin_identidad(self):
        with self.assertRaises(DecisionesOfertasError):
            guardar_decision({"source": "portal", "source_id": "1"}, "aplicada", "", self.ruta)
        with self.assertRaises(DecisionesOfertasError):
            guardar_decision({"title": "sin URL"}, "interesante", "", self.ruta)


if __name__ == "__main__":
    unittest.main()
