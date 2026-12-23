from pydantic import BaseModel, Field
from typing import Dict, List, Optional


class CeldaForm(BaseModel):
    entrada: str = Field(..., max_length=5)
    salida: str = Field(..., max_length=5)


class Modulos(BaseModel):
    nombre: str


class FotoUnica(BaseModel):
    url: str
    public_id: Optional[str] = None
    cantidadBandas: Optional[int] = None


class FotoDanoItem(FotoUnica):
    seccionKey: Optional[str] = None
    itemNombre: Optional[str] = None
    momento: Optional[str] = None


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
    imagen_danos: list[FotoDanoItem | str] = []
    inspeccion: Dict[str, List[CeldaForm]]
    editado_por: Optional[str] = ""
    fotoBanda: list[FotoUnica | str] = []
    bandas: int
    bandas_extra: Optional[int] = 0


class InspeccionUpdate(BaseModel):
    numero_economico_s: str
    comentarios_salida: Optional[str] = ""
    firma_op_s: Optional[str] = None
    firma_ay_s: Optional[str] = None
    imagen_danos: list[FotoDanoItem | str] = []
    bandas: list[FotoUnica | str] = []
    imagen_conductor: Optional[str] = None
    danos: bool = False
    inspeccion: Dict[str, List[CeldaForm]]
    salida_por: str


class EliminarImagenPayload(BaseModel):
    public_id: str


class Login(BaseModel):
    username: str
    password: str


class Register(Login):
    rol: str
    modulos: list[Modulos]
    creado_por: str


class Forgot(BaseModel):
    id: int
    password: str


class ActualizarBandas(BaseModel):
    nombre: str
    bandas: int
