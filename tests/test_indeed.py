"""Pruebas aisladas del adaptador y normalizador de Indeed."""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.fuentes.adaptador_indeed import AdaptadorIndeed, construir_entrada_indeed
from scripts.fuentes.contratos import ContextoFuente, ErrorAdaptadorFuente
from scripts.fuentes.orquestador import orquestar_fuentes
from scripts.fuentes.registro import REGISTRO_FUENTES
from scripts.fuentes.indeed import IndeedDataError, normalizar_ofertas_indeed


FIXTURE = Path(__file__).parent / "fixtures" / "indeed.json"
METADATOS = {"run_id": "run-ficticio", "captured_at": "2026-11-19T12:00:00Z"}


def _registro() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class NormalizadorIndeedTests(unittest.TestCase):
    def test_normaliza_campos_anidados_y_procedencia(self) -> None:
        oferta = normalizar_ofertas_indeed([_registro()], METADATOS)[0]
        self.assertEqual((oferta["source"], oferta["source_id"]), ("indeed", "demo-indeed-001"))
        self.assertEqual(oferta["title"], "Técnico de soporte IT")
        self.assertEqual(oferta["company"], "Empresa Ficticia")
        self.assertEqual(oferta["location"], "Madrid, Madrid")
        self.assertEqual(oferta["url"], "https://es.indeed.com/viewjob?jk=demo-001")
        self.assertEqual(oferta["published"], "2026-11-18T10:00:00Z")
        self.assertEqual(oferta["experience"], "Sin experiencia")
        self.assertEqual(oferta["technologies"], ["Windows"])
        self.assertEqual(oferta["contract_type"], "Full-time")
        self.assertEqual(oferta["modality"], "Remoto")
        self.assertEqual(oferta["salary"], "22.000 € al año")
        self.assertEqual(oferta["salary_details"]["min"], 22000)
        self.assertEqual(oferta["requirements"], "Conocimientos de Windows")
        self.assertEqual(oferta["description"], "Descripción ficticia para pruebas.")
        self.assertEqual(oferta["source_actor"], "kaix/indeed-scraper")
        self.assertEqual(oferta["source_run_id"], "run-ficticio")

    def test_campos_opcionales_ausentes_no_se_inventan(self) -> None:
        registro = _registro()
        for campo in ("salary", "requirements", "workArrangement", "dates", "classification"):
            registro.pop(campo, None)
        oferta = normalizar_ofertas_indeed([registro], METADATOS)[0]
        self.assertNotIn("salary", oferta)
        self.assertIsNone(oferta["modality"] if "modality" in oferta else None)
        self.assertNotIn("published", oferta)
        self.assertEqual(oferta["technologies"], [])

    def test_fallbacks_de_ubicacion_y_modalidad_solo_explicita(self) -> None:
        registro = _registro()
        registro["location"] = {"formattedShort": "Madrid"}
        registro["workArrangement"] = {"isRemote": False}
        oferta = normalizar_ofertas_indeed([registro], METADATOS)[0]
        self.assertEqual(oferta["location"], "Madrid")
        self.assertNotIn("modality", oferta)

    def test_requisitos_recoge_cualificaciones_y_certificaciones(self) -> None:
        registro = _registro()
        registro["requirements"]["certifications"] = ["Certificado ficticio"]
        oferta = normalizar_ofertas_indeed([registro], METADATOS)[0]
        self.assertEqual(oferta["requirements_items"], ["Conocimientos de Windows", "Certificado ficticio"])

    def test_campos_obligatorios_url_y_source_id_se_validan(self) -> None:
        for campo in ("id", "title", "company", "location", "urls"):
            registro = _registro()
            registro.pop(campo)
            with self.subTest(campo=campo), self.assertRaises(IndeedDataError):
                normalizar_ofertas_indeed([registro], METADATOS)
        registro = _registro()
        registro["urls"]["indeed"] = "javascript:alert(1)"
        with self.assertRaises(IndeedDataError):
            normalizar_ofertas_indeed([registro], METADATOS)


class AdaptadorIndeedTests(unittest.TestCase):
    def test_consulta_or_exacta_y_configuracion_derivada_del_perfil(self) -> None:
        perfil = {
            "location": "Madrid", "keywords": ["soporte N1", "helpdesk", "CAU", "Active Directory", "administrador de sistemas"],
            "max_results_per_source": 10,
        }
        opciones = {"country": "ES", "fromDays": "7", "sort": "date", "searchMode": "basic", "radius": "25", "radiusUnit": "km", "proxyConfig": {"useApifyProxy": True}}
        entrada = construir_entrada_indeed(perfil, opciones)
        self.assertEqual(entrada["keyword"], 'title:("soporte N1" or "helpdesk" or "CAU" or "Active Directory" or "administrador de sistemas")')
        self.assertEqual((entrada["country"], entrada["location"], entrada["maxItems"]), ("ES", "Madrid", 10))
        self.assertEqual(entrada["proxyConfig"], {"useApifyProxy": True})

    def test_requiere_confirmacion_sin_cargar_configuracion_ni_ejecutar(self) -> None:
        with (
            patch("scripts.fuentes.adaptador_indeed.cargar_perfil_busqueda") as perfil,
            patch("scripts.fuentes.adaptador_indeed.ejecutar_actor_indeed") as ejecutar,
        ):
            with self.assertRaisesRegex(ErrorAdaptadorFuente, "--confirm-run"):
                AdaptadorIndeed().ejecutar(ContextoFuente())
        perfil.assert_not_called()
        ejecutar.assert_not_called()

    def test_ejecuta_normaliza_y_notifica_resultado(self) -> None:
        perfil = {"location": "Madrid", "keywords": ["helpdesk"], "max_results_per_source": 10}
        opciones = {"country": "ES", "fromDays": "7", "sort": "date", "searchMode": "basic", "radius": "25", "radiusUnit": "km", "proxyConfig": {"useApifyProxy": True}}
        ejecucion = {"run_id": "run-ficticio", "status": "SUCCEEDED", "records": [_registro()]}
        eventos = []
        with (
            patch("scripts.fuentes.adaptador_indeed.cargar_perfil_busqueda", return_value=perfil),
            patch("scripts.fuentes.adaptador_indeed.cargar_configuracion_indeed", return_value=opciones),
            patch("scripts.fuentes.adaptador_indeed.ejecutar_actor_indeed", return_value=ejecucion) as ejecutar,
            patch("scripts.fuentes.adaptador_indeed.normalizar_ofertas_indeed", wraps=normalizar_ofertas_indeed) as normalizar,
        ):
            ofertas = AdaptadorIndeed().ejecutar(ContextoFuente(confirm_run=True, notificar_ejecucion=lambda source, meta: eventos.append((source, dict(meta)))))
        ejecutar.assert_called_once()
        self.assertEqual(ejecutar.call_args.args[0]["maxItems"], 10)
        ejecutar.assert_called_once_with(ejecutar.call_args.args[0], max_items=10)
        normalizar.assert_called_once()
        self.assertEqual(ofertas[0]["source_run_id"], "run-ficticio")
        self.assertEqual(eventos[0][0], "indeed")

    def test_error_de_ejecucion_se_presenta_sanitizado(self) -> None:
        perfil = {"location": "Madrid", "keywords": ["helpdesk"], "max_results_per_source": 10}
        opciones = {"country": "ES", "fromDays": "7", "sort": "date", "searchMode": "basic", "radius": "25", "radiusUnit": "km", "proxyConfig": {"useApifyProxy": True}}
        with (
            patch("scripts.fuentes.adaptador_indeed.cargar_perfil_busqueda", return_value=perfil),
            patch("scripts.fuentes.adaptador_indeed.cargar_configuracion_indeed", return_value=opciones),
            patch("scripts.fuentes.adaptador_indeed.ejecutar_actor_indeed", side_effect=RuntimeError("secreto privado")),
        ):
            with self.assertRaises(ErrorAdaptadorFuente) as error:
                AdaptadorIndeed().ejecutar(ContextoFuente(confirm_run=True))
        self.assertNotIn("secreto privado", str(error.exception))

    def test_orquestador_ejecuta_solo_indeed_y_exige_confirmacion(self) -> None:
        perfil = {"location": "Madrid", "keywords": ["helpdesk"], "max_results_per_source": 10}
        opciones = {"country": "ES", "fromDays": "7", "sort": "date", "searchMode": "basic", "radius": "25", "radiusUnit": "km", "proxyConfig": {"useApifyProxy": True}}
        ejecucion = {"run_id": "run-mock", "status": "SUCCEEDED", "records": []}
        with patch("scripts.fuentes.adaptador_indeed.ejecutar_actor_indeed", return_value=ejecucion) as indeed:
            with self.assertRaisesRegex(ValueError, "--confirm-run"):
                orquestar_fuentes(("indeed",), ContextoFuente(), REGISTRO_FUENTES)
            indeed.assert_not_called()
        with (
            patch("scripts.fuentes.adaptador_indeed.cargar_perfil_busqueda", return_value=perfil),
            patch("scripts.fuentes.adaptador_indeed.cargar_configuracion_indeed", return_value=opciones),
            patch("scripts.fuentes.adaptador_indeed.ejecutar_actor_indeed", return_value=ejecucion) as indeed,
            patch("scripts.fuentes.adaptador_linkedin.ejecutar_actor_linkedin") as linkedin,
            patch("scripts.fuentes.adaptador_tecnoempleo.ejecutar_actor_tecnoempleo") as tecno,
            patch("scripts.fuentes.adaptador_infojobs.ejecutar_actor_infojobs") as infojobs,
        ):
            resultado = orquestar_fuentes(("indeed",), ContextoFuente(confirm_run=True), REGISTRO_FUENTES)
        self.assertEqual([fuente.fuente_id for fuente in resultado.fuentes], ["indeed"])
        indeed.assert_called_once()
        linkedin.assert_not_called()
        tecno.assert_not_called()
        infojobs.assert_not_called()

    def test_lee_plantilla_publica_de_configuracion(self) -> None:
        from scripts.fuentes.configuracion_indeed import (
            cargar_configuracion_indeed,
            validar_configuracion_indeed,
        )

        ruta = Path(__file__).resolve().parents[1] / "config" / "indeed.example.json"
        self.assertEqual(cargar_configuracion_indeed(ruta), {
            "country": "ES", "fromDays": "7", "sort": "date", "searchMode": "basic",
            "radius": "25", "radiusUnit": "km", "proxyConfig": {"useApifyProxy": True},
        })
        self.assertEqual(validar_configuracion_indeed({"country": "us"})["country"], "US")


if __name__ == "__main__":
    unittest.main()
