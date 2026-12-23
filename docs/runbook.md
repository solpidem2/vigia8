# Runbook — de cero a la app corriendo en el iPhone 8

## 0. Requisitos

| Pieza | Dónde | Qué hace |
|---|---|---|
| Cámara IP | LAN, H.264, IP fija | fuente de video |
| go2rtc | PC o mini-servidor en la LAN | RTSP → MJPEG/WebRTC |
| Supervisor | PC i5 | VLM local, reglas, evidencia |
| GitHub (repo público) | nube | compila el `.ipa` y exporta Core ML |
| Sideloadly + iTunes/iCloud web | PC Windows | firma e instala en el iPhone 8 |

## 1. Gateway (go2rtc)

```powershell
# Descargar el binario de windows_amd64 de github.com/AlexxIT/go2rtc/releases
# Editar tools\go2rtc.yaml con la URL RTSP real
.\go2rtc.exe -config tools\go2rtc.yaml
```

Comprobar en el navegador: `http://<ip>:1984` → debe listar la cámara y mostrar imagen.
El endpoint que usa la app es:

```
http://<ip>:1984/api/stream.mjpeg?src=cam01
```

**Requisito de la cámara:** H.264. Si solo entrega H.265, usar el substream H.264
o activar la línea de transcodificación del `go2rtc.yaml`.

### Probar el gateway sin cámara (verificado)

Sirve para comprobar toda la cadena de video antes de tener la cámara conectada:

```powershell
# Terminal 1: MJPEG sintético
.\supervisor\.venv\Scripts\python.exe tools\mock_mjpeg.py --puerto 8099

# Terminal 2: go2rtc apuntando al mock
.\tools\go2rtc.exe -config tools\go2rtc.test.yaml

# Terminal 3: comprobar que el endpoint entrega frames
curl.exe -s --max-time 4 -o $env:TEMP\probe.bin "http://127.0.0.1:1985/api/stream.mjpeg?src=test"
```

Resultado esperado (medido con go2rtc 1.9.15): **~10 fps**, unos 70 KB por frame,
cabecera `--frame` + `Content-Type: image/jpeg`. Si el archivo crece y contiene
marcadores `FF D8`, el camino de video está sano.

Sustituye en `go2rtc.test.yaml` la fuente `http://127.0.0.1:8099/stream.mjpeg` por la
URL RTSP real y el mismo comando prueba la cámara.

### Probar el camino RTSP (verificado)

Sin cámara, encadenando dos instancias: la primera publica el stream sintético por
su servidor RTSP y la segunda lo consume **por RTSP**, igual que hará con la cámara.

```powershell
# Terminal 1: MJPEG sintético
.\supervisor\.venv\Scripts\python.exe tools\mock_mjpeg.py --puerto 8099

# Terminal 2: A — toma el MJPEG y lo publica por RTSP en :8554
.\tools\go2rtc.exe -config tools\go2rtc.test.yaml

# Terminal 3: B — consume rtsp://127.0.0.1:8554/test y sirve MJPEG en :1986
.\tools\go2rtc.exe -config tools\go2rtc.rtsp.yaml

# Terminal 4: comprobar
curl.exe -s --max-time 5 -o $env:TEMP\rtsp.bin "http://127.0.0.1:1986/api/stream.mjpeg?src=test"
```

Resultado medido: **357 843 bytes y 49 frames JPEG en 5 s** (~10 fps, sin pérdidas).
Ese es el transporte que usará la cámara; lo único que falta probar es el handshake
con el modelo concreto (usuario, clave y ruta del stream).


## 2. Supervisor

```powershell
cd supervisor
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 1
```

Probar: `http://<ip>:8080/api/v1/health`.

El VLM es opcional al principio: sin él, todo funciona con reglas y `fuente: "reglas"`.
Para levantarlo (llama.cpp + modelo GGUF) sigue
[supervisor/README.md](../supervisor/README.md#2-levantar-el-vlm-proceso-aparte).

> Los `.gguf` **no se versionan**: son 266 MB. Si `models/` está vacío, hay que
> descargarlos otra vez con los comandos de ese README (~30 min a 150 KB/s).

## 3. Modelo Core ML

No se puede exportar en Windows. Dos caminos:

- **CI (recomendado):** el workflow `.github/workflows/ios.yml` exporta y publica el
  `.mlpackage` como artefacto.
- **WSL2:** `pip install "ultralytics[export-coreml]"` y luego
  `python tools/export_coreml.py --weights models/yolov8n.pt --imgsz 640 --quantize 16`.

Colocar el resultado en `ios/Resources/yolov8n.mlpackage` para una compilación local.

## 4. Compilar

La primera vez hay que autenticarse y crear el repositorio:

```powershell
.\tools\gh\bin\gh.exe auth login          # GitHub.com → HTTPS → navegador
.\tools\publicar.ps1                      # crea el repo público y lanza el build
```

Después, cada iteración:

```powershell
git add . ; git commit -m "..." ; git push
.\tools\gh\bin\gh.exe run watch
.\tools\gh\bin\gh.exe run download -n vigia8-ipa -D .\out
```

Si el workflow falla, revisar que `IPHONEOS_DEPLOYMENT_TARGET=16.0` y
`SWIFT_VERSION=5.0` siguen puestos.

## 5. Instalar en el iPhone 8

1. Instalar **iTunes** e **iCloud** de Apple (no las versiones de Microsoft Store).
2. Instalar **Sideloadly**.
3. iPhone: Ajustes → Privacidad y seguridad → **Modo de desarrollador** → activar y reiniciar.
4. Conectar por USB y pulsar **Confiar**.
5. Arrastrar `Vigia8.ipa` a Sideloadly, escribir el Apple ID, Start.
6. iPhone: Ajustes → General → VPN y gestión de dispositivos → **Confiar** en el perfil.
7. Abrir la app y en el engranaje elegir la **Fuente de video**: cámara IP (con la URL MJPEG) o cámara trasera/frontal del iPhone (solo necesita la URL del supervisor). Con la cámara del iPhone concede el permiso de Cámara al aplicar.

Caduca a los **7 días** con Apple ID gratuito. Se vuelve a firmar con Sideloadly
(mantiene los datos porque el bundle id no cambia).

## 6. Diagnóstico rápido

| Síntoma | Causa probable |
|---|---|
| "Unable to Install" | deployment target > 16.7, perfil caducado o 3 apps ya instaladas |
| "Untrusted Developer" | falta confiar el perfil en Ajustes |
| Video negro | URL MJPEG mal escrita, o cámara en H.265 |
| Sin red local | falta `NSLocalNetworkUsageDescription` o ATS bloquea `http://` |
| "sin IA" en el HUD | el supervisor no responde o el VLM no está levantado |
| 2-4 fps | thermal throttling: subir el intervalo o bajar a 416 px |
| No aparece el modelo | el `.mlpackage` no llegó a `ios/Resources/` antes de `xcodegen` |
