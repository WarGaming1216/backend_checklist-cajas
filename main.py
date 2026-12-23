import os
import math
import json
import logging
import psycopg
import cloudinary
import cloudinary.uploader
from fastapi import Query
from fastapi import FastAPI, HTTPException, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row
from dotenv import load_dotenv
from models import (
    InspeccionCreate,
    InspeccionUpdate,
    EliminarImagenPayload,
    Login,
    Register,
    Forgot,
    ActualizarBandas,
)
from typing import Optional
from datetime import datetime
from auth.auth_utils import verificar_secreto, hashear_secreto
from export.pdf import exportar_pdf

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

# Cloudinary configuration
cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_SECRET_KEY"),
    secure=True,
)

DATABASE_URL = os.getenv("DATABASE_URL")

logger = logging.getLogger(__name__)


def get_db_connection():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


@app.get("/")
def health_check():
    return {"status": "ok", "mensaje": "API de inspecciones activa"}


@app.get("/api/bitacora")
def revisar_bitacora(
    pagina: int = Query(1, ge=1),
    limite: int = Query(20, ge=1, le=20),
):
    limite_seguro = max(1, min(limite, 20))
    offset = (pagina - 1) * limite_seguro

    query_total = """
        SELECT COUNT(*) AS total
        FROM bitacora;
    """

    query_items = """
        SELECT *
        FROM bitacora
        ORDER BY creado_el DESC, id DESC
        LIMIT %s OFFSET %s;
    """

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query_total)
                fila_total = cur.fetchone()
                total = (
                    fila_total["total"]
                    if isinstance(fila_total, dict)
                    else fila_total[0]
                )

                cur.execute(query_items, (limite_seguro, offset))
                items = cur.fetchall()

        total_paginas = math.ceil(total / limite_seguro) if total > 0 else 1

        return {
            "items": items,
            "pagina": pagina,
            "limite": limite_seguro,
            "total": total,
            "total_paginas": total_paginas,
            "tiene_anterior": pagina > 1,
            "tiene_siguiente": pagina < total_paginas,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/bitacora/bandas")
def bitacora_bandas(
    pagina: int = Query(1, ge=1),
    limite: int = Query(20, ge=1, le=20),
    linea: Optional[str] = None,
):
    limite_seguro = max(1, min(limite, 20))
    offset = (pagina - 1) * limite_seguro

    condiciones = []
    valores = []

    if linea:
        condiciones.append("nombre = %s")
        valores.append(f"{linea.strip()}")

    where_sql = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""

    query_total = f"""
        SELECT COUNT(*) AS total
        FROM lineas_transportistas
        {where_sql};
    """

    query = f"""
        SELECT *
        FROM lineas_transportistas
        {where_sql}
        ORDER BY modificado_el DESC, id DESC
        LIMIT %s OFFSET %s;
    """

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query_total, tuple(valores))
                fila_total = cur.fetchone()
                total = (
                    fila_total["total"]
                    if isinstance(fila_total, dict)
                    else fila_total[0]
                )

                cur.execute(
                    query,
                    (*valores, limite_seguro, offset),
                )
                items = cur.fetchall()
        total_paginas = math.ceil(total / limite_seguro) if total > 0 else 1

        return {
            "items": items,
            "pagina": pagina,
            "limite": limite_seguro,
            "total": total,
            "total_paginas": total_paginas,
            "tiene_anterior": pagina > 1,
            "tiene_siguiente": pagina < total_paginas,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/bitacora/bandas")
def actualizar_bandas(data: ActualizarBandas):
    query_prev = """
        SELECT bandas
        FROM lineas_transportistas
        WHERE nombre = %s
        ORDER BY modificado_el DESC, id DESC
        LIMIT 1
    """

    query_insert = """
        INSERT INTO lineas_transportistas (nombre, bandas, operacion, num_caja)
        VALUES (%s, %s, '', 'ACTUALIZADO')
        RETURNING id
    """

    query_bitacora = """
        INSERT INTO bitacora (evento, creado_por, estado_anterior)
        VALUES (%s, %s, %s::jsonb)
    """

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                # 1. Leer estado anterior ANTES de insertar
                cur.execute(query_prev, (data.nombre,))
                fila_prev = cur.fetchone()

                if fila_prev is None:
                    bandas_anterior = None
                elif isinstance(fila_prev, dict):
                    bandas_anterior = fila_prev.get("bandas")
                else:
                    bandas_anterior = fila_prev[0]

                # 2. Insertar nuevo registro
                cur.execute(query_insert, (data.nombre, data.bandas))
                nuevo = cur.fetchone()
                nuevo_id = nuevo["id"] if isinstance(nuevo, dict) else nuevo[0]

                # 3. Guardar snapshot JSONB en bitácora
                estado_anterior_json = json.dumps(
                    {"bandas": bandas_anterior}, default=str
                )
                cur.execute(
                    query_bitacora,
                    ("ACTUALIZACIÓN", "prueba", estado_anterior_json),
                )

            conn.commit()

        return {"message": "Actualización exitosa", "id": nuevo_id}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "Error en POST /api/bitacora/bandas para nombre=%s bandas=%s",
            data.nombre,
            data.bandas,
        )
        detalle = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
        raise HTTPException(
            status_code=500,
            detail=f"Error al actualizar bandas: {detalle}",
        )


@app.get("/api/inspecciones/entrada-pendiente")
def verificar_entrada_pendiente(caja: str):
    caja_limpia = (caja or "").strip()
    if not caja_limpia:
        return {"existe": False, "inspeccion": None, "pendientes": []}

    query = """
        SELECT id, numero_caja, creado_en, auditor_yarda, numero_economico
        FROM inspecciones_caja
        WHERE UPPER(TRIM(numero_caja)) = UPPER(%s)
          AND salida_en IS NULL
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
        condiciones.append("salida_en IS NULL")
    else:
        condiciones.append("salida_en IS NOT NULL")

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
    orden_sql = "creado_en DESC" if estado_limpio == "entradas" else "salida_en DESC"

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

        raw_danos = registro.get("imagen_danos") or []
        if isinstance(raw_danos, str):
            raw_danos = json.loads(raw_danos)

        imagen_danos_lista = [
            (
                item.model_dump()
                if hasattr(item, "model_dump")
                else (json.loads(item) if isinstance(item, str) else item)
            )
            for item in raw_danos
        ]

        raw_bandas = registro.get("foto_banda") or []
        if isinstance(raw_bandas, str):
            raw_bandas = json.loads(raw_bandas)

        imagen_banda_lista = [
            (
                item.model_dump()
                if hasattr(item, "model_dump")
                else (json.loads(item) if isinstance(item, str) else item)
            )
            for item in raw_bandas
        ]

        inspeccion_data = registro.get("inspeccion") or {}
        if isinstance(inspeccion_data, str):
            inspeccion_data = json.loads(inspeccion_data)

        return exportar_pdf(
            registro, inspeccion_data, imagen_danos_lista, imagen_banda_lista
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al generar PDF: {str(e)}")


@app.post("/api/inspecciones", status_code=201)
def crear_inspeccion(data: InspeccionCreate):
    bandas_extra = data.bandas_extra or 0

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
            inspeccion,
            foto_banda,
            bandas,
            bandas_extra
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
        RETURNING id, creado_en;
    """

    query_bitacora = """
        INSERT INTO bitacora (evento, creado_por)
        VALUES (%s, %s);
    """

    query_ultima_banda = """
        SELECT bandas
        FROM lineas_transportistas
        WHERE nombre = %s
        ORDER BY modificado_el DESC, id DESC
        LIMIT 1
    """

    query_mov_banda = """
        INSERT INTO lineas_transportistas (nombre, bandas, operacion, num_caja)
        VALUES (%s, %s, %s, %s);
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

    bandas_lista = [
        (
            item.model_dump()
            if hasattr(item, "model_dump")
            else (json.loads(item) if isinstance(item, str) else item)
        )
        for item in (data.fotoBanda or [])
    ]
    foto_bandas_json = json.dumps(bandas_lista, default=str)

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
                        foto_bandas_json,
                        data.bandas,
                        data.bandas_extra,
                    ),
                )
                nuevo_registro = cur.fetchone()

                # Determinar movimiento de bandas (excluyente con if / elif)
                delta_bandas = None
                operacion = None

                if bandas_extra > 0:
                    delta_bandas = bandas_extra
                    operacion = "+"
                elif data.bandas < 2:
                    delta_bandas = -(2 - data.bandas)
                    operacion = "-"

                if operacion is not None:
                    cur.execute(query_ultima_banda, (data.linea_transportista,))
                    fila_banda = cur.fetchone()

                    if fila_banda is None:
                        bandas_prev = 0
                    elif isinstance(fila_banda, dict):
                        bandas_prev = int(fila_banda["bandas"] or 0)
                    else:
                        bandas_prev = int(fila_banda[0] or 0)

                    bandas_res = bandas_prev + delta_bandas

                    cur.execute(
                        query_mov_banda,
                        (
                            data.linea_transportista,
                            bandas_res,
                            operacion,
                            data.numero_caja,
                        ),
                    )

                cur.execute(query_bitacora, ("ENTRADA", data.auditor_yarda))
                conn.commit()

        nuevo_id = (
            nuevo_registro["id"]
            if isinstance(nuevo_registro, dict)
            else nuevo_registro[0]
        )
        creado_en = (
            nuevo_registro["creado_en"]
            if isinstance(nuevo_registro, dict)
            else nuevo_registro[1]
        )

        return {
            "mensaje": "Inspección guardada correctamente",
            "id": nuevo_id,
            "creado_en": creado_en,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al guardar en BD: {str(e)}")


@app.get("/api/auth/usuarios")
def listar_usuarios():
    query = """
        SELECT id, nombre, username, rol, modulos
        FROM usuarios
        ORDER BY id ASC;
    """

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                return cur.fetchall()
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al obtener valores de la BD: {str(e)}"
        )


@app.post("/api/auth/generar_hash")
def generar_hash(password: str):
    hash = hashear_secreto(password)
    return hash


@app.post("/api/auth/login")
def login_usuario(payload: Login):
    usuario_limpio = (payload.username or "").strip()
    if not usuario_limpio or not payload.password:
        raise HTTPException(status_code=400, detail="Usuario y contraseña requeridos.")

    query = """
        SELECT id, username, nombre, password_hash, activo
        FROM usuarios
        WHERE LOWER(TRIM(username)) = LOWER(%s)
        LIMIT 1;
    """

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, (usuario_limpio,))
                user = cur.fetchone()

        if not user or not user.get("activo"):
            raise HTTPException(status_code=401, detail="Credenciales inválidas.")

        if not verificar_secreto(payload.password, user.get("password_hash", "")):
            raise HTTPException(status_code=401, detail="Credenciales inválidas.")

        return {
            "id": user["id"],
            "username": user["username"],
            "nombre": user["nombre"],
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al iniciar sesión: {str(e)}"
        )


@app.post("/api/auth/register")
def registrar_usuario(payload: Register):
    user_limpio = (payload.username or "").strip()
    nombre_limpio = (payload.nombre or "").strip()
    if not user_limpio or not payload.password:
        raise HTTPException(status_code=400, detail="Usuario y contraseña requeridos.")

    hash = hashear_secreto(payload.password)

    query = """
        INSERT INTO
        usuarios(nombre, username, password_hash, rol, modulos, creado_por)
        VALUES(%s, %s, %s, %s, %s::jsonb, %s)
        RETURNING id, nombre, username, rol, modulos, creado_por
    """

    modulos_list = [
        (
            item.model_dump()
            if hasattr(item, "model_dump")
            else (json.loads(item) if isinstance(item, str) else item)
        )
        for item in (payload.modulos or [])
    ]

    modulos_json = json.dumps(modulos_list, default=str)

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    query,
                    (
                        nombre_limpio,
                        user_limpio,
                        hash,
                        payload.rol,
                        modulos_json,
                        payload.creado_por,
                    ),
                )
                usuario = cur.fetchone()
                conn.commit()
        return usuario
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error al registrar usuario: {str(e)}"
        )


@app.post("/api/auth/reset")
def reiniciar_contrasena(payload: Forgot):
    if not payload.password or len(payload.password.strip()) < 4:
        raise HTTPException(
            status_code=400,
            detail="La contraseña debe tener al menos 4 caracteres.",
        )

    password_hash = hashear_secreto(payload.password.strip())

    consulta_reseteo = """
        SELECT id, reseteo
        FROM usuarios
        WHERE id = %s;
    """

    actualizar_password = """
        UPDATE usuarios
        SET password_hash = %s,
            reseteo = FALSE
        WHERE id = %s
          AND reseteo = TRUE
        RETURNING id;
    """

    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(consulta_reseteo, (payload.id,))
                user = cur.fetchone()

                if not user:
                    raise HTTPException(
                        status_code=404,
                        detail="Usuario no encontrado.",
                    )

                if not user.get("reseteo"):
                    raise HTTPException(
                        status_code=403,
                        detail="Ese usuario no está autorizado a cambiar contraseña.",
                    )

                cur.execute(actualizar_password, (password_hash, payload.id))
                actualizado = cur.fetchone()

                if not actualizado:
                    raise HTTPException(
                        status_code=400,
                        detail="No fue posible actualizar la contraseña.",
                    )

                conn.commit()

        return {
            "mensaje": "Contraseña actualizada correctamente.",
            "id": actualizado["id"],
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error en el reinicio de contraseña: {str(e)}",
        )


@app.post("/api/cloudinary/upload-dano")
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
            editado_por = %s,
            editado_en = now()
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

    usuario_edicion = getattr(data, "editado_por", None) or data.auditor_yarda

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
            bandas = %s::jsonb,
            imagen_conductor = %s,
            danos = %s,
            inspeccion = %s::jsonb,
            salida_por = %s,
            salida_en = NOW()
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
