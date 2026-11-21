import Foundation

/// Metadatos de una detección lista para dibujar y enviar.
///
/// `caja` está normalizada (0…1) con origen **arriba-izquierda**, que es el
/// sistema de coordenadas de SwiftUI. Vision devuelve origen abajo-izquierda, así
/// que la conversión ocurre una sola vez, en `Detector`.
struct Deteccion: Identifiable, Equatable {
    let id = UUID()
    let clase: String
    let confianza: Float
    let caja: CGRect

    var area: CGFloat { max(0, caja.width) * max(0, caja.height) }

    static func == (izq: Deteccion, der: Deteccion) -> Bool {
        izq.clase == der.clase
            && abs(izq.confianza - der.confianza) < 0.001
            && abs(izq.caja.minX - der.caja.minX) < 0.001
            && abs(izq.caja.minY - der.caja.minY) < 0.001
    }
}

/// Resultado del análisis local de un frame.
struct AnalisisLocal {
    let detecciones: [Deteccion]
    let riesgo: String
    let motivo: String
    let milisegundos: Double
}
