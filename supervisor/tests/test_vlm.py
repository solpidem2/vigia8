"""Pruebas de la ruta del VLM contra un llama-server falso.

No hace falta un modelo real: se comprueba el contrato HTTP, el parseo, la
tolerancia a texto alrededor del JSON y el fallback cuando no hay servidor.
"""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from app.config import Config
from app.esquema import MetaEvento
from app.vlm import ClienteVLM, _validar

ANALISIS = {
    "descripcion": "Una persona camina hacia la puerta con una mochila.",
    "riesgo": "bajo",
    "motivo": "Actividad normal en zona permitida.",
    "accion_sugerida": "Ninguna",
    "confianza": 0.71,
}


class _Manejador(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # silencio en las pruebas
        pass

    def do_GET(self) -> None:  # /health
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def do_POST(self) -> None:
        largo = int(self.headers.get("Content-Length", 0) or 0)
        if largo:
            self.rfile.read(largo)
        contenido = self.server.contenido  # type: ignore[attr-defined]
        cuerpo = json.dumps(
            {"choices": [{"message": {"content": contenido}}]}
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


class ServidorFalso:
    def __init__(self) -> None:
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Manejador)
        self.servidor.contenido = json.dumps(ANALISIS)  # type: ignore[attr-defined]
        self.hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}"

    def __enter__(self) -> "ServidorFalso":
        self.hilo.start()
        return self

    def __exit__(self, *_) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()
        self.hilo.join(timeout=3)


def config_con(url: str, carpeta: Path) -> Config:
    return Config(
        host="127.0.0.1",
        puerto=0,
        vlm_url=url,
        vlm_modelo="modelo-de-prueba",
        espera_app_s=8.0,
        espera_vlm_s=5.0,
        cola_max=8,
        dir_evidencia=carpeta,
        dir_cache=carpeta,
        ttl_cache_h=24.0,
        imagen_max_lado=448,
    )


def meta() -> MetaEvento:
    return MetaEvento(
        evento_id="evt_vlm_0001",
        camara_id="cam01",
        clase="person",
        confianza=0.82,
        bbox_norm=[0.4, 0.2, 0.6, 0.65],
        detecciones_en_frame=1,
    )


class PruebasVLM(unittest.IsolatedAsyncioTestCase):
    async def test_respuesta_valida(self) -> None:
        with ServidorFalso() as falso, TemporaryDirectory() as tmp:
            cliente = ClienteVLM(config_con(falso.url, Path(tmp)))
            try:
                self.assertTrue(await cliente.saludable())
                analisis = await cliente.analizar(b"\xff\xd8fake\xff\xd9", meta())
                self.assertIsNotNone(analisis)
                assert analisis is not None
                self.assertEqual(analisis.riesgo, "bajo")
                self.assertIn("persona", analisis.descripcion)
                self.assertAlmostEqual(analisis.confianza, 0.71)
            finally:
                await cliente.cerrar()

    async def test_json_entre_markdown(self) -> None:
        with ServidorFalso() as falso, TemporaryDirectory() as tmp:
            falso.servidor.contenido = (  # type: ignore[attr-defined]
                "Claro:\n```json\n" + json.dumps(ANALISIS) + "\n```\n"
            )
            cliente = ClienteVLM(config_con(falso.url, Path(tmp)))
            try:
                analisis = await cliente.analizar(b"x", meta())
                self.assertIsNotNone(analisis)
            finally:
                await cliente.cerrar()

    async def test_respuesta_invalida(self) -> None:
        with ServidorFalso() as falso, TemporaryDirectory() as tmp:
            falso.servidor.contenido = "no tengo ni idea"  # type: ignore[attr-defined]
            cliente = ClienteVLM(config_con(falso.url, Path(tmp)))
            try:
                self.assertIsNone(await cliente.analizar(b"x", meta()))
            finally:
                await cliente.cerrar()

    async def test_sin_servidor(self) -> None:
        with TemporaryDirectory() as tmp:
            # Puerto cerrado: la conexión se rechaza de inmediato.
            cliente = ClienteVLM(config_con("http://127.0.0.1:1", Path(tmp)))
            try:
                self.assertFalse(await cliente.saludable())
                self.assertIsNone(await cliente.analizar(b"x", meta()))
            finally:
                await cliente.cerrar()


class PruebasValidacion(unittest.TestCase):
    def test_json_directo(self) -> None:
        self.assertIsNotNone(_validar(json.dumps(ANALISIS)))

    def test_json_con_basura(self) -> None:
        self.assertIsNotNone(_validar("xxx " + json.dumps(ANALISIS) + " yyy"))

    def test_campo_faltante(self) -> None:
        incompleto = {"descripcion": "algo pasa aquí", "riesgo": "bajo"}
        self.assertIsNone(_validar(json.dumps(incompleto)))

    def test_riesgo_invalido(self) -> None:
        malo = {**ANALISIS, "riesgo": "catastrofico"}
        self.assertIsNone(_validar(json.dumps(malo)))

    def test_texto_vacio(self) -> None:
        self.assertIsNone(_validar(""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
