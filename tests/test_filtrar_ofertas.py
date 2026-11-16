"""Pruebas unitarias del motor de filtrado de ofertas."""

import copy
import unittest

from scripts.filtrar_ofertas import filtrar_ofertas


class FiltrarOfertasTests(unittest.TestCase):
    """Comprueba puntuación, coincidencias y conservación de datos."""

    def setUp(self) -> None:
        self.configuracion = {
            "locations": ["Madrid"],
            "job_titles": ["Helpdesk", "IT Support", "CAU", "Sistemas junior"],
            "technologies": ["Windows", "Microsoft 365", "Active Directory"],
            "modalities": ["Presencial", "Híbrido", "Remoto"],
            "minimum_score": 3,
        }

    def test_oferta_relevante(self) -> None:
        oferta = {
            "company": "Empresa Demo",
            "title": "Helpdesk",
            "location": "Madrid",
            "modality": "Híbrido",
            "description": "Soporte a usuarios",
        }

        resultado = filtrar_ofertas([oferta], self.configuracion)

        self.assertEqual(len(resultado["relevantes"]), 1)
        registro = resultado["relevantes"][0]
        self.assertEqual(registro["puntuacion"], 6)
        self.assertEqual(len(registro["motivos"]), 3)

    def test_oferta_no_relevante(self) -> None:
        oferta = {
            "company": "Empresa Demo",
            "title": "Diseñador gráfico",
            "location": "Valencia",
            "modality": "Presencial",
        }

        resultado = filtrar_ofertas([oferta], self.configuracion)

        self.assertEqual(resultado["relevantes"], [])
        self.assertEqual(len(resultado["descartadas"]), 1)
        self.assertEqual(resultado["descartadas"][0]["puntuacion"], 1)

    def test_compara_sin_distinguir_mayusculas_ni_acentos(self) -> None:
        oferta = {
            "title": "TÉCNICO DE CAU",
            "location": "MADRID",
            "modality": "HIBRIDO",
        }

        resultado = filtrar_ofertas([oferta], self.configuracion)

        self.assertEqual(resultado["relevantes"][0]["puntuacion"], 6)

    def test_tecnologia_suma_un_punto_por_coincidencia(self) -> None:
        oferta = {
            "title": "Administrador de sistemas",
            "location": "Barcelona",
            "description": "Administración de Active Directory y Windows",
        }

        resultado = filtrar_ofertas([oferta], self.configuracion)

        registro = resultado["descartadas"][0]
        self.assertEqual(registro["puntuacion"], 2)
        self.assertEqual(
            registro["motivos"],
            ["Tecnología: Windows (+1)", "Tecnología: Active Directory (+1)"],
        )

    def test_acepta_listas_vacias(self) -> None:
        resultado = filtrar_ofertas([], self.configuracion)

        self.assertEqual(resultado, {"relevantes": [], "descartadas": []})

    def test_no_modifica_las_ofertas_originales(self) -> None:
        ofertas = [
            {
                "title": "Helpdesk",
                "location": "Madrid",
                "technologies": ["Windows"],
                "metadata": {"source": "demo"},
            }
        ]
        copia_original = copy.deepcopy(ofertas)

        filtrar_ofertas(ofertas, self.configuracion)

        self.assertEqual(ofertas, copia_original)


if __name__ == "__main__":
    unittest.main()
