"""Pruebas del almacenamiento persistente de ofertas detectadas."""

import copy
from datetime import datetime
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.persistir_ofertas import (
    PersistenciaError,
    _fechas_extremas,
    persistir_ofertas,
)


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

    def test_actualiza_campos_disponibles_sin_perder_first_seen(self) -> None:
        self.persistir([crear_oferta(description="Descripción inicial", salary="30k")])
        actualizada = crear_oferta(description="Descripción revisada", salary=None)

        with patch("scripts.persistir_ofertas._ahora_utc", return_value="2026-11-18T10:00:00+00:00"):
            resultado = self.persistir([actualizada])

        registro = self.leer_almacenamiento()["offers"][0]
        self.assertEqual(resultado["actualizadas"], 1)
        self.assertEqual(registro["offer"]["description"], "Descripción revisada")
        self.assertEqual(registro["offer"]["salary"], "30k")
        self.assertNotIn("first_seen_at", registro["offer"])
        self.assertEqual(registro["first_seen_at"], resultado["ofertas_actualizadas_con_metadatos"][0]["first_seen_at"])
        self.assertEqual(registro["last_seen_at"], "2026-11-18T10:00:00+00:00")

    def test_campos_vacios_de_actualizacion_no_borran_informacion(self) -> None:
        self.persistir([crear_oferta(description="Texto conservado", modality="Híbrido")])
        incompleta = crear_oferta(description="   ", modality="", salary=None)
        incompleta.pop("location")

        self.persistir([incompleta])

        almacenada = self.leer_almacenamiento()["offers"][0]["offer"]
        self.assertEqual(almacenada["description"], "Texto conservado")
        self.assertEqual(almacenada["modality"], "Híbrido")
        self.assertEqual(almacenada["location"], "Madrid")

    def test_fusion_recursiva_conserva_subcampos_y_reemplaza_listas_completas(self) -> None:
        anterior = crear_oferta(
            salary={"amount": 30000, "currency": "EUR", "period": "year"},
            technologies=["Windows", "Microsoft 365"],
        )
        copia_anterior = json.loads(json.dumps(anterior))
        self.persistir([anterior])
        nueva = crear_oferta(
            salary={"amount": 35000, "currency": "", "metadata": {"level": "junior"}},
            technologies=["Linux"],
        )
        copia_nueva = json.loads(json.dumps(nueva))

        self.persistir([nueva])

        almacenada = self.leer_almacenamiento()["offers"][0]["offer"]
        self.assertEqual(almacenada["salary"], {
            "amount": 35000, "currency": "EUR", "period": "year",
            "metadata": {"level": "junior"},
        })
        # Las listas son indivisibles: se reemplazan completas, nunca por índice.
        self.assertEqual(almacenada["technologies"], ["Linux"])
        self.assertEqual(anterior, copia_anterior)
        self.assertEqual(nueva, copia_nueva)

    def test_lista_vacia_no_borra_lista_persistida(self) -> None:
        self.persistir([crear_oferta(technologies=["Windows", "M365"])])

        self.persistir([crear_oferta(technologies=[])])

        self.assertEqual(
            self.leer_almacenamiento()["offers"][0]["offer"]["technologies"],
            ["Windows", "M365"],
        )

    def test_lote_de_duplicados_nuevos_tiene_canonica_independiente_del_orden(self) -> None:
        primera = crear_oferta(
            company="Empresa Alfa", source="fuente-z", source_id="z-1",
            url="https://portal.example/jobs/9", title="Puesto A",
        )
        segunda = crear_oferta(
            company="Empresa Beta", source="fuente-a", source_id="a-1",
            url="https://PORTAL.example/jobs/9/", title="Puesto B", salary="30k",
        )
        resultados = []
        for orden in ([primera, segunda], [segunda, primera]):
            with tempfile.TemporaryDirectory() as temporal:
                raiz = Path(temporal) / "project"
                raiz.mkdir()
                ruta = raiz / "data" / "offers.json"
                with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", raiz):
                    with patch(
                        "scripts.persistir_ofertas._ahora_utc",
                        return_value="2026-11-20T10:00:00+00:00",
                    ):
                        persistir_ofertas(orden, ruta)
                resultados.append(json.loads(ruta.read_text(encoding="utf-8"))["offers"])

        self.assertEqual(resultados[0], resultados[1])
        self.assertEqual(resultados[0][0]["offer"]["company"], "Empresa Alfa")
        self.assertEqual(resultados[0][0]["offer"]["salary"], "30k")
        self.assertEqual(len(resultados[0][0]["detecciones"]), 2)

    def test_canonica_ignora_metadatos_volatiles_y_conserva_procedencias(self) -> None:
        base_a = crear_oferta(
            source="portal-a", source_id="a-1", url="https://portal.example/jobs/9",
            company="Empresa Demo", title="Helpdesk", location="Madrid",
        )
        base_b = crear_oferta(
            source="portal-b", source_id="b-1", url="https://PORTAL.example/jobs/9/",
            company="Empresa Demo", title="Helpdesk", location="Madrid",
        )
        ejecuciones = (
            ("run-a-1", "2026-11-20T09:00:00Z", "run-b-1", "2026-11-20T09:01:00Z"),
            ("run-a-1", "2026-11-20T09:00:00Z", "run-b-1", "2026-11-20T09:01:00Z"),
            ("run-a-2", "2026-11-21T12:00:00Z", "run-b-2", "2026-11-21T12:01:00Z"),
            ("run-a-2", "2026-11-21T12:00:00Z", "run-b-2", "2026-11-21T12:01:00Z"),
        )
        ordenes = (False, True, False, True)
        resultados = []

        for datos_ejecucion, invertir in zip(ejecuciones, ordenes, strict=True):
            run_a, captured_a, run_b, captured_b = datos_ejecucion
            oferta_a = {
                **base_a, "source_run_id": run_a, "captured_at": captured_a,
            }
            oferta_b = {
                **base_b, "source_run_id": run_b, "captured_at": captured_b,
            }
            lote = [oferta_b, oferta_a] if invertir else [oferta_a, oferta_b]
            with tempfile.TemporaryDirectory() as temporal:
                raiz = Path(temporal) / "project"
                raiz.mkdir()
                ruta = raiz / "data" / "offers.json"
                with patch("scripts.persistir_ofertas._RAIZ_PROYECTO", raiz):
                    with patch(
                        "scripts.persistir_ofertas._ahora_utc",
                        return_value="2026-11-22T10:00:00+00:00",
                    ):
                        persistir_ofertas(lote, ruta)
                resultados.append(json.loads(ruta.read_text(encoding="utf-8"))["offers"][0])

        canonicas_estables = [
            {
                campo: valor
                for campo, valor in resultado["offer"].items()
                if campo not in {"captured_at", "source_run_id"}
            }
            for resultado in resultados
        ]
        self.assertTrue(all(canonica == canonicas_estables[0] for canonica in canonicas_estables))
        self.assertEqual(canonicas_estables[0]["source"], "portal-a")
        self.assertEqual(resultados[0]["offer"]["source_run_id"], "run-a-1")
        self.assertEqual(resultados[2]["offer"]["source_run_id"], "run-a-2")

        for resultado, metadatos in zip(resultados, ejecuciones, strict=True):
            run_a, captured_a, run_b, captured_b = metadatos
            secundaria = next(
                deteccion for deteccion in resultado["detecciones"]
                if deteccion["source"] == "portal-b"
            )
            self.assertEqual(resultado["offer"]["captured_at"], captured_a)
            self.assertEqual(secundaria["source_run_id"], run_b)
            self.assertEqual(secundaria["captured_at"], captured_b)
            self.assertEqual(secundaria["offer"]["source_run_id"], run_b)
            self.assertEqual(secundaria["offer"]["captured_at"], captured_b)

    def test_indices_de_posibles_duplicados_siguen_el_orden_original_de_entrada(self) -> None:
        primera = crear_oferta(
            company="Empresa Demo", url="https://portal-a.example/jobs/1",
            source="portal-a", source_id="1",
        )
        segunda = crear_oferta(
            company=" EMPRESA   DEMO ", url="https://portal-b.example/jobs/2",
            source="portal-b", source_id="2",
        )

        resultado = self.persistir([primera, segunda])

        grupo = resultado["posibles_duplicados"][0]
        self.assertEqual(grupo["indices_originales"], [0, 1])
        self.assertEqual(grupo["ofertas"], [primera, segunda])

    def test_deteccion_sin_source_id_se_reutiliza_por_url_normalizada(self) -> None:
        momentos = (
            "2026-11-20T10:00:00+00:00",
            "2026-11-20T11:00:00+00:00",
            "2026-11-20T12:00:00+00:00",
        )
        ofertas = [
            crear_oferta(source_id=None, url=f"https://portal.example/jobs/1?utm_source={indice}")
            for indice in range(3)
        ]

        with patch("scripts.persistir_ofertas._ahora_utc", side_effect=momentos):
            for observacion in ofertas:
                self.persistir([observacion])

        registro = self.leer_almacenamiento()["offers"][0]
        self.assertEqual(len(registro["detecciones"]), 1)
        self.assertIsNone(registro["detecciones"][0]["source_id"])
        self.assertEqual(registro["detecciones"][0]["detected_at"], momentos[-1])

    def test_fallback_url_no_fusiona_detecciones_de_fuentes_distintas(self) -> None:
        primaria = crear_oferta(source="portal-a", source_id=None)
        secundaria = crear_oferta(source="portal-b", source_id=None, url=primaria["url"])

        resultado = self.persistir([primaria, secundaria])

        self.assertEqual(resultado["total_almacenado"], 1)
        detecciones = self.leer_almacenamiento()["offers"][0]["detecciones"]
        self.assertEqual(len(detecciones), 2)
        self.assertEqual({d["source"] for d in detecciones}, {"portal-a", "portal-b"})

    def test_fechas_extremas_compara_instantes_con_zona_en_utc(self) -> None:
        temprano = "2026-11-20T10:00:00+02:00"
        tarde = "2026-11-20T09:30:00Z"

        self.assertEqual(_fechas_extremas(temprano, tarde), (temprano, tarde))

    def test_fechas_ingenuas_o_invalidas_se_preservan_sin_asignar_zona(self) -> None:
        ingenua = "2026-11-20T10:00:00"
        aware = "2026-11-20T09:00:00+00:00"
        invalida = "fecha-desconocida"

        self.assertEqual(_fechas_extremas(ingenua, aware), (aware, ingenua))
        self.assertEqual(_fechas_extremas(invalida, aware), (aware, invalida))

    def test_compactacion_repetida_es_idempotente(self) -> None:
        primera = crear_oferta(source="portal-a", source_id="101")
        secundaria = crear_oferta(
            source="portal-b", source_id="202", url=primera["url"],
            salary="40k", source_run_id="run-b", source_actor="actor-b",
        )
        historico = {
            "schema_version": 1,
            "updated_at": "2026-11-20T10:00:00+00:00",
            "offers": [
                {"offer": primera, "first_seen_at": "2026-11-01T00:00:00+00:00", "last_seen_at": "2026-11-05T00:00:00+00:00", "detecciones": [
                    {"source": "portal-a", "source_id": "101", "url": primera["url"], "detected_at": "2026-11-05T00:00:00+00:00"}
                ]},
                {"offer": secundaria, "first_seen_at": "2026-11-02T00:00:00+00:00", "last_seen_at": "2026-11-07T00:00:00+00:00", "detecciones": [
                    {"source": "portal-b", "source_id": "202", "url": secundaria["url"], "detected_at": "2026-11-07T00:00:00+00:00", "source_actor": "actor-b", "source_run_id": "run-b"}
                ]},
            ],
        }
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text(json.dumps(historico), encoding="utf-8")

        self.persistir([])
        compactado_una_vez = self.leer_almacenamiento()["offers"]
        self.persistir([])
        compactado_dos_veces = self.leer_almacenamiento()["offers"]

        self.assertEqual(compactado_una_vez, compactado_dos_veces)
        self.assertEqual(len(compactado_dos_veces), 1)
        self.assertEqual(len(compactado_dos_veces[0]["detecciones"]), 2)
        secondary_detection = next(
            item for item in compactado_dos_veces[0]["detecciones"]
            if item["source"] == "portal-b"
        )
        self.assertEqual(secondary_detection["offer"]["salary"], "40k")
        self.assertEqual(secondary_detection["source_run_id"], "run-b")
        self.assertEqual(compactado_dos_veces[0]["first_seen_at"], "2026-11-01T00:00:00+00:00")
        self.assertEqual(compactado_dos_veces[0]["last_seen_at"], "2026-11-07T00:00:00+00:00")

    def test_duplicado_entre_fuentes_conserva_oferta_y_procedencia_secundarias(self) -> None:
        primaria = crear_oferta(source_actor="actor-a", source_run_id="run-a", captured_at="2026-11-17T10:00:00Z")
        secundaria = crear_oferta(
            source="portal-b", source_id="202", source_actor="actor-b",
            source_run_id="run-b", captured_at="2026-11-17T11:00:00Z",
            url=primaria["url"], salary="35k", contract_type="Indefinido",
        )

        resultado = self.persistir([primaria, secundaria])

        registro = self.leer_almacenamiento()["offers"][0]
        self.assertEqual(resultado["total_almacenado"], 1)
        self.assertEqual(registro["offer"]["salary"], "35k")
        self.assertEqual(registro["offer"]["contract_type"], "Indefinido")
        procedencia_esperada = {
            "portal-a": ("actor-a", "run-a", "2026-11-17T10:00:00Z"),
            "portal-b": ("actor-b", "run-b", "2026-11-17T11:00:00Z"),
        }
        ofertas_por_fuente = {"portal-a": primaria, "portal-b": secundaria}
        self.assertEqual(
            {deteccion["source"] for deteccion in registro["detecciones"]},
            set(procedencia_esperada),
        )
        for deteccion in registro["detecciones"]:
            actor, run, captura = procedencia_esperada[deteccion["source"]]
            self.assertEqual(deteccion["source_actor"], actor)
            self.assertEqual(deteccion["source_run_id"], run)
            self.assertEqual(deteccion["captured_at"], captura)
            if deteccion["source"] != registro["offer"]["source"]:
                self.assertEqual(deteccion["offer"], ofertas_por_fuente[deteccion["source"]])

    def test_copia_secundaria_actualizada_fusiona_diccionarios_anidados(self) -> None:
        primaria = crear_oferta(company="Empresa Alfa")
        secundaria = crear_oferta(
            company="Empresa Beta", source="portal-b", source_id="202", url=primaria["url"],
            salary={"amount": 30000, "currency": "EUR"},
        )
        self.persistir([primaria, secundaria])
        secundaria_actualizada = {
            **secundaria,
            "salary": {"amount": 35000},
        }

        self.persistir([secundaria_actualizada])

        registro = self.leer_almacenamiento()["offers"][0]
        deteccion_b = next(d for d in registro["detecciones"] if d["source"] == "portal-b")
        self.assertEqual(deteccion_b["offer"]["salary"], {
            "amount": 35000, "currency": "EUR",
        })

    def test_compacta_historico_duplicado_fusionando_detecciones_y_fechas(self) -> None:
        primera = crear_oferta(source="portal-a", source_id="101", url="https://portal.example/jobs/1")
        secundaria = crear_oferta(
            source="portal-b", source_id="202", url="https://PORTAL.example/jobs/1/",
            salary="40k", source_actor="actor-b", source_run_id="run-b",
        )
        contenido = {
            "schema_version": 1,
            "updated_at": "2026-11-19T10:00:00+00:00",
            "offers": [
                {"offer": primera, "first_seen_at": "2026-11-10T00:00:00+00:00", "last_seen_at": "2026-11-12T00:00:00+00:00", "detecciones": [
                    {"source": "portal-a", "source_id": "101", "url": primera["url"], "detected_at": "2026-11-12T00:00:00+00:00"}
                ]},
                {"offer": secundaria, "first_seen_at": "2026-11-08T00:00:00+00:00", "last_seen_at": "2026-11-19T00:00:00+00:00", "detecciones": [
                    {"source": "portal-b", "source_id": "202", "url": secundaria["url"], "detected_at": "2026-11-19T00:00:00+00:00", "source_actor": "actor-b", "source_run_id": "run-b"}
                ]},
            ],
        }
        self.ruta.parent.mkdir(parents=True)
        self.ruta.write_text(json.dumps(contenido), encoding="utf-8")

        resultado = self.persistir([])

        registro = self.leer_almacenamiento()["offers"][0]
        self.assertEqual(resultado["total_almacenado"], 1)
        self.assertEqual(registro["first_seen_at"], "2026-11-08T00:00:00+00:00")
        self.assertEqual(registro["last_seen_at"], "2026-11-19T00:00:00+00:00")
        self.assertEqual({d["source"] for d in registro["detecciones"]}, {"portal-a", "portal-b"})
        deteccion_b = next(d for d in registro["detecciones"] if d["source"] == "portal-b")
        self.assertEqual(deteccion_b["offer"]["salary"], "40k")
        self.assertEqual(deteccion_b["source_actor"], "actor-b")

    def test_ids_textuales_distinguen_mayusculas(self) -> None:
        self.persistir([crear_oferta(source_id="ABC", url="https://a.example/1")])

        resultado = self.persistir([crear_oferta(source_id="abc", url="https://b.example/2")])

        self.assertEqual(resultado["nuevas"], 1)
        self.assertEqual(resultado["actualizadas"], 0)
        self.assertEqual(resultado["total_almacenado"], 2)

    def test_id_numerico_y_texto_numerico_se_consideran_equivalentes(self) -> None:
        self.persistir([crear_oferta(source_id=101)])

        resultado = self.persistir([crear_oferta(source_id="101")])

        self.assertEqual(resultado["nuevas"], 0)
        self.assertEqual(resultado["actualizadas"], 1)
        self.assertEqual(resultado["total_almacenado"], 1)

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
        self.assertEqual(registro["offer"]["source"], "portal-a")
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
