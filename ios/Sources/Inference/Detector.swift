import CoreML
import Foundation
import Vision

/// Envuelve el modelo YOLOv8n de Core ML.
///
/// Es un `actor` porque `MLModel` no es `Sendable` y porque serializa el acceso:
/// una sola inferencia a la vez, sin contención entre el hilo de video y la UI.
actor Detector {
    /// Nombre del recurso compilado por Xcode a partir del `.mlpackage`.
    private static let recurso = "yolov8n"

    private var modelo: VNCoreMLModel?
    private var errorCarga: String?
    /// Nombres de las salidas del modelo. Sirve para diagnosticar en el HUD
    /// cuando el modelo carga pero Vision no devuelve observaciones.
    private(set) var diagnostico: String = ""

    /// Carga perezosa, una sola vez. Devuelve false si falló.
    @discardableResult
    func preparar() -> Bool {
        if modelo != nil { return true }
        if errorCarga != nil { return false }

        guard let url = Bundle.main.url(forResource: Self.recurso, withExtension: "mlmodelc") else {
            errorCarga = "No se encontró \(Self.recurso).mlmodelc en el bundle"
            return false
        }

        do {
            let configuracion = MLModelConfiguration()
            // La GPU la usa el preview del video: sin ella evitamos jitter (ADR 0003).
            configuracion.computeUnits = .cpuAndNeuralEngine
            let ml = try MLModel(contentsOf: url, configuration: configuracion)
            modelo = try VNCoreMLModel(for: ml)

            let salidas = ml.modelDescription.outputDescriptionsByName.keys.sorted()
            diagnostico = salidas.joined(separator: "+")
            return true
        } catch {
            errorCarga = "Core ML no pudo cargar el modelo: \(error.localizedDescription)"
            return false
        }
    }

    var mensajeError: String? { errorCarga }

    /// Analiza un frame. El umbral descarta detecciones débiles.
    func analizar(_ imagen: CGImage, umbral: Float, numeroFotograma: Int) -> AnalisisLocal {
        let inicio = CFAbsoluteTimeGetCurrent()

        guard preparar(), let modelo else {
            return AnalisisLocal(
                detecciones: [],
                riesgo: "bajo",
                motivo: errorCarga ?? "modelo no disponible",
                milisegundos: 0
            )
        }

        let peticion = VNCoreMLRequest(model: modelo)
        // scaleFit mantiene la proporción original y deja que Vision devuelva la
        // caja ya mapeada a la imagen de entrada (también hace el letterbox).
        peticion.imageCropAndScaleOption = .scaleFit

        let manejador = VNImageRequestHandler(cgImage: imagen, orientation: .up, options: [:])
        do {
            try manejador.perform([peticion])
        } catch {
            return AnalisisLocal(
                detecciones: [],
                riesgo: "bajo",
                motivo: "fallo de inferencia: \(error.localizedDescription)",
                milisegundos: (CFAbsoluteTimeGetCurrent() - inicio) * 1000
            )
        }

        let crudas = (peticion.results as? [VNRecognizedObjectObservation]) ?? []
        var detecciones: [Deteccion] = []
        for observacion in crudas {
            guard let etiqueta = observacion.labels.first else { continue }
            guard etiqueta.confidence >= umbral else { continue }

            // Vision: origen abajo-izquierda, normalizado. SwiftUI: arriba-izquierda.
            let caja = observacion.boundingBox
            let convertida = CGRect(
                x: caja.minX,
                y: 1 - caja.maxY,
                width: caja.width,
                height: caja.height
            )
            detecciones.append(
                Deteccion(clase: etiqueta.identifier, confianza: etiqueta.confidence, caja: convertida)
            )
        }

        // Más confiables primero: el HUD y el evento usan la primera.
        detecciones.sort { $0.confianza > $1.confianza }
        let milisegundos = (CFAbsoluteTimeGetCurrent() - inicio) * 1000

        return AnalisisLocal(
            detecciones: detecciones,
            riesgo: riesgoPreliminar(detecciones: detecciones),
            motivo: motivoPreliminar(detecciones: detecciones),
            milisegundos: milisegundos
        )
    }
}

// MARK: - Reglas locales (espejo de supervisor/app/reglas.py)

/// Clases COCO que justifican revisión humana por sí mismas.
private let clasesAlto: Set<String> = ["knife", "baseball bat"]

func riesgoPreliminar(detecciones: [Deteccion]) -> String {
    guard let principal = detecciones.first else { return "bajo" }

    if clasesAlto.contains(principal.clase) { return "alto" }
    if principal.clase == "person" {
        if principal.area >= 0.30 && principal.confianza >= 0.75 { return "alto" }
        if detecciones.count >= 3 { return "medio" }
        if principal.confianza < 0.40 { return "medio" }
        return "bajo"
    }
    if principal.clase == "desconocido" || principal.confianza < 0.40 { return "medio" }
    return "bajo"
}

func motivoPreliminar(detecciones: [Deteccion]) -> String {
    guard let principal = detecciones.first else { return "sin detecciones" }
    if clasesAlto.contains(principal.clase) {
        return "objeto sensible detectado (\(principal.clase))"
    }
    if principal.clase == "person" {
        if principal.area >= 0.30 && principal.confianza >= 0.75 {
            return "persona muy cerca de la cámara"
        }
        if detecciones.count >= 3 { return "\(detecciones.count) personas en el encuadre" }
    }
    return "\(principal.clase) detectado con \(String(format: "%.2f", principal.confianza))"
}
