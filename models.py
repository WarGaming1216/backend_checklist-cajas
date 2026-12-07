from pydantic import BaseModel, Field
from typing import Dict, List, Optional


class CeldaForm(BaseModel):
    entrada: str = Field(..., max_length=5)
    salida: str = Field(..., max_length=5)


class InspeccionCreate(BaseModel):
    linea_transportista: str
    numero_caja: str
    numero_economico: str
    numero_precinto: str
    tipo: str = Field(..., max_length=3)
    ejes: bool = True
    danos: bool = False
    auditor_yarda: str
    comentarios_entrada: Optional[str] = ""
    firma_op_e: Optional[str] = None
    firma_ay_e: Optional[str] = None
    imagen_danos: List[str] = []
    inspeccion: Dict[str, List[CeldaForm]]
    editado_por: Optional[str] = ""


class InspeccionUpdate(BaseModel):
    numero_economico_s: str
    comentarios_salida: Optional[str] = ""
    firma_op_s: Optional[str] = None
    firma_ay_s: Optional[str] = None
    imagen_conductor: Optional[str] = None
    danos: bool = False
    imagen_danos: Optional[List[str]] = None
    inspeccion: Dict[str, List[CeldaForm]]
    salida_por: str
