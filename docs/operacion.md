# Guía de operación

Para el día a día, una vez instalado todo. La instalación está en
[runbook.md](runbook.md).

## Probar sin cámara (laboratorio)

Una sola orden levanta el stream sintético, el gateway y el supervisor en la misma
máquina:

```powershell
.\tools\laboratorio.ps1
```

Muestra las URLs que hay que poner en la app:

```
Stream para la app : http://<ip>:1985/api/stream.mjpeg?src=test
Supervisor         : http://<ip>:8080
Cámara             : test
```

Verificado: 30 frames JPEG en 3 s (~10 fps). Sirve para comprobar la app completa
—video, detección, overlay, eventos— **sin cámara y sin la PC del supervisor**.
`Ctrl+C` para parar los tres procesos.

## Arranque diario (PC del supervisor)

Dos procesos, en este orden:

```powershell
# 1. El VLM (tarda ~2 s en cargar el modelo)
tools\llama\llama-server.exe `
  -m models\SmolVLM-256M-Q8_0.gguf `
  --mmproj models\mmproj-SmolVLM-256M-Q8_0.gguf `
  -t 3 -c 4096 --jinja --port 9931 --host 127.0.0.1

# 2. El supervisor
cd supervisor
$env:VIGIA_VLM_URL="http://127.0.0.1:9931"
$env:VIGIA_VLM_MODELO="smolvlm-256m"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 1
```

Comprobación rápida: `http://<ip>:8080/api/v1/health` debe decir
`"vlm_disponible": true`. Si dice `false`, todo sigue funcionando con reglas: la
app muestra el riesgo pero no la descripción.

## En el iPhone

1. Abrir **Vigía 8**.
2. Engranaje → elegir **Fuente de video**:
   - **Cámara IP (gateway MJPEG)**: rellenar también la URL del stream MJPEG;
   - **Cámara trasera del iPhone** o **Cámara frontal del iPhone**: no hace falta URL de stream, solo la URL del supervisor.
3. Aplicar. Si eliges la cámara del iPhone, concede el permiso **Cámara** cuando lo pida.
    El indicador debe ponerse verde y aparecer el video.
4. Dejar el teléfono enchufado y con la pantalla encendida: iOS no permite
   capturar video en segundo plano.

### Qué significa cada cosa en pantalla

| Elemento | Significado |
|---|---|
| Punto verde + `en vivo` | el stream llega |
| `x.x fps` | frames por segundo del stream (no de la inferencia) |
| `xxx ms` | lo que tardó la última inferencia en el teléfono |
| Insignia **IA local** | el supervisor respondió y hay VLM; **sin IA** = solo reglas |
| Color del chip de riesgo | verde bajo · amarillo medio · rojo alto |
| Texto pequeño bajo el riesgo | descripción del VLM (si llegó) |
| Aviso naranja | problema concreto: stream caído, iPhone caliente, 0 detecciones |

## Mantenimiento

### Disco

La evidencia se guarda en `evidence/<cámara>/<fecha>/<evento>/`. Por defecto se
conservan **30 días** y se purga al arrancar. Para forzarlo:

```powershell
curl.exe -X POST http://127.0.0.1:8080/api/v1/mantenimiento/purgar
```

Cambiar la retención: `$env:VIGIA_RETENCION_DIAS = "15"` antes de arrancar.

### Cámaras registradas

```powershell
curl.exe http://127.0.0.1:8080/api/v1/camaras
```

Se guardan en `supervisor/data/camaras.json`. La **zona horaria** de la cámara
importa: con ella se decide si es horario nocturno.

### Cuando algo va mal

| Síntoma | Qué mirar |
|---|---|
| Video negro | URL MJPEG; que go2rtc tenga la cámara en `http://<ip>:1984` |
| `0 detecciones` + nombres raros | el HUD muestra las salidas del modelo; el `.mlpackage` no es el esperado |
| Sin descripción nunca | `/api/v1/health` → `vlm_disponible`; logs de llama-server |
| Descripción inútil/telegráfica | el modelo es demasiado pequeño; ver [mediciones](mediciones.md) |
| Se calienta y baja a 2 fps | normal en un A11; subir el intervalo de análisis en Ajustes |
| "sin IA" tras un rato | el WebSocket se reconecta solo; si persiste, reiniciar el supervisor |

## Copias de seguridad

Lo único irreemplazable es:

- `supervisor/data/camaras.json` (configuración de cámaras)
- `evidence/` (si quieres conservar eventos)
- `.env` con las credenciales reales (nunca en el repositorio)

El resto se regenera: el modelo se descarga, el `.ipa` se recompila.

## Actualizar la app

```powershell
git add -A ; git commit -m "cambios" ; git push
.\tools\gh\bin\gh.exe run watch
.\tools\gh\bin\gh.exe run download -n vigia8-ipa -D .\out
# firmar de nuevo con Sideloadly (conserva los datos si el bundle id no cambia)
```
