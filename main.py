import io
import os
import json
import psycopg
from fastapi import FastAPI, HTTPException, File, UploadFile
import cloudinary
import cloudinary.uploader
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row
from dotenv import load_dotenv
from models import InspeccionCreate, InspeccionUpdate, EliminarImagenPayload
from typing import Optional
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

load_dotenv()

app = FastAPI(title="API Inspección de Cajas")

# Permitir peticiones desde tu app Expo / Android
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # En producción puedes restringirlo si lo deseas
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATABASE_URL = os.getenv("DATABASE_URL")

ZONA_LOCAL = ZoneInfo("America/Mexico_City")


def get_db_connection():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


SECCIONES_META = [
    (
        "frontal",
        "ESTRUCTURA FRONTAL",
        [
            "1.- Gomitas",
            "2.- Manitas (azul y roja)",
            "3.- Mangueras de entrada (azul y roja)",
            "4.- Hembra y base 7 líneas",
            "5.- Paneles",
            "6.- Poste esquinero izquierdo",
            "7.- Poste esquinero derecho",
            "8.- Borda frontal superior",
            "9.- Plafones superior de cuartos",
            "10.- Otros",
        ],
    ),
    (
        "lateral_izq",
        "ESTRUCTURA LATERAL IZQUIERDA",
        [
            "1.- Paneles",
            "2.- Postes",
            "3.- Cejas de Toldo",
            "4.- Borda superior",
            "5.- Borda inferior",
            "6.- Plafon direccional y base",
            "7.- Plafon ABS y cuartos",
            "8.- Otros",
        ],
    ),
    (
        "trasera",
        "ESTRUCTURA TRASERA",
        [
            "1.- Base porta, candado y maroma",
            "2.- Base de bisagras",
            "3.- Bisagras",
            "4.- Estribo y soportes",
            "5.- Plafoneras",
            "6.- Plafones inferiores, direccional y stop",
            "7.- Gancho Tiron (placa, tornillería y chamber)",
            "8.- Otros",
        ],
    ),
    (
        "lateral_der",
        "ESTRUCTURA LATERAL DERECHA",
        [
            "1.- Paneles",
            "2.- Postes",
            "3.- Cejas de Toldo",
            "4.- Borda superior",
            "5.- Borda inferior",
            "6.- Plafon direccional y base",
            "7.- Plafon ABS y cuartos",
            "8.- Otros",
        ],
    ),
    (
        "inferior_sus",
        "ESTRUCTURA INFERIOR Y SUSPENSIÓN",
        [
            "1.- Placa de enganche y perno rey",
            "2.- Manivela y punto de soldadura en tornillo",
            "3.- Loderas y base de loderas",
            "4.- Llantas",
            "5.- Otros",
        ],
    ),
    (
        "servicios",
        "SERVICIOS",
        [
            "1.- Revisión general en frenos (luces/cableado)",
        ],
    ),
]

MESES_ES = {
    1: "ene",
    2: "feb",
    3: "mar",
    4: "abr",
    5: "may",
    6: "jun",
    7: "jul",
    8: "ago",
    9: "sep",
    10: "oct",
    11: "nov",
    12: "dic",
}


def formatear_fecha_corta(valor, incluir_hora: bool = True) -> str:
    if not valor:
        return "-"

    if isinstance(valor, str):
        try:
            dt = datetime.fromisoformat(valor.replace("Z", "+00:00"))
        except ValueError:
            return valor
    elif isinstance(valor, datetime):
        dt = valor
    else:
        return str(valor)

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZONA_LOCAL)
    else:
        dt = dt.astimezone(ZONA_LOCAL)

    mes_str = MESES_ES.get(dt.month, "")
    fecha_base = f"{dt.day:02d}-{mes_str}-{dt.strftime('%y')}"

    if incluir_hora:
        return f"{fecha_base} {dt.strftime('%H:%M')}"
    return fecha_base


def formatear_ejes(valor) -> str:
    if isinstance(valor, bool):
        return "Recorrieron" if valor else "No recorrieron"
    if str(valor).lower() in ("true", "1", "si", "sí"):
        return "Recorrieron"
    return "No recorrieron"


@app.get("/")
def health_check():
    return {"status": "ok", "mensaje": "API de inspecciones activa"}


@app.get("/api/inspecciones/entrada-pendiente")
def verificar_entrada_pendiente(caja: str):
    caja_limpia = (caja or "").strip()
    if not caja_limpia:
        return {"existe": False, "inspeccion": None, "pendientes": []}

    query = """
        SELECT id, numero_caja, creado_en, auditor_yarda, numero_economico
        FROM inspecciones_caja
        WHERE UPPER(TRIM(numero_caja)) = UPPER(%s)
          AND editado_en IS NULL
        ORDER BY creado_en DESC;
    """

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (caja_limpia,))
                pendientes = cur.fetchall() or []

        return {
            "existe": len(pendientes) > 0,
            "inspeccion": pendientes[0] if pendientes else None,
            "pendientes": pendientes,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al consultar BD: {str(e)}")


@app.get("/api/inspecciones")
def listar_inspecciones(
    limite: int = 20,
    caja: Optional[str] = None,
    proveedor: Optional[str] = None,
    turno_inicio: Optional[str] = None,
    turno_fin: Optional[str] = None,
    estado: str = "entradas",
):
    estado_limpio = (estado or "entradas").strip().lower()
    if estado_limpio not in ("entradas", "salidas"):
        raise HTTPException(
            status_code=400, detail="estado debe ser 'entradas' o 'salidas'"
        )

    condiciones = []
    valores = []

    if estado_limpio == "entradas":
        condiciones.append("editado_en IS NULL")
    else:
        condiciones.append("editado_en IS NOT NULL")

    if caja and caja.strip():
        condiciones.append("numero_caja ILIKE %s")
        valores.append(f"{caja.strip()}%")

    if proveedor:
        condiciones.append("linea transportista ILIKE %s")
        valores.append(f"%{proveedor.strip()}%")

    if turno_inicio and turno_inicio.strip():
        try:
            dt_inicio = datetime.fromisoformat(turno_inicio.strip())
        except ValueError:
            raise HTTPException(
                status_code=400, detail="Formato inválido en turno_inicio"
            )
        condiciones.append("creado_en >= %s")
        valores.append(dt_inicio)

    if turno_fin and turno_fin.strip():
        try:
            dt_fin = datetime.fromisoformat(turno_fin.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="Formato inválido en turno_fin")
        condiciones.append("creado_en <= %s")
        valores.append(dt_fin)

    where_sql = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
    orden_sql = "creado_en DESC" if estado_limpio == "entradas" else "editado_en DESC"

    query = f"""
        SELECT *
        FROM inspecciones_caja
        {where_sql}
        ORDER BY {orden_sql}
        LIMIT %s;
    """
    valores.append(limite)

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, tuple(valores))
                return cur.fetchall()
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# 1. Obtener una inspección completa por su ID (incluye el JSONB de los 80 campos)
@app.get("/api/inspecciones/{inspeccion_id}")
def obtener_inspeccion(inspeccion_id: int):
    query = """
        SELECT *
        FROM inspecciones_caja
        WHERE id = %s;
    """
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (inspeccion_id,))
                registro = cur.fetchone()

        if not registro:
            raise HTTPException(status_code=404, detail="Inspección no encontrada")

        return registro
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/inspecciones/{inspeccion_id}/pdf")
def generar_pdf_inspeccion(inspeccion_id: int):
    query = """
        SELECT *
        FROM inspecciones_caja
        WHERE id = %s;
    """

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (inspeccion_id,))
                registro = cur.fetchone()

        if not registro:
            raise HTTPException(status_code=404, detail="Inspección no encontrada")

        if not registro.get("editado_en"):
            raise HTTPException(
                status_code=400,
                detail="La inspección aún no tiene salida registrada.",
            )

        inspeccion_data = registro.get("inspeccion") or {}
        if isinstance(inspeccion_data, str):
            inspeccion_data = json.loads(inspeccion_data)

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=32, bottomMargin=32)
        styles = getSampleStyleSheet()
        elementos = []

        elementos.append(
            Paragraph(
                f"<b>Reporte de Inspección de Caja #{registro['id']}</b>",
                styles["Title"],
            )
        )
        elementos.append(Spacer(1, 10))

        fecha_entrada_str = formatear_fecha_corta(registro.get("creado_en"))
        fecha_salida_str = formatear_fecha_corta(registro.get("editado_en"))
        danos_str = "SÍ" if registro.get("danos") else "NO"
        ejes_str = formatear_ejes(registro.get("ejes"))

        datos_generales = [
            [
                "No. de caja",
                str(registro.get("numero_caja") or "-"),
                "Tipo de caja",
                str(registro.get("tipo") or "-"),
            ],
            [
                "Tracto de entrada",
                str(registro.get("numero_economico") or "-"),
                "Tracto de salida",
                str(registro.get("numero_economico_s") or "-"),
            ],
            [
                "Línea transportista",
                str(registro.get("linea_transportista") or "-"),
                "No. de precinto",
                str(registro.get("numero_precinto") or "-"),
            ],
            [
                "Auditor de entrada",
                str(registro.get("auditor_yarda") or "-"),
                "Auditor de salida",
                str(registro.get("salida_por") or "-"),
            ],
            [
                "Recorrido de ejes",
                ejes_str,
                "Daños",
                danos_str,
            ],
            [
                "Fecha de entrada",
                fecha_entrada_str,
                "Fecha de salida",
                fecha_salida_str,
            ],
        ]

        tabla_general = Table(datos_generales, colWidths=[115, 155, 115, 155])
        tabla_general.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
                    ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f1f5f9")),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elementos.append(tabla_general)
        elementos.append(Spacer(1, 14))

        filas_checklist = [["Sección", "Elemento", "Entrada", "Salida"]]
        for key_sec, titulo_sec, nombres_items in SECCIONES_META:
            celdas_sec = (
                inspeccion_data.get(key_sec)
                if isinstance(inspeccion_data, dict)
                else []
            )
            if not isinstance(celdas_sec, list):
                celdas_sec = []

            for idx, nombre_item in enumerate(nombres_items):
                celda = (
                    celdas_sec[idx]
                    if idx < len(celdas_sec) and isinstance(celdas_sec[idx], dict)
                    else {}
                )
                val_entrada = str(celda.get("entrada") or "-")
                val_salida = str(celda.get("salida") or "-")
                filas_checklist.append(
                    [titulo_sec, nombre_item, val_entrada, val_salida]
                )

        tabla_checklist = Table(
            filas_checklist,
            colWidths=[155, 245, 70, 70],
            repeatRows=1,
        )
        tabla_checklist.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("ALIGN", (2, 1), (3, -1), "CENTER"),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f8fafc")],
                    ),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elementos.append(tabla_checklist)

        if registro.get("comentarios_entrada"):
            elementos.append(Spacer(1, 10))
            elementos.append(
                Paragraph(
                    f"<b>Comentarios de entrada:</b> {registro['comentarios_entrada']}",
                    styles["Normal"],
                )
            )

        if registro.get("comentarios_salida"):
            elementos.append(Spacer(1, 6))
            elementos.append(
                Paragraph(
                    f"<b>Comentarios de salida:</b> {registro['comentarios_salida']}",
                    styles["Normal"],
                )
            )

        doc.build(elementos)
        buffer.seek(0)

        headers = {
            "Content-Disposition": f'inline; filename="inspeccion_{inspeccion_id}.pdf"'
        }
        return StreamingResponse(buffer, media_type="application/pdf", headers=headers)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al generar PDF: {str(e)}")


@app.post("/api/inspecciones", status_code=201)
def crear_inspeccion(data: InspeccionCreate):
    query = """
        INSERT INTO inspecciones_caja (
            linea_transportista,
            numero_caja,
            numero_economico,
            numero_precinto,
            tipo,
            ejes,
            danos,
            auditor_yarda,
            firma_op_e,
            firma_ay_e,
            comentarios_entrada,
            imagen_danos,
            inspeccion
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
        RETURNING id, creado_en;
    """

    queryB = """
        INSERT INTO bitacora(
            evento,
            creado_por
        )
        VALUES (%s, %s)
    """

    # Convertimos el diccionario de Pydantic a texto JSON para PostgreSQL
    inspeccion_json = json.dumps(
        {k: [celda.model_dump() for celda in v] for k, v in data.inspeccion.items()}
    )

    imagen_danos_lista = [
        (
            item.model_dump()
            if hasattr(item, "model_dump")
            else (json.loads(item) if isinstance(item, str) else item)
        )
        for item in (data.imagen_danos or [])
    ]
    imagen_danos_json = json.dumps(imagen_danos_lista, default=str)

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        data.linea_transportista,
                        data.numero_caja,
                        data.numero_economico,
                        data.numero_precinto,
                        data.tipo,
                        data.ejes,
                        data.danos,
                        data.auditor_yarda,
                        data.firma_op_e,
                        data.firma_ay_e,
                        data.comentarios_entrada,
                        imagen_danos_json,
                        inspeccion_json,
                    ),
                )
                nuevo_registro = cur.fetchone()
                cur.execute(
                    queryB,
                    (
                        "ENTRADA",
                        data.auditor_yarda,
                    ),
                )
                conn.commit()

        return {
            "mensaje": "Inspección guardada correctamente",
            "id": nuevo_registro["id"],
            "creado_en": nuevo_registro["creado_en"],
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al guardar en BD: {str(e)}")


import os
from dotenv import load_dotenv
import cloudinary
import cloudinary.uploader
from cloudinary.utils import cloudinary_url

load_dotenv()

# Configuration
cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv(
        "CLOUDINARY_SECRET_KEY"
    ),  # Click 'View API Keys' above to copy your API secret
    secure=True,
)

# Upload an image
upload_result = cloudinary.uploader.upload(
    "https://res.cloudinary.com/demo/image/upload/getting-started/shoes.jpg",
    public_id="shoes",
)
print(upload_result["secure_url"])

# Optimize delivery by resizing and applying auto-format and auto-quality
optimize_url, _ = cloudinary_url("shoes", fetch_format="auto", quality="auto")
print(optimize_url)

# Transform the image: auto-crop to square aspect_ratio
auto_crop_url, _ = cloudinary_url(
    "shoes", width=500, height=500, crop="auto", gravity="auto"
)
print(auto_crop_url)


@app.post("/api/test/upload-dano")
async def subir_foto_prueba(file: UploadFile = File(...)):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="El archivo debe ser una imagen.")

    try:
        resultado = cloudinary.uploader.upload(
            file.file,
            folder="inspecciones_caja/pruebas",
            resource_type="image",
        )
        return {
            "url": resultado.get("secure_url"),
            "public_id": resultado.get("public_id"),
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al subir a Cloudinary: {str(e)}"
        )
    finally:
        await file.close()


@app.post("/api/uploads/dano/eliminar")
def eliminar_foto_cloudinary(payload: EliminarImagenPayload):
    public_id_limpio = (payload.public_id or "").strip()
    if not public_id_limpio:
        raise HTTPException(status_code=400, detail="public_id es requerido.")

    try:
        resultado = cloudinary.uploader.destroy(
            public_id_limpio,
            resource_type="image",
        )
        return {
            "eliminado": resultado.get("result") in ("ok", "not found"),
            "detalle": resultado,
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al eliminar en Cloudinary: {str(e)}"
        )


@app.put("/api/inspecciones/{inspeccion_id}/editar", status_code=200)
def editar_inspeccion(inspeccion_id: int, data: InspeccionCreate):
    query_anterior = """
        SELECT *
        FROM inspecciones_caja
        WHERE id = %s;
    """

    query_update = """
        UPDATE inspecciones_caja
        SET linea_transportista = %s,
            numero_caja = %s,
            numero_economico = %s,
            numero_precinto = %s,
            tipo = %s,
            ejes = %s,
            danos = %s,
            auditor_yarda = %s,
            firma_op_e = %s,
            firma_ay_e = %s,
            comentarios_entrada = %s,
            imagen_danos = %s::jsonb,
            inspeccion = %s::jsonb,
            editado_por = %s
        WHERE id = %s
        RETURNING id;
    """

    query_bitacora = """
        INSERT INTO bitacora (
            evento,
            creado_por,
            estado_anterior
        )
        VALUES (%s, %s, %s::jsonb);
    """

    usuario_edicion = getattr(data, "editado_por", None) or data.editado_por

    # Convertimos el diccionario de Pydantic a texto JSON para PostgreSQL
    inspeccion_json = json.dumps(
        {k: [celda.model_dump() for celda in v] for k, v in data.inspeccion.items()},
        default=str,
    )

    imagen_danos_lista = [
        (
            item.model_dump()
            if hasattr(item, "model_dump")
            else (json.loads(item) if isinstance(item, str) else item)
        )
        for item in (data.imagen_danos or [])
    ]
    imagen_danos_json = json.dumps(imagen_danos_lista, default=str)

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query_anterior, (inspeccion_id,))
                registro_anterior = cur.fetchone()

                if not registro_anterior:
                    raise HTTPException(
                        status_code=404, detail="Inspección no encontrada"
                    )

                estado_anterior_json = json.dumps(dict(registro_anterior), default=str)

                cur.execute(
                    query_update,
                    (
                        data.linea_transportista,
                        data.numero_caja,
                        data.numero_economico,
                        data.numero_precinto,
                        data.tipo,
                        data.ejes,
                        data.danos,
                        data.auditor_yarda,
                        data.firma_op_e,
                        data.firma_ay_e,
                        data.comentarios_entrada,
                        imagen_danos_json,
                        inspeccion_json,
                        usuario_edicion,
                        inspeccion_id,
                    ),
                )
                actualizado = cur.fetchone()

                cur.execute(
                    query_bitacora,
                    (
                        "EDITAR",
                        usuario_edicion,
                        estado_anterior_json,
                    ),
                )

                conn.commit()

        return {"mensaje": "Modificación correcta", "id": actualizado["id"]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/inspecciones/{inspeccion_id}")
def salida_inspeccion(inspeccion_id: int, data: InspeccionUpdate):
    query = """
        UPDATE inspecciones_caja
        SET numero_economico_s = %s,
            comentarios_salida = %s,
            firma_op_s = %s,
            firma_ay_s = %s,
            imagen_danos = %s::jsonb,
            imagen_conductor = %s,
            danos = %s,
            inspeccion = %s::jsonb,
            salida_por = %s,
            editado_en = NOW()
        WHERE id = %s
        RETURNING id;
    """

    queryB = """
        INSERT INTO bitacora(
            evento,
            creado_por
        )
        VALUES (%s, %s)
    """

    inspeccion_json = json.dumps(
        {k: [celda.model_dump() for celda in v] for k, v in data.inspeccion.items()}
    )

    imagen_danos_lista = [
        (
            item.model_dump()
            if hasattr(item, "model_dump")
            else (json.loads(item) if isinstance(item, str) else item)
        )
        for item in (data.imagen_danos or [])
    ]
    imagen_danos_json = json.dumps(imagen_danos_lista, default=str)

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        data.numero_economico_s,
                        data.comentarios_salida,
                        data.firma_op_s,
                        data.firma_ay_s,
                        imagen_danos_json,
                        data.imagen_conductor,
                        data.danos,
                        inspeccion_json,
                        data.salida_por,
                        inspeccion_id,
                    ),
                )
                actualizado = cur.fetchone()
                cur.execute(
                    queryB,
                    ("SALIDA", data.salida_por),
                )
                conn.commit()

        if not actualizado:
            raise HTTPException(status_code=404, detail="Inspección no encontrada")

        return {"mensaje": "Salidas guardadas correctamente", "id": actualizado["id"]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
