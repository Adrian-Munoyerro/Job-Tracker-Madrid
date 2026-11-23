"""Normalización y traducción de entrada LinkedIn sin servicios externos."""

import json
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
        self.assertEqual(oferta["work_type"], "Information Technology")
        self.assertNotIn("recruiterName", oferta)
        self.assertNotIn("recruiterUrl", oferta)
        self.assertNotIn("modality", oferta)

    def test_campos_opcionales_ausentes_se_omiten(self) -> None:
        oferta = self.normalizar(registro_linkedin(
            salary=None, experienceLevel="", contractType="", description="",
            companyUrl=None, workType=None, descriptionHtml=None,
        ))
        for campo in ("salary", "experience", "contract_type", "description", "company_url", "work_type"):
            self.assertNotIn(campo, oferta)

    def test_fecha_se_conserva_sin_transformar(self) -> None:
        original = "2026-11-17T08:45:00+01:00"
        self.assertEqual(self.normalizar(registro_linkedin(postedDate=original))["published"], original)

    def test_faltan_campos_obligatorios(self) -> None:
        for campo in ("id", "title", "companyName", "location", "url"):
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

    def test_valida_parametros_propios_y_rechaza_tipos_incorrectos(self) -> None:
        self.assertEqual(
            validar_configuracion_linkedin({"datePosted": "r604800", "easyApply": False}),
            {"datePosted": "r604800", "easyApply": False},
        )
        for datos in ({"datePosted": "viejo"}, {"easyApply": "sí"}, {"arbitrario": 1}):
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
            "datePosted": "r604800",
            "limit": 10,
            "titleInclude": perfil["keywords"],
        })
        self.assertIsInstance(entrada["keywords"], str)
        self.assertTrue(entrada["keywords"].strip())
        self.assertIsInstance(entrada["location"], str)
        self.assertIsInstance(entrada["datePosted"], str)
        self.assertIsInstance(entrada["limit"], int)
        self.assertIsInstance(entrada["titleInclude"], list)
        self.assertTrue(all(isinstance(termino, str) for termino in entrada["titleInclude"]))

    def test_rechaza_primer_termino_ausente_o_vacio(self) -> None:
        for terminos in ([], ["   "], [None]):
            with self.subTest(terminos=terminos), self.assertRaises(ValueError):
                construir_entrada_linkedin(
                    {"location": "Madrid", "keywords": terminos, "max_results_per_source": 1},
                    {"datePosted": "r604800"},
                )


if __name__ == "__main__":
    unittest.main()
