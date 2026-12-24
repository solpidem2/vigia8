import CoreML
import CoreVideo
import Foundation
import UIKit

/// Ejecuta un YOLO (YOLOv8n, YOLOv8s o YOLO26n) exportado a Core ML con `nms=True`.
///
/// Contrato del modelo (verificado en el exportador de Ultralytics,
/// `utils/export/coreml.py`):
///   entradas : "image" (ImageType, 1/255) + "iouThreshold" y "confidenceThreshold" (Double)
///   salidas  : "confidence" (N, clases) y "coordinates" (N, 4) en xywh normalizado
///
/// Se usa `MLModel` y no `VNCoreMLRequest` porque Vision no rellena las dos entradas
/// de umbral opcionales del pipeline, y sin ellas la petición falla o no devuelve nada.
actor Detector {
    private var recurso = "yolov8n"

    private var modelo: MLModel?
    private var errorCarga: String?
    private var nombreEntrada = "image"
    private var anchoEntrada = 640
    private var altoEntrada = 640
    private var tieneUmbrales = false
    private var nombresClases: [String] = []
    private var colorCache: [Int: CGColor] = [:]

    /// Nombres de las entradas/salidas reales: sirve para diagnosticar en el HUD.
    private(set) var diagnostico: String = ""

    // MARK: - Carga

    /// Cambia el modelo cargado. Si es distinto del actual, se descarga de memoria
    /// y `preparar()` cargará el nuevo `.mlmodelc` del bundle en la próxima llamada.
    func seleccionarModelo(_ nombre: String) {
        guard nombre != recurso else { return }
        recurso = nombre
        modelo = nil
        errorCarga = nil
        tieneUmbrales = false
        nombresClases = []
        diagnostico = ""
    }

    @discardableResult
    func preparar() -> Bool {
        if modelo != nil { return true }
        if errorCarga != nil { return false }

        guard let url = Bundle.main.url(forResource: recurso, withExtension: "mlmodelc") else {
            errorCarga = "No se encontró \(recurso).mlmodelc en el bundle"
            return false
        }

        do {
            let configuracion = MLModelConfiguration()
            // La GPU la ocupa el preview: usar ANE + CPU evita jitter (ADR 0003).
            configuracion.computeUnits = .cpuAndNeuralEngine
            let cargado = try MLModel(contentsOf: url, configuration: configuracion)
            guard let entrada = cargado.modelDescription.inputDescriptionsByName.first(where: {
                $0.value.type == .image
            }) else {
                errorCarga = "El modelo no tiene una entrada de imagen"
                return false
            }

            nombreEntrada = entrada.key
            if let restriccion = entrada.value.imageConstraint {
                anchoEntrada = restriccion.pixelsWide
                altoEntrada = restriccion.pixelsHigh
            }
            tieneUmbrales = cargado.modelDescription.inputDescriptionsByName["confidenceThreshold"] != nil

            let salidas = cargado.modelDescription.outputDescriptionsByName.keys.sorted()
            diagnostico = "\(nombreEntrada) → \(salidas.joined(separator: "+"))"

            modelo = cargado
            return true
        } catch {
            errorCarga = "Core ML no pudo cargar el modelo: \(error.localizedDescription)"
            return false
        }
    }

    var mensajeError: String? { errorCarga }

    // MARK: - Inferencia

    func analizar(_ imagen: CGImage, umbral: Float, iou: Float, numeroFotograma: Int) -> AnalisisLocal {
        let inicio = CFAbsoluteTimeGetCurrent()

        guard preparar(), let modelo else {
            return AnalisisLocal(
                detecciones: [],
                riesgo: "bajo",
                motivo: errorCarga ?? "modelo no disponible",
                milisegundos: 0
            )
        }

        guard let marco = Self.pixelBuffer(
            imagen,
            ancho: anchoEntrada,
            alto: altoEntrada,
            colorCache: &colorCache
        ) else {
            return AnalisisLocal(
                detecciones: [],
                riesgo: "bajo",
                motivo: "no se pudo preparar el frame",
                milisegundos: (CFAbsoluteTimeGetCurrent() - inicio) * 1000
            )
        }

        var entradas: [String: MLFeatureValue] = [
            nombreEntrada: MLFeatureValue(pixelBuffer: marco.buffer)
        ]
        if tieneUmbrales {
            // El NMS del pipeline lee ambos umbrales en tiempo de ejecución.
            entradas["confidenceThreshold"] = MLFeatureValue(double: Double(umbral))
            entradas["iouThreshold"] = MLFeatureValue(double: Double(iou))
        }

        let proveedor = try? MLDictionaryFeatureProvider(dictionary: entradas)
        guard let proveedor,
              let salida = try? modelo.prediction(from: proveedor)
        else {
            return AnalisisLocal(
                detecciones: [],
                riesgo: "bajo",
                motivo: "la predicción falló",
                milisegundos: (CFAbsoluteTimeGetCurrent() - inicio) * 1000
            )
        }

        let detecciones = decodificar(salida, umbral: umbral, marco: marco)
        let milisegundos = (CFAbsoluteTimeGetCurrent() - inicio) * 1000

        return AnalisisLocal(
            detecciones: detecciones,
            riesgo: riesgoPreliminar(detecciones: detecciones),
            motivo: motivoPreliminar(detecciones: detecciones),
            milisegundos: milisegundos
        )
    }

    /// Traduce las salidas del pipeline (ya con NMS) a detecciones en coordenadas
    /// normalizadas de la imagen original, con origen arriba-izquierda.
    ///
    /// El modelo devuelve xywh normalizado **al lienzo de entrada** (640×640 con
    /// relleno), así que hay que deshacer el letterbox antes de dibujar.
    private func decodificar(
        _ salida: MLFeatureProvider,
        umbral: Float,
        marco: MarcoLetterbox
    ) -> [Deteccion] {
        guard let confianza = salida.featureValue(for: "confidence")?.multiArrayValue,
              let coordenadas = salida.featureValue(for: "coordinates")?.multiArrayValue
        else { return [] }

        let forma = confianza.shape.map { $0.intValue }
        let formaCaja = coordenadas.shape.map { $0.intValue }
        // El pipeline de coremltools devuelve 2D: (N, clases) y (N, 4).
        // Se acepta también 3D con batch 1 por si otra versión lo cambia.
        let esTresD = forma.count == 3 && forma[0] == 1
            && formaCaja.count == 3 && formaCaja[0] == 1
        let esDosD = forma.count == 2 && formaCaja.count == 2
        guard esTresD || esDosD else { return [] }

        let cajas = esTresD ? forma[1] : forma[0]
        let clases = esTresD ? forma[2] : forma[1]
        // Modelo FP16/FP32: se lee por puntero cuando el tipo lo permite.
        let lectorConf = LectorMultiArray(confianza)
        let lectorCaja = LectorMultiArray(coordenadas)

        var resultado: [Deteccion] = []
        for indice in 0..<cajas {
            var mejorClase = -1
            var mejorValor: Float = 0
            for clase in 0..<clases {
                let valor = esTresD
                    ? lectorConf.valor([0, indice, clase])
                    : lectorConf.valor([indice, clase])
                if valor > mejorValor {
                    mejorValor = valor
                    mejorClase = clase
                }
            }
            guard mejorClase >= 0, mejorValor >= umbral else { continue }

            let cx = esTresD ? lectorCaja.valor([0, indice, 0]) : lectorCaja.valor([indice, 0])
            let cy = esTresD ? lectorCaja.valor([0, indice, 1]) : lectorCaja.valor([indice, 1])
            let ancho = esTresD ? lectorCaja.valor([0, indice, 2]) : lectorCaja.valor([indice, 2])
            let alto = esTresD ? lectorCaja.valor([0, indice, 3]) : lectorCaja.valor([indice, 3])
            guard ancho > 0, alto > 0 else { continue }

            // Normalizado al lienzo → píxeles del lienzo → píxeles de la imagen original.
            let cxLienzo = CGFloat(cx) * marco.anchoLienzo
            let cyLienzo = CGFloat(cy) * marco.altoLienzo
            let anchoLienzo = CGFloat(ancho) * marco.anchoLienzo
            let altoLienzo = CGFloat(alto) * marco.altoLienzo

            let x1 = (cxLienzo - anchoLienzo / 2 - marco.padX) / marco.escala
            let y1 = (cyLienzo - altoLienzo / 2 - marco.padY) / marco.escala
            let x2 = (cxLienzo + anchoLienzo / 2 - marco.padX) / marco.escala
            let y2 = (cyLienzo + altoLienzo / 2 - marco.padY) / marco.escala
            guard x2 > x1, y2 > y1 else { continue }

            let caja = CGRect(
                x: x1 / marco.anchoOriginal,
                y: y1 / marco.altoOriginal,
                width: (x2 - x1) / marco.anchoOriginal,
                height: (y2 - y1) / marco.altoOriginal
            ).intersection(CGRect(x: 0, y: 0, width: 1, height: 1))

            guard !caja.isNull, caja.width > 0, caja.height > 0 else { continue }
            resultado.append(
                Deteccion(clase: nombre(clase: mejorClase), confianza: mejorValor, caja: caja)
            )
        }

        resultado.sort { $0.confianza > $1.confianza }
        return resultado
    }

    private func nombre(clase: Int) -> String {
        if nombresClases.isEmpty {
            // Los nombres vienen del metadata del modelo; si faltan, usamos el índice.
            if let datos = modelo?.modelDescription.metadata[MLModelMetadataKey.creatorDefinedKey] as? [String: String],
               let lista = datos["names"] {
                nombresClases = Self.extraerNombres(lista)
            }
        }
        return clase < nombresClases.count ? nombresClases[clase] : "clase_\(clase)"
    }

    /// El metadata de Ultralytics serializa las clases como "{0: 'person', 1: 'bicycle'}".
    private static func extraerNombres(_ texto: String) -> [String] {
        var resultado: [Int: String] = [:]
        let patron = #"(\d+)\s*:\s*['"]([^'"]+)['"]"#
        guard let expresion = try? NSRegularExpression(pattern: patron) else { return [] }
        let rango = NSRange(texto.startIndex..<texto.endIndex, in: texto)
        for coincidencia in expresion.matches(in: texto, range: rango) {
            guard coincidencia.numberOfRanges == 3,
                  let claveRango = Range(coincidencia.range(at: 1), in: texto),
                  let valorRango = Range(coincidencia.range(at: 2), in: texto),
                  let clave = Int(texto[claveRango])
            else { continue }
            resultado[clave] = String(texto[valorRango])
        }
        let maximo = resultado.keys.max() ?? -1
        return (0...max(0, maximo)).map { resultado[$0] ?? "clase_\($0)" }
    }

    // MARK: - Imagen

    /// Letterbox a la entrada del modelo, con relleno gris 114 (el mismo del entrenamiento).
    private static func pixelBuffer(
        _ imagen: CGImage,
        ancho: Int,
        alto: Int,
        colorCache: inout [Int: CGColor]
    ) -> MarcoLetterbox? {
        let atributos: [String: Any] = [
            kCVPixelBufferCGImageCompatibilityKey as String: true,
            kCVPixelBufferCGBitmapContextCompatibilityKey as String: true,
        ]
        var creado: CVPixelBuffer?
        guard CVPixelBufferCreate(
            kCFAllocatorDefault, ancho, alto, kCVPixelFormatType_32BGRA,
            atributos as CFDictionary, &creado
        ) == kCVReturnSuccess, let buffer = creado else { return nil }

        CVPixelBufferLockBaseAddress(buffer, [])
        defer { CVPixelBufferUnlockBaseAddress(buffer, []) }

        guard let contexto = CGContext(
            data: CVPixelBufferGetBaseAddress(buffer),
            width: ancho,
            height: alto,
            bitsPerComponent: 8,
            bytesPerRow: CVPixelBufferGetBytesPerRow(buffer),
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue
                | CGBitmapInfo.byteOrder32Little.rawValue
        ) else { return nil }

        // El contexto tiene origen abajo-izquierda; se voltea para que el buffer
        // quede derecho, como lo espera Core ML.
        contexto.translateBy(x: 0, y: CGFloat(alto))
        contexto.scaleBy(x: 1, y: -1)

        let gris = colorCache[114] ?? CGColor(red: 114 / 255, green: 114 / 255, blue: 114 / 255, alpha: 1)
        colorCache[114] = gris
        contexto.setFillColor(gris)
        contexto.fill(CGRect(x: 0, y: 0, width: ancho, height: alto))

        let escala = min(CGFloat(ancho) / CGFloat(imagen.width), CGFloat(alto) / CGFloat(imagen.height))
        let anchoDibujo = CGFloat(imagen.width) * escala
        let altoDibujo = CGFloat(imagen.height) * escala
        let padX = (CGFloat(ancho) - anchoDibujo) / 2
        let padY = (CGFloat(alto) - altoDibujo) / 2
        contexto.interpolationQuality = .medium
        contexto.draw(
            imagen,
            in: CGRect(x: padX, y: padY, width: anchoDibujo, height: altoDibujo)
        )

        return MarcoLetterbox(
            buffer: buffer,
            anchoLienzo: CGFloat(ancho),
            altoLienzo: CGFloat(alto),
            escala: escala,
            padX: padX,
            padY: padY,
            anchoOriginal: CGFloat(imagen.width),
            altoOriginal: CGFloat(imagen.height)
        )
    }
}

/// Datos del letterbox aplicado, necesarios para deshacerlo al decodificar.
private struct MarcoLetterbox {
    let buffer: CVPixelBuffer
    let anchoLienzo: CGFloat
    let altoLienzo: CGFloat
    let escala: CGFloat
    let padX: CGFloat
    let padY: CGFloat
    let anchoOriginal: CGFloat
    let altoOriginal: CGFloat
}

/// Acceso rápido a `MLMultiArray` evitando puentes de NSNumber cuando es posible.
private struct LectorMultiArray {
    private let datos: MLMultiArray
    private let puntero: UnsafeMutablePointer<Float>?
    private let forma: [Int]
    private let saltos: [Int]
    private let esContiguo32: Bool

    init(_ datos: MLMultiArray) {
        self.datos = datos
        self.forma = datos.shape.map { $0.intValue }
        self.saltos = datos.strides.map { $0.intValue }
        if datos.dataType == .float32 {
            self.puntero = datos.dataPointer.bindMemory(to: Float.self, capacity: datos.count)
            self.esContiguo32 = true
        } else {
            self.puntero = nil
            self.esContiguo32 = false
        }
    }

    func valor(_ indices: [Int]) -> Float {
        if esContiguo32, let puntero {
            var desplazamiento = 0
            for (dimension, indice) in indices.enumerated() where dimension < saltos.count {
                desplazamiento += indice * saltos[dimension]
            }
            return puntero[desplazamiento]
        }
        return datos[indices.map { NSNumber(value: $0) }].floatValue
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
