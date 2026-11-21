# Plan de fine-tuning para clases propias

El MVP usa las 80 clases de COCO. Cuando la cámara vigile algo concreto (cascos,
uniformes, vehículos de la empresa, herramientas, animales), conviene entrenar un
modelo propio. Este documento es la ruta completa, de los datos al `.mlpackage`.

## 0. Cuándo merece la pena

- COCO **no tiene** la clase que te importa (casco, chaleco, placa de matrícula,
  extintor, persona caída).
- COCO la tiene pero **no distingue** lo que necesitas (te vale "person", no
  "persona con uniforme").
- La escena es muy distinta del dataset original (cámara nocturna, ángulo alto,
  infrarrojo): el modelo falla y hay que adaptarlo.

## 1. Recolectar datos (sin trabajo extra)

El supervisor ya guarda cada evento en `evidence/<camara>/<fecha>/<evento>/frame.jpg`.
Eso es un conjunto de datos real, del sitio real, gratis:

- Deja la app corriendo una o dos semanas.
- Recoge mínimo **300–500 imágenes por clase**, en las condiciones reales
  (día, noche, lluvia, con y sin el objeto).
- Añade **negativos**: escenas parecidas sin el objeto, para reducir falsos positivos.

## 2. Etiquetar

Herramientas: [Label Studio](https://labelstud.io) (local, gratis),
[Roboflow](https://roboflow.com) (nube, rápido) o `labelImg`.

Formato: **YOLO** (`clase cx cy w h`, normalizado, una línea por objeto).

Estructura:

```
dataset/
  images/train  images/val
  labels/train  labels/val
  data.yaml
```

`data.yaml`:

```yaml
path: ./dataset
train: images/train
val: images/val
names: {0: casco, 1: chaleco, 2: persona}
```

Reparto: 80 % train / 20 % val, y **por fecha o por escena**, no por frame
consecutivo: si mezclas frames casi idénticos, la validación miente.

## 3. Entrenar (en la RTX 3060)

```powershell
cd C:\yolo iphone
.\.venv\Scripts\python.exe -m ultralytics yolo detect train `
  model=yolov8s.pt data=dataset/data.yaml epochs=100 imgsz=640 batch=16 `
  device=0 patience=25 project=models/runs name=casquitos
```

Notas:

- Empieza con **`yolov8s`** (no `n`): la 3060 lo entrena en un par de horas y gana
  bastante precisión. Si luego no cabe en el A11, se exporta el `n` destilado.
- `batch=16` suele caber en 6 GB a 640 px; si da OOM, baja a 8.
- Mira `results.png`: si `val/box_loss` deja de bajar, para (`patience`).
- Guarda también la matriz de confusión: es lo que dice si confunde clases.

## 4. Exportar a Core ML

En macOS o WSL2 (no en Windows nativo):

```bash
python tools/export_coreml.py --weights models/runs/casquitos/weights/best.pt \
  --imgsz 640 --quantize 16
```

Copiar el `.mlpackage` a `ios/Resources/` o dejar que el workflow de CI lo haga.
La app **no cambia**: detecta las clases que traiga el modelo y las manda con su
nombre al supervisor.

## 5. Ajustar el supervisor a las clases nuevas

En `supervisor/app/reglas.py`:

- `CLASES_ALTO`: las que exigen revisión humana inmediata.
- Añadir ramas por clase con su propio umbral.

Y en el prompt del VLM (`supervisor/app/vlm.py`), mencionar el dominio concreto
para que las descripciones sean útiles.

## 6. Verificar antes de confiar

1. **Matriz de confusión** del entrenamiento: ¿separa las clases que importan?
2. **Prueba ciega en dispositivo**: un video que el modelo no vio, pasado por la app.
3. Medir **precisión y recall por clase** con `yolo detect val`, no solo mAP global.
4. Comparar contra el modelo COCO en la misma escena: si no mejora, no lo adoptes.

## 7. Presupuesto realista

| Etapa | Tiempo | Nota |
|---|---|---|
| Recolección | 1–2 semanas de app corriendo | pasivo |
| Etiquetado | 4–8 h por 500 imágenes | la parte cara, en horas humanas |
| Entrenamiento | 1–3 h | RTX 3060, 100 épocas |
| Exportación y prueba | 1 h | + ciclo de firma |

## Advertencia

Un modelo entrenado con datos de un solo sitio **no generaliza** a otro. Si la
cámara se mueve o cambia la iluminación de forma radical, hay que reentrenar con
muestras nuevas. Y nunca presentes como "detección de X" un modelo cuya matriz de
confusión no hayas mirado.
