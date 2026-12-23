import io
import json
from fastapi.responses import StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from constants.formateo import formatear_fecha_corta, formatear_ejes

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

COLORES_LETRA = {
    "B": colors.HexColor("#c8f2d4"),
    "N/A": colors.HexColor("#dce1e7"),
    "R": colors.HexColor("#ffe699"),
    "D": colors.HexColor("#ff9e9e"),
    "M": colors.HexColor("#f0a6ff"),
    "H": colors.HexColor("#bdd7ff"),
    "P": colors.HexColor("#bfeff2"),
    "C": colors.HexColor("#d4c4fb"),
}

COLORES_EJES = {
    "Recorrieron": colors.HexColor("#88ff8c"),
    "No recorrieron": colors.HexColor("#ff8888"),
}

import io
import urllib.request
from PIL import Image as PILImage
from reportlab.platypus import Image as RLImage


def _construir_tarjeta_foto(
    foto: dict, max_w: float = 230, max_h: float = 150, styles=None
):
    url = foto.get("url")
    item_nombre = str(foto.get("itemNombre") or "Bandas")
    momento_raw = str(foto.get("momento") or "").strip().lower()
    momento_str = "Salida" if momento_raw == "salida" else "Entrada"

    contenido_imagen = Paragraph("<i>Imagen no disponible</i>", styles["Normal"])

    if url:
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                img_bytes = resp.read()

            pil_img = PILImage.open(io.BytesIO(img_bytes))
            w_orig, h_orig = pil_img.size
            if w_orig > 0 and h_orig > 0:
                escala = min(max_w / w_orig, max_h / h_orig, 1.0)
                ancho_final = w_orig * escala
                alto_final = h_orig * escala
                bio = io.BytesIO(img_bytes)
                contenido_imagen = RLImage(bio, width=ancho_final, height=alto_final)
        except Exception:
            contenido_imagen = Paragraph(
                "<i>No se pudo cargar la foto</i>",
                styles["Normal"],
            )

    descripcion = Paragraph(
        f"<b>Elemento:</b> {item_nombre}<br/><b>Momento:</b> {momento_str}",
        styles["Normal"],
    )

    # Tarjeta vertical: foto arriba, descripción corta debajo
    return [[contenido_imagen], [descripcion]]


def exportar_pdf(
    registro: dict,
    inspeccion_data: any,
    imagen_danos_lista: list | None = None,
    imagen_banda_lista: list | None = None,
):
    if isinstance(imagen_danos_lista, str):
        imagen_danos_lista = json.loads(imagen_danos_lista)
    fotos_danos = imagen_danos_lista or []

    bandas_items = imagen_banda_lista
    if isinstance(bandas_items, str):
        try:
            bandas_items = json.loads(bandas_items)
        except Exception:
            bandas_items = [bandas_items] if bandas_items else []
    elif isinstance(bandas_items, dict):
        bandas_items = [bandas_items]

    primera_banda = (
        bandas_items[0]
        if isinstance(bandas_items, list) and len(bandas_items) > 0
        else None
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    elementos = []

    elementos.append(
        Paragraph(
            f"<b>Reporte de Inspección Folio #{registro['id']}</b>",
            styles["Title"],
        )
    )
    elementos.append(Spacer(1, 10))

    fecha_entrada_str = formatear_fecha_corta(registro.get("creado_en"))
    fecha_salida_str = formatear_fecha_corta(registro.get("editado_en"))
    danos_str = "SÍ" if registro.get("danos") else "NO"
    ejes_str = formatear_ejes(registro.get("ejes"))
    color_ejes = COLORES_EJES.get(ejes_str)
    bandas = registro.get("bandas")
    bandas_extra = (
        registro.get("bandas_extra") if registro.get("bandas_extra") != None else "0"
    )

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
        ["Bandas en ingreso", bandas, "Bandas extra", bandas_extra],
    ]

    estilos_general = [
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f1f5f9")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]

    if color_ejes:
        # Fila 4 = "Recorrido de ejes", Columna 1 = valor ejes_str
        estilos_general.append(("BACKGROUND", (1, 4), (1, 4), color_ejes))
        estilos_general.append(("FONTNAME", (1, 4), (1, 4), "Helvetica-Bold"))

    tabla_general = Table(datos_generales, colWidths=[115, 155, 115, 155])
    tabla_general.setStyle(TableStyle(estilos_general))

    elementos.append(tabla_general)
    elementos.append(Spacer(1, 14))

    elementos.append(
        Paragraph(
            f"<b>Raspado (R) Cortada (C) Hoyo (H) Doblado (D) Parche (P) Bueno (B) Malo (M) No Aplica (N/A)</b>",
            styles["Heading3"],
        )
    )
    elementos.append(Spacer(1, 14))

    # filas_checklist = [["Elemento", "Entrada", "Salida"]]
    for key_sec, titulo_sec, nombres_items in SECCIONES_META:
        filas_checklist = [[titulo_sec, "Entrada", "Salida"]]
        estilos_extra = []

        celdas_sec = (
            inspeccion_data.get(key_sec) if isinstance(inspeccion_data, dict) else []
        )
        if not isinstance(celdas_sec, list):
            celdas_sec = []

        for idx, nombre_item in enumerate(nombres_items):
            fila_pdf = idx + 1  # Fila 0 es el encabezado de sección
            celda = (
                celdas_sec[idx]
                if idx < len(celdas_sec) and isinstance(celdas_sec[idx], dict)
                else {}
            )
            val_entrada = str(celda.get("entrada") or "-").strip()
            val_salida = str(celda.get("salida") or "-").strip()
            filas_checklist.append([nombre_item, val_entrada or "-", val_salida or "-"])

            color_entrada = COLORES_LETRA.get(val_entrada.upper())
            if color_entrada:
                estilos_extra.append(
                    ("BACKGROUND", (1, fila_pdf), (1, fila_pdf), color_entrada)
                )

            color_salida = COLORES_LETRA.get(val_salida.upper())
            if color_salida:
                estilos_extra.append(
                    ("BACKGROUND", (2, fila_pdf), (2, fila_pdf), color_salida)
                )

        tabla_checklist = Table(
            filas_checklist,
            colWidths=[220, 70, 70],
            repeatRows=1,
        )
        tabla_checklist.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("ALIGN", (1, 1), (2, -1), "CENTER"),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f8fafc")],
                    ),
                    *estilos_extra,
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elementos.append(tabla_checklist)
        elementos.append(Spacer(1, 10))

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

    if fotos_danos:
        elementos.append(Spacer(1, 16))
        elementos.append(
            Paragraph("<b>Evidencia fotográfica de daños</b>", styles["Heading2"])
        )
        elementos.append(Spacer(1, 8))

        for key_sec, titulo_sec, nombres_items in SECCIONES_META:
            fotos_sec = [
                f
                for f in fotos_danos
                if isinstance(f, dict) and f.get("seccionKey") == key_sec
            ]
            if not fotos_sec:
                continue

            elementos.append(Paragraph(f"<b>{titulo_sec}</b>", styles["Heading3"]))
            elementos.append(Spacer(1, 6))

            tarjetas = [
                _construir_tarjeta_foto(foto, max_w=235, max_h=145, styles=styles)
                for foto in fotos_sec
            ]

            # Acomodar tarjetas de 2 en 2 por fila
            filas_grid = []
            for i in range(0, len(tarjetas), 2):
                izq = tarjetas[i]
                der = (
                    tarjetas[i + 1]
                    if i + 1 < len(tarjetas)
                    else [[Spacer(1, 1)], [Spacer(1, 1)]]
                )

                # Combinar fila de imagen y fila de descripción en una fila de cuadrícula de 2 columnas
                fila_imgs = [izq[0][0], der[0][0]]
                fila_desc = [izq[1][0], der[1][0]]
                filas_grid.append(fila_imgs)
                filas_grid.append(fila_desc)

            tabla_fotos = Table(filas_grid, colWidths=[265, 265])
            tabla_fotos.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            elementos.append(tabla_fotos)
            elementos.append(Spacer(1, 12))

    if primera_banda:
        if isinstance(primera_banda, str):
            foto_dict = {"url": primera_banda}
        elif isinstance(primera_banda, dict):
            foto_dict = primera_banda
        else:
            foto_dict = {}

        url_banda = foto_dict.get("url")

        if url_banda:
            elementos.append(Spacer(1, 16))
            elementos.append(
                Paragraph("<b>Evidencia fotográfica de bandas</b>", styles["Heading2"])
            )
            elementos.append(Spacer(1, 6))

            tarjeta = _construir_tarjeta_foto(
                foto_dict, max_w=235, max_h=145, styles=styles
            )
            # Misma estructura de 2 columnas que usas en daños (segunda celda vacía)
            fila_imgs = [tarjeta[0][0], Spacer(1, 1)]
            fila_desc = [tarjeta[1][0], Spacer(1, 1)]

            tabla_banda = Table([fila_imgs, fila_desc], colWidths=[265, 265])
            tabla_banda.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            elementos.append(tabla_banda)
            elementos.append(Spacer(1, 12))

    doc.build(elementos)
    buffer.seek(0)

    headers = {
        "Content-Disposition": f'inline; filename="caja_{registro.get("numero_caja")}.pdf"'
    }
    return StreamingResponse(buffer, media_type="application/pdf", headers=headers)
