"""Pruebas aisladas de la configuración local de las rutas Excel."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.configuracion_excel import (
    ConfiguracionExcelError,
    cargar_configuracion_excel,
    guardar_configuracion_excel,
)
import scripts.configuracion_excel as modulo


class ConfiguracionExcelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config_dir = self.root / "config"
        self.config_dir.mkdir()
        self.local = self.config_dir / "excel.json"
        self.example = self.config_dir / "excel.example.json"
        self.example.write_text('{"original":"","salida":""}', encoding="utf-8")
        self.patchers = [
            patch.object(modulo, "_RAIZ", self.root),
            patch.object(modulo, "_RUTA_LOCAL", self.local),
            patch.object(modulo, "_RUTA_EJEMPLO", self.example),
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_plantilla_significa_excel_no_configurado(self):
        self.assertEqual(cargar_configuracion_excel(), {"original": None, "salida": None})

    def test_guarda_rutas_relativas_a_raiz_y_puede_leerlas(self):
        guardadas = guardar_configuracion_excel("libros/base.xlsx", "salida/trabajo.xlsx")
        self.assertEqual(guardadas["original"], (self.root / "libros/base.xlsx").resolve())
        self.assertEqual(cargar_configuracion_excel(), guardadas)
        self.assertEqual(set(json.loads(self.local.read_text(encoding="utf-8"))), {"original", "salida"})

    def test_rechaza_una_sola_ruta_o_mismo_archivo(self):
        with self.assertRaises(ConfiguracionExcelError):
            guardar_configuracion_excel("base.xlsx", "")
        with self.assertRaises(ConfiguracionExcelError):
            guardar_configuracion_excel("base.xlsx", "base.xlsx")

    def test_rutas_vacias_desactivan_la_integracion(self):
        guardar_configuracion_excel("base.xlsx", "salida.xlsx")
        self.assertEqual(guardar_configuracion_excel("", ""), {"original": None, "salida": None})
        self.assertEqual(cargar_configuracion_excel(), {"original": None, "salida": None})


if __name__ == "__main__":
    unittest.main()
