"""Pruebas de la capa web sin levantar NiceGUI ni contactar fuentes externas."""

import asyncio
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.web import app as web_app
from scripts.historial_ejecuciones import consultar_ejecuciones, registrar_ejecucion
from scripts.fuentes.diagnosticos import diagnosticar_excepcion


def resultado_busqueda(
    estado="exito", *, imported=None, error=None, error_historial=None,
    fuentes=None, run_id=None,
):
    return SimpleNamespace(
        estado=estado,
        codigo_salida=0 if estado == "exito" else 1,
        error=error,
        error_historial=error_historial,
        ofertas_importadas=imported or [],
        nuevas_ofertas=[{"title": "nueva"}],
        ofertas_actualizadas=[],
        resultados_fuentes=fuentes or [],
        metadatos_ejecucion={"infojobs": {"run_id": run_id}} if run_id else {},
    )


class WebDataTests(unittest.TestCase):
    def test_demo_requiere_una_opcion_explicita_y_es_identificable(self):
        modelo = web_app.construir_modelo_dashboard(demo=True)
        self.assertTrue(modelo["is_demo"])
        self.assertIn("ficticios", modelo["notice"])

    def test_duracion_de_ejecucion_demo_ausente_y_duracion_numerica(self):
        modelo = web_app.construir_modelo_dashboard(demo=True)
        # Los ejemplos no declaran tiempos reales ni necesitan incluir duration.
        self.assertNotIn("duration", modelo["runs"][0])
        self.assertEqual(
            web_app._formatear_duracion(modelo["runs"][0].get("duration")),
            "Duración no disponible",
        )
        self.assertEqual(web_app._formatear_duracion(2.345), "2.3 s")

    def test_duracion_nula_se_muestra_como_no_disponible(self):
        self.assertEqual(web_app._formatear_duracion(None), "Duración no disponible")

    def test_dashboard_real_usa_datos_consultados_y_clasificacion_actual(self):
        ofertas = [{"title": "Helpdesk", "company": "Empresa", "location": "Madrid", "source": "json"}]
        clasificacion = {
            "relevantes": [{"oferta": ofertas[0], "puntuacion": 5, "motivos": []}],
            "pendientes_revision": [],
            "descartadas": [],
        }
        with (
            patch.object(web_app, "consultar_ofertas", return_value=ofertas),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app, "consultar_ejecuciones", return_value=[]),
            patch.object(web_app, "cargar_configuracion", return_value={}),
            patch.object(web_app, "filtrar_ofertas", return_value=clasificacion),
        ):
            modelo = web_app.construir_modelo_dashboard()
        metricas = {item["label"]: item["value"] for item in modelo["metrics"]}
        self.assertEqual(metricas["Ofertas detectadas"], "1")
        self.assertEqual(metricas["Ofertas relevantes"], "1")
        self.assertEqual(modelo["offers"][0]["score"], 5)
        self.assertFalse(modelo["is_demo"])

    def test_dashboard_vacio_no_inventa_estadisticas(self):
        with (
            patch.object(web_app, "consultar_ofertas", return_value=[]),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app, "consultar_ejecuciones", return_value=[]),
        ):
            modelo = web_app.construir_modelo_dashboard()
        metricas = {item["label"]: item["value"] for item in modelo["metrics"]}
        self.assertEqual(metricas["Ofertas detectadas"], "0")
        self.assertEqual(metricas["Ofertas relevantes"], "0")
        self.assertEqual(modelo["offers"], [])
        self.assertEqual(modelo["runs"], [])

    def test_dashboard_cuenta_solo_decisiones_interesantes(self):
        ofertas = [
            {"source": "portal", "source_id": "1", "url": "https://jobs.test/1"},
            {"source": "portal", "source_id": "2", "url": "https://jobs.test/2"},
        ]
        with (
            patch.object(web_app, "consultar_ofertas", return_value=ofertas),
            patch.object(web_app, "consultar_ejecuciones", return_value=[]),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {
                "source:portal:1": {"decision": "interesante", "notes": "", "url_key": None},
                "source:portal:2": {"decision": "descartada", "notes": "", "url_key": None},
            }}),
            patch.object(web_app, "cargar_configuracion", return_value={}),
            patch.object(web_app, "filtrar_ofertas", return_value={"relevantes": [], "pendientes_revision": [], "descartadas": []}),
        ):
            modelo = web_app.construir_modelo_dashboard()
        interesantes = next(metrica for metrica in modelo["metrics"] if metrica["label"] == "Interesantes para ti")
        self.assertEqual(interesantes["value"], "1")

    def test_fuentes_visibles_salen_del_registro_real_y_marcan_coste(self):
        fuentes = web_app.obtener_fuentes_disponibles()
        por_id = {fuente.fuente_id: fuente for fuente in fuentes}
        self.assertEqual(set(por_id), set(web_app.REGISTRO_FUENTES.ids))
        self.assertFalse(por_id["json"].puede_tener_coste)
        self.assertTrue(por_id["infojobs"].puede_tener_coste)
        self.assertTrue(por_id["tecnoempleo"].puede_tener_coste)
        self.assertTrue(por_id["tecnoempleo"].requiere_confirmacion)
        self.assertTrue(por_id["linkedin"].puede_tener_coste)
        self.assertTrue(por_id["linkedin"].requiere_confirmacion)
        self.assertTrue(por_id["indeed"].puede_tener_coste)
        self.assertTrue(por_id["indeed"].requiere_confirmacion)
        self.assertTrue(por_id["spain_jobs"].puede_tener_coste)
        self.assertTrue(por_id["spain_jobs"].requiere_confirmacion)
        self.assertTrue(all(fuente.descripcion for fuente in fuentes))
        self.assertEqual(len(fuentes), 6)  # Cinco conectores externos más JSON local.

    def test_navegacion_incluye_las_secciones_funcionales(self):
        self.assertEqual(
            [(item["key"], item["path"]) for item in web_app.NAVIGATION],
            [("dashboard", "/"), ("ofertas", "/ofertas"), ("fuentes", "/fuentes"), ("historial", "/historial")],
        )

    def test_registro_de_paginas_no_inicia_servidor(self):
        rutas = {}

        def registrar(ruta, **kwargs):
            def decorador(funcion):
                rutas[ruta] = funcion
                return funcion
            return decorador

        with (
            patch.object(web_app.ui, "page", side_effect=registrar),
            patch.object(web_app.ui, "add_head_html"),
            patch.object(web_app.ui, "run") as iniciar,
        ):
            web_app.build_ui()
        self.assertEqual(set(rutas), {"/", "/demo", "/ofertas", "/fuentes", "/historial"})
        iniciar.assert_not_called()

    def test_modelo_historial_muestra_ejecuciones_persistidas_en_orden_reciente(self):
        ejecuciones = [
            {"execution_id": "old", "started_at": "2026-01-01T10:00:00+00:00", "selected_sources": ["json"]},
            {"execution_id": "new", "started_at": "2026-01-02T10:00:00+00:00", "selected_sources": ["json", "infojobs"]},
        ]
        with patch.object(web_app, "consultar_ejecuciones", return_value=ejecuciones):
            modelo = web_app.construir_modelo_historial()
        self.assertEqual([item["execution_id"] for item in modelo["executions"]], ["new", "old"])

    def test_historial_web_se_recupera_desde_archivo_tras_reinicio(self):
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "history.json"
            registro = {
                "execution_id": "persisted", "started_at": "2026-01-01T10:00:00+00:00",
                "finished_at": "2026-01-01T10:00:01+00:00", "duration_seconds": 1,
                "selected_sources": ["json"], "status": "success", "offers_obtained": 0,
                "new_offers": 0, "updated_offers": 0, "confirmed_duplicates": 0,
                "possible_duplicate_groups": 0,
                "source_results": [{"source_id": "json", "name": "JSON", "status": "exito",
                                    "offer_count": 0, "duration_seconds": 1, "error": None}],
                "excel_export": None,
            }
            registrar_ejecucion(registro, ruta)
            with patch.object(web_app, "consultar_ejecuciones", side_effect=lambda: consultar_ejecuciones(ruta)):
                modelo = web_app.construir_modelo_historial()
            self.assertEqual(modelo["executions"][0]["execution_id"], "persisted")


class WebSearchTests(unittest.IsolatedAsyncioTestCase):
    async def _inline_io(self, callback):
        return callback()

    async def test_fuente_json_seleccionada_lanza_servicio_sin_confirmacion(self):
        runner = Mock(return_value=resultado_busqueda(imported=[{"title": "x"}]))
        response = await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False, runner=runner, io_bound=self._inline_io
        )
        self.assertEqual(response["estado"], "exito")
        runner.assert_called_once()
        argumentos = runner.call_args.kwargs
        self.assertEqual(argumentos["fuentes"], ("json",))
        self.assertFalse(argumentos["confirm_run"])

    async def test_sin_fuentes_seleccionadas_no_llama_al_servicio(self):
        runner = Mock()
        response = await web_app.ejecutar_busqueda_desde_ui(
            [], confirm_run=False, runner=runner, io_bound=self._inline_io
        )
        self.assertEqual(response["estado"], "error")
        runner.assert_not_called()

    async def test_infojobs_sin_confirmacion_no_llama_al_servicio(self):
        runner = Mock()
        response = await web_app.ejecutar_busqueda_desde_ui(
            ["infojobs"], confirm_run=False, runner=runner, io_bound=self._inline_io
        )
        self.assertEqual(response["estado"], "cancelada")
        runner.assert_not_called()

    async def test_infojobs_confirmado_se_pasa_al_servicio(self):
        runner = Mock(return_value=resultado_busqueda("exito", run_id="run-test"))
        response = await web_app.ejecutar_busqueda_desde_ui(
            ["infojobs"], confirm_run=True, runner=runner, io_bound=self._inline_io
        )
        self.assertEqual(response["estado"], "exito")
        self.assertEqual(runner.call_args.kwargs["fuentes"], ("infojobs",))
        self.assertTrue(runner.call_args.kwargs["confirm_run"])

    async def test_pasa_callback_de_error_al_servicio(self):
        runner = Mock(return_value=resultado_busqueda("error", error="fallo"))
        callback = Mock()
        await web_app.ejecutar_busqueda_desde_ui(
            ["linkedin"], confirm_run=True, runner=runner,
            io_bound=self._inline_io, on_error=callback,
        )
        self.assertIs(runner.call_args.kwargs["notificar_error"], callback)

    async def test_diagnostico_seguro_se_escribe_en_stderr_y_se_vacia(self):
        class ErrorHTTP(Exception):
            status_code = 403

        error_original = ErrorHTTP("body=privado token=secreto")
        error_original.headers = {"Authorization": "secreto"}  # type: ignore[attr-defined]
        diagnostico = diagnosticar_excepcion(
            error_original, "actor_call", estado_actor="FAILED", run_id="run-safe-123"
        )
        salida = io.StringIO()
        with redirect_stderr(salida):
            web_app._registrar_diagnostico_terminal("linkedin", diagnostico)
        texto = salida.getvalue()
        self.assertIn("fuente=linkedin", texto)
        self.assertIn("fase=actor_call", texto)
        self.assertIn("tipo=ErrorHTTP", texto)
        self.assertIn("http=403", texto)
        self.assertIn("estado=FAILED", texto)
        self.assertIn("run_id=run-safe-123", texto)
        self.assertNotIn("privado", texto)
        self.assertNotIn("secreto", texto)
        self.assertNotIn("Authorization", texto)

    async def test_informa_resultado_parcial_y_fallo_completo(self):
        parcial = await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False,
            runner=Mock(return_value=resultado_busqueda("parcial", error="una fuente falló")),
            io_bound=self._inline_io,
        )
        completo = await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False,
            runner=Mock(return_value=resultado_busqueda("error", error="fallo total")),
            io_bound=self._inline_io,
        )
        self.assertEqual(parcial["estado"], "parcial")
        self.assertEqual(completo["estado"], "error")

    def test_error_total_solo_muestra_notificacion_negativa(self):
        resultado = resultado_busqueda("error", error="fallo total")
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with("fallo total", type="negative")
        navegar.assert_not_called()

    def test_resultado_parcial_muestra_advertencia_sin_exito_completo(self):
        resultado = resultado_busqueda("parcial")
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with(
            "Búsqueda parcial: algunas fuentes fallaron; se conservaron los resultados válidos.",
            type="warning",
        )
        navegar.assert_called_once_with("/")

    def test_exito_muestra_notificacion_positiva(self):
        resultado = resultado_busqueda("exito")
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with(
            "Búsqueda terminada. El dashboard consultará el almacenamiento actualizado.",
            type="positive",
        )
        navegar.assert_called_once_with("/")

    def test_fallo_al_guardar_historial_no_muestra_exito(self):
        resultado = resultado_busqueda(
            "exito", error_historial="No se pudo guardar el historial."
        )
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with(
            "No se pudo guardar el historial.", type="warning"
        )
        navegar.assert_not_called()

    def test_fallo_historial_en_resultado_parcial_conserva_aviso(self):
        resultado = resultado_busqueda(
            "parcial", error_historial="No se pudo guardar el historial."
        )
        with (
            patch.object(web_app.ui, "notify") as notificar,
            patch.object(web_app.ui.navigate, "to") as navegar,
        ):
            web_app._notificar_resultado_busqueda(resultado)

        notificar.assert_called_once_with(
            "No se pudo guardar el historial.", type="warning"
        )
        navegar.assert_not_called()

    async def test_tras_busqueda_el_dashboard_vuelve_a_consultar_el_almacen(self):
        oferta = {"title": "Puesto actualizado", "company": "Empresa", "location": "Madrid"}
        resultado = await web_app.ejecutar_busqueda_desde_ui(
            ["json"], confirm_run=False,
            runner=Mock(return_value=resultado_busqueda(imported=[oferta])),
            io_bound=self._inline_io,
        )
        self.assertEqual(resultado["estado"], "exito")
        clasificacion = {
            "relevantes": [{"oferta": oferta, "puntuacion": 4, "motivos": []}],
            "pendientes_revision": [], "descartadas": [],
        }
        with (
            patch.object(web_app, "consultar_ofertas", return_value=[oferta]),
            patch.object(web_app, "leer_decisiones", return_value={"schema_version": 1, "decisions": {}}),
            patch.object(web_app, "consultar_ejecuciones", return_value=[]),
            patch.object(web_app, "cargar_configuracion", return_value={}),
            patch.object(web_app, "filtrar_ofertas", return_value=clasificacion),
        ):
            modelo = web_app.construir_modelo_dashboard()
        self.assertEqual(modelo["offers"][0]["title"], "Puesto actualizado")
        self.assertEqual(modelo["metrics"][0]["value"], "1")

    async def test_una_busqueda_concurrente_se_rechaza(self):
        runner = Mock()
        web_app._BUSQUEDA_LOCK.acquire()
        try:
            response = await web_app.ejecutar_busqueda_desde_ui(
                ["json"], confirm_run=False, runner=runner, io_bound=self._inline_io
            )
        finally:
            web_app._BUSQUEDA_LOCK.release()
        self.assertEqual(response["estado"], "ocupada")
        runner.assert_not_called()

    async def test_busqueda_no_imprime_en_consola(self):
        runner = Mock(return_value=resultado_busqueda())
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            await web_app.ejecutar_busqueda_desde_ui(
                ["json"], confirm_run=False, runner=runner, io_bound=self._inline_io
            )
        self.assertEqual(buffer.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
