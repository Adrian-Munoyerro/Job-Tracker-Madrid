"""Pruebas de la integración del flujo con almacenamiento persistente."""

import copy
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts.main import main


def oferta(
    titulo: str = "Helpdesk",
    empresa: str = "Empresa Demo",
    ubicacion: str = "Madrid",
    url: str = "https://example.com/jobs/1",
    source: str = "portal-a",
    source_id: str = "1",
    modality: str = "Híbrido",
    description: str = "Soporte Windows",
) -> dict[str, str]:
    """Crea una oferta de prueba sin usar datos reales."""
    return {
        "company": empresa,
        "title": titulo,
        "location": ubicacion,
        "url": url,
        "source": source,
        "source_id": source_id,
        "modality": modality,
        "description": description,
    }


def configuracion(titulos: list[str] | None = None) -> dict[str, object]:
    """Devuelve preferencias de prueba para el filtrador."""
    return {
        "locations": ["Madrid"],
        "job_titles": titulos if titulos is not None else ["Helpdesk"],
        "technologies": ["Windows"],
        "modalities": ["Híbrido"],
        "minimum_score": 3,
        "max_experience_years": 2,
    }


class MainPersistenciaTests(unittest.TestCase):
    """Verifica qué ofertas se filtran en ejecuciones sucesivas."""

    def setUp(self) -> None:
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.directorio = Path(self.temporal.name)
        self.ruta_ofertas = self.directorio / "ofertas.json"
        self.ruta_configuracion = self.directorio / "config.json"
        self.ruta_almacenamiento = self.directorio / "data" / "ofertas_detectadas.json"

    def escribir_json(self, ruta: Path, datos: object) -> None:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(datos), encoding="utf-8")

    def ejecutar(self, ofertas: list[dict[str, str]], config: object | None = None):
        self.escribir_json(self.ruta_ofertas, ofertas)
        self.escribir_json(
            self.ruta_configuracion,
            config if config is not None else configuracion(),
        )
        argumentos = ["--ofertas", str(self.ruta_ofertas)]
        if config is not None:
            argumentos.extend(["--configuracion", str(self.ruta_configuracion)])

        salida, errores = StringIO(), StringIO()
        with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.directorio):
            with redirect_stdout(salida), redirect_stderr(errores):
                codigo = main(argumentos, ruta_almacenamiento=self.ruta_almacenamiento)
        return codigo, salida.getvalue(), errores.getvalue()

    def leer_almacenamiento(self) -> dict[str, object]:
        return json.loads(self.ruta_almacenamiento.read_text(encoding="utf-8"))

    def test_primera_ejecucion_persiste_tambien_oferta_irrelevante(self) -> None:
        ofertas = [
            oferta(url="https://a.example/1"),
            oferta(
                url="https://b.example/2",
                source="portal-b",
                source_id="2",
            ),
            oferta(
                titulo="Diseñador gráfico",
                empresa="Otra Empresa",
                ubicacion="Barcelona",
                url="https://c.example/3",
                source="portal-c",
                source_id="3",
                modality="Presencial",
                description="Diseño gráfico",
            ),
        ]

        codigo, salida, errores = self.ejecutar(ofertas)

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Ofertas importadas: 3", salida)
        self.assertIn("Nuevas ofertas: 3", salida)
        self.assertIn("Ofertas actualizadas: 0", salida)
        self.assertIn("Posibles duplicados: 1 grupo(s)", salida)
        self.assertIn("Total almacenado: 3", salida)
        self.assertIn("Relevantes: 2", salida)
        self.assertIn("Descartadas: 1", salida)
        self.assertEqual(len(self.leer_almacenamiento()["offers"]), 3)

    def test_segunda_ejecucion_igual_no_presenta_ofertas_como_nuevas(self) -> None:
        lote = [oferta(), oferta(url="https://b.example/2", source="portal-b", source_id="2")]
        self.ejecutar(lote)

        codigo, salida, errores = self.ejecutar(lote)

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Nuevas ofertas: 0", salida)
        self.assertIn("Ofertas actualizadas: 2", salida)
        self.assertIn("Relevantes: 0", salida)
        self.assertIn("Descartadas: 0", salida)

    def test_lote_mezclado_filtra_solo_la_oferta_nueva(self) -> None:
        conocida = oferta()
        self.ejecutar([conocida])
        nueva = oferta(
            titulo="IT Support",
            url="https://example.com/jobs/2",
            source_id="2",
        )

        codigo, salida, errores = self.ejecutar([conocida, nueva])

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Nuevas ofertas: 1", salida)
        self.assertIn("Ofertas actualizadas: 1", salida)
        self.assertIn("Relevantes: 1", salida)
        self.assertIn("IT Support", salida)
        self.assertNotIn("1. Helpdesk", salida)

    def test_duplicados_entre_fuentes_se_filtran_una_sola_vez(self) -> None:
        primera = oferta()
        misma_url_otra_fuente = oferta(source="portal-b", source_id="202")

        codigo, salida, errores = self.ejecutar([primera, misma_url_otra_fuente])

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Nuevas ofertas: 1", salida)
        self.assertIn("Relevantes: 1", salida)
        almacen = self.leer_almacenamiento()
        self.assertEqual(len(almacen["offers"]), 1)
        self.assertEqual(len(almacen["offers"][0]["detecciones"]), 2)

    def test_posibles_duplicados_se_guardan_por_separado_y_se_filtran(self) -> None:
        primera = oferta()
        posible = oferta(
            source="portal-b",
            source_id="202",
            url="https://portal-b.example/jobs/2",
        )

        codigo, salida, errores = self.ejecutar([primera, posible])

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Posibles duplicados: 1 grupo(s)", salida)
        self.assertIn("Nuevas ofertas: 2", salida)
        self.assertIn("Relevantes: 2", salida)
        self.assertEqual(len(self.leer_almacenamiento()["offers"]), 2)

    def test_usa_configuracion_personalizada(self) -> None:
        config_personalizada = {
            "locations": [],
            "job_titles": ["Otro puesto"],
            "technologies": [],
            "modalities": [],
            "minimum_score": 3,
            "max_experience_years": 2,
        }
        codigo, salida, errores = self.ejecutar([oferta()], config_personalizada)

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Relevantes: 0", salida)
        self.assertIn("Descartadas: 1", salida)
        self.assertIn("Sin coincidencias con las preferencias", salida)

    def test_almacenamiento_corrupto_falla_sin_filtrar_ni_sobrescribir(self) -> None:
        self.ruta_almacenamiento.parent.mkdir(parents=True)
        contenido_corrupto = b"{ corrupto"
        self.ruta_almacenamiento.write_bytes(contenido_corrupto)

        codigo, salida, errores = self.ejecutar([oferta()])

        self.assertEqual(codigo, 1)
        self.assertEqual(salida, "")
        self.assertIn("JSON inválido", errores)
        self.assertEqual(self.ruta_almacenamiento.read_bytes(), contenido_corrupto)

    def test_no_repite_ofertas_antiguas_en_ejecuciones_posteriores(self) -> None:
        antigua = oferta()
        self.ejecutar([antigua])
        primera_repeticion = self.ejecutar([antigua])[1]
        segunda_repeticion = self.ejecutar([antigua])[1]

        self.assertIn("Nuevas ofertas: 0", primera_repeticion)
        self.assertIn("Relevantes: 0", primera_repeticion)
        self.assertIn("Nuevas ofertas: 0", segunda_repeticion)
        self.assertIn("Relevantes: 0", segunda_repeticion)

    def test_rutas_predeterminadas_sin_usar_almacenamiento_real(self) -> None:
        oferta_muestra = oferta()
        with (
            patch("scripts.main.cargar_ofertas", return_value=[oferta_muestra]) as importar,
            patch("scripts.main.cargar_configuracion", return_value=configuracion()) as config,
            patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.directorio),
        ):
            salida, errores = StringIO(), StringIO()
            with redirect_stdout(salida), redirect_stderr(errores):
                codigo = main([], ruta_almacenamiento=self.ruta_almacenamiento)

        ruta_entrada_predeterminada = (
            Path(__file__).resolve().parent.parent
            / "entrada"
            / "ofertas_demo.json"
        )
        importar.assert_called_once_with(ruta_entrada_predeterminada)
        config.assert_called_once_with(None)
        self.assertEqual(codigo, 0, errores.getvalue())
        self.assertTrue(self.ruta_almacenamiento.exists())

    def test_no_modifica_las_ofertas_originales(self) -> None:
        ofertas = [oferta(), oferta(source="portal-b", source_id="2", url="https://b.example/2")]
        copia = copy.deepcopy(ofertas)
        self.escribir_json(self.ruta_configuracion, configuracion())
        with patch("scripts.main.cargar_ofertas", return_value=ofertas):
            with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.directorio):
                salida, errores = StringIO(), StringIO()
                with redirect_stdout(salida), redirect_stderr(errores):
                    codigo = main(
                        ["--configuracion", str(self.ruta_configuracion)],
                        ruta_almacenamiento=self.ruta_almacenamiento,
                    )

        self.assertEqual(codigo, 0, errores.getvalue())
        self.assertEqual(ofertas, copia)


if __name__ == "__main__":
    unittest.main()
