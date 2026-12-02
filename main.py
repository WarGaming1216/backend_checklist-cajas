import os
import json
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from models import InspeccionCreate
from typing import Optional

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

def get_db_connection():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)

@app.get("/")
def health_check():
    return {"status": "ok", "mensaje": "API de inspecciones activa"}

@app.post("/api/inspecciones", status_code=201)
def crear_inspeccion(data: InspeccionCreate):
    query = """
        INSERT INTO inspecciones_caja (
            linea_transportista,
            numero_caja,
            numero_economico,
            tipo,
            ejes,
            auditor_yarda,
            comentarios_entrada,
            comentarios_salida,
            danos,
            imagen_danos,
            imagen_conductor,
            inspeccion
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
        RETURNING id, creado_en;
    """

    # Convertimos el diccionario de Pydantic a texto JSON para PostgreSQL
    inspeccion_json = json.dumps(
        {k: [celda.model_dump() for celda in v] for k, v in data.inspeccion.items()}
    )

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        data.linea_transportista,
                        data.numero_caja,
                        data.numero_economico,
                        data.tipo,
                        data.ejes,
                        data.auditor_yarda,
                        data.comentarios_entrada,
                        data.comentarios_salida,
                        data.danos,
                        data.imagen_danos,
                        data.imagen_conductor,
                        inspeccion_json,
                    ),
                )
                nuevo_registro = cur.fetchone()
                conn.commit()

        return {
            "mensaje": "Inspección guardada correctamente",
            "id": nuevo_registro["id"],
            "creado_en": nuevo_registro["creado_en"],
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al guardar en BD: {str(e)}")

@app.get("/api/inspecciones")
def listar_inspecciones(limite: int = 20, caja: Optional[str] = None):
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                if caja and caja.strip():
                    query = """
                        SELECT id, linea_transportista, numero_caja, numero_economico,
                               tipo, ejes, auditor_yarda, creado_en, editado_en, danos
                        FROM inspecciones_caja
                        WHERE numero_caja ILIKE %s
                        ORDER BY creado_en DESC
                        LIMIT %s;
                    """
                    cur.execute(query, (f"%{caja.strip()}%", limite))
                else:
                    query = """
                        SELECT id, linea_transportista, numero_caja, numero_economico,
                               tipo, ejes, auditor_yarda, creado_en, editado_en, danos
                        FROM inspecciones_caja
                        ORDER BY creado_en DESC
                        LIMIT %s;
                    """
                    cur.execute(query, (limite,))

                return cur.fetchall()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

from models import InspeccionCreate, InspeccionUpdate

# 1. Obtener una inspección completa por su ID (incluye el JSONB de los 80 campos)
@app.get("/api/inspecciones/{inspeccion_id}")
def obtener_inspeccion(inspeccion_id: int):
    query = """
        SELECT id, linea_transportista, numero_caja, numero_economico,
               tipo, ejes, auditor_yarda, comentarios_entrada,
               comentarios_salida, danos, imagen_danos, imagen_conductor,
               inspeccion, creado_en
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


# 2. Actualizar la inspección (para guardar las SALIDAS)
@app.put("/api/inspecciones/{inspeccion_id}")
def actualizar_inspeccion(inspeccion_id: int, data: InspeccionUpdate):
    query = """
        UPDATE inspecciones_caja
        SET comentarios_salida = %s,
            inspeccion = %s::jsonb,
            editado_en = NOW(),
            danos = %s
        WHERE id = %s
        RETURNING id;
    """
    inspeccion_json = json.dumps(
        {k: [celda.model_dump() for celda in v] for k, v in data.inspeccion.items()}
    )

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        data.comentarios_salida,
                        inspeccion_json,
                        data.danos,
                        inspeccion_id,
                    ),
                )
                actualizado = cur.fetchone()
                conn.commit()

        if not actualizado:
            raise HTTPException(status_code=404, detail="Inspección no encontrada")

        return {"mensaje": "Salidas guardadas correctamente", "id": actualizado["id"]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
