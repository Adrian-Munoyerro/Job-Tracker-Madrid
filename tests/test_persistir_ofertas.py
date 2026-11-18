"""Pruebas del almacenamiento persistente de ofertas detectadas."""

import copy
from datetime import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.persistir_ofertas import PersistenciaError, persistir_ofertas


def crear_oferta(**cambios: object) -> dict[str, object]:
    """Devuelve una oferta de muestra con campos opcionales preservables."""
    oferta: dict[str, object] = {
        "company": "Empresa Demo",
        "title": "Helpdesk",
        "location": "Madrid",
        "url": "https://portal.example/jobs/1",
        "source": "portal-a",
        "source_id": "101",
        "description": "Soporte a usuarios",
        "metadata": {"categoria": "IT"},
    }
    oferta.update(cambios)
    return oferta


class PersistirOfertasTests(unittest.TestCase):
    """Comprueba persistencia, actualización, copias y errores de almacenamiento."""

    def setUp(self) -> None:
        self.temporal = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporal.cleanup)
        self.raiz = Path(self.temporal.name) / "proyecto"
        self.raiz.mkdir()
        self.ruta = self.raiz / "data" / "ofertas_detectadas.json"

    def persistir(self, ofertas: list[dict[str, object]], ruta: Path | None = None):
        """Aísla también la carpeta de copias de seguridad en la prueba."""
        with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.raiz):
            return persistir_ofertas(ofertas, ruta)

    def leer_almacenamiento(self) -> dict[str, object]:
        return json.loads(self.ruta.read_text(encoding="utf-8"))

    def test_primera_ejecucion_crea_archivo_y_metadatos(self) -> None:
        oferta = crear_oferta()
        resultado = self.persistir([oferta])
        almacen = self.leer_almacenamiento()

        self.assertEqual(resultado["nuevas"], 1)
        self.assertEqual(resultado["actualizadas"], 0)
        self.assertEqual(resultado["total_almacenado"], 1)
        self.assertEqual(resultado["ruta"], self.ruta.resolve())
        self.assertEqual(resultado["ruta_almacenamiento"], self.ruta.resolve())
        self.assertEqual(resultado["nuevas_ofertas"], [oferta])
        self.assertEqual(resultado["ofertas_actualizadas"], [])
        self.assertEqual(almacen["schema_version"], 1)
        self.assertEqual(len(almacen["offers"]), 1)
        registro = almacen["offers"][0]
        self.assertEqual(
            resultado["nuevas_ofertas_con_metadatos"][0]["first_seen_at"],
            registro["first_seen_at"],
        )
        self.assertEqual(
            resultado["nuevas_ofertas_con_metadatos"][0]["last_seen_at"],
            registro["last_seen_at"],
        )
        self.assertEqual(registro["offer"]["description"], "Soporte a usuarios")
        self.assertEqual(registro["offer"]["metadata"], {"categoria": "IT"})
        self.assertEqual(registro["first_seen_at"], registro["last_seen_at"])
        self.assertEqual(len(registro["detecciones"]), 1)
        self.assertEqual(
            set(registro["detecciones"][0]),
            {"source", "source_id", "url", "detected_at"},
        )

    def test_fechas_se_guardan_en_formato_iso_utc(self) -> None:
        resultado = self.persistir([crear_oferta()])
        almacen = self.leer_almacenamiento()
        fecha = almacen["updated_at"]

        self.assertTrue(fecha.endswith("+00:00"))
        self.assertEqual(datetime.fromisoformat(fecha).utcoffset().total_seconds(), 0)
        self.assertEqual(
            datetime.fromisoformat(almacen["offers"][0]["first_seen_at"]).utcoffset().total_seconds(),
            0,
        )
        self.assertEqual(resultado["nuevas"], 1)

    def test_segunda_ejecucion_actualiza_last_seen_y_no_repite_procedencia(self) -> None:
        oferta = crear_oferta()
        with patch(
            "scripts.persistir_ofertas._ahora_utc",
            side_effect=("2026-11-17T10:00:00+00:00", "2026-11-17T11:00:00+00:00"),
        ):
            self.persistir([oferta])
            resultado = self.persistir([oferta])

        registro = self.leer_almacenamiento()["offers"][0]
        self.assertEqual(resultado["nuevas"], 0)
        self.assertEqual(resultado["actualizadas"], 1)
        self.assertEqual(resultado["nuevas_ofertas"], [])
        self.assertEqual(resultado["ofertas_actualizadas"], [oferta])
        self.assertEqual(registro["first_seen_at"], "2026-11-17T10:00:00+00:00")
        self.assertEqual(registro["last_seen_at"], "2026-11-17T11:00:00+00:00")
        self.assertEqual(
            resultado["ofertas_actualizadas_con_metadatos"][0]["first_seen_at"],
            "2026-11-17T10:00:00+00:00",
        )
        self.assertEqual(
            resultado["ofertas_actualizadas_con_metadatos"][0]["last_seen_at"],
            "2026-11-17T11:00:00+00:00",
        )
        self.assertEqual(len(registro["detecciones"]), 1)
        self.assertEqual(registro["detecciones"][0]["detected_at"], "2026-11-17T11:00:00+00:00")

    def test_agrega_oferta_nueva_y_actualiza_la_existente(self) -> None:
        self.persistir([crear_oferta()])
        nueva = crear_oferta(
            title="IT Support",
            url="https://portal.example/jobs/2",
            source_id="102",
        )

        resultado = self.persistir([crear_oferta(), nueva])

        self.assertEqual(resultado["nuevas"], 1)
        self.assertEqual(resultado["actualizadas"], 1)
        self.assertEqual(resultado["total_almacenado"], 2)
        self.assertEqual(resultado["nuevas_ofertas"], [nueva])
        self.assertEqual(resultado["ofertas_actualizadas"], [crear_oferta()])

    def test_duplicados_confirmados_del_lote_no_crean_registros_repetidos(self) -> None:
        primera = crear_oferta()
        segunda = crear_oferta(url="https://otro.example/jobs/1")

        resultado = self.persistir([primera, segunda])
        registro = self.leer_almacenamiento()["offers"][0]

        self.assertEqual(resultado["nuevas"], 1)
        self.assertEqual(resultado["total_almacenado"], 1)
        self.assertEqual(len(registro["detecciones"]), 1)

    def test_url_duplicada_de_otra_fuente_agrega_otra_deteccion(self) -> None:
        primera = crear_oferta()
        segunda = crear_oferta(source="portal-b", source_id="202")

        resultado = self.persistir([primera, segunda])
        registro = self.leer_almacenamiento()["offers"][0]

        self.assertEqual(resultado["total_almacenado"], 1)
        self.assertEqual(len(registro["detecciones"]), 2)
        self.assertEqual(
            {(d["source"], d["source_id"]) for d in registro["detecciones"]},
            {("portal-a", "101"), ("portal-b", "202")},
        )

    def test_no_repite_misma_fuente_e_identificador_aunque_cambie_mayuscula(self) -> None:
        self.persistir([crear_oferta()])
        otra_observacion = crear_oferta(source="PORTAL-A", url="https://portal.example/jobs/1?utm=x")

        self.persistir([otra_observacion])

        registro = self.leer_almacenamiento()["offers"][0]
        self.assertEqual(len(registro["detecciones"]), 1)
        self.assertEqual(registro["detecciones"][0]["url"], otra_observacion["url"])

    def test_posibles_duplicados_se_conservan_sin_fusionar(self) -> None:
        primera = crear_oferta()
        segunda = crear_oferta(
            source="portal-b",
            source_id="202",
            url="https://portal-b.example/jobs/1",
        )

        resultado = self.persistir([primera, segunda])

        self.assertEqual(resultado["nuevas"], 2)
        self.assertEqual(resultado["total_almacenado"], 2)
        self.assertEqual(len(resultado["posibles_duplicados"]), 1)
        self.assertEqual(
            resultado["posibles_duplicados"][0]["indices_originales"], [0, 1]
        )

    def test_no_modifica_los_objetos_originales(self) -> None:
        ofertas = [crear_oferta(), crear_oferta(source="portal-b", source_id="202")]
        copia = copy.deepcopy(ofertas)

        self.persistir(ofertas)

        self.assertEqual(ofertas, copia)

    def test_ruta_personalizada(self) -> None:
        ruta_personalizada = self.raiz / "custom" / "mi_almacen.json"

        resultado = self.persistir([crear_oferta()], ruta_personalizada)

        self.assertTrue(ruta_personalizada.exists())
        self.assertEqual(resultado["ruta"], ruta_personalizada.resolve())

    def test_ruta_predeterminada_se_resuelve_desde_raiz_proyecto(self) -> None:
        with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", self.raiz):
            resultado = persistir_ofertas([crear_oferta()])

        self.assertEqual(resultado["ruta"], self.ruta.resolve())
        self.assertTrue(self.ruta.exists())

    def test_json_corrupto_no_se_sobrescribe(self) -> None:
        self.ruta.parent.mkdir(parents=True)
        contenido_corrupto = b"{ JSON roto"
        self.ruta.write_bytes(contenido_corrupto)

        with self.assertRaisesRegex(PersistenciaError, "JSON inválido"):
            self.persistir([crear_oferta()])

        self.assertEqual(self.ruta.read_bytes(), contenido_corrupto)
        self.assertFalse((self.raiz / "backups").exists())

    def test_error_de_io_al_reemplazar_preserva_original_y_crea_backup(self) -> None:
        self.persistir([crear_oferta()])
        contenido_anterior = self.ruta.read_bytes()
        oferta_actualizada = crear_oferta()

        with patch("scripts.persistir_ofertas.os.replace", side_effect=OSError("fallo simulado")):
            with self.assertRaisesRegex(PersistenciaError, "fallo simulado"):
                self.persistir([oferta_actualizada])

        self.assertEqual(self.ruta.read_bytes(), contenido_anterior)
        copias = list((self.raiz / "backups").glob("*.bak"))
        self.assertEqual(len(copias), 1)
        self.assertEqual(copias[0].read_bytes(), contenido_anterior)
        self.assertEqual(list(self.ruta.parent.glob("*.tmp")), [])

    def test_error_de_io_al_leer_se_comunica_sin_escritura(self) -> None:
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text("{}", encoding="utf-8")

        with patch("scripts.persistir_ofertas.Path.open", side_effect=PermissionError("sin acceso")):
            with self.assertRaisesRegex(PersistenciaError, "sin acceso"):
                self.persistir([crear_oferta()])

        self.assertEqual(self.ruta.read_text(encoding="utf-8"), "{}")

    def test_entrada_incorrecta_se_rechaza(self) -> None:
        with self.assertRaisesRegex(PersistenciaError, "lista de diccionarios"):
            self.persistir([crear_oferta(), "no es oferta"])  # type: ignore[list-item]


if __name__ == "__main__":
    unittest.main()
