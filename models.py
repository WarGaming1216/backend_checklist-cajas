from pydantic import BaseModel, Field
from typing import Dict, List, Optional

class CeldaForm(BaseModel):
    entrada: str = Field(..., max_length=5)
    salida: str = Field(..., max_length=5)

class InspeccionCreate(BaseModel):
    linea_transportista: str
    numero_caja: str
    numero_economico: str
    tipo: str = Field(..., max_length=3)
    ejes: bool = True
    auditor_yarda: str
    comentarios_entrada: Optional[str] = ""
    comentarios_salida: Optional[str] = ""
    danos: bool = False
    imagen_danos: List[str] = []
    imagen_conductor: Optional[str] = None
    # Valida que inspeccion sea un diccionario con las secciones y listas de entrada/salida
    inspeccion: Dict[str, List[CeldaForm]]

class InspeccionUpdate(BaseModel):
    comentarios_salida: Optional[str] = ""
    danos: bool = False
    imagen_danos: Optional[List[str]] = None
    inspeccion: Dict[str, List[CeldaForm]]
