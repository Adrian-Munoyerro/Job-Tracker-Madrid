"""Pruebas unitarias del módulo de deduplicación de ofertas."""

import copy
import unittest

from scripts.deduplicar_ofertas import DeduplicacionError, deduplicar_ofertas


def oferta(**cambios: object) -> dict[str, object]:
    """Construye una oferta completa y permite sustituir campos."""
    datos: dict[str, object] = {
        "company": "Empresa Demo",
        "title": "Técnico de soporte",
        "location": "Madrid",
        "url": "https://example.com/jobs/1",
        "source": "portal-a",
        "source_id": "001",
        "extra": {"detalles": ["conservar"]},
    }
    datos.update(cambios)
    return datos


class DeduplicarOfertasTests(unittest.TestCase):
    """Comprueba identificación, trazabilidad y conservación de ofertas."""

    def test_duplicado_por_mismo_origen_e_identificador(self) -> None:
        original = oferta(url="https://example.com/1")
        duplicada = oferta(url="https://example.com/2", extra="dato del duplicado")

        conservadas, confirmadas, posibles = deduplicar_ofertas([original, duplicada])

        self.assertEqual(len(conservadas), 1)
        self.assertEqual(len(confirmadas), 1)
        self.assertEqual(posibles, [])
        self.assertEqual(confirmadas[0]["criterio"], "source_id")
        self.assertEqual(confirmadas[0]["indice_original"], 1)
        self.assertEqual(confirmadas[0]["indice_conservado"], 0)
        self.assertEqual(confirmadas[0]["oferta"], duplicada)

    def test_duplicado_por_url_normalizada(self) -> None:
        primera = oferta(url="https://Example.COM/jobs/1/")
        segunda = oferta(
            source="portal-b",
            source_id="999",
            url="https://example.com/jobs/1",
        )

        conservadas, confirmadas, _ = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(conservadas), 1)
        self.assertEqual(confirmadas[0]["criterio"], "url")
        self.assertEqual(confirmadas[0]["indice_conservado"], 0)

    def test_ignora_fragmentos_y_parametros_de_seguimiento(self) -> None:
        primera = oferta(url="https://example.com/job/7?utm_source=mail&trackingId=abc#apply")
        segunda = oferta(
            source="portal-b",
            source_id="2",
            url="https://EXAMPLE.com/job/7/?trk=xyz#details",
        )

        _, confirmadas, _ = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(confirmadas), 1)
        self.assertEqual(confirmadas[0]["criterio"], "url")

    def test_http_y_https_con_puertos_predeterminados_son_equivalentes(self) -> None:
        primera = oferta(url="http://example.com:80/job/9")
        segunda = oferta(
            source="portal-b",
            source_id="2",
            url="https://EXAMPLE.com/job/9",
        )

        _, confirmadas, _ = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(confirmadas), 1)
        self.assertEqual(confirmadas[0]["criterio"], "url")

    def test_conserva_parametros_que_identifican_vacantes(self) -> None:
        base = oferta(url="https://example.com/jobs?jobId=10&id=1&utm_medium=email")
        mismo_recurso = oferta(
            source="portal-b",
            source_id="2",
            url="https://example.com/jobs?id=1&jobId=10",
        )
        otra_vacante = oferta(
            source="portal-c",
            source_id="3",
            url="https://example.com/jobs?id=2&jobId=10",
        )

        conservadas, confirmadas, _ = deduplicar_ofertas(
            [base, mismo_recurso, otra_vacante]
        )

        self.assertEqual(len(confirmadas), 1)
        self.assertEqual(len(conservadas), 2)

    def test_mismo_recurso_con_parametros_en_orden_distinto(self) -> None:
        primera = oferta(url="https://example.com/job?id=8&jobId=21")
        segunda = oferta(
            source="portal-b",
            source_id="2",
            url="https://example.com/job?jobId=21&id=8",
        )

        _, confirmadas, _ = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(confirmadas), 1)

    def test_ref_se_conserva_como_parametro_potencialmente_identificador(self) -> None:
        primera = oferta(url="https://example.com/jobs?ref=vacante-1")
        segunda = oferta(
            source="portal-b", source_id="2",
            url="https://example.com/jobs?ref=vacante-2",
        )

        conservadas, confirmadas, _ = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(conservadas), 2)
        self.assertEqual(confirmadas, [])

    def test_id_de_origen_distingue_mayusculas_y_normaliza_entero_a_texto(self) -> None:
        mayuscula = oferta(source_id="ABC", url="https://a.example/1")
        minuscula = oferta(source_id="abc", url="https://b.example/2")
        numero = oferta(source_id=42, url="https://c.example/3")
        numero_texto = oferta(source_id="42", url="https://d.example/4")

        conservadas, confirmadas, _ = deduplicar_ofertas(
            [mayuscula, minuscula, numero, numero_texto]
        )

        self.assertEqual(len(conservadas), 3)
        self.assertEqual(len(confirmadas), 1)
        self.assertEqual(confirmadas[0]["criterio"], "source_id")

    def test_id_con_ceros_iniciales_no_se_confunde_con_entero(self) -> None:
        conservadas, confirmadas, _ = deduplicar_ofertas([
            oferta(source_id="001", url="https://a.example/1"),
            oferta(source_id=1, url="https://b.example/2"),
        ])

        self.assertEqual(len(conservadas), 2)
        self.assertEqual(confirmadas, [])

    def test_posibles_duplicados_por_empresa_puesto_y_ubicacion(self) -> None:
        primera = oferta(url="https://portal-a.example/jobs/1")
        segunda = oferta(
            company="  EMPRESA   DEMO ",
            title="TECNICO DE SOPORTE",
            location=" madrid ",
            source="portal-b",
            source_id="222",
            url="https://portal-b.example/jobs/2",
        )

        conservadas, confirmadas, posibles = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(conservadas), 2)
        self.assertEqual(confirmadas, [])
        self.assertEqual(len(posibles), 1)
        self.assertEqual(posibles[0]["indices_originales"], [0, 1])
        self.assertEqual(posibles[0]["ofertas"], [primera, segunda])

    def test_empresa_no_publicada_no_agrupa_ofertas_distintas(self) -> None:
        primera = oferta(company="Empresa no publicada", url="https://portal-a.example/1")
        segunda = oferta(
            company="  EMPRESA   NO PUBLICADA ",
            source="portal-b",
            source_id="222",
            url="https://portal-b.example/2",
        )

        conservadas, confirmadas, posibles = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(conservadas), 2)
        self.assertEqual(confirmadas, [])
        self.assertEqual(posibles, [])

    def test_empresa_real_sigue_agrupandose_como_posible_duplicado(self) -> None:
        primera = oferta(company="Empresa Demo", url="https://portal-a.example/1")
        segunda = oferta(
            company="  EMPRESA   DEMO ",
            source="portal-b",
            source_id="222",
            url="https://portal-b.example/2",
        )

        conservadas, confirmadas, posibles = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(conservadas), 2)
        self.assertEqual(confirmadas, [])
        self.assertEqual(len(posibles), 1)
        self.assertEqual(posibles[0]["indices_originales"], [0, 1])

    def test_posibles_duplicados_se_mantienen_conservados(self) -> None:
        primera = oferta(url="https://portal-a.example/jobs/1")
        segunda = oferta(
            source="portal-b",
            source_id="222",
            url="https://portal-b.example/jobs/2",
        )

        conservadas, _, posibles = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(conservadas), 2)
        self.assertEqual(len(posibles[0]["ofertas"]), 2)

    def test_empresas_distintas_no_se_agrupan_como_posibles_duplicados(self) -> None:
        primera = oferta(
            company="Empresa Uno",
            source_id="101",
            url="https://portal.example/jobs/1",
        )
        segunda = oferta(
            company="Empresa Dos",
            source_id="202",
            url="https://portal.example/jobs/2",
        )

        conservadas, confirmadas, posibles = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(conservadas), 2)
        self.assertEqual(confirmadas, [])
        self.assertEqual(posibles, [])

    def test_preserva_informacion_de_procedencia_y_campos_opcionales(self) -> None:
        primera = oferta(source_id=101, description="Texto original")
        segunda = oferta(source="portal-b", source_id="202", url=primera["url"])

        conservadas, confirmadas, _ = deduplicar_ofertas([primera, segunda])

        self.assertEqual(conservadas[0]["source"], "portal-a")
        self.assertEqual(conservadas[0]["source_id"], 101)
        self.assertEqual(conservadas[0]["description"], "Texto original")
        self.assertEqual(confirmadas[0]["oferta"]["source"], "portal-b")
        self.assertEqual(confirmadas[0]["oferta"]["source_id"], "202")
        self.assertIn("extra", confirmadas[0]["oferta"])

    def test_no_modifica_las_ofertas_originales(self) -> None:
        ofertas = [oferta(), oferta(source="portal-b", source_id="2")]
        copia = copy.deepcopy(ofertas)

        deduplicar_ofertas(ofertas)

        self.assertEqual(ofertas, copia)

    def test_lista_vacia(self) -> None:
        self.assertEqual(deduplicar_ofertas([]), ([], [], []))

    def test_entrada_que_no_es_lista(self) -> None:
        with self.assertRaisesRegex(DeduplicacionError, "lista"):
            deduplicar_ofertas({})  # type: ignore[arg-type]

    def test_elementos_deben_ser_diccionarios(self) -> None:
        with self.assertRaisesRegex(DeduplicacionError, "diccionario"):
            deduplicar_ofertas([oferta(), "no es una oferta"])  # type: ignore[list-item]

    def test_url_mal_formada_no_elimina_ni_falla(self) -> None:
        primera = oferta(url="https://[hostname-mal-formado")
        segunda = oferta(
            source="portal-b",
            source_id="2",
            url="https://[hostname-mal-formado",
        )

        conservadas, confirmadas, _ = deduplicar_ofertas([primera, segunda])

        self.assertEqual(len(conservadas), 2)
        self.assertEqual(confirmadas, [])


if __name__ == "__main__":
    unittest.main()
