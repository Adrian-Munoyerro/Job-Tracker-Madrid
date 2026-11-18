"""Pruebas de lectura aislada del almacenamiento persistente."""

import json
from pathlib import Path
import tempfile
import unittest

from scripts.consultar_ofertas import (
    ConsultaOfertasError,
    consultar_detecciones,
    consultar_ofertas,
)


class ConsultarOfertasTests(unittest.TestCase):
    def test_almacenamiento_ausente_se_interpreta_como_vacio(self):
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "no_existe.json"
            self.assertEqual(consultar_ofertas(ruta), [])
            self.assertEqual(consultar_detecciones(ruta), [])

    def test_consulta_devuelve_oferta_fechas_y_procedencias(self):
        datos = {
            "schema_version": 1,
            "updated_at": "2026-11-18T12:00:00+00:00",
            "offers": [{
                "offer": {"title": "Puesto", "company": "Empresa", "source": "json"},
                "first_seen_at": "2026-11-17T12:00:00+00:00",
                "last_seen_at": "2026-11-18T12:00:00+00:00",
                "detecciones": [{
                    "source": "json", "source_id": "42", "url": "https://example.test/42",
                    "detected_at": "2026-11-18T12:00:00+00:00",
                }],
            }],
        }
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "ofertas.json"
            ruta.write_text(json.dumps(datos), encoding="utf-8")
            oferta = consultar_ofertas(ruta)[0]
            deteccion = consultar_detecciones(ruta)[0]
            self.assertEqual(oferta["first_seen_at"], datos["offers"][0]["first_seen_at"])
            self.assertEqual(oferta["detecciones"][0]["source_id"], "42")
            self.assertEqual(deteccion["source"], "json")
            oferta["detecciones"].clear()
            self.assertEqual(len(consultar_ofertas(ruta)[0]["detecciones"]), 1)

    def test_estructura_invalida_no_se_devuelve_silenciosamente(self):
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "ofertas.json"
            ruta.write_text("{broken", encoding="utf-8")
            with self.assertRaises(ConsultaOfertasError):
                consultar_ofertas(ruta)


if __name__ == "__main__":
    unittest.main()
