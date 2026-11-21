# ADR 0003 — Video y modelo en el iPhone 8

- **Fecha:** 2026-11-20
- **Estado:** aceptada
- **Contexto:** el iPhone 8 llega a iOS 16.7 y su A11 rinde muy por debajo de un
  A14/A15. Hay tres librerías de video con problemas y el modelo debe caber en
  2 GB de RAM.

## Decisión

1. **Un gateway go2rtc en la LAN como único punto de entrada al video.** La app
   habla **WHEP (WebRTC/H.264)**; el decodificado lo hace VideoToolbox por
   hardware y llega como `CVPixelBuffer`. Sin librerías de códecs en la app.
2. **La cámara debe emitir H.264.** iOS 16 no negocia H.265 por WebRTC (requiere
   Safari 18 / iOS 18). Si la cámara solo da H.265, go2rtc transcodifica o se usa
   el substream H.264. **Prerrequisito de configuración, no de código.**
3. **YOLOv8n en FP16 (`quantize=16`), no INT8.** En el A11 el INT8 solo reduce el
   tamaño: Core ML lo descomprime a FP16 al cargar. Geekbench ML en iPhone 8:
   27,3 IPS F32 / 24,7 F16 / 21,8 I8 → INT8 es **más lento**.
4. **`nms=True` en el export**: el grafo incluye NMS y entrega `confidence` (N,80)
   y `coordinates` (N,4) en **centro-x, centro-y, ancho, alto normalizados 0–1**
   respecto del input. Hay que escalar a píxeles y deshacer el letterbox.
5. **`.cpuAndNeuralEngine`, nunca `.all`**: la GPU está ocupada con el preview y
   añade jitter.
6. **MobileVLCKit solo como modo degradado**, fuera del target principal por
   tamaño (251 MB el tarball; +40–70 MB al `.ipa`) y licencia LGPLv2.1.

## Consecuencias

- Se descarta **ffmpeg-kit** (retirado en abril de 2025, binarios iOS eliminados;
  el fork mantenido es solo Android) y **GStreamer** (303 MB y build cerbero).
- **`AVPlayer` no sirve**: AVFoundation no implementa RTSP.
- Presupuesto de rendimiento: **8–10 FPS efectivos**, detector cada 2–3 frames con
  mailbox de 1, overlay a 10 Hz. 640 px FP16 ≈ 90–180 ms/frame; 416 px ≈ 40–80 ms.
- Memoria: `CVPixelBufferPool`, sin `UIImage` por frame, `autoreleasepool`,
  footprint < 300 MB para no rozar el jetsam de 2 GB.
- Térmica: vigilar `ProcessInfo.thermalState`; a partir de `.serious`, bajar
  cadencia o `imgsz`.

## Riesgos abiertos

| Riesgo | Mitigación |
|---|---|
| Cámara en H.265 y sin substream H.264 | configuración de la cámara + transcodificación en go2rtc |
| A11 por debajo de tiempo real | medir con Core ML Performance Report; plan B 416 px y detector cada 3 frames |
| Jetsam en 2 GB | pools y presupuesto de memoria duro |
| CocoaPods trunk read-only (2-dic-2026) | SPM + XcodeGen, versiones pinneadas |
