"""Pruebas del exportador con libros ficticios en directorios temporales."""

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

from scripts.exportar_excel import (
    ExportacionExcelError,
    _instantanea_hoja,
    exportar_ofertas_excel,
)
import scripts.exportar_excel as exportador_excel


def _crear_libro(ruta: Path) -> None:
    libro = Workbook()
    resumen = libro.active
    resumen.title = "Resumen"
    resumen["A1"] = "Resumen ficticio"
    resumen.merge_cells("A1:B1")
    resumen["A3"] = "Total"
    resumen["B3"] = "=1+1"
    resumen.freeze_panes = "A3"

    candidaturas = libro.create_sheet("Candidaturas")
    encabezados = [
        "ID", "Fecha detectada", "Empresa", "Puesto", "Área", "Ubicación",
        "Modalidad", "Fuente", "Enlace oferta", "Estado", "Próximo seguimiento",
        "Recruiter / contacto", "Requisitos clave", "Última actualización", "Notas / siguiente paso",
    ]
    candidaturas.append(encabezados)
    candidaturas.append(["fake-1", None, "Empresa ficticia", "Puesto ficticio"] + [None] * 11)
    candidaturas.freeze_panes = "A2"
    validacion = DataValidation(type="list", formula1='"Pendiente,Enviada"', allow_blank=True)
    candidaturas.add_data_validation(validacion)
    validacion.add("J2:J20")
    candidaturas.conditional_formatting.add(
        "J2:J20", FormulaRule(formula=['J2="Enviada"'])
    )
    candidaturas.add_table(Table(displayName="CandidaturasTable", ref="A1:O2"))

    contactos = libro.create_sheet("Contactos")
    contactos.append([f"Campo {indice}" for indice in range(1, 12)])
    contactos.append([None] * 11)
    contactos.add_table(Table(displayName="ContactosTable", ref="A1:K2"))

    guia = libro.create_sheet("Guía rápida")
    guia["A1"] = "Instrucciones ficticias"
    guia.freeze_panes = "A2"
    libro.save(ruta)
    libro.close()


def _resultados(oferta: dict, categoria: str = "relevantes") -> dict:
    resultado = {"relevantes": [], "pendientes_revision": [], "descartadas": []}
    resultado[categoria].append(
        {"oferta": oferta, "puntuacion": 6, "motivos": ["Coincide el puesto", "Madrid"]}
    )
    return resultado


def _oferta(**cambios) -> dict:
    oferta = {
        "source": "InfoJobs",
        "source_id": "job-001",
        "company": "Empresa ficticia",
        "title": "Técnico de soporte",
        "subcategory": "Sistemas",
        "location": "Madrid",
        "modality": "Híbrido",
        "contract_type": "Indefinido",
        "salary": None,
        "experience": "2 años",
        "requirements": "Requisitos ficticios",
        "published": "2026-11-15T10:30:00Z",
        "captured_at": "2026-11-17T12:00:00Z",
        "url": "https://example.invalid/oferta/1",
        "source_run_id": "run-ficticio",
        "source_actor": "actor-ficticio",
    }
    oferta.update(cambios)
    return oferta


class ExportarOfertasExcelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.directorio = Path(self.temporal.name)
        self.original = self.directorio / "original.xlsx"
        self.salida = self.directorio / "salida.xlsx"
        _crear_libro(self.original)
        self.raiz_proyecto = self.directorio / "proyecto"
        self.raiz_proyecto.mkdir()
        self.patch_raiz = patch("scripts.exportar_excel._RAIZ_PROYECTO", self.raiz_proyecto)
        self.patch_raiz.start()
        self.addCleanup(self.patch_raiz.stop)

    @staticmethod
    def _hash(ruta: Path) -> str:
        return hashlib.sha256(ruta.read_bytes()).hexdigest()

    def test_snapshot_ignora_ids_de_estilo_distintos_tras_guardar_y_reabrir(self) -> None:
        hojas = []
        identificadores = []
        for cantidad_estilos_previos in (1, 3):
            ruta = self.directorio / f"estilos_{cantidad_estilos_previos}.xlsx"
            libro = Workbook()
            hoja = libro.active
            celda = hoja["A1"]
            celda.value = "valor ficticio"
            for indice in range(cantidad_estilos_previos):
                celda.font = Font(name=f"Estilo auxiliar {indice}", italic=True)
                _ = celda.style_id
            celda.font = Font(name="Estilo compartido", bold=True, color="123456")
            identificadores.append(celda.style_id)
            libro.save(ruta)
            libro.close()

            libro_reabierto = load_workbook(ruta, data_only=False)
            self.addCleanup(libro_reabierto.close)
            hojas.append(libro_reabierto.active)

        self.assertNotEqual(identificadores[0], identificadores[1])
        self.assertEqual(_instantanea_hoja(hojas[0]), _instantanea_hoja(hojas[1]))

    def test_snapshot_detecta_cambio_real_de_estilo(self) -> None:
        libro = load_workbook(self.original, data_only=False)
        self.addCleanup(libro.close)
        hoja = libro["Resumen"]
        antes = _instantanea_hoja(hoja)
        hoja["A1"].font = Font(bold=True, color="FF0000")
        despues = _instantanea_hoja(hoja)
        self.assertNotEqual(antes, despues)

    def test_snapshot_normaliza_precision_decimal_de_altura_de_fila(self) -> None:
        libro = Workbook()
        self.addCleanup(libro.close)
        hoja = libro.active
        hoja.row_dimensions[2].height = 27.950000762939453
        antes = _instantanea_hoja(hoja)

        hoja.row_dimensions[2].height = 27.95000076293945
        despues = _instantanea_hoja(hoja)

        self.assertEqual(antes, despues)

    def test_snapshot_detecta_cambio_real_de_altura_de_fila(self) -> None:
        libro = Workbook()
        self.addCleanup(libro.close)
        hoja = libro.active
        hoja.row_dimensions[2].height = 27.95
        antes = _instantanea_hoja(hoja)

        hoja.row_dimensions[2].height = 30.0
        despues = _instantanea_hoja(hoja)

        self.assertNotEqual(antes, despues)

    def test_crea_hoja_tabla_y_mapea_clasificacion(self) -> None:
        hash_original = self._hash(self.original)
        salida = exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))

        self.assertEqual(salida["nuevas"], 1)
        self.assertEqual(salida["actualizadas"], 0)
        self.assertEqual(self._hash(self.original), hash_original)
        self.assertTrue(self.salida.exists())

        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        self.assertEqual(
            libro.sheetnames,
            ["Resumen", "Candidaturas", "Ofertas detectadas", "Contactos", "Guía rápida"],
        )
        hoja = libro["Ofertas detectadas"]
        self.assertEqual(hoja.freeze_panes, "A2")
        self.assertEqual(hoja["A1"].value, "ID fuente")
        self.assertEqual(hoja["A2"].value, "job-001")
        self.assertEqual(hoja["B2"].value, "InfoJobs")
        self.assertEqual(hoja["C2"].value, "Empresa ficticia")
        self.assertEqual(hoja["D2"].value, "Técnico de soporte")
        self.assertEqual(hoja["E2"].value, "Sistemas")
        self.assertEqual(hoja["F2"].value, "Madrid")
        self.assertEqual(hoja["G2"].value, "Híbrido")
        self.assertEqual(hoja["H2"].value, "Indefinido")
        self.assertIsNone(hoja["I2"].value)
        self.assertEqual(hoja["J2"].value, "2 años")
        self.assertEqual(hoja["K2"].value, "Requisitos ficticios")
        self.assertEqual(hoja["L2"].value.isoformat(), "2026-11-15T10:30:00")
        self.assertEqual(hoja["M2"].value.isoformat(), "2026-11-17T12:00:00")
        self.assertEqual(hoja["N2"].value.isoformat(), "2026-11-17T12:00:00")
        self.assertEqual(hoja["O2"].value, "Relevante")
        self.assertEqual(hoja["P2"].value, 6)
        self.assertEqual(hoja["Q2"].value, "Coincide el puesto; Madrid")
        self.assertEqual(hoja["R2"].value, "https://example.invalid/oferta/1")
        self.assertEqual(hoja["R2"].hyperlink.target, "https://example.invalid/oferta/1")
        self.assertEqual(hoja["S2"].value, "run-ficticio")
        self.assertEqual(hoja["T2"].value, "actor-ficticio")
        self.assertIsNone(hoja["U2"].value)
        self.assertIsNone(hoja["V2"].value)
        self.assertEqual(hoja["W1"].value, "Decisión personal")
        self.assertIsNone(hoja["W2"].value)
        tabla = hoja.tables["OfertasDetectadasTable"]
        self.assertEqual(tuple(col.name for col in tabla.tableColumns)[0], "ID fuente")
        self.assertEqual(tabla.autoFilter.ref, tabla.ref)
        self.assertEqual(hoja.column_dimensions["C"].width, 28)
        self.assertIsNotNone(hoja["L2"].number_format)
        self.assertEqual(libro["Resumen"]["B3"].value, "=1+1")
        self.assertIn("A1:B1", {str(rango) for rango in libro["Resumen"].merged_cells.ranges})
        self.assertIn("CandidaturasTable", libro["Candidaturas"].tables)
        self.assertEqual(len(libro["Candidaturas"].data_validations.dataValidation), 1)
        self.assertGreater(len(libro["Candidaturas"].conditional_formatting), 0)
        self.assertEqual(libro["Candidaturas"].freeze_panes, "A2")

    def test_crea_hoja_vacia_si_no_hay_resultados(self) -> None:
        resultado = exportar_ofertas_excel(
            self.original,
            self.salida,
            {"relevantes": [], "pendientes_revision": [], "descartadas": []},
        )
        self.assertEqual(resultado["nuevas"], 0)
        self.assertEqual(resultado["total_exportadas"], 0)
        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        hoja = libro["Ofertas detectadas"]
        self.assertEqual(hoja.max_row, 1)
        self.assertIn("OfertasDetectadasTable", hoja.tables)

    def test_clasifica_pendiente_y_descartada(self) -> None:
        for categoria, esperado in (
            ("pendientes_revision", "Pendiente de revisión"),
            ("descartadas", "Descartada"),
        ):
            with self.subTest(categoria=categoria):
                ruta_salida = self.directorio / f"{categoria}.xlsx"
                exportar_ofertas_excel(self.original, ruta_salida, _resultados(_oferta(), categoria))
                libro = load_workbook(ruta_salida, data_only=False)
                self.addCleanup(libro.close)
                self.assertEqual(libro["Ofertas detectadas"]["O2"].value, esperado)

    def test_actualiza_por_source_id_y_conserva_campos_personales_y_primera_fecha(self) -> None:
        exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))
        libro = load_workbook(self.salida)
        hoja = libro["Ofertas detectadas"]
        hoja["U2"] = "En revisión"
        hoja["V2"] = "Nota ficticia privada"
        primera_fecha = hoja["M2"].value
        libro.save(self.salida)
        libro.close()

        actualizada = _oferta(title="Puesto actualizado", captured_at="2026-11-18T12:00:00Z")
        resultado = exportar_ofertas_excel(self.original, self.salida, _resultados(actualizada))
        self.assertEqual(resultado["nuevas"], 0)
        self.assertEqual(resultado["actualizadas"], 1)
        self.assertEqual(resultado["total_exportadas"], 1)
        self.assertTrue(Path(resultado["backup"]).is_file())
        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        hoja = libro["Ofertas detectadas"]
        self.assertEqual(hoja["D2"].value, "Puesto actualizado")
        self.assertEqual(hoja["U2"].value, "En revisión")
        self.assertEqual(hoja["V2"].value, "Nota ficticia privada")
        self.assertEqual(hoja["M2"].value, primera_fecha)
        self.assertEqual(hoja["N2"].value.isoformat(), "2026-11-18T12:00:00")

    def test_sincroniza_estado_decision_y_notas_sin_borrar_valores_vacios(self) -> None:
        oferta = _oferta(_datos_personales={
            "estado_candidatura": "enviada", "decision": "interesante",
            "notas": "Nota JSON ficticia", "decision_definida": True,
        })
        exportar_ofertas_excel(self.original, self.salida, _resultados(oferta))
        libro = load_workbook(self.salida, data_only=False)
        hoja = libro["Ofertas detectadas"]
        hoja["U2"] = "Entrevista"
        hoja["V2"] = "Nota Excel existente"
        hoja["W2"] = "descartada"
        libro.save(self.salida)
        libro.close()

        vacia = _oferta(_datos_personales={
            "estado_candidatura": "", "decision": "sin_revisar",
            "notas": "", "decision_definida": False,
        })
        resultado = exportar_ofertas_excel(self.original, self.salida, _resultados(vacia))
        self.assertEqual(resultado["campos_personales_preservados"], 3)
        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        hoja = libro["Ofertas detectadas"]
        self.assertEqual(hoja["U2"].value, "Entrevista")
        self.assertEqual(hoja["V2"].value, "Nota Excel existente")
        self.assertEqual(hoja["W2"].value, "descartada")

        establecer = _oferta(_datos_personales={
            "estado_candidatura": "rechazada", "estado_candidatura_intencion": "set",
            "decision": "interesante", "decision_definida": True,
            "notas": "Nota JSON actualizada", "notas_intencion": "set",
        })
        exportar_ofertas_excel(self.original, self.salida, _resultados(establecer))
        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        self.assertEqual(libro["Ofertas detectadas"]["U2"].value, "rechazada")
        self.assertEqual(libro["Ofertas detectadas"]["V2"].value, "Nota JSON actualizada")

        borrar = _oferta(_datos_personales={
            "estado_candidatura": "", "estado_candidatura_intencion": "clear",
            "decision": "sin_revisar", "decision_definida": False,
            "notas": "", "notas_intencion": "clear",
        })
        resultado = exportar_ofertas_excel(self.original, self.salida, _resultados(borrar))
        self.assertEqual(resultado["actualizadas"], 1)
        # Repetir clear es idempotente: continúa borrado y no añade filas.
        exportar_ofertas_excel(self.original, self.salida, _resultados(borrar))
        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        hoja = libro["Ofertas detectadas"]
        self.assertIsNone(hoja["U2"].value)
        self.assertIsNone(hoja["V2"].value)
        self.assertEqual(hoja.max_row, 2)

    def test_exportaciones_repetidas_actualizan_la_misma_fila(self) -> None:
        exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))
        resultado = exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))
        self.assertEqual(resultado["nuevas"], 0)
        self.assertEqual(resultado["actualizadas"], 1)
        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        self.assertEqual(libro["Ofertas detectadas"].max_row, 2)

    def test_migra_cabeceras_anteriores_sin_perder_estado_ni_notas(self) -> None:
        exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))
        libro = load_workbook(self.salida, data_only=False)
        hoja = libro["Ofertas detectadas"]
        hoja["U2"] = "Entrevista existente"
        hoja["V2"] = "Nota que debe conservarse"
        hoja["W1"] = None
        hoja["X1"] = None
        hoja["X2"] = None
        del hoja.tables["OfertasDetectadasTable"]
        tabla_anterior = Table(displayName="OfertasDetectadasTable", ref="A1:V2")
        hoja.add_table(tabla_anterior)
        # Reproduce el esquema previo: la antigua columna personal no tenía
        # semántica suficientemente clara para convertirla en candidatura.
        hoja["U1"] = "Estado personal"
        libro.save(self.salida)
        libro.close()

        exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))
        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        hoja = libro["Ofertas detectadas"]
        self.assertEqual(hoja["U1"].value, "Estado de candidatura")
        self.assertEqual(hoja["V2"].value, "Nota que debe conservarse")
        self.assertIsNone(hoja["U2"].value)
        self.assertEqual(hoja["W1"].value, "Decisión personal")
        self.assertEqual(hoja["X1"].value, "Estado personal anterior (sin clasificar)")
        self.assertEqual(hoja["X2"].value, "Entrevista existente")

    def test_usa_url_normalizada_si_falta_identificador(self) -> None:
        original = _oferta(source_id=None, url="https://example.invalid/job/1?utm_source=a")
        exportar_ofertas_excel(self.original, self.salida, _resultados(original))
        nueva = _oferta(
            source_id=None,
            url="http://EXAMPLE.invalid/job/1/#detalles",
            title="Puesto actualizado por URL",
        )
        resultado = exportar_ofertas_excel(self.original, self.salida, _resultados(nueva))
        self.assertEqual(resultado["nuevas"], 0)
        self.assertEqual(resultado["actualizadas"], 1)

    def test_ofertas_parecidas_no_se_fusionan_y_se_exportan_todas(self) -> None:
        oferta_a = _oferta(source_id="id-a", url="https://example.invalid/a")
        oferta_b = _oferta(source_id="id-b", url="https://example.invalid/b")
        resultado = _resultados(oferta_a)
        resultado["relevantes"].append(
            {"oferta": oferta_b, "puntuacion": 5, "motivos": ["Otro identificador"]}
        )
        exportacion = exportar_ofertas_excel(self.original, self.salida, resultado)
        self.assertEqual(exportacion["nuevas"], 2)
        libro = load_workbook(self.salida, data_only=False)
        self.addCleanup(libro.close)
        hoja = libro["Ofertas detectadas"]
        self.assertEqual(hoja.max_row, 3)
        self.assertEqual(hoja["A2"].value, "id-a")
        self.assertEqual(hoja["A3"].value, "id-b")

    def test_backup_no_se_sobrescribe_en_actualizaciones_sucesivas(self) -> None:
        exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))
        exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta(title="Cambio 1")))
        primer_backup = next((self.raiz_proyecto / "backups").glob("*.bak"))
        contenido_backup = primer_backup.read_bytes()
        exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta(title="Cambio 2")))
        backups = list((self.raiz_proyecto / "backups").glob("*.bak"))
        self.assertEqual(len(backups), 2)
        self.assertEqual(primer_backup.read_bytes(), contenido_backup)

    def test_salida_corrupta_no_se_sobrescribe(self) -> None:
        self.salida.write_bytes(b"no es un libro xlsx")
        contenido = self.salida.read_bytes()
        with self.assertRaises(ExportacionExcelError):
            exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))
        self.assertEqual(self.salida.read_bytes(), contenido)

    def test_fallo_en_verificacion_cierra_el_libro_y_conserva_salida(self) -> None:
        exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta()))
        contenido_salida = self._hash(self.salida)
        cargador_real = exportador_excel.load_workbook
        instantanea_real = exportador_excel._instantanea_hoja
        libros = []
        llamadas_instantanea = 0
        cierre_verificacion = None

        def cargar_y_observar(*args, **kwargs):
            nonlocal cierre_verificacion
            libro = cargador_real(*args, **kwargs)
            libros.append(libro)
            if len(libros) == 2:
                cierre_verificacion = Mock(wraps=libro.close)
                libro.close = cierre_verificacion
            return libro

        def fallar_en_la_verificacion(hoja):
            nonlocal llamadas_instantanea
            llamadas_instantanea += 1
            resultado = instantanea_real(hoja)
            # Cuatro instantáneas corresponden a las hojas previas al guardado;
            # la primera lectura posterior simula una diferencia estructural.
            if llamadas_instantanea == 5:
                return ("estructura modificada",)
            return resultado

        with (
            patch.object(exportador_excel, "load_workbook", side_effect=cargar_y_observar),
            patch.object(exportador_excel, "_instantanea_hoja", side_effect=fallar_en_la_verificacion),
        ):
            with self.assertRaisesRegex(ExportacionExcelError, "cambió durante la exportación"):
                exportar_ofertas_excel(self.original, self.salida, _resultados(_oferta(title="Cambio")))

        self.assertEqual(len(libros), 2)
        self.assertIsNotNone(cierre_verificacion)
        cierre_verificacion.assert_called_once_with()
        self.assertEqual(self._hash(self.salida), contenido_salida)
        self.assertFalse((self.raiz_proyecto / "backups").exists())

    def test_resultados_invalidos_se_rechazan_antes_de_modificar(self) -> None:
        with self.assertRaises(ExportacionExcelError):
            exportar_ofertas_excel(self.original, self.salida, {"relevantes": []})
        self.assertFalse(self.salida.exists())


if __name__ == "__main__":
    unittest.main()
