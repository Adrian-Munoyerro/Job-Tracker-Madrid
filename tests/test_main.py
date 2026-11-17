"""Pruebas del punto de entrada del flujo de ofertas."""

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
) -> dict[str, str]:
    """Crea una oferta de muestra compatible con los módulos existentes."""
    return {
        "company": empresa,
        "title": titulo,
        "location": ubicacion,
        "url": url,
        "source": source,
        "source_id": source_id,
        "modality": "Híbrido",
        "description": "Soporte Windows",
    }


def configuracion() -> dict[str, object]:
    """Devuelve preferencias suficientes para puntuar la oferta de muestra."""
    return {
        "locations": ["Madrid"],
        "job_titles": ["Helpdesk"],
        "technologies": ["Windows"],
        "modalities": ["Híbrido"],
        "minimum_score": 3,
    }


class MainTests(unittest.TestCase):
    """Comprueba el flujo, sus rutas, salida y códigos de estado."""

    def setUp(self) -> None:
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.directorio = Path(self.temporal.name)
        self.ruta_ofertas = self.directorio / "ofertas.json"
        self.ruta_configuracion = self.directorio / "config.json"

    def escribir_json(self, ruta: Path, datos: object) -> None:
        ruta.write_text(json.dumps(datos), encoding="utf-8")

    def ejecutar(self, argumentos: list[str]) -> tuple[int, str, str]:
        salida, errores = StringIO(), StringIO()
        with redirect_stdout(salida), redirect_stderr(errores):
            codigo = main(argumentos)
        return codigo, salida.getvalue(), errores.getvalue()

    def test_flujo_completo_con_rutas_personalizadas(self) -> None:
        datos = [
            oferta(url="https://portal-a.example/jobs/1"),
            oferta(
                url="https://portal-b.example/jobs/2",
                source="portal-b",
                source_id="2",
            ),
            oferta(
                titulo="Helpdesk",
                empresa="Otra Empresa",
                url="https://portal-c.example/jobs/3",
                source="portal-c",
                source_id="3",
            ),
        ]
        self.escribir_json(self.ruta_ofertas, datos)
        self.escribir_json(self.ruta_configuracion, configuracion())

        codigo, salida, errores = self.ejecutar(
            ["--ofertas", str(self.ruta_ofertas), "--configuracion", str(self.ruta_configuracion)]
        )

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Ofertas importadas: 3", salida)
        self.assertIn("Duplicados confirmados: 0", salida)
        self.assertIn("Posibles duplicados: 1 grupo(s)", salida)
        self.assertIn("Índices originales: 0, 1", salida)
        self.assertIn("Ofertas conservadas: 3", salida)
        self.assertIn("Relevantes: 3", salida)
        self.assertIn("Descartadas: 0", salida)
        self.assertIn("7 puntos", salida)
        self.assertIn("Tecnología: Windows (+1)", salida)

    def test_rutas_predeterminadas_de_modulos_existentes(self) -> None:
        ofertas = [oferta()]
        with (
            patch("scripts.main.cargar_ofertas", return_value=ofertas) as cargar,
            patch("scripts.main.cargar_configuracion", return_value=configuracion()) as config,
        ):
            codigo, salida, errores = self.ejecutar([])

        ruta_predeterminada = (
            Path(__file__).resolve().parent.parent
            / "entrada"
            / "ofertas_demo.json"
        )
        cargar.assert_called_once_with(ruta_predeterminada)
        config.assert_called_once_with(None)
        self.assertEqual(codigo, 0, errores)
        self.assertIn("Relevantes: 1", salida)

    def test_archivo_de_ofertas_inexistente_devuelve_codigo_uno(self) -> None:
        codigo, salida, errores = self.ejecutar(
            ["--ofertas", str(self.directorio / "no-existe.json")]
        )

        self.assertEqual(codigo, 1)
        self.assertEqual(salida, "")
        self.assertIn("No se encontró el archivo", errores)

    def test_configuracion_invalida_devuelve_codigo_uno(self) -> None:
        self.escribir_json(self.ruta_ofertas, [oferta()])
        self.ruta_configuracion.write_text("{}", encoding="utf-8")

        codigo, _, errores = self.ejecutar(
            ["--ofertas", str(self.ruta_ofertas), "--configuracion", str(self.ruta_configuracion)]
        )

        self.assertEqual(codigo, 1)
        self.assertIn("Faltan claves obligatorias", errores)

    def test_conserva_posibles_duplicados_en_el_filtrado(self) -> None:
        primera = oferta(url="https://a.example/1")
        segunda = oferta(
            url="https://b.example/2", source="portal-b", source_id="2"
        )
        self.escribir_json(self.ruta_ofertas, [primera, segunda])
        self.escribir_json(self.ruta_configuracion, configuracion())

        codigo, salida, errores = self.ejecutar(
            ["--ofertas", str(self.ruta_ofertas), "--configuracion", str(self.ruta_configuracion)]
        )

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Posibles duplicados: 1 grupo(s)", salida)
        self.assertIn("Ofertas conservadas: 2", salida)
        self.assertIn("Relevantes: 2", salida)

    def test_duplicado_confirmado_se_informa_y_se_excluye(self) -> None:
        primera = oferta()
        segunda = oferta(url="https://example.com/jobs/2")
        self.escribir_json(self.ruta_ofertas, [primera, segunda])
        self.escribir_json(self.ruta_configuracion, configuracion())

        codigo, salida, errores = self.ejecutar(
            ["--ofertas", str(self.ruta_ofertas), "--configuracion", str(self.ruta_configuracion)]
        )

        self.assertEqual(codigo, 0, errores)
        self.assertIn("Duplicados confirmados: 1", salida)
        self.assertIn("confirmado por source_id", salida)
        self.assertIn("Ofertas conservadas: 1", salida)
        self.assertIn("Relevantes: 1", salida)

    def test_no_modifica_las_entradas_recibidas_de_los_modulos(self) -> None:
        ofertas = [
            oferta(),
            oferta(url="https://other.example/2", source="portal-b", source_id="2"),
        ]
        copia_ofertas = copy.deepcopy(ofertas)
        config = configuracion()
        copia_config = copy.deepcopy(config)
        with (
            patch("scripts.main.cargar_ofertas", return_value=ofertas),
            patch("scripts.main.cargar_configuracion", return_value=config),
        ):
            codigo, _, errores = self.ejecutar([])

        self.assertEqual(codigo, 0, errores)
        self.assertEqual(ofertas, copia_ofertas)
        self.assertEqual(config, copia_config)


if __name__ == "__main__":
    unittest.main()
