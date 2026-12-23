# ADR 0004 — Detección con `MLModel` directo, no con Vision

- **Fecha:** 2026-11-20
- **Estado:** aceptada
- **Sustituye parcialmente:** ADR 0003 (que asumía `VNCoreMLRequest`).

## Contexto

Verificado en el código de exportación de Ultralytics
(`ultralytics/utils/export/coreml.py`, `pipeline_coreml()`): al exportar con
`nms=True`, el `.mlpackage` no es un modelo simple, sino un **pipeline Core ML**
con:

| Entrada | Tipo |
|---|---|
| `image` | ImageType RGB, 640×640, escala 1/255 |
| `iouThreshold` | Double |
| `confidenceThreshold` | Double |

| Salida | Forma | Significado |
|---|---|---|
| `confidence` | `(N, clases)` | caja × clase, ya con NMS aplicado |
| `coordinates` | `(N, 4)` | `x, y, ancho, alto` **normalizados al lienzo de entrada** |

**Corrección tras ejecutar el CI (2026-12-23):** el `.mlpackage` real
(Ultralytics 8.4.254 + coremltools 9.0) devuelve las salidas como **arrays 2D**
`(N, 80)` y `(N, 4)`, con dimensión de cajas dinámica `(0..-1)`. El código
original asumía 3D `(1, N, 80)` y habría descartado todas las detecciones sin
error visible. Ahora el decodificador acepta ambas formas.

`VNCoreMLRequest` solo rellena la imagen: no hay forma de pasar los dos umbrales,
y la documentación del propio exportador los declara como entradas del pipeline.
Además Vision solo crea `VNRecognizedObjectObservation` para modelos con metadatos
concretos, que este pipeline no garantiza.

## Decisión

Se usa `MLModel.prediction(from:)` con un `MLDictionaryFeatureProvider` explícito:

1. La imagen se **letterboxea a 640×640** con relleno gris 114 (el del
   entrenamiento), en un `CVPixelBuffer` BGRA construido con `CGContext`.
2. Se pasan `confidenceThreshold` e `iouThreshold` como `MLFeatureValue`.
3. Se leen `confidence` y `coordinates` como `MLMultiArray`, se toma el argmax por
   caja y se descarta lo que no llega al umbral.
4. **Se deshace el letterbox**: píxeles del lienzo → restar relleno → dividir por
   la escala → normalizar por el tamaño original.
5. Los nombres de clase se extraen del metadata `creatorDefined` que escribe
   Ultralytics (`{0: 'person', ...}`).

`computeUnits = .cpuAndNeuralEngine` y NMS ya viene en el grafo: no se reimplementa.

## Consecuencias

- El código depende del contrato exacto del exportador. Si una versión futura
  cambia los nombres de salida, se detectará: el HUD muestra las salidas reales
  del modelo cuando no hay detecciones.
- Se paga una conversión `CGImage → CVPixelBuffer` por frame (~2-4 ms en A11),
  aceptable frente a los 90-180 ms de inferencia.
- Al no usar Vision, no hay `VNRecognizedObjectObservation` con etiquetas ya
  resueltas: las clases salen del metadata del modelo.
- Si el modelo se exportara **sin** `nms=True`, las salidas serían otras y la app
  no detectaría nada (mostraría el diagnóstico con los nombres reales).

## Verificación pendiente

- En el dispositivo: comprobar que `N` (número de cajas tras NMS) es coherente y
  que las cajas se dibujan en el objeto correcto, especialmente con video 16:9
  (caso en que el letterbox importa).
