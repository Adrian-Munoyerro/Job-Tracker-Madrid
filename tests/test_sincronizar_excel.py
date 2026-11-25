"""Pruebas del servicio de sincronización con mocks y almacenamiento temporal."""

from pathlib import Path
import hashlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from openpyxl import Workbook, load_workbook
from scripts.decisiones_ofertas import buscar_decision, leer_decisiones
from scripts.sincronizar_excel import (
    DependenciasSincronizacionExcel,
    SincronizacionExcelError,
    guardar_y_sincronizar_decision,
    reintentar_sincronizacion_excel,
    sincronizar_excel,
    sincronizar_excel_despues_busqueda,
)


class SincronizarExcelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.decisions_path = self.root / "decisions.json"
        self.offer = {
            "source": "demo", "source_id": "job-1", "url": "https://jobs.test/1",
            "title": "Soporte IT", "company": "Empresa ficticia", "location": "Madrid",
        }

    def _crear_original(self, path):
        libro = Workbook()
        libro.active.title = "Resumen"
        libro.create_sheet("Candidaturas")
        libro.create_sheet("Contactos")
        libro.create_sheet("Guía rápida")
        libro.save(path)
        libro.close()

    def test_exporta_todas_las_categorias_con_datos_personales(self):
        offer = dict(self.offer)
        calls = {}
        def filtro(ofertas, config):
            return {
                "relevantes": [{"oferta": ofertas[0], "puntuacion": 3, "motivos": []}],
                "pendientes_revision": [], "descartadas": [],
            }
        def exportar(original, salida, resultados):
            calls.update({"original": original, "salida": salida, "resultados": resultados})
            return {"nuevas": 1, "actualizadas": 0}
        deps = DependenciasSincronizacionExcel(
            consultar_ofertas=lambda: [offer],
            cargar_configuracion=lambda: {"minimum_score": 3},
            leer_decisiones=lambda: {"schema_version": 1, "decisions": {
                "source:demo:job-1": {
                    "decision": "interesante", "notes": "nota ficticia",
                    "estado_candidatura": "preparando", "decision_definida": True,
                    "estado_candidatura_intencion": "set", "notas_intencion": "set",
                },
            }},
            filtrar_ofertas=filtro,
            exportar=exportar,
            cargar_rutas=lambda: {"original": self.root / "original.xlsx", "salida": self.root / "output.xlsx"},
        )
        sincronizar_excel(dependencias=deps)
        datos_personales = calls["resultados"]["relevantes"][0]["oferta"]["_datos_personales"]
        self.assertEqual(datos_personales["estado_candidatura"], "preparando")
        self.assertEqual(datos_personales["decision"], "interesante")
        self.assertEqual(datos_personales["notas"], "nota ficticia")
        self.assertEqual(datos_personales["notas_intencion"], "set")
        self.assertEqual(datos_personales["estado_candidatura_intencion"], "set")
        self.assertEqual(calls["original"], self.root / "original.xlsx")
        self.assertEqual(calls["salida"], self.root / "output.xlsx")
        self.assertNotIn("_datos_personales", offer)

    def test_sync_real_repetido_actualiza_la_misma_fila_y_decisiones(self):
        original = self.root / "original.xlsx"
        output = self.root / "working.xlsx"
        self._crear_original(original)
        from scripts.decisiones_ofertas import guardar_decision
        guardar_decision(
            self.offer, "interesante", "nota ficticia", self.decisions_path,
            estado_candidatura="preparando",
        )
        deps = DependenciasSincronizacionExcel(
            consultar_ofertas=lambda: [dict(self.offer)],
            cargar_configuracion=lambda: {},
            leer_decisiones=lambda: leer_decisiones(self.decisions_path),
            filtrar_ofertas=lambda offers, config: {
                "relevantes": [{"oferta": offers[0], "puntuacion": 4, "motivos": ["test"]}],
                "pendientes_revision": [], "descartadas": [],
            },
            cargar_rutas=lambda: {"original": original, "salida": output},
        )
        with patch("scripts.exportar_excel._RAIZ_PROYECTO", self.root / "project"):
            sync1 = sincronizar_excel(dependencias=deps)
            sync2 = sincronizar_excel(dependencias=deps)
        self.assertEqual(sync1["nuevas"], 1)
        self.assertEqual(sync2["nuevas"], 0)
        self.assertEqual(sync2["actualizadas"], 1)
        libro = load_workbook(output, data_only=False)
        self.addCleanup(libro.close)
        hoja = libro["Ofertas detectadas"]
        self.assertEqual(hoja.max_row, 2)
        self.assertEqual(hoja["U2"].value, "preparando")
        self.assertEqual(hoja["V2"].value, "nota ficticia")
        self.assertEqual(hoja["W2"].value, "interesante")

    def test_fallo_de_reemplazo_conserva_excel_anterior_y_el_json(self):
        original = self.root / "original.xlsx"
        output = self.root / "working.xlsx"
        self._crear_original(original)
        from scripts.decisiones_ofertas import guardar_decision
        guardar_decision(self.offer, "sin_revisar", "", self.decisions_path)
        deps = DependenciasSincronizacionExcel(
            consultar_ofertas=lambda: [dict(self.offer)],
            cargar_configuracion=lambda: {},
            leer_decisiones=lambda: leer_decisiones(self.decisions_path),
            filtrar_ofertas=lambda offers, config: {
                "relevantes": [{"oferta": offers[0], "puntuacion": 4, "motivos": []}],
                "pendientes_revision": [], "descartadas": [],
            },
            cargar_rutas=lambda: {"original": original, "salida": output},
        )
        with patch("scripts.exportar_excel._RAIZ_PROYECTO", self.root / "project"):
            sincronizar_excel(dependencias=deps)
            anterior = hashlib.sha256(output.read_bytes()).hexdigest()
            def sincronizar_real():
                return sincronizar_excel(dependencias=deps)
            with patch(
                "scripts.exportar_excel.os",
                SimpleNamespace(replace=Mock(side_effect=PermissionError("locked"))),
            ):
                resultado = guardar_y_sincronizar_decision(
                    self.offer, "interesante", "cambio guardado", "enviada",
                    ruta_decisiones=self.decisions_path,
                    sincronizar=sincronizar_real,
                )
        self.assertFalse(resultado["excel_sincronizado"])
        self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(), anterior)
        personal = buscar_decision(self.offer, leer_decisiones(self.decisions_path))
        self.assertEqual(personal["decision"], "interesante")
        self.assertEqual(personal["notes"], "cambio guardado")
        self.assertEqual(personal["estado_candidatura"], "enviada")
        self.assertTrue(personal["excel_sync_pending"])

    def test_error_de_exportacion_es_sanitizado(self):
        deps = DependenciasSincronizacionExcel(
            consultar_ofertas=lambda: [],
            cargar_configuracion=lambda: {},
            leer_decisiones=lambda: {"schema_version": 1, "decisions": {}},
            filtrar_ofertas=lambda ofertas, config: {
                "relevantes": [], "pendientes_revision": [], "descartadas": [],
            },
            exportar=Mock(side_effect=OSError("C:\\Users\\private\\book.xlsx token=secret")),
            cargar_rutas=lambda: {"original": self.root / "original.xlsx", "salida": self.root / "output.xlsx"},
        )
        with self.assertRaises(SincronizacionExcelError) as contexto:
            sincronizar_excel(dependencias=deps)
        self.assertNotIn("private", str(contexto.exception))
        self.assertNotIn("secret", str(contexto.exception))

    def test_decision_json_se_guarda_antes_del_fallo_excel_y_queda_pendiente(self):
        def fallo_excel():
            raise SincronizacionExcelError("Libro bloqueado.")
        resultado = guardar_y_sincronizar_decision(
            self.offer, "interesante", "nota ficticia", "preparando",
            ruta_decisiones=self.decisions_path, sincronizar=fallo_excel,
        )
        self.assertFalse(resultado["excel_sincronizado"])
        guardado = buscar_decision(self.offer, leer_decisiones(self.decisions_path))
        self.assertEqual(guardado["decision"], "interesante")
        self.assertEqual(guardado["notes"], "nota ficticia")
        self.assertEqual(guardado["estado_candidatura"], "preparando")
        self.assertTrue(guardado["excel_sync_pending"])

    def test_fallo_excel_no_revierte_un_borrado_explicito_guardado_en_json(self):
        resultado = guardar_y_sincronizar_decision(
            self.offer, "interesante", "", "", ruta_decisiones=self.decisions_path,
            estado_candidatura_intencion="clear", notas_intencion="clear",
            sincronizar=lambda: (_ for _ in ()).throw(SincronizacionExcelError("bloqueado")),
        )
        self.assertFalse(resultado["excel_sincronizado"])
        personal = buscar_decision(self.offer, leer_decisiones(self.decisions_path))
        self.assertEqual(personal["notes"], "")
        self.assertEqual(personal["estado_candidatura"], "")
        self.assertEqual(personal["notas_intencion"], "clear")
        self.assertEqual(personal["estado_candidatura_intencion"], "clear")
        self.assertTrue(personal["excel_sync_pending"])

    def test_reintento_correcto_limpia_el_estado_pendiente(self):
        guardar_y_sincronizar_decision(
            self.offer, "interesante", "nota", "enviada",
            ruta_decisiones=self.decisions_path,
            sincronizar=lambda: (_ for _ in ()).throw(SincronizacionExcelError("bloqueado")),
        )
        resultado = reintentar_sincronizacion_excel(
            self.offer, ruta_decisiones=self.decisions_path,
            sincronizar=lambda: {"nuevas": 0, "actualizadas": 1},
        )
        self.assertTrue(resultado["excel_sincronizado"])
        self.assertFalse(buscar_decision(self.offer, leer_decisiones(self.decisions_path))["excel_sync_pending"])

    def test_busqueda_omite_excel_si_no_se_ha_configurado(self):
        sync = Mock()
        resultado = sincronizar_excel_despues_busqueda(
            cargar_rutas=lambda: {"original": None, "salida": None},
            sincronizar=sync,
        )
        self.assertEqual(resultado["estado"], "sin_configurar")
        sync.assert_not_called()

    def test_busqueda_fallida_marca_sincronizacion_global_pendiente(self):
        marcar = Mock()
        resultado = sincronizar_excel_despues_busqueda(
            cargar_rutas=lambda: {"original": self.root / "original.xlsx", "salida": self.root / "output.xlsx"},
            sincronizar=Mock(side_effect=SincronizacionExcelError("fallo simulado")),
            marcar_global=marcar,
        )
        self.assertEqual(resultado["estado"], "pendiente")
        marcar.assert_called_once_with(True)

    def test_error_al_guardar_json_impide_iniciar_sincronizacion(self):
        sync = Mock()
        invalid_offer = {"title": "sin identidad"}
        with self.assertRaises(Exception):
            guardar_y_sincronizar_decision(
                invalid_offer, "interesante", "", "",
                ruta_decisiones=self.decisions_path, sincronizar=sync,
            )
        sync.assert_not_called()

    def test_guardar_confirma_json_antes_de_intentar_excel(self):
        orden = []
        resultado = guardar_y_sincronizar_decision(
            self.offer, "interesante", "nota", "preparando",
            ruta_decisiones=self.decisions_path,
            guardar=lambda *args, **kwargs: orden.append("json") or {
                "decision": "interesante", "notes": "nota", "estado_candidatura": "preparando",
            },
            sincronizar=lambda: orden.append("excel") or {"actualizadas": 1},
            marcar_global=lambda *args: orden.append("estado_sync"),
        )
        self.assertTrue(resultado["excel_sincronizado"])
        self.assertEqual(orden[:2], ["json", "excel"])


if __name__ == "__main__":
    unittest.main()
