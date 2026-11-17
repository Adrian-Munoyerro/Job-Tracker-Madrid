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
            "max_experience_years": 2,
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
        self.assertEqual(len(registro["motivos"]), 4)
        self.assertIn("Experiencia no indicada o pendiente de revisión", registro["motivos"])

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
            [
                "Experiencia no indicada o pendiente de revisión",
                "Tecnología: Windows (+1)",
                "Tecnología: Active Directory (+1)",
            ],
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

    def test_frases_de_experiencia_cero_no_descartan(self) -> None:
        for experiencia in ("No requerida", "Sin experiencia", "No se requiere experiencia"):
            with self.subTest(experiencia=experiencia):
                oferta = {"title": "Helpdesk", "location": "Madrid", "experience": experiencia}
                resultado = filtrar_ofertas([oferta], self.configuracion)
                self.assertEqual(len(resultado["relevantes"]), 1)
                self.assertFalse(resultado["descartadas"])

    def test_minimos_explicitos_se_comparan_con_el_limite(self) -> None:
        casos = (
            ("Al menos 1 año", "relevantes"),
            ("Al menos 2 años", "relevantes"),
            ("Al menos 3 años", "descartadas"),
            ("Más de 5 años", "descartadas"),
            ("Más de 10 años", "descartadas"),
        )
        for experiencia, categoria in casos:
            with self.subTest(experiencia=experiencia):
                oferta = {"title": "Helpdesk", "location": "Madrid", "experience": experiencia}
                resultado = filtrar_ofertas([oferta], self.configuracion)
                self.assertEqual(len(resultado[categoria]), 1)

    def test_experiencia_superior_descarta_con_motivo_y_sin_cambiar_puntuacion(self) -> None:
        oferta = {
            "title": "Helpdesk",
            "location": "Madrid",
            "experience": "Al menos 3 años",
        }
        resultado = filtrar_ofertas([oferta], self.configuracion)

        self.assertEqual(resultado["descartadas"][0]["puntuacion"], 5)
        self.assertIn("supera el límite de 2 años", resultado["descartadas"][0]["motivos"][0])

    def test_experiencia_ausente_o_no_interpretable_queda_pendiente(self) -> None:
        for experiencia in (None, "", "Experiencia amplia en sistemas"):
            with self.subTest(experiencia=experiencia):
                oferta = {"title": "Helpdesk", "location": "Madrid", "experience": experiencia}
                resultado = filtrar_ofertas([oferta], self.configuracion)
                self.assertEqual(len(resultado["relevantes"]), 1)
                self.assertIn(
                    "Experiencia no indicada o pendiente de revisión",
                    resultado["relevantes"][0]["motivos"],
                )

    def test_null_desactiva_limite_de_experiencia(self) -> None:
        configuracion = {**self.configuracion, "max_experience_years": None}
        oferta = {"title": "Helpdesk", "location": "Madrid", "experience": "Más de 10 años"}

        resultado = filtrar_ofertas([oferta], configuracion)

        self.assertEqual(len(resultado["relevantes"]), 1)
        self.assertFalse(resultado["descartadas"])

    def test_max_experience_years_directo_debe_ser_no_negativo_o_none(self) -> None:
        for valor in (-1, True, "2"):
            with self.subTest(valor=valor):
                configuracion = {**self.configuracion, "max_experience_years": valor}
                with self.assertRaisesRegex(ValueError, "max_experience_years"):
                    filtrar_ofertas([], configuracion)


if __name__ == "__main__":
    unittest.main()
