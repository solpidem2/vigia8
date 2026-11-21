"""Cliente HTTP del VLM que corre en llama-server (llama.cpp, multimodal).

El modelo vive en otro proceso: aquí solo se habla HTTP. Si algo falla, se
devuelve None y el servicio cae a las reglas deterministas.
"""

from __future__ import annotations

import base64
import json
import re
import time

import httpx

from .config import Config
from .esquema import Analisis, MetaEvento

PROMPT_SISTEMA = """\
Eres el supervisor de una cámara de seguridad. Recibes UN frame y los metadatos
del detector (clase, confianza, caja). Devuelve SOLO un objeto JSON, sin markdown
y sin explicaciones, con estas claves exactas:

{"descripcion": string, "riesgo": "bajo"|"medio"|"alto", "motivo": string,
 "accion_sugerida": string, "confianza": number}

Reglas:
- descripcion: 1 frase en español, entre 8 y 25 palabras; qué se ve, cuántas
  personas, qué hacen y objetos relevantes. NO repitas solo la clase detectada:
  describe la escena.
- riesgo: bajo = actividad normal en zona permitida; medio = presencia no
  identificada, merodeo u objeto abandonado; alto = forcejeo, intrusión, caída,
  arma o persona en el suelo.
- motivo: 1 frase, máximo 20 palabras, basada SOLO en lo visible.
- accion_sugerida: "Ninguna" o una acción corta (avisar, revisar grabación, llamar).
- confianza: 0.0-1.0 según nitidez y certeza; si la imagen es oscura o borrosa,
  usa como máximo 0.4.
- Si no distingues algo, dilo; no inventes identidades ni matrículas.
- Responde siempre en español.
"""

_PATRON_JSON = re.compile(r"\{.*\}", re.S)


class ClienteVLM:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._cliente = httpx.AsyncClient(
            base_url=cfg.vlm_url.rstrip("/"),
            timeout=httpx.Timeout(cfg.espera_vlm_s, connect=1.5),
        )
        # Tras un fallo de conexión no reintentamos durante un rato: con un solo
        # worker, cada intento contra un VLM caído retrasa la cola entera.
        self._silencio_hasta = 0.0

    async def cerrar(self) -> None:
        await self._cliente.aclose()

    async def saludable(self) -> bool:
        try:
            r = await self._cliente.get("/health", timeout=2.0)
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def analizar(self, jpeg: bytes, meta: MetaEvento) -> Analisis | None:
        """Pide la descripción al VLM. None si no hay respuesta usable."""
        if time.monotonic() < self._silencio_hasta:
            return None
        contexto = {
            "clase_detectada": meta.clase,
            "confianza_detector": round(meta.confianza, 3),
            "caja_normalizada": meta.bbox_norm,
            "objetos_en_frame": meta.detecciones_en_frame,
            "riesgo_preliminar": meta.riesgo_preliminar,
        }
        b64 = base64.b64encode(jpeg).decode("ascii")
        cuerpo = {
            "model": self.cfg.vlm_modelo,
            "temperature": 0.0,
            # Holgado: si el modelo "piensa" antes de responder, con 160 tokens se
            # queda sin presupuesto y devuelve contenido vacío (observado en pruebas).
            "max_tokens": 256,
            # Los modelos con cadena de pensamiento (Qwen3, etc.) se saltan el
            # razonamiento si el servidor soporta el parámetro; si no, se ignora.
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [
                {"role": "system", "content": PROMPT_SISTEMA},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Metadatos del detector: "
                            + json.dumps(contexto, ensure_ascii=False)
                            + "\nAnaliza el frame.",
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                        },
                    ],
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "analisis",
                    "strict": True,
                    "schema": Analisis.model_json_schema(),
                },
            },
        }

        try:
            respuesta = await self._cliente.post("/v1/chat/completions", json=cuerpo)
            if respuesta.status_code == 400:
                # Servidores sin soporte de json_schema: reintento sin el formato.
                alternativo = {k: v for k, v in cuerpo.items() if k != "response_format"}
                respuesta = await self._cliente.post(
                    "/v1/chat/completions", json=alternativo
                )
            respuesta.raise_for_status()
            datos = respuesta.json()
            texto = datos["choices"][0]["message"]["content"]
        except httpx.HTTPError:
            # Sin servidor: silencio temporal para no penalizar cada evento.
            self._silencio_hasta = time.monotonic() + 20.0
            return None
        except (KeyError, IndexError, ValueError):
            return None

        return _validar(texto)


def _validar(texto: str) -> Analisis | None:
    """Escalera de degradación: JSON directo -> recorte -> None."""
    if not isinstance(texto, str):
        return None
    for candidato in (texto.strip(), _recortar(texto)):
        if not candidato:
            continue
        try:
            return Analisis.model_validate_json(candidato)
        except ValueError:
            continue
    return None


def _recortar(texto: str) -> str | None:
    coincide = _PATRON_JSON.search(texto)
    return coincide.group(0) if coincide else None
