"""Pruebas de carga y validación del perfil común de búsqueda."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.perfil_busqueda import (
    PerfilBusquedaError,
    cargar_perfil_busqueda,
    validar_perfil_busqueda,
)


RAIZ = Path(__file__).resolve().parents[1]
EJEMPLO = RAIZ / "config" / "busqueda.example.json"


class PerfilBusquedaTests(unittest.TestCase):
    def test_carga_ejemplo_con_valores_iniciales(self) -> None:
        perfil = cargar_perfil_busqueda(EJEMPLO)
        self.assertEqual(perfil["location"], "Madrid")
        self.assertEqual(len(perfil["keywords"]), 5)
        self.assertEqual(perfil["max_results_per_source"], 5)

    def test_configuracion_local_personalizada(self) -> None:
        with tempfile.TemporaryDirectory() as temporal:
            ruta = Path(temporal) / "busqueda.json"
            datos = {"location": "Getafe", "keywords": ["soporte"], "max_results_per_source": 3}
            ruta.write_text(json.dumps(datos), encoding="utf-8")
            self.assertEqual(cargar_perfil_busqueda(ruta), datos)

    def test_rechaza_ubicacion_vacia_palabras_invalidas_y_limites(self) -> None:
        base = cargar_perfil_busqueda(EJEMPLO)
        casos = [
            dict(base, location="  "),
            dict(base, keywords=[]),
            dict(base, keywords=["helpdesk", " "]),
            dict(base, keywords="helpdesk"),
            dict(base, max_results_per_source=0),
            dict(base, max_results_per_source=11),
            dict(base, max_results_per_source=True),
            dict(base, max_results_per_source=2.5),
            dict(base, extra=True),
        ]
        for datos in casos:
            with self.subTest(datos=datos), self.assertRaises(PerfilBusquedaError):
                validar_perfil_busqueda(datos)

    def test_acepta_limites_minimo_y_maximo(self) -> None:
        base = cargar_perfil_busqueda(EJEMPLO)
        for limite in (1, 10):
            with self.subTest(limite=limite):
                self.assertEqual(
                    validar_perfil_busqueda(dict(base, max_results_per_source=limite))[
                        "max_results_per_source"
                    ],
                    limite,
                )

    def test_usa_ejemplo_si_no_hay_perfil_local(self) -> None:
        with tempfile.TemporaryDirectory() as temporal:
            ruta_local = Path(temporal) / "ausente.json"
            ruta_ejemplo = Path(temporal) / "ejemplo.json"
            ruta_ejemplo.write_text(EJEMPLO.read_text(encoding="utf-8"), encoding="utf-8")
            with (
                patch("scripts.perfil_busqueda._RUTA_LOCAL", ruta_local),
                patch("scripts.perfil_busqueda._RUTA_EJEMPLO", ruta_ejemplo),
            ):
                self.assertEqual(cargar_perfil_busqueda()["location"], "Madrid")
                self.assertEqual(cargar_perfil_busqueda()["max_results_per_source"], 5)

    def test_perfil_local_invalido_no_se_sustituye_silenciosamente(self) -> None:
        with tempfile.TemporaryDirectory() as temporal:
            ruta_local = Path(temporal) / "local.json"
            ruta_local.write_text("{}", encoding="utf-8")
            with (
                patch("scripts.perfil_busqueda._RUTA_LOCAL", ruta_local),
                self.assertRaises(PerfilBusquedaError),
            ):
                cargar_perfil_busqueda()


if __name__ == "__main__":
    unittest.main()
