# Supervisor (PC i5)

Servicio FastAPI que recibe eventos del iPhone, responde al instante con reglas
deterministas y enriquece la descripción con un VLM local en diferido.
Decisiones: [ADR 0002](../docs/adr/0002-supervisor-local.md) · Contrato:
[protocolo](../docs/protocolo.md).

## 1. Instalar dependencias

```powershell
cd supervisor
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 2. Levantar el VLM (proceso aparte)

Descarga llama.cpp (build `win-cpu-x64` de los releases de `ggml-org/llama.cpp`) y
descomprímelo en `tools/llama/`.

Descarga el modelo y el proyector multimodal directamente de Hugging Face —es más
fiable que `-hf`, que puede quedarse colgado sin mostrar progreso:

```powershell
$base = 'https://huggingface.co/ggml-org/SmolVLM-256M-Instruct-GGUF/resolve/main'
curl.exe -L -C - -o models\SmolVLM-256M-Q8_0.gguf "$base/SmolVLM-256M-Instruct-Q8_0.gguf"
curl.exe -L -C - -o models\mmproj-SmolVLM-256M-Q8_0.gguf "$base/mmproj-SmolVLM-256M-Instruct-Q8_0.gguf"
```

Arranque con los dos archivos explícitos:

```powershell
tools\llama\llama-server.exe `
  -m models\SmolVLM-256M-Q8_0.gguf `
  --mmproj models\mmproj-SmolVLM-256M-Q8_0.gguf `
  -t 3 -c 4096 --jinja --port 9931 --host 127.0.0.1
```

`-t 3` deja un núcleo libre para el supervisor (ADR 0002). Comprueba que responde y
que detecta visión: `curl http://127.0.0.1:9931/props` debe incluir
`"vision": true`.

## 3. Levantar el supervisor

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8080 --workers 1
```

## 4. Comprobar

```powershell
curl.exe http://127.0.0.1:8080/api/v1/health
```

Debe decir `"vlm_disponible": true`. Si dice `false`, el servicio sigue
funcionando con reglas: la app simplemente no recibe descripción enriquecida.

## 5. Probar un evento a mano

```powershell
curl.exe -X POST http://127.0.0.1:8080/api/v1/eventos `
  -F 'meta={"evento_id":"evt_prueba_1","camara_id":"cam01","clase":"person","confianza":0.82,"bbox_norm":[0.4,0.2,0.6,0.8],"detecciones_en_frame":1}' `
  -F "frame=@..\samples\frame.jpg"
```

## Sin VLM disponible

El servicio arranca igual: `fuente` será `"reglas"` y `pendiente` puede venir en
`true`. La evidencia se guarda siempre en `evidence/<camara>/<fecha>/<evento_id>/`.
