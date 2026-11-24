"""Tests ficticios y aislados para la fuente agregada Spain Jobs Scraper."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.deduplicar_ofertas import deduplicar_ofertas
from scripts.fuentes.adaptador_spain_jobs import AdaptadorSpainJobs, construir_entrada_spain_jobs
from scripts.fuentes.configuracion_spain_jobs import (
    ConfiguracionSpainJobsError,
    cargar_configuracion_spain_jobs,
    validar_configuracion_spain_jobs,
)
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente
from scripts.fuentes.orquestador import orquestar_fuentes
from scripts.fuentes.registro import REGISTRO_FUENTES
from scripts.fuentes.spain_jobs import (
    EMPRESA_NO_PUBLICADA,
    SpainJobsDataError,
    normalizar_ofertas_spain_jobs,
)


FIXTURE = Path(__file__).parent / "fixtures" / "spain_jobs.json"
METADATOS = {"run_id": "run-spain-ficticio", "captured_at": "2026-11-19T12:00:00Z"}


def _registros() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _config() -> dict:
    return {
        "keywords": "soporte N1", "location": "Madrid",
        "sources": ["infoempleo", "empleate", "trabajos", "ticjob"],
        "publishedWithinDays": 7, "maxItems": 10, "remote": "any",
        "includeDescriptions": True, "onlyNew": False,
    }


def _perfil(max_results_per_source: object = 1) -> dict:
    return {
        "location": "Madrid",
        "keywords": ["soporte N1"],
        "max_results_per_source": max_results_per_source,
    }


class ConfiguracionSpainJobsTests(unittest.TestCase):
    def test_plantilla_carga_y_valida_configuracion_inicial(self) -> None:
        ruta = Path(__file__).resolve().parents[1] / "config" / "spain_jobs.example.json"
        configuracion = cargar_configuracion_spain_jobs(ruta)
        self.assertEqual(configuracion, _config())

    def test_configuracion_local_personalizada_desde_archivo_temporal(self) -> None:
        datos = _config()
        datos["keywords"] = "administrador de sistemas"
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "spain.json"
            ruta.write_text(json.dumps(datos), encoding="utf-8")
            self.assertEqual(cargar_configuracion_spain_jobs(ruta)["keywords"], "administrador de sistemas")

    def test_keywords_es_un_unico_string_y_only_new_no_puede_activarse(self) -> None:
        datos = _config()
        datos["keywords"] = ["soporte N1", "helpdesk"]
        with self.assertRaisesRegex(ConfiguracionSpainJobsError, "único texto"):
            validar_configuracion_spain_jobs(datos)
        datos = _config()
        datos["onlyNew"] = True
        with self.assertRaisesRegex(ConfiguracionSpainJobsError, "false"):
            validar_configuracion_spain_jobs(datos)

    def test_limite_global_rechaza_valores_fuera_de_rango(self) -> None:
        datos = _config()
        datos["maxItems"] = 11
        with self.assertRaisesRegex(ConfiguracionSpainJobsError, "entre 1 y 10"):
            validar_configuracion_spain_jobs(datos)


class NormalizadorSpainJobsTests(unittest.TestCase):
    def test_normaliza_los_cuatro_portales_y_conserva_procedencia(self) -> None:
        ofertas = normalizar_ofertas_spain_jobs(_registros(), METADATOS)
        self.assertEqual(len(ofertas), 4)
        self.assertEqual([oferta["source"] for oferta in ofertas], [
            "infoempleo.com", "empleate.gob.es", "trabajos.com", "ticjob.es"
        ])
        self.assertEqual([oferta["source_id"] for oferta in ofertas], ["demo-1", "demo-2", "demo-3", "demo-4"])
        self.assertEqual(ofertas[0]["source_record_id"], "infoempleo.com:demo-1")
        self.assertEqual(ofertas[0]["source_actor"], "bibian/spain-jobs-scraper")
        self.assertEqual(ofertas[0]["source_run_id"], "run-spain-ficticio")
        self.assertEqual(ofertas[0]["captured_at"], METADATOS["captured_at"])

    def test_empresa_empleate_confidencial_usa_marcador_y_conserva_flag(self) -> None:
        oferta = normalizar_ofertas_spain_jobs(_registros(), METADATOS)[1]
        self.assertEqual(oferta["company"], EMPRESA_NO_PUBLICADA)
        self.assertTrue(oferta["confidential_company"])

    def test_ubicacion_fallback_sin_inventar_y_modalidad_conocida(self) -> None:
        ofertas = normalizar_ofertas_spain_jobs(_registros(), METADATOS)
        self.assertEqual(ofertas[2]["location"], "Alcalá de Henares, Madrid")
        self.assertEqual(ofertas[0]["modality"], "Presencial")
        self.assertEqual(ofertas[2]["modality"], "Híbrido")
        self.assertNotIn("modality", ofertas[1])
        self.assertNotIn("modality", ofertas[3])

    def test_modalidad_desconocida_no_rechaza_la_oferta_ni_se_inventa(self) -> None:
        registro = _registros()[0]
        registro["remote"] = "unspecified-provider-value"
        oferta = normalizar_ofertas_spain_jobs([registro], METADATOS)[0]
        self.assertNotIn("modality", oferta)

    def test_salario_preserva_valores_moneda_periodo_y_resumen(self) -> None:
        oferta = normalizar_ofertas_spain_jobs(_registros(), METADATOS)[0]
        self.assertEqual(oferta["salary"], "22000–26000 EUR/year")
        self.assertEqual((oferta["salary_min"], oferta["salary_max"]), (22000, 26000))
        self.assertEqual((oferta["salary_currency"], oferta["salary_period"]), ("EUR", "year"))
        self.assertNotIn("salary", normalizar_ofertas_spain_jobs(_registros(), METADATOS)[1])

    def test_fechas_iso_se_conservan_sin_interpretar_valid_through(self) -> None:
        registros = _registros()
        registros[1]["validThrough"] = "2026-12-05"
        oferta = normalizar_ofertas_spain_jobs(registros, METADATOS)[1]
        self.assertEqual(oferta["published"], "2026-11-17")
        self.assertEqual(oferta["valid_through"], "2026-12-05")
        primera = normalizar_ofertas_spain_jobs(_registros(), METADATOS)[0]
        self.assertEqual(primera["valid_through"], "2026-12-01")

    def test_id_compuesto_es_respaldo_y_url_obligatoria_http(self) -> None:
        registro = _registros()[0]
        registro.pop("sourceId")
        oferta = normalizar_ofertas_spain_jobs([registro], METADATOS)[0]
        self.assertEqual(oferta["source_id"], "demo-1")
        for field, value in (("url", "javascript:invalid"), ("url", "https://"), ("source", "")):
            invalido = _registros()[0]
            invalido[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(SpainJobsDataError):
                normalizar_ofertas_spain_jobs([invalido], METADATOS)

    def test_empresa_no_confidencial_ausente_y_estructura_incorrecta_se_rechazan(self) -> None:
        registro = _registros()[0]
        registro["companyName"] = None
        with self.assertRaisesRegex(SpainJobsDataError, "companyName"):
            normalizar_ofertas_spain_jobs([registro], METADATOS)


class AdaptadorSpainJobsTests(unittest.TestCase):
    def test_input_conserva_opciones_locales_y_usa_limite_comun_de_uno(self) -> None:
        configuracion = _config()
        entrada = construir_entrada_spain_jobs(configuracion, max_items=1)
        esperado = {**configuracion, "maxItems": 1}
        self.assertEqual(entrada, esperado)
        self.assertEqual(entrada["keywords"], "soporte N1")
        self.assertEqual(entrada["location"], "Madrid")
        self.assertEqual(entrada["sources"], ["infoempleo", "empleate", "trabajos", "ticjob"])
        self.assertEqual(entrada["maxItems"], 1)
        self.assertEqual(configuracion["maxItems"], 10)
        self.assertIs(entrada["onlyNew"], False)

    def test_constructor_rechaza_limites_no_positivos_o_booleanos(self) -> None:
        for limite in (True, False, 0, -1):
            with self.subTest(limite=limite), self.assertRaisesRegex(ValueError, "entero positivo"):
                construir_entrada_spain_jobs(_config(), max_items=limite)

    def test_exige_confirmacion_antes_de_cargar_configuracion_o_ejecutar(self) -> None:
        with (
            patch("scripts.fuentes.adaptador_spain_jobs.cargar_configuracion_spain_jobs") as cargar,
            patch("scripts.fuentes.adaptador_spain_jobs.cargar_perfil_busqueda") as cargar_perfil,
            patch("scripts.fuentes.adaptador_spain_jobs.ejecutar_actor_spain_jobs") as ejecutar,
        ):
            with self.assertRaisesRegex(ErrorAdaptadorFuente, "--confirm-run"):
                AdaptadorSpainJobs().ejecutar(ContextoFuente())
        cargar.assert_not_called()
        cargar_perfil.assert_not_called()
        ejecutar.assert_not_called()

    def test_ejecuta_normaliza_y_notifica(self) -> None:
        ejecucion = {"run_id": "spain-run", "status": "SUCCEEDED", "records": _registros()}
        eventos = []
        with (
            patch("scripts.fuentes.adaptador_spain_jobs.cargar_configuracion_spain_jobs", return_value=_config()),
            patch("scripts.fuentes.adaptador_spain_jobs.cargar_perfil_busqueda", return_value=_perfil(1)),
            patch("scripts.fuentes.adaptador_spain_jobs.ejecutar_actor_spain_jobs", return_value=ejecucion) as ejecutar,
        ):
            ofertas = AdaptadorSpainJobs().ejecutar(ContextoFuente(
                confirm_run=True,
                notificar_ejecucion=lambda source, data: eventos.append((source, dict(data))),
            ))
        esperado = {**_config(), "maxItems": 1}
        ejecutar.assert_called_once_with(esperado, max_items=1)
        self.assertEqual(len(ofertas), 4)
        self.assertEqual(eventos[0][0], "spain_jobs")
        self.assertEqual(eventos[0][1]["records_count"], 4)

    def test_fallo_de_ejecucion_se_sanitiza(self) -> None:
        with (
            patch("scripts.fuentes.adaptador_spain_jobs.cargar_configuracion_spain_jobs", return_value=_config()),
            patch("scripts.fuentes.adaptador_spain_jobs.cargar_perfil_busqueda", return_value=_perfil(1)),
            patch("scripts.fuentes.adaptador_spain_jobs.ejecutar_actor_spain_jobs", side_effect=RuntimeError("respuesta privada")),
        ):
            with self.assertRaises(ErrorAdaptadorFuente) as error:
                AdaptadorSpainJobs().ejecutar(ContextoFuente(confirm_run=True))
        self.assertNotIn("respuesta privada", str(error.exception))

    def test_orquestador_registra_y_ejecuta_solo_el_conector_seleccionado(self) -> None:
        with self.assertRaisesRegex(ValueError, "--confirm-run"):
            orquestar_fuentes(("spain_jobs",), ContextoFuente())
        ejecucion = {"run_id": "spain-run", "status": "SUCCEEDED", "records": []}
        with (
            patch("scripts.fuentes.adaptador_spain_jobs.cargar_configuracion_spain_jobs", return_value=_config()),
            patch("scripts.fuentes.adaptador_spain_jobs.cargar_perfil_busqueda", return_value=_perfil(1)),
            patch("scripts.fuentes.adaptador_spain_jobs.ejecutar_actor_spain_jobs", return_value=ejecucion) as spain,
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as infojobs,
            patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo") as tecno,
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin") as linkedin,
            patch("scripts.fuentes.adaptador_indeed.ejecutar_actor_indeed") as indeed,
        ):
            resultado = orquestar_fuentes(("spain_jobs",), ContextoFuente(confirm_run=True))
        self.assertEqual([fuente.fuente_id for fuente in resultado.fuentes], ["spain_jobs"])
        spain.assert_called_once()
        for actor in (infojobs, tecno, linkedin, indeed):
            actor.assert_not_called()

    def test_deduplicador_conserva_identidad_de_portal_y_detecta_url_repetida(self) -> None:
        ofertas = normalizar_ofertas_spain_jobs(_registros()[:2], METADATOS)
        ofertas[1]["url"] = ofertas[0]["url"]
        conservadas, duplicadas, _ = deduplicar_ofertas(ofertas)
        self.assertEqual(len(conservadas), 1)
        self.assertEqual(len(duplicadas), 1)
        self.assertEqual(conservadas[0]["source"], "infoempleo.com")
        self.assertEqual(duplicadas[0]["oferta"]["source"], "empleate.gob.es")


if __name__ == "__main__":
    unittest.main()
