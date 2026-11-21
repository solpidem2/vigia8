"""Servicio supervisor de Vigía 8.

Recibe eventos del iPhone, responde de inmediato con las reglas deterministas y
enriquece la descripción con un VLM local en diferido (ADR 0002).

Ejecución:
    uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 1
"""

from __future__ import annotations

import asyncio
import io
import re
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from zoneinfo import ZoneInfo

from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from PIL import Image

from .almacen import Almacen, huella, preparar_imagen
from .calidad import descripcion_util
from .config import Config
from .esquema import Analisis, MetaEvento, RespuestaEvento
from .reglas import evaluar
from .registro import ZONA_POR_DEFECTO, RegistroCamaras
from .vlm import ClienteVLM

ARRANQUE = time.time()


def _a_hora_local(meta: MetaEvento, zona: str) -> MetaEvento:
    """Convierte `ts_dispositivo` a la zona de la cámara, si viene con zona."""
    momento = meta.ts_dispositivo
    if momento is None or momento.tzinfo is None:
        return meta
    try:
        local = momento.astimezone(ZoneInfo(zona))
    except Exception:
        return meta
    return meta.model_copy(update={"ts_dispositivo": local})


def _respuesta(
    meta: MetaEvento,
    analisis: Analisis,
    fuente: str,
    latencia_ms: int,
    modelo: str,
    pendiente: bool = False,
    avisos: list[str] | None = None,
) -> RespuestaEvento:
    # Con fuente "reglas" ningún modelo evaluó el frame: la confianza del
    # detector no es una confianza del VLM y no debe presentarse como tal.
    confianza = 0.0 if fuente == "reglas" else analisis.confianza
    return RespuestaEvento(
        evento_id=meta.evento_id,
        descripcion=analisis.descripcion,
        riesgo=analisis.riesgo,
        motivo=analisis.motivo,
        accion_sugerida=analisis.accion_sugerida,
        confianza_modelo=confianza,
        fuente=fuente,  # type: ignore[arg-type]
        latencia_ms=latencia_ms,
        modelo=modelo,
        pendiente=pendiente,
        avisos=avisos or [],
    )


class Supervisor:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.cola: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=cfg.cola_max)
        self.semaforo = asyncio.Semaphore(1)
        self.cliente = ClienteVLM(cfg)
        self.almacen = Almacen(cfg)
        self.conexiones: set[WebSocket] = set()
        self.camaras = RegistroCamaras(cfg.dir_datos)
        self._tarea: asyncio.Task[None] | None = None
        self.contadores = {"eventos": 0, "vlm": 0, "reglas": 0, "cache": 0}

    async def iniciar(self) -> None:
        purgadas = self.almacen.purgar()
        if purgadas:
            print(f"[supervisor] evidencia purgada: {purgadas} días antiguos")
        self._tarea = asyncio.create_task(self._bucle(), name="supervisor-vlm")

    async def detener(self) -> None:
        if self._tarea:
            self._tarea.cancel()
            try:
                await self._tarea
            except asyncio.CancelledError:
                pass
        await self.cliente.cerrar()

    # ------------------------------------------------------------------ cola
    async def _bucle(self) -> None:
        while True:
            trabajo = await self.cola.get()
            try:
                await self._procesar(trabajo)
            except Exception as exc:  # nunca dejamos morir al worker
                futuro: asyncio.Future = trabajo["futuro"]
                if not futuro.done():
                    futuro.set_result(None)
                print(f"[supervisor] error procesando {trabajo['meta'].evento_id}: {exc!r}")
            finally:
                self.cola.task_done()

    async def _procesar(self, trabajo: dict[str, Any]) -> None:
        meta: MetaEvento = trabajo["meta"]
        jpeg: bytes = trabajo["jpeg"]
        reglas: Analisis = trabajo["reglas"]
        inicio: float = trabajo["inicio"]
        futuro: asyncio.Future = trabajo["futuro"]
        clave: str = trabajo["clave"]

        analisis: Analisis | None = self.almacen.cache_leer(clave)
        fuente = "vlm"
        if analisis is not None:
            self.contadores["cache"] += 1
        else:
            async with self.semaforo:
                analisis = await self.cliente.analizar(jpeg, meta)
            if analisis is None:
                analisis = reglas
                fuente = "reglas"
                self.contadores["reglas"] += 1
            else:
                self.contadores["vlm"] += 1
                self.almacen.cache_escribir(clave, analisis)

        latencia = int((time.perf_counter() - inicio) * 1000)
        avisos: list[str] = []
        if fuente == "reglas":
            avisos.append("vlm_no_disponible")
        elif not descripcion_util(analisis.descripcion, meta.clase):
            # Modelos pequeños devuelven JSON válido pero sin contenido útil.
            avisos.append("descripcion_pobre")

        salida = _respuesta(
            meta, analisis, fuente, latencia, self.cfg.vlm_modelo, avisos=avisos
        )
        self.contadores["eventos"] += 1

        try:
            self.almacen.guardar(meta, jpeg, analisis, fuente)
        except OSError as exc:
            print(f"[supervisor] no se pudo guardar evidencia: {exc!r}")

        await self._difundir({"tipo": "enriquecido", **salida.model_dump()})

        if not futuro.done():
            futuro.set_result(salida)

    # ------------------------------------------------------------ websocket
    async def _difundir(self, mensaje: dict[str, Any]) -> None:
        for conexion in list(self.conexiones):
            try:
                await conexion.send_json(mensaje)
            except Exception:
                self.conexiones.discard(conexion)


CFG = Config.cargar()


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI) -> AsyncIterator[None]:
    supervisor = Supervisor(CFG)
    await supervisor.iniciar()
    app.state.sup = supervisor
    try:
        yield
    finally:
        await supervisor.detener()


app = FastAPI(
    title="Vigía 8 — supervisor",
    version="0.1.0",
    description="Análisis semántico de eventos de cámara con VLM local.",
    lifespan=ciclo_de_vida,
)


def _sup() -> Supervisor:
    return app.state.sup


@app.get("/")
async def raiz() -> dict[str, Any]:
    return {
        "servicio": "vigia8-supervisor",
        "version": app.version,
        "protocolo": "/api/v1/eventos",
    }


@app.get("/api/v1/health")
async def salud() -> dict[str, Any]:
    sup = _sup()
    return {
        "estado": "ok",
        "modelo": CFG.vlm_modelo,
        "vlm_disponible": await sup.cliente.saludable(),
        "cola": sup.cola.qsize(),
        "cola_max": CFG.cola_max,
        "eventos": sup.contadores,
        "espacio_libre_gb": sup.almacen.espacio_libre_gb(),
        "uptime_s": int(time.time() - ARRANQUE),
    }


@app.post("/api/v1/camaras", status_code=201)
async def registrar_camara(datos: dict[str, Any]) -> dict[str, Any]:
    try:
        entrada = _sup().camaras.registrar(datos)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"camara_id": entrada["camara_id"], "creada": True}


@app.get("/api/v1/camaras")
async def listar_camaras() -> list[dict[str, Any]]:
    return _sup().camaras.todos()


@app.post("/api/v1/mantenimiento/purgar")
async def purgar_evidencia() -> dict[str, Any]:
    borradas = _sup().almacen.purgar()
    return {"dias_purgados": borradas, "retencion_dias": CFG.retencion_dias}


@app.post("/api/v1/eventos", response_model=RespuestaEvento)
async def recibir_evento(
    meta: str = Form(..., description="JSON de MetaEvento"),
    frame: UploadFile = File(..., description="JPEG del evento"),
) -> RespuestaEvento:
    sup = _sup()

    try:
        datos_meta = MetaEvento.model_validate_json(meta)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"meta inválida: {exc}") from exc

    zona = sup.camaras.zona(datos_meta.camara_id)
    datos_meta = _a_hora_local(datos_meta, zona)

    crudo = await frame.read()
    if not crudo:
        raise HTTPException(status_code=422, detail="frame vacío")
    if len(crudo) > 3 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="frame mayor de 3 MB")

    try:
        with Image.open(io.BytesIO(crudo)) as imagen:
            imagen.verify()
    except Exception as exc:
        raise HTTPException(status_code=415, detail="el frame no es una imagen válida") from exc

    reglas = evaluar(datos_meta)
    inicio = time.perf_counter()

    # Saturación: respondemos rápido en vez de encolar sin límite.
    if sup.cola.full():
        return _respuesta(
            datos_meta,
            reglas,
            "reglas",
            0,
            CFG.vlm_modelo,
            pendiente=True,
            avisos=["cola_llena", "vlm_pendiente"],
        )

    jpeg = preparar_imagen(crudo, CFG.imagen_max_lado)
    clave = huella(jpeg)

    bucle = asyncio.get_running_loop()
    futuro: asyncio.Future = bucle.create_future()
    sup.cola.put_nowait(
        {
            "meta": datos_meta,
            "jpeg": jpeg,
            "reglas": reglas,
            "inicio": inicio,
            "futuro": futuro,
            "clave": clave,
        }
    )

    try:
        resultado = await asyncio.wait_for(
            asyncio.shield(futuro), timeout=CFG.espera_app_s
        )
    except asyncio.TimeoutError:
        resultado = None

    if resultado is None:
        # La app no espera más: devolvemos reglas y el enriquecido llegará por WS.
        latencia = int((time.perf_counter() - inicio) * 1000)
        return _respuesta(
            datos_meta,
            reglas,
            "reglas",
            latencia,
            CFG.vlm_modelo,
            pendiente=True,
            avisos=["vlm_pendiente"],
        )

    return resultado  # type: ignore[return-value]


_PATRON_ID = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")


def _validar_id(valor: str, campo: str) -> str:
    """Evita que un `evento_id` con "../" escriba fuera de la carpeta de evidencia."""
    if not _PATRON_ID.match(valor) or valor in {".", ".."}:
        raise HTTPException(status_code=422, detail=f"{campo} inválido")
    return valor


@app.post("/api/v1/evidencia/{evento_id}")
async def subir_evidencia(
    evento_id: str,
    camara_id: str = Query(..., description="Identificador de la cámara"),
    clip: UploadFile | None = File(None, description="Clip MP4 del evento"),
    frames: list[UploadFile] | None = File(None, description="Frames JPEG adicionales"),
) -> dict[str, Any]:
    _validar_id(evento_id, "evento_id")
    _validar_id(camara_id, "camara_id")

    if clip is None and not frames:
        raise HTTPException(status_code=422, detail="envía 'clip' o 'frames'")

    sup = _sup()
    guardados: list[str] = []

    if clip is not None:
        datos = await clip.read()
        if not datos:
            raise HTTPException(status_code=422, detail="clip vacío")
        if len(datos) > 50 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="clip mayor de 50 MB")
        ruta = sup.almacen.guardar_clip(camara_id, evento_id, datos)
        guardados.append(ruta.name)

    for indice, frame in enumerate(frames or []):
        datos = await frame.read()
        if not datos:
            continue
        if len(datos) > 3 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="frame mayor de 3 MB")
        ruta = sup.almacen.guardar_frame_extra(camara_id, evento_id, indice, datos)
        guardados.append(ruta.name)

    return {"guardada": True, "evento_id": evento_id, "archivos": guardados}


@app.websocket("/ws/alertas")
async def alertas(websocket: WebSocket) -> None:
    await websocket.accept()
    sup = _sup()
    sup.conexiones.add(websocket)
    try:
        while True:
            # El cliente no manda nada útil; esto solo detecta la desconexión.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        sup.conexiones.discard(websocket)
