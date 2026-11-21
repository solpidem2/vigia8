# ADR 0001 — Compilar y firmar iOS sin Mac

- **Fecha:** 2026-11-20
- **Estado:** aceptada
- **Contexto:** el desarrollo ocurre en Windows 11 sin Xcode ni cuenta de Apple
  Developer. El destino es un iPhone 8 con iOS 16.7.x.

## Decisión

1. **Build en GitHub Actions, repositorio público** (runner `macos-latest`, sin
   coste, minutos ilimitados en repos públicos). Produce un **`.ipa` sin firmar**
   como artefacto.
2. **Firma e instalación en Windows con Sideloadly** (Apple ID gratuito) durante
   las primeras iteraciones; migrar a **SideStore** cuando el ciclo de 7 días
   empiece a molestar.
3. **Conversión Core ML en el mismo job macOS** (Ultralytics no exporta Core ML en
   Windows; en Linux x86-64 también funciona, pero así se hace todo en un paso).
4. **Cuenta de pago (99 USD/año)** solo cuando duela la caducidad semanal o se
   necesite TestFlight/multicast.

## Consecuencias

- **Obligatorio** `IPHONEOS_DEPLOYMENT_TARGET=16.0`: si el proyecto hereda 26.x
  del SDK actual, la instalación falla en el iPhone 8.
- **Swift 5 language mode**, no Swift 6, para evitar errores de concurrencia
  estricta en un primer MVP.
- La app **no podrá** usar push notifications, App Groups, multicast/mDNS ni
  `increased-memory-limit` con firma gratuita. Por eso: cámara por **IP fija**, sin
  descubrimiento Bonjour; alertas por WebSocket en primer plano, no APNs.
- El `.ipa` caduca cada 7 días → runbook de re-firma documentado en
  `docs/runbook.md`.
- Memoria limitada a lo estándar en un A11 con 2 GB: modelo `yolov8n` en FP16/INT8,
  640 px o menos.

## Alternativas descartadas

| Opción | Por qué no |
|---|---|
| Xcode Cloud / TestFlight | exige cuenta de 99 USD |
| Codemagic / Bitrise | válidos, pero 500 min/mes y otra cuenta que mantener |
| MacinCloud / MacStadium | coste recurrente alto, sin ventaja frente a Actions |
| Mac mini propio | mejor a largo plazo (599 USD), innecesario para el MVP |

## Verificación pendiente

- Confirmar que el runner `macos-latest` actual (macOS 26, Xcode 26.6) sigue
  aceptando `deployment target 16.0` y Swift 5 mode con XcodeGen.
- Probar el ciclo completo: push → artifact `.ipa` → Sideloadly → app abierta en el
  iPhone 8.
