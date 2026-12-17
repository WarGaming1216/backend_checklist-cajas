from datetime import datetime
from zoneinfo import ZoneInfo

ZONA_LOCAL = ZoneInfo("America/Mexico_City")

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
