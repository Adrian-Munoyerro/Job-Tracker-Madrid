"""Pruebas de almacenamiento persistente de resúmenes de ejecución."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts.historial_ejecuciones import (
    HistorialEjecucionesError,
    consultar_ejecucion,
    consultar_ejecuciones,
    registrar_ejecucion,
)


def ejecucion(
    execution_id="run-1", *, status="success", offers=2, source_status="exito",
    error=None, started="2026-01-01T10:00:00+00:00", excel=None,
):
    finish = (datetime.fromisoformat(started) + timedelta(seconds=2)).isoformat()
    return {
        "execution_id": execution_id,
        "started_at": started,
        "finished_at": finish,
        "duration_seconds": 2.0,
        "selected_sources": ["json"],
        "status": status,
        "offers_obtained": offers,
        "new_offers": offers,
        "updated_offers": 0,
        "confirmed_duplicates": 0,
        "possible_duplicate_groups": 0,
        "source_results": [{
            "source_id": "json", "name": "JSON", "status": source_status,
            "offer_count": offers, "duration_seconds": 1.5, "error": error,
        }],
        "excel_export": excel,
    }


class HistorialEjecucionesTests(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.ruta = Path(self.temporal.name) / "data" / "historial.json"

    def tearDown(self):
        self.temporal.cleanup()

    def test_registra_ejecuciones_correctas_parciales_fallidas_y_vacias(self):
        items = [
            ejecucion("ok"),
            ejecucion("partial", status="partial", source_status="error", error="trace token=secret"),
            ejecucion("failed", status="failed", offers=0, source_status="error", error="Apify diagnostic: phase=actor_call; type=ForbiddenError; http=403"),
            ejecucion("empty", offers=0),
        ]
        for item in items:
            registrar_ejecucion(item, self.ruta)
        guardadas = consultar_ejecuciones(self.ruta)
        self.assertEqual({item["status"] for item in guardadas}, {"success", "partial", "failed"})
        self.assertEqual(consultar_ejecucion("empty", self.ruta)["offers_obtained"], 0)
        errores_guardados = [
            item["source_results"][0]["error"]
            for item in guardadas
            if item["source_results"][0]["status"] == "error"
        ]
        self.assertEqual(
            errores_guardados,
            ["Error controlado durante la ejecución de la fuente."] * 2,
        )

    def test_consulta_orden_cronologico_consulta_individual_y_reinicio(self):
        registrar_ejecucion(ejecucion("later", started="2026-01-02T10:00:00+00:00"), self.ruta)
        registrar_ejecucion(ejecucion("earlier", started="2026-01-01T10:00:00+00:00"), self.ruta)
        self.assertEqual([item["execution_id"] for item in consultar_ejecuciones(self.ruta)], ["earlier", "later"])
        # Una consulta nueva simula la lectura tras reiniciar el proceso.
        self.assertEqual(consultar_ejecucion("later", self.ruta)["execution_id"], "later")
        self.assertIsNone(consultar_ejecucion("missing", self.ruta))

    def test_identificadores_unicos_no_se_sobrescriben(self):
        registrar_ejecucion(ejecucion(), self.ruta)
        with self.assertRaises(HistorialEjecucionesError):
            registrar_ejecucion(ejecucion(), self.ruta)
        self.assertEqual(len(consultar_ejecuciones(self.ruta)), 1)

    def test_historial_corrupto_no_se_sobrescribe(self):
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text("{ corrupto", encoding="utf-8")
        with self.assertRaises(HistorialEjecucionesError):
            registrar_ejecucion(ejecucion(), self.ruta)
        self.assertEqual(self.ruta.read_text(encoding="utf-8"), "{ corrupto")

    def test_error_de_escritura_no_reemplaza_historial_anterior(self):
        registrar_ejecucion(ejecucion("old"), self.ruta)
        anterior = self.ruta.read_bytes()
        with patch("scripts.historial_ejecuciones.os.replace", side_effect=OSError("fallo")):
            with self.assertRaises(HistorialEjecucionesError):
                registrar_ejecucion(ejecucion("new"), self.ruta)
        self.assertEqual(self.ruta.read_bytes(), anterior)
        self.assertEqual([item["execution_id"] for item in consultar_ejecuciones(self.ruta)], ["old"])

    def test_error_de_lectura_se_convierte_en_error_controlado(self):
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text("{}", encoding="utf-8")
        with patch("pathlib.Path.open", side_effect=OSError("permiso denegado")):
            with self.assertRaises(HistorialEjecucionesError):
                consultar_ejecuciones(self.ruta)

    def test_serializa_solo_resumen_sin_ofertas_notas_rutas_ni_detalle_sensible(self):
        item = ejecucion(error="credencial super-secreta")
        item["offers"] = [{"company": "Persona privada"}]
        item["notes"] = "nota personal privada"
        item["absolute_path"] = "C:/Users/private/file.xlsx"
        registrar_ejecucion(item, self.ruta)
        contenido = self.ruta.read_text(encoding="utf-8")
        for no_debe_aparecer in ("super-secreta", "Persona privada", "nota personal privada", "Users/private", '"offers":'):
            self.assertNotIn(no_debe_aparecer, contenido)
        self.assertIn("Error controlado durante la ejecución de la fuente.", contenido)

    def test_escrituras_concurrentes_no_pierden_registros(self):
        registros = [ejecucion(f"id-{numero}") for numero in range(12)]
        with ThreadPoolExecutor(max_workers=6) as executor:
            list(executor.map(lambda item: registrar_ejecucion(item, self.ruta), registros))
        self.assertEqual(len(consultar_ejecuciones(self.ruta)), len(registros))

    def test_validacion_rechaza_fecha_sin_zona_y_conteos_booleanos(self):
        mal = ejecucion()
        mal["started_at"] = "2026-01-01T10:00:00"
        with self.assertRaises(HistorialEjecucionesError):
            registrar_ejecucion(mal, self.ruta)
        mal = ejecucion()
        mal["offers_obtained"] = True
        with self.assertRaises(HistorialEjecucionesError):
            registrar_ejecucion(mal, self.ruta)

    def test_estado_excel_se_guarda_sin_ruta_ni_mensaje_privado(self):
        item = ejecucion(excel={
            "status": "error", "error": "C:/Users/private/response secret",
            "ruta_salida": "C:/Users/private/Seguimiento.xlsx",
        })
        registrar_ejecucion(item, self.ruta)
        guardada = consultar_ejecuciones(self.ruta)[0]["excel_export"]
        contenido = self.ruta.read_text(encoding="utf-8")
        self.assertEqual(guardada, {"status": "error", "error": "La exportación Excel no se completó."})
        self.assertNotIn("Users/private", contenido)


if __name__ == "__main__":
    unittest.main()
