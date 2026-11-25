"""Exporta ofertas clasificadas a una hoja separada del registro de candidaturas."""

from copy import copy
from datetime import date, datetime, timezone
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.table import Table, TableStyleInfo

from scripts.deduplicar_ofertas import deduplicar_ofertas


class ExportacionExcelError(ValueError):
    """Indica que el libro o los resultados no se pudieron exportar con seguridad."""


HOJA_OFERTAS = "Ofertas detectadas"
TABLA_OFERTAS = "OfertasDetectadasTable"
_HOJAS_ORIGINALES = ("Resumen", "Candidaturas", "Contactos", "Guía rápida")
_ENCABEZADOS = (
    "ID fuente",
    "Fuente",
    "Empresa",
    "Puesto",
    "Subcategoría",
    "Ubicación",
    "Modalidad",
    "Tipo de contrato",
    "Salario",
    "Experiencia",
    "Requisitos",
    "Fecha publicación",
    "Fecha primera detección",
    "Fecha última detección",
    "Clasificación",
    "Puntuación",
    "Motivos",
    "Enlace oferta",
    "Run ID",
    "Actor",
    "Estado de candidatura",
    "Notas personales",
    "Decisión personal",
    "Estado personal anterior (sin clasificar)",
)
_ENCABEZADOS_ACTUALES_ANTERIORES = _ENCABEZADOS[:-1]
_ENCABEZADOS_ANTERIORES = tuple(
    "Estado personal" if nombre == "Estado de candidatura" else nombre
    for nombre in _ENCABEZADOS[:-2]
)
_COLUMNA_POR_CAMPO = {
    "ID fuente": "source_id",
    "Fuente": "source",
    "Empresa": "company",
    "Puesto": "title",
    "Subcategoría": "subcategory",
    "Ubicación": "location",
    "Modalidad": "modality",
    "Tipo de contrato": "contract_type",
    "Salario": "salary",
    "Experiencia": "experience",
    "Requisitos": "requirements",
    "Fecha publicación": "published",
    "Fecha primera detección": "first_seen_at",
    "Fecha última detección": "last_seen_at",
    "Enlace oferta": "url",
    "Run ID": "source_run_id",
    "Actor": "source_actor",
}
_CLASIFICACIONES = {
    "relevantes": "Relevante",
    "pendientes_revision": "Pendiente de revisión",
    "descartadas": "Descartada",
}
_INDICES_ENCABEZADO = {nombre: indice + 1 for indice, nombre in enumerate(_ENCABEZADOS)}
_ANCHO_COLUMNAS = (
    18, 16, 28, 34, 24, 26, 18, 22, 25, 22, 55, 22, 24, 24, 26, 14, 55, 52, 28, 32, 24, 42, 24, 38
)
_RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
_PRESERVAR_CELDA = object()


def _validar_resultados(resultados: object) -> list[tuple[dict[str, Any], str, Any, list[str]]]:
    if not isinstance(resultados, dict):
        raise ExportacionExcelError("Los resultados del filtrador deben ser un diccionario.")

    filas: list[tuple[dict[str, Any], str, Any, list[str]]] = []
    for categoria, etiqueta in _CLASIFICACIONES.items():
        registros = resultados.get(categoria)
        if not isinstance(registros, list):
            raise ExportacionExcelError(f"La categoría '{categoria}' debe ser una lista.")
        for indice, registro in enumerate(registros):
            if not isinstance(registro, dict) or not isinstance(registro.get("oferta"), dict):
                raise ExportacionExcelError(
                    f"El registro {indice} de '{categoria}' no contiene una oferta válida."
                )
            motivos = registro.get("motivos", [])
            if not isinstance(motivos, list) or any(not isinstance(motivo, str) for motivo in motivos):
                raise ExportacionExcelError(
                    f"Los motivos del registro {indice} de '{categoria}' deben ser textos."
                )
            puntuacion = registro.get("puntuacion")
            if puntuacion is not None and (
                isinstance(puntuacion, bool) or not isinstance(puntuacion, (int, float))
            ):
                raise ExportacionExcelError(
                    f"La puntuación del registro {indice} de '{categoria}' no es numérica."
                )
            filas.append((dict(registro["oferta"]), etiqueta, puntuacion, motivos.copy()))
    return filas


def _a_fecha_excel(valor: Any) -> Any:
    """Convierte fechas ISO a fecha Excel; deja intactos los textos no interpretables."""
    if isinstance(valor, datetime):
        fecha = valor
    elif isinstance(valor, date):
        return valor
    elif isinstance(valor, str) and valor.strip():
        texto = valor.strip()
        if texto.endswith("Z"):
            texto = f"{texto[:-1]}+00:00"
        try:
            fecha = datetime.fromisoformat(texto)
        except ValueError:
            return valor
    else:
        return valor

    if fecha.tzinfo is not None:
        fecha = fecha.astimezone(timezone.utc).replace(tzinfo=None)
    return fecha


def _valor_celda(valor: Any) -> Any:
    if valor is None or isinstance(valor, (str, int, float, bool, date, datetime)):
        return valor
    raise ExportacionExcelError("Una oferta contiene un tipo de dato no compatible con Excel.")


def _fila_automatica(
    oferta: dict[str, Any], categoria: str, puntuacion: Any, motivos: list[str]
) -> dict[str, Any]:
    primera_deteccion = oferta.get("first_seen_at") or oferta.get("captured_at")
    ultima_deteccion = oferta.get("last_seen_at") or oferta.get("captured_at")
    valores = {
        "ID fuente": oferta.get("source_id"),
        "Fuente": oferta.get("source"),
        "Empresa": oferta.get("company"),
        "Puesto": oferta.get("title"),
        "Subcategoría": oferta.get("subcategory"),
        "Ubicación": oferta.get("location"),
        "Modalidad": oferta.get("modality"),
        "Tipo de contrato": oferta.get("contract_type"),
        "Salario": oferta.get("salary"),
        "Experiencia": oferta.get("experience"),
        "Requisitos": oferta.get("requirements"),
        "Fecha publicación": oferta.get("published"),
        "Fecha primera detección": primera_deteccion,
        "Fecha última detección": ultima_deteccion,
        "Clasificación": categoria,
        "Puntuación": puntuacion,
        "Motivos": "; ".join(motivos),
        "Enlace oferta": oferta.get("url"),
        "Run ID": oferta.get("source_run_id"),
        "Actor": oferta.get("source_actor"),
    }
    datos_personales = oferta.get("_datos_personales")
    if isinstance(datos_personales, dict):
        estado = datos_personales.get("estado_candidatura") or ""
        notas = datos_personales.get("notas") or ""
        intencion_estado = datos_personales.get(
            "estado_candidatura_intencion", "set" if estado else "preserve"
        )
        intencion_notas = datos_personales.get(
            "notas_intencion", "set" if notas else "preserve"
        )
        if intencion_estado not in {"preserve", "set", "clear"}:
            raise ExportacionExcelError("La intención del estado de candidatura no es válida.")
        if intencion_notas not in {"preserve", "set", "clear"}:
            raise ExportacionExcelError("La intención de las notas personales no es válida.")
        valores["Estado de candidatura"] = (
            estado if intencion_estado == "set"
            else None if intencion_estado == "clear"
            else _PRESERVAR_CELDA
        )
        valores["Notas personales"] = (
            notas if intencion_notas == "set"
            else None if intencion_notas == "clear"
            else _PRESERVAR_CELDA
        )
        valores["Decisión personal"] = (
            datos_personales.get("decision")
            if datos_personales.get("decision_definida")
            else _PRESERVAR_CELDA
        )
    valores["Estado personal anterior (sin clasificar)"] = _PRESERVAR_CELDA
    return {
        nombre: valor if valor is _PRESERVAR_CELDA else _valor_celda(valor)
        for nombre, valor in valores.items()
    }


def _clave_origen(oferta: dict[str, Any]) -> bool:
    source, source_id = oferta.get("source"), oferta.get("source_id")
    return (
        isinstance(source, str)
        and bool(source.strip())
        and not isinstance(source_id, bool)
        and isinstance(source_id, (str, int))
        and (not isinstance(source_id, str) or bool(source_id.strip()))
    )


def _es_duplicado_confirmado(existente: dict[str, Any], nuevo: dict[str, Any]) -> bool:
    try:
        _, duplicados, _ = deduplicar_ofertas([existente, nuevo])
    except (TypeError, ValueError):
        return False
    if not duplicados:
        return False
    criterio = duplicados[0]["criterio"]
    return criterio == ("source_id" if _clave_origen(nuevo) else "url")


def _fila_existente(hoja: Any, fila: int) -> dict[str, Any]:
    return {
        "source_id": hoja.cell(fila, _INDICES_ENCABEZADO["ID fuente"]).value,
        "source": hoja.cell(fila, _INDICES_ENCABEZADO["Fuente"]).value,
        "url": hoja.cell(fila, _INDICES_ENCABEZADO["Enlace oferta"]).value,
        "company": hoja.cell(fila, _INDICES_ENCABEZADO["Empresa"]).value,
        "title": hoja.cell(fila, _INDICES_ENCABEZADO["Puesto"]).value,
        "location": hoja.cell(fila, _INDICES_ENCABEZADO["Ubicación"]).value,
    }


def _ultima_fila_con_datos(hoja: Any) -> int:
    for fila in range(hoja.max_row, 1, -1):
        if any(hoja.cell(fila, columna).value is not None for columna in range(1, len(_ENCABEZADOS) + 1)):
            return fila
    return 1


def _crear_hoja(wb: Any) -> Any:
    indice = wb.sheetnames.index("Candidaturas") + 1
    hoja = wb.create_sheet(HOJA_OFERTAS, index=indice)
    hoja.freeze_panes = "A2"
    hoja.sheet_view.showGridLines = False

    estilo_base = wb["Candidaturas"]["A1"]
    for columna, encabezado in enumerate(_ENCABEZADOS, start=1):
        celda = hoja.cell(1, columna, encabezado)
        celda._style = copy(estilo_base._style)
        celda.font = copy(estilo_base.font)
        celda.fill = copy(estilo_base.fill)
        celda.border = copy(estilo_base.border)
        celda.alignment = copy(estilo_base.alignment)
        if not celda.fill.fill_type:
            celda.fill = PatternFill("solid", fgColor="17365D")
            celda.font = Font(bold=True, color="FFFFFF")
        alineacion = copy(celda.alignment)
        alineacion.horizontal = "center"
        alineacion.vertical = "center"
        alineacion.wrap_text = True
        celda.alignment = alineacion
        hoja.column_dimensions[celda.column_letter].width = _ANCHO_COLUMNAS[columna - 1]

    hoja.row_dimensions[1].height = 32
    return hoja


def _obtener_hoja_ofertas(wb: Any) -> Any:
    if HOJA_OFERTAS not in wb.sheetnames:
        if any(tabla.displayName == TABLA_OFERTAS for hoja in wb.worksheets for tabla in hoja.tables.values()):
            raise ExportacionExcelError("El nombre de tabla de ofertas ya está utilizado en otra hoja.")
        return _crear_hoja(wb)

    hoja = wb[HOJA_OFERTAS]
    encabezados_actuales = tuple(hoja.cell(1, columna).value for columna in range(1, len(_ENCABEZADOS) + 1))
    encabezados_actuales_anteriores = tuple(
        hoja.cell(1, columna).value for columna in range(1, len(_ENCABEZADOS_ACTUALES_ANTERIORES) + 1)
    )
    encabezados_anteriores = tuple(
        hoja.cell(1, columna).value for columna in range(1, len(_ENCABEZADOS_ANTERIORES) + 1)
    )
    tabla = hoja.tables.get(TABLA_OFERTAS)
    if tabla is None:
        raise ExportacionExcelError("La hoja existente no contiene la tabla de ofertas esperada.")

    if encabezados_actuales_anteriores == _ENCABEZADOS_ACTUALES_ANTERIORES and encabezados_actuales[-1] is None:
        _completar_columna_historica(hoja, tabla, copiar_estado_anterior=False)
    elif encabezados_anteriores == _ENCABEZADOS_ANTERIORES:
        _completar_columna_historica(hoja, tabla, copiar_estado_anterior=True)
    elif encabezados_actuales != _ENCABEZADOS:
        raise ExportacionExcelError("La hoja 'Ofertas detectadas' tiene encabezados incompatibles.")
    return hoja


def _completar_columna_historica(hoja: Any, tabla: Any, *, copiar_estado_anterior: bool) -> None:
    """Añade metadatos nuevos y archiva sin interpretar la antigua columna personal."""
    columna_archivo = len(_ENCABEZADOS)
    if any(hoja.cell(fila, columna_archivo).value is not None for fila in range(1, hoja.max_row + 1)):
        raise ExportacionExcelError("La columna reservada para conservar el estado anterior ya contiene datos.")
    if copiar_estado_anterior:
        for fila in range(1, hoja.max_row + 1):
            origen = hoja.cell(fila, _INDICES_ENCABEZADO["Estado de candidatura"])
            destino = hoja.cell(fila, columna_archivo)
            destino.value = origen.value
            destino._style = copy(origen._style)
            destino.number_format = origen.number_format
            if fila > 1:
                origen.value = None
        hoja.cell(1, _INDICES_ENCABEZADO["Estado de candidatura"], "Estado de candidatura")
        decision_columna = _INDICES_ENCABEZADO["Decisión personal"]
        hoja.cell(1, decision_columna, "Decisión personal")
        hoja.cell(1, decision_columna)._style = copy(
            hoja.cell(1, _INDICES_ENCABEZADO["Estado de candidatura"])._style
        )
        hoja.column_dimensions[hoja.cell(1, decision_columna).column_letter].width = _ANCHO_COLUMNAS[
            decision_columna - 1
        ]
    hoja.cell(1, columna_archivo, _ENCABEZADOS[-1])
    hoja.cell(1, columna_archivo)._style = copy(
        hoja.cell(1, _INDICES_ENCABEZADO["Estado de candidatura"])._style
    )
    hoja.column_dimensions[hoja.cell(1, columna_archivo).column_letter].width = _ANCHO_COLUMNAS[-1]
    from openpyxl.worksheet.table import TableColumn
    tabla.tableColumns = [
        TableColumn(id=indice, name=nombre)
        for indice, nombre in enumerate(_ENCABEZADOS, start=1)
    ]
    ultima_columna = hoja.cell(1, columna_archivo).column_letter
    tabla.ref = f"A1:{ultima_columna}{max(1, _ultima_fila_con_datos(hoja))}"
    tabla.autoFilter = AutoFilter(ref=tabla.ref)


def _escribir_en_fila(hoja: Any, fila: int, valores: dict[str, Any], es_actualizacion: bool) -> int:
    campos_personales_preservados = 0
    for encabezado, valor in valores.items():
        columna = _INDICES_ENCABEZADO[encabezado]
        celda = hoja.cell(fila, columna)
        if valor is _PRESERVAR_CELDA:
            if (
                es_actualizacion
                and encabezado in {"Estado de candidatura", "Notas personales", "Decisión personal"}
                and celda.value not in (None, "")
            ):
                campos_personales_preservados += 1
            continue
        if es_actualizacion and encabezado == "Fecha primera detección" and celda.value is not None:
            continue
        if es_actualizacion and encabezado == "ID fuente" and valor is None and celda.value is not None:
            continue
        if es_actualizacion and encabezado == "Fuente" and valor is None and celda.value is not None:
            continue
        if encabezado in {"Fecha publicación", "Fecha primera detección", "Fecha última detección"}:
            valor = _a_fecha_excel(valor)
            celda.number_format = "dd/mm/yyyy hh:mm"
        celda.value = valor
        if encabezado == "Enlace oferta" and isinstance(valor, str) and valor:
            celda.hyperlink = valor
            celda.style = "Hyperlink"
    return campos_personales_preservados


def _tabla_hoja(hoja: Any) -> Table:
    tabla = hoja.tables.get(TABLA_OFERTAS)
    if tabla is None:
        ultima_columna = hoja.cell(1, len(_ENCABEZADOS)).column_letter
        tabla = Table(displayName=TABLA_OFERTAS, ref=f"A1:{ultima_columna}{max(1, _ultima_fila_con_datos(hoja))}")
        tabla.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        hoja.add_table(tabla)
    ultima_fila = max(_ultima_fila_con_datos(hoja), int(re.search(r"\d+$", tabla.ref.split(":")[-1]).group()))
    ultima_columna = hoja.cell(1, len(_ENCABEZADOS)).column_letter
    tabla.ref = f"A1:{ultima_columna}{ultima_fila}"
    tabla.autoFilter = AutoFilter(ref=tabla.ref)
    return tabla


def _instantanea_hoja(hoja: Any) -> tuple[Any, ...]:
    """Devuelve una vista estructural sin depender de IDs internos de estilos."""

    def atributos_estilo(celda: Any) -> tuple[Any, ...]:
        # Las copias de los modelos públicos contienen los valores reales del
        # estilo (fuente, relleno, bordes, alineación y protección). Los style_id
        # son posiciones de una tabla interna de openpyxl y pueden variar.
        return tuple(
            copy(getattr(celda, atributo))
            for atributo in ("font", "fill", "border", "alignment", "protection")
        )

    celdas = tuple(
        sorted(
            (
                celda.coordinate,
                celda.value,
                celda.data_type,
                atributos_estilo(celda),
                celda.number_format,
                celda.hyperlink.target if celda.hyperlink else None,
            )
            for celda in hoja._cells.values()
            if not isinstance(celda, MergedCell)
        )
    )
    validaciones = tuple(
        sorted(
            (dv.type, str(dv.sqref), dv.formula1, dv.formula2, dv.allow_blank)
            for dv in hoja.data_validations.dataValidation
        )
    )
    formatos_condicionales = tuple(
        sorted(
            (str(rango), tuple((regla.type, tuple(regla.formula or ())) for regla in hoja.conditional_formatting[rango]))
            for rango in hoja.conditional_formatting
        )
    )
    tablas = tuple(
        sorted(
            (
                tabla.displayName,
                tabla.ref,
                tuple(columna.name for columna in tabla.tableColumns),
                tabla.tableStyleInfo.name if tabla.tableStyleInfo else None,
                tabla.autoFilter.ref if tabla.autoFilter else None,
            )
            for tabla in hoja.tables.values()
        )
    )
    filas_ocultas = tuple(
        sorted(
            (
                indice,
                dimension.hidden,
                round(dimension.height, 6)
                if isinstance(dimension.height, float)
                else dimension.height,
            )
            for indice, dimension in hoja.row_dimensions.items()
        )
    )
    columnas_ocultas = tuple(sorted((clave, dimension.hidden, dimension.width) for clave, dimension in hoja.column_dimensions.items()))
    return (
        celdas,
        tuple(sorted(str(rango) for rango in hoja.merged_cells.ranges)),
        hoja.freeze_panes,
        validaciones,
        formatos_condicionales,
        tablas,
        filas_ocultas,
        columnas_ocultas,
        hoja.sheet_state,
        hoja.protection.sheet,
    )


def _crear_backup(ruta: Path) -> Path:
    directorio = _RAIZ_PROYECTO / "backups"
    directorio.mkdir(parents=True, exist_ok=True)
    marca = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    base = f"{ruta.stem}.{marca}{ruta.suffix}.bak"
    destino = directorio / base
    sufijo = 1
    while destino.exists():
        destino = directorio / f"{ruta.stem}.{marca}.{sufijo}{ruta.suffix}.bak"
        sufijo += 1
    shutil.copy2(ruta, destino)
    return destino


def exportar_ofertas_excel(
    ruta_original: str | Path,
    ruta_salida: str | Path,
    resultados_filtrado: dict[str, Any],
) -> dict[str, Any]:
    """Copia o actualiza un libro y exporta los resultados del filtrador.

    Se requiere una ruta de original y otra de salida. Una salida existente es
    la fuente de la siguiente actualización y recibe un backup antes del
    reemplazo. El original nunca se guarda ni se modifica. Devuelve la ruta,
    conteos de filas nuevas/actualizadas y la ubicación del backup si aplica.
    """
    ofertas = _validar_resultados(resultados_filtrado)
    ruta_origen = Path(ruta_original).resolve()
    ruta_destino = Path(ruta_salida).resolve()
    if ruta_origen == ruta_destino:
        raise ExportacionExcelError("El original y la salida deben ser rutas distintas.")
    if ruta_destino.exists() and ruta_destino.is_dir():
        raise ExportacionExcelError("La ruta de salida debe ser un archivo Excel.")
    salida_existente = ruta_destino.is_file()
    ruta_fuente = ruta_destino if salida_existente else ruta_origen
    if not ruta_fuente.is_file():
        raise ExportacionExcelError("No se encontró el libro de Excel de entrada.")

    ruta_destino.parent.mkdir(parents=True, exist_ok=True)
    temporal_dir: str | None = None
    libro = None
    verificacion = None
    try:
        temporal_dir = tempfile.mkdtemp(prefix=".exportar_excel_", dir=ruta_destino.parent)
        ruta_temporal = Path(temporal_dir) / ruta_destino.name
        shutil.copy2(ruta_fuente, ruta_temporal)
        libro = load_workbook(ruta_temporal, data_only=False)
        if any(nombre not in libro.sheetnames for nombre in _HOJAS_ORIGINALES):
            raise ExportacionExcelError("El libro no contiene todas las hojas originales esperadas.")
        if salida_existente and HOJA_OFERTAS not in libro.sheetnames:
            raise ExportacionExcelError("La salida existente no contiene la hoja de ofertas.")
        instantaneas = {
            nombre: _instantanea_hoja(libro[nombre])
            for nombre in _HOJAS_ORIGINALES
        }
        hoja = _obtener_hoja_ofertas(libro)

        nuevas = 0
        actualizadas = 0
        campos_personales_preservados = 0
        for oferta, etiqueta, puntuacion, motivos in ofertas:
            valores = _fila_automatica(oferta, etiqueta, puntuacion, motivos)
            oferta_clave = {
                "source": oferta.get("source"),
                "source_id": oferta.get("source_id"),
                "url": oferta.get("url"),
                "company": oferta.get("company"),
                "title": oferta.get("title"),
                "location": oferta.get("location"),
            }
            fila_existente = None
            ultima = max(hoja.max_row, _ultima_fila_con_datos(hoja))
            for fila in range(2, ultima + 1):
                existente = _fila_existente(hoja, fila)
                if _es_duplicado_confirmado(existente, oferta_clave):
                    fila_existente = fila
                    break
            if fila_existente is None:
                fila_existente = _ultima_fila_con_datos(hoja) + 1
                nuevas += 1
                _escribir_en_fila(hoja, fila_existente, valores, es_actualizacion=False)
                hoja.cell(fila_existente, _INDICES_ENCABEZADO["Estado de candidatura"]).value = None
                hoja.cell(fila_existente, _INDICES_ENCABEZADO["Notas personales"]).value = None
            else:
                actualizadas += 1
                campos_personales_preservados += _escribir_en_fila(
                    hoja, fila_existente, valores, es_actualizacion=True
                )

        tabla = _tabla_hoja(hoja)
        # Comprobar que la tabla declara exactamente las columnas previstas.
        if not tabla.tableColumns or tuple(columna.name for columna in tabla.tableColumns) != _ENCABEZADOS:
            tabla.tableColumns = []
            for indice, nombre in enumerate(_ENCABEZADOS, start=1):
                from openpyxl.worksheet.table import TableColumn
                tabla.tableColumns.append(TableColumn(id=indice, name=nombre))

        libro.save(ruta_temporal)
        libro.close()
        libro = None

        verificacion = load_workbook(ruta_temporal, data_only=False)
        if any(nombre not in verificacion.sheetnames for nombre in (*_HOJAS_ORIGINALES, HOJA_OFERTAS)):
            raise ExportacionExcelError("La verificación no encontró todas las hojas esperadas.")
        for nombre, instantanea in instantaneas.items():
            if _instantanea_hoja(verificacion[nombre]) != instantanea:
                raise ExportacionExcelError(
                    f"La hoja original '{nombre}' cambió durante la exportación; no se reemplazó la salida."
                )
        hoja_verificada = verificacion[HOJA_OFERTAS]
        encabezados_verificados = tuple(
            hoja_verificada.cell(1, columna).value for columna in range(1, len(_ENCABEZADOS) + 1)
        )
        tabla_verificada = hoja_verificada.tables.get(TABLA_OFERTAS)
        if (
            encabezados_verificados != _ENCABEZADOS
            or tabla_verificada is None
            or tabla_verificada.autoFilter is None
            or tabla_verificada.autoFilter.ref != tabla_verificada.ref
            or hoja_verificada.freeze_panes != "A2"
        ):
            raise ExportacionExcelError("La hoja de ofertas no superó la verificación estructural.")
        backup = _crear_backup(ruta_destino) if salida_existente else None
        os.replace(ruta_temporal, ruta_destino)
        return {
            "ruta_salida": ruta_destino,
            "nuevas": nuevas,
            "actualizadas": actualizadas,
            "total_exportadas": max(0, _ultima_fila_con_datos(hoja) - 1),
            "campos_personales_preservados": campos_personales_preservados,
            "backup": backup,
        }
    except ExportacionExcelError:
        raise
    except Exception as error:
        raise ExportacionExcelError(
            "No se pudo exportar el libro Excel; la salida anterior se conservó."
        ) from error
    finally:
        try:
            if verificacion is not None:
                verificacion.close()
        finally:
            try:
                if libro is not None:
                    libro.close()
            finally:
                if temporal_dir is not None:
                    shutil.rmtree(temporal_dir, ignore_errors=True)
