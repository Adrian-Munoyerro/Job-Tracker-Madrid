"""Normalización y traducción de entrada LinkedIn sin servicios externos."""

import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.fuentes.configuracion_linkedin import (
    ConfiguracionLinkedInError,
    cargar_configuracion_linkedin,
    validar_configuracion_linkedin,
)
from scripts.fuentes.linkedin import (
    LinkedInDataError,
    normalizar_ofertas_linkedin,
)
from scripts.fuentes.adaptador_linkedin import construir_entrada_linkedin
from scripts.filtrar_ofertas import filtrar_ofertas


RAIZ = Path(__file__).resolve().parents[1]
FIXTURE = RAIZ / "tests" / "fixtures" / "linkedin.json"
METADATOS = {"run_id": "fake-linkedin-run", "captured_at": "2026-11-18T09:30:00Z"}


def registro_linkedin(**cambios: object) -> dict[str, object]:
    registro = json.loads(FIXTURE.read_text(encoding="utf-8"))
    registro.update(cambios)
    return registro


class LinkedInNormalizerTests(unittest.TestCase):
    def test_normaliza_campos_y_procedencia(self) -> None:
        oferta = normalizar_ofertas_linkedin([registro_linkedin()], METADATOS)[0]
        self.assertEqual(oferta["source"], "linkedin")
        self.assertEqual(oferta["source_id"], "4219847745")
        self.assertEqual(oferta["title"], "Helpdesk Technician")
        self.assertEqual(oferta["company"], "Empresa Ficticia")
        self.assertEqual(oferta["published"], "2026-11-16")
        self.assertEqual(oferta["source_run_id"], "fake-linkedin-run")
        self.assertEqual(oferta["extraction_method"], "apify_actor")
        self.assertEqual(oferta["description"], "Descripción ficticia de soporte técnico.")
        self.assertEqual(oferta["url"], "https://www.linkedin.com/jobs/view/helpdesk-technician-4219847745")
        self.assertEqual(oferta["contract_type"], "Full-time")
        self.assertEqual(oferta["salary"], "25,000 EUR/year")
        self.assertEqual(oferta["applications_count"], "12")
        self.assertEqual(oferta["source_actor"], "curious_coder/linkedin-jobs-scraper")
        self.assertNotIn("recruiterName", oferta)
        self.assertNotIn("recruiterUrl", oferta)
        self.assertNotIn("modality", oferta)

    def test_campos_opcionales_ausentes_se_omiten(self) -> None:
        oferta = self.normalizar(registro_linkedin(
            salaryInfo=None, employmentType="", descriptionText="", applicantsCount=None,
            postedAt=None,
        ))
        for campo in ("salary", "contract_type", "description", "applications_count", "published"):
            self.assertNotIn(campo, oferta)

    def test_salario_admite_lista_cadena_y_none(self) -> None:
        self.assertEqual(self.normalizar(registro_linkedin(salaryInfo=[" 25k ", "EUR "]))["salary"], "25k; EUR")
        self.assertEqual(self.normalizar(registro_linkedin(salaryInfo=" 30k EUR "))["salary"], "30k EUR")
        self.assertNotIn("salary", self.normalizar(registro_linkedin(salaryInfo=None)))
        for value in (3, {"amount": 3}, ["valid", 3]):
            with self.subTest(value=value), self.assertRaises(LinkedInDataError):
                self.normalizar(registro_linkedin(salaryInfo=value))

    def test_applicants_count_admite_texto_e_integer_y_rechaza_tipos_invalidos(self) -> None:
        self.assertEqual(self.normalizar(registro_linkedin(applicantsCount=" 12 "))["applications_count"], "12")
        self.assertEqual(self.normalizar(registro_linkedin(applicantsCount=12))["applications_count"], "12")
        for value in (True, -1, "1.5", "many", [], {}):
            with self.subTest(value=value), self.assertRaises(LinkedInDataError):
                self.normalizar(registro_linkedin(applicantsCount=value))

    def test_fecha_publicacion_iso_valida_y_rechaza_fecha_invalida(self) -> None:
        self.assertEqual(self.normalizar(registro_linkedin(postedAt="2026-11-17"))["published"], "2026-11-17")
        for value in ("ayer", "2026-02-30", 20261117):
            with self.subTest(value=value), self.assertRaises(LinkedInDataError):
                self.normalizar(registro_linkedin(postedAt=value))

    def test_extrae_experiencia_minima_explicita_de_uno_y_dos_anos(self) -> None:
        casos = (
            ("Experiencia mínima de 1 año en soporte técnico.", "Al menos 1 año"),
            ("Experiencia mínima de 2 años en sistemas.", "Al menos 2 años"),
        )
        for descripcion, esperado in casos:
            with self.subTest(descripcion=descripcion):
                oferta = self.normalizar(registro_linkedin(descriptionText=descripcion))
                self.assertEqual(oferta["experience"], esperado)
                self.assertEqual(oferta["description"], descripcion)

    def test_no_infiere_experiencia_si_falta_o_es_ambigua(self) -> None:
        descripciones = (
            "Soporte técnico en entornos IT.",
            "Se valorará una experiencia amplia en sistemas.",
            "Experiencia mínima de 1 año. Experiencia mínima de 2 años.",
        )
        for descripcion in descripciones:
            with self.subTest(descripcion=descripcion):
                oferta = self.normalizar(registro_linkedin(descriptionText=descripcion))
                self.assertNotIn("experience", oferta)

    def test_flujo_linkedin_normalizacion_y_filtrado(self) -> None:
        registro = registro_linkedin(
            title="Helpdesk Technician",
            location="Madrid",
            postedAt="2026-11-17",
            descriptionText="Experiencia mínima de 1 año en soporte técnico, sistemas o entornos IT.",
        )
        oferta = self.normalizar(registro)
        configuracion = {
            "locations": ["Madrid"],
            "job_titles": ["Helpdesk"],
            "technologies": [],
            "modalities": [],
            "minimum_score": 3,
            "max_experience_years": 2,
            "max_publication_age_days": 7,
        }
        ahora = datetime(2026, 11, 24, 10, tzinfo=timezone.utc)
        with patch("scripts.filtrar_ofertas._ahora_utc", return_value=ahora):
            clasificacion = filtrar_ofertas([oferta], configuracion)

        self.assertEqual(len(clasificacion["relevantes"]), 1)
        motivos = clasificacion["relevantes"][0]["motivos"]
        self.assertNotIn("Fecha de publicación ausente o inválida; pendiente de revisión", motivos)
        self.assertNotIn("Experiencia no indicada o pendiente de revisión", motivos)

    def test_link_invalido_se_rechaza(self) -> None:
        for value in (None, "javascript:alert(1)", "https://"):
            with self.subTest(value=value), self.assertRaises(LinkedInDataError):
                self.normalizar(registro_linkedin(link=value))

    def test_faltan_campos_obligatorios(self) -> None:
        for campo in ("id", "title", "companyName", "location", "link"):
            registro = registro_linkedin()
            registro.pop(campo)
            with self.subTest(campo=campo), self.assertRaises(LinkedInDataError):
                self.normalizar(registro)

    def test_registro_no_diccionario(self) -> None:
        with self.assertRaisesRegex(LinkedInDataError, "no es un objeto"):
            normalizar_ofertas_linkedin([None], METADATOS)  # type: ignore[list-item]

    def normalizar(self, registro: dict[str, object]) -> dict[str, object]:
        return normalizar_ofertas_linkedin([registro], METADATOS)[0]


class LinkedInConfigurationTests(unittest.TestCase):
    def test_configuracion_predeterminada_usa_siete_dias(self) -> None:
        self.assertEqual(cargar_configuracion_linkedin()["datePosted"], "r604800")
        self.assertTrue(cargar_configuracion_linkedin()["autoConvertToAiSearch"])

    def test_valida_parametros_propios_y_rechaza_tipos_incorrectos(self) -> None:
        self.assertEqual(
            validar_configuracion_linkedin({"datePosted": "r604800", "under10Applicants": False}),
            {"datePosted": "r604800", "under10Applicants": False, "autoConvertToAiSearch": True},
        )
        for datos in (
            {"datePosted": "viejo"}, {"under10Applicants": "sí"},
            {"autoConvertToAiSearch": 1}, {"arbitrario": 1},
            {"easyApply": True}, {"titleExclude": ["contractor"]},
        ):
            with self.subTest(datos=datos), self.assertRaises(ConfiguracionLinkedInError):
                validar_configuracion_linkedin(datos)

    def test_carga_configuracion_personalizada(self) -> None:
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "linkedin.json"
            ruta.write_text(json.dumps({"datePosted": "r86400"}), encoding="utf-8")
            self.assertEqual(cargar_configuracion_linkedin(ruta)["datePosted"], "r86400")


class LinkedInInputTests(unittest.TestCase):
    def test_perfil_comun_se_traduce_a_una_busqueda_con_limite_total(self) -> None:
        perfil = {
            "location": "Madrid",
            "keywords": ["soporte N1", "helpdesk", "CAU", "Active Directory", "administrador de sistemas"],
            "max_results_per_source": 10,
        }
        entrada = construir_entrada_linkedin(perfil, {"datePosted": "r604800"})
        self.assertEqual(entrada, {
            "keywords": "soporte N1",
            "location": "Madrid",
            "datePosted": "pastWeek",
            "limitPerSource": 10,
            "autoConvertToAiSearch": True,
        })
        self.assertEqual(set(entrada), {"keywords", "location", "datePosted", "limitPerSource", "autoConvertToAiSearch"})
        self.assertIsInstance(entrada["keywords"], str)
        self.assertTrue(entrada["keywords"].strip())
        self.assertIsInstance(entrada["location"], str)
        self.assertIsInstance(entrada["datePosted"], str)
        self.assertIsInstance(entrada["limitPerSource"], int)
        self.assertIsInstance(entrada["autoConvertToAiSearch"], bool)
        self.assertNotIn("urls", entrada)
        self.assertNotIn("limit", entrada)
        self.assertNotIn("titleInclude", entrada)
        self.assertNotIn("titleExclude", entrada)
        self.assertNotIn("easyApply", entrada)

    def test_traduce_todos_los_valores_date_posted(self) -> None:
        traducciones = {"r86400": "past24Hours", "r604800": "pastWeek", "r2592000": "pastMonth"}
        for original, esperado in traducciones.items():
            with self.subTest(original=original):
                entrada = construir_entrada_linkedin(
                    {"location": "Madrid", "keywords": ["soporte"], "max_results_per_source": 1},
                    {"datePosted": original, "autoConvertToAiSearch": False},
                )
                self.assertEqual(entrada["datePosted"], esperado)
                self.assertEqual(entrada["limitPerSource"], 1)
                self.assertIs(entrada["autoConvertToAiSearch"], False)

    def test_rechaza_primer_termino_ausente_o_vacio(self) -> None:
        for terminos in ([], ["   "], [None]):
            with self.subTest(terminos=terminos), self.assertRaises(ValueError):
                construir_entrada_linkedin(
                    {"location": "Madrid", "keywords": terminos, "max_results_per_source": 1},
                    {"datePosted": "r604800"},
                )


if __name__ == "__main__":
    unittest.main()
