"""Pruebas del caso de uso sin consola ni servicios externos."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts.fuentes.contratos import ResultadoFuente
from scripts.fuentes.registro import DefinicionFuente, RegistroFuentes
from scripts.historial_ejecuciones import (
    HistorialEjecucionesError,
    consultar_ejecuciones,
    registrar_ejecucion,
)
from scripts.persistir_ofertas import persistir_ofertas as persistir_ofertas_real
from scripts.servicios.busqueda import DependenciasBusqueda, ejecutar_busqueda


def configuracion():
    return {
        "locations": ["Madrid"], "job_titles": ["Helpdesk"],
        "technologies": [], "modalities": [], "minimum_score": 3,
        "max_experience_years": 2, "max_publication_age_days": None,
    }


def oferta(url="https://empleo.example/1", source="portal", source_id="1"):
    return {
        "company": "Empresa", "title": "Helpdesk", "location": "Madrid",
        "url": url, "source": source, "source_id": source_id,
    }


def persistencia(ofertas, ruta):
    nuevos = [dict(item) for item in ofertas]
    return {
        "nuevas_ofertas": nuevos,
        "ofertas_actualizadas": [],
        "nuevas_ofertas_con_metadatos": nuevos,
        "ofertas_actualizadas_con_metadatos": [],
        "posibles_duplicados": [],
        "total_almacenado": len(nuevos),
        "ruta_almacenamiento": ruta or Path("tmp/ofertas.json"),
    }


class Adaptador:
    def __init__(self, ofertas=None, error=None):
        self.ofertas = ofertas or []
        self.error = error

    def ejecutar(self, contexto):
        if self.error:
            raise self.error
        return self.ofertas


class ServicioBusquedaTests(unittest.TestCase):
    def deps(self, fuentes, **overrides):
        base = {
            "cargar_configuracion": Mock(return_value=configuracion()),
            "persistir_ofertas": Mock(side_effect=persistencia),
            "filtrar_ofertas": Mock(return_value={
                "relevantes": [], "pendientes_revision": [], "descartadas": [],
            }),
            "exportar_ofertas_excel": Mock(return_value={
                "ruta_salida": "salida.xlsx", "nuevas": 1,
                "actualizadas": 0, "total_exportadas": 1,
            }),
            "registrar_ejecucion": Mock(return_value={}),
            "registro_fuentes": RegistroFuentes(fuentes),
        }
        base.update(overrides)
        return DependenciasBusqueda(**base)

    def test_fuente_json_se_procesa_y_devuelve_resultado_estructurado(self):
        oferta_json = oferta(source="JSON", source_id="demo-1")
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "entrada.json"
            ruta.write_text(json.dumps([oferta_json]), encoding="utf-8")
            deps = self.deps([
                DefinicionFuente("json", "JSON", lambda: Adaptador([oferta_json]))
            ])
            ruta_storage = Path(temporal) / "stored.json"
            salida = StringIO()
            with redirect_stdout(salida):
                resultado = ejecutar_busqueda(
                    fuentes=("json",), ruta_ofertas=ruta,
                    ruta_almacenamiento=ruta_storage, dependencias=deps,
                )

        self.assertEqual(salida.getvalue(), "")
        self.assertEqual(resultado.estado, "exito")
        self.assertEqual(resultado.ofertas_importadas, [oferta_json])
        self.assertEqual(resultado.nuevas_ofertas, [oferta_json])
        self.assertEqual(resultado.ruta_almacenamiento, ruta_storage)
        deps.persistir_ofertas.assert_called_once()
        deps.registrar_ejecucion.assert_called_once()

    def test_varias_fuentes_se_persisten_en_una_sola_llamada(self):
        una, dos = oferta("https://a.example/1", "a", "1"), oferta("https://b.example/2", "b", "2")
        deps = self.deps([
            DefinicionFuente("a", "Fuente A", lambda: Adaptador([una])),
            DefinicionFuente("b", "Fuente B", lambda: Adaptador([dos])),
        ])
        resultado = ejecutar_busqueda(fuentes=("a", "b"), dependencias=deps)
        self.assertEqual(resultado.estado, "exito")
        self.assertEqual(resultado.ofertas_importadas, [una, dos])
        deps.persistir_ofertas.assert_called_once()
        self.assertEqual(deps.persistir_ofertas.call_args.args[0], [una, dos])

    def test_limite_seleccionado_llega_al_contexto_de_las_fuentes(self):
        recibidos = []

        def orquestar(_fuentes, contexto, _registro):
            recibidos.append(contexto.max_results_per_source)
            from scripts.fuentes.contratos import ResultadoOrquestacion
            return ResultadoOrquestacion(ofertas=[], fuentes=[
                ResultadoFuente("json", "JSON", "exito", [])
            ])

        deps = self.deps([
            DefinicionFuente("json", "JSON", lambda: Adaptador())
        ], orquestar_fuentes=Mock(side_effect=orquestar))
        resultado = ejecutar_busqueda(
            fuentes=("json",), max_results_per_source=10, dependencias=deps
        )
        self.assertEqual(resultado.estado, "exito")
        self.assertEqual(recibidos, [10])

    def test_fuente_facturable_exige_confirmacion_antes_de_cargar_configuracion(self):
        crear = Mock(side_effect=AssertionError("no debe crear el adaptador"))
        deps = self.deps([
            DefinicionFuente("pago", "Fuente de pago", crear, puede_tener_coste=True)
        ])
        resultado = ejecutar_busqueda(fuentes=("pago",), dependencias=deps)
        self.assertEqual(resultado.codigo_salida, 2)
        self.assertIn("confirmación", resultado.error)
        deps.cargar_configuracion.assert_not_called()
        deps.persistir_ofertas.assert_not_called()
        crear.assert_not_called()

    def test_fallo_parcial_conserva_y_procesa_resultados_validos(self):
        buena = oferta()
        deps = self.deps([
            DefinicionFuente("ok", "Correcta", lambda: Adaptador([buena])),
            DefinicionFuente("mal", "Fallida", lambda: Adaptador(error=ValueError("falló"))),
        ])
        resultado = ejecutar_busqueda(fuentes=("ok", "mal"), dependencias=deps)
        self.assertEqual(resultado.estado, "parcial")
        self.assertEqual(resultado.codigo_salida, 1)
        self.assertEqual(resultado.ofertas_importadas, [buena])
        self.assertEqual(len(resultado.resultados_fuentes), 2)
        self.assertEqual(len(resultado.errores_parciales), 1)
        deps.persistir_ofertas.assert_called_once_with([buena], None)
        deps.registrar_ejecucion.assert_called_once()
        registro = deps.registrar_ejecucion.call_args.args[0]
        self.assertEqual(registro["status"], "partial")
        self.assertEqual(registro["offers_obtained"], 1)

    def test_fallo_total_no_persiste(self):
        deps = self.deps([
            DefinicionFuente("mal", "Fallida", lambda: Adaptador(error=RuntimeError("falló")))
        ])
        resultado = ejecutar_busqueda(fuentes=("mal",), dependencias=deps)
        self.assertEqual(resultado.estado, "error")
        self.assertIn("Todas las fuentes", resultado.error)
        deps.persistir_ofertas.assert_not_called()
        deps.registrar_ejecucion.assert_called_once()
        self.assertEqual(deps.registrar_ejecucion.call_args.args[0]["status"], "failed")

    def test_busqueda_vacia_se_registra_y_no_duplica_persistencia(self):
        deps = self.deps([
            DefinicionFuente("json", "JSON", lambda: Adaptador([]))
        ])
        resultado = ejecutar_busqueda(fuentes=("json",), dependencias=deps)
        self.assertEqual(resultado.estado, "exito")
        self.assertEqual(resultado.ofertas_importadas, [])
        deps.persistir_ofertas.assert_called_once_with([], None)
        deps.registrar_ejecucion.assert_called_once()
        registro = deps.registrar_ejecucion.call_args.args[0]
        self.assertEqual(registro["offers_obtained"], 0)
        self.assertEqual(registro["status"], "success")

    def test_cancelacion_previa_no_registra_una_ejecucion(self):
        deps = self.deps([
            DefinicionFuente("pago", "Fuente de pago", lambda: Adaptador(), puede_tener_coste=True)
        ])
        ejecutar_busqueda(fuentes=("pago",), confirm_run=False, dependencias=deps)
        deps.registrar_ejecucion.assert_not_called()

    def test_fallo_al_escribir_historial_no_oculta_resultado(self):
        oferta_ok = oferta()
        deps = self.deps([
            DefinicionFuente("json", "JSON", lambda: Adaptador([oferta_ok]))
        ], registrar_ejecucion=Mock(side_effect=HistorialEjecucionesError("historial corrupto")))
        resultado = ejecutar_busqueda(fuentes=("json",), dependencias=deps)
        self.assertEqual(resultado.estado, "exito")
        self.assertEqual(resultado.nuevas_ofertas, [oferta_ok])
        self.assertIn("No se pudo registrar", resultado.error_historial)
        deps.persistir_ofertas.assert_called_once()
        deps.registrar_ejecucion.assert_called_once()

    def test_filtra_nuevas_y_exporta_nuevas_mas_actualizadas(self):
        nueva, actualizada = oferta(source_id="nueva"), oferta("https://b.example", source_id="actualizada")
        actualizado_con_meta = {**actualizada, "first_seen_at": "fecha", "last_seen_at": "fecha"}
        persist = Mock(return_value={
            "nuevas_ofertas": [nueva], "ofertas_actualizadas": [actualizada],
            "nuevas_ofertas_con_metadatos": [nueva],
            "ofertas_actualizadas_con_metadatos": [actualizado_con_meta],
            "posibles_duplicados": [[nueva, actualizada]], "total_almacenado": 2,
            "ruta_almacenamiento": Path("stored.json"),
        })
        clasificador = Mock(return_value={
            "relevantes": [nueva], "pendientes_revision": [], "descartadas": [],
        })
        deps = self.deps([
            DefinicionFuente("json", "JSON", lambda: Adaptador([nueva, actualizada]))
        ], persistir_ofertas=persist, filtrar_ofertas=clasificador)
        resultado = ejecutar_busqueda(
            fuentes=("json",), ruta_excel_original="original.xlsx",
            ruta_excel_salida="salida.xlsx", dependencias=deps,
        )
        self.assertEqual(clasificador.call_count, 2)
        self.assertEqual(clasificador.call_args_list[0].args[0], [nueva])
        self.assertEqual(clasificador.call_args_list[1].args[0], [nueva, actualizado_con_meta])
        self.assertEqual(resultado.clasificacion_nuevas["relevantes"], [nueva])
        self.assertEqual(resultado.posibles_duplicados, [[nueva, actualizada]])
        deps.exportar_ofertas_excel.assert_called_once()
        self.assertEqual(deps.exportar_ofertas_excel.call_args.args[2]["relevantes"], [nueva])
        self.assertEqual(resultado.exportacion_excel["estado"], "exito")
        registro = deps.registrar_ejecucion.call_args.args[0]
        self.assertEqual(registro["excel_export"]["status"], "exito")

    def test_registra_una_sola_vez_en_ruta_temporal_sin_incluir_ofertas(self):
        oferta_privada = oferta()
        deps = self.deps([
            DefinicionFuente("json", "JSON", lambda: Adaptador([oferta_privada]))
        ], registrar_ejecucion=registrar_ejecucion)
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "history.json"
            resultado = ejecutar_busqueda(
                fuentes=("json",), ruta_historial=ruta, dependencias=deps,
            )
            guardadas = consultar_ejecuciones(ruta)
            contenido = ruta.read_text(encoding="utf-8")
        self.assertEqual(resultado.estado, "exito")
        self.assertEqual(len(guardadas), 1)
        self.assertEqual(guardadas[0]["execution_id"], resultado.execution_id)
        self.assertEqual(guardadas[0]["source_results"][0]["offer_count"], 1)
        self.assertNotIn("https://empleo.example/1", contenido)
        self.assertNotIn('"company"', contenido)

    def test_servicio_devuelve_actualizacion_con_datos_historicos_conservados(self):
        original = oferta()
        original["salary"] = "30k"
        actualizada = oferta()
        actualizada["description"] = "Descripción nueva"
        actualizada["salary"] = ""
        entregadas = iter(([original], [actualizada]))
        adaptador = lambda: Adaptador(next(entregadas))
        deps = self.deps([
            DefinicionFuente("feed", "Feed", adaptador),
        ], persistir_ofertas=persistir_ofertas_real)

        with tempfile.TemporaryDirectory() as temporal:
            raiz = Path(temporal) / "project"
            raiz.mkdir()
            storage = raiz / "data" / "offers.json"
            history = raiz / "history.json"
            with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", raiz):
                with patch(
                    "scripts.persistir_ofertas._ahora_utc",
                    side_effect=("2026-11-17T10:00:00+00:00", "2026-11-17T11:00:00+00:00"),
                ):
                    ejecutar_busqueda(
                        fuentes=("feed",), ruta_almacenamiento=storage,
                        ruta_historial=history, dependencias=deps,
                    )
                    resultado = ejecutar_busqueda(
                        fuentes=("feed",), ruta_almacenamiento=storage,
                        ruta_historial=history, dependencias=deps,
                    )

            almacen = json.loads(storage.read_text(encoding="utf-8"))

        self.assertEqual(resultado.estado, "exito")
        self.assertEqual(resultado.ofertas_actualizadas[0]["description"], "Descripción nueva")
        self.assertEqual(resultado.ofertas_actualizadas[0]["salary"], "30k")
        self.assertEqual(almacen["offers"][0]["offer"]["salary"], "30k")
        self.assertEqual(almacen["offers"][0]["first_seen_at"], "2026-11-17T10:00:00+00:00")
        self.assertEqual(almacen["offers"][0]["last_seen_at"], "2026-11-17T11:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
