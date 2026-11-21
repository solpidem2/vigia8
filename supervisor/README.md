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

Descarga un `llama-server` con soporte multimodal (build oficial de llama.cpp):

```powershell
llama-server.exe -hf ggml-org/Qwen2-VL-2B-Instruct-GGUF:Q4_K_M `
  -t 3 --prio 1 -c 4096 -np 1 --no-mmproj-offload `
  --image-max-tokens 256 --jinja --port 9931 --alias vlm
```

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
