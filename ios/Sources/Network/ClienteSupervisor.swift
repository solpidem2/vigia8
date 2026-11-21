import CoreGraphics
import Foundation
import UIKit

// MARK: - Modelos

struct SaludSupervisor: Decodable {
    let estado: String
    let modelo: String
    let vlmDisponible: Bool
    let cola: Int
    let colaMax: Int
}

struct AnalisisRemoto: Decodable, Identifiable {
    let eventoId: String
    let descripcion: String
    let riesgo: String
    let motivo: String
    let accionSugerida: String
    let confianzaModelo: Double
    let fuente: String
    let latenciaMs: Int
    let pendiente: Bool?
    /// Avisos del supervisor: "descripcion_pobre", "vlm_no_disponible", ...
    let avisos: [String]?

    var id: String { eventoId }
    var vieneDelModelo: Bool { fuente == "vlm" }
    var descripcionPobre: Bool { avisos?.contains("descripcion_pobre") ?? false }
}

enum ErrorSupervisor: LocalizedError {
    case urlInvalida
    case respuesta(Int)
    case sinJPEG

    var errorDescription: String? {
        switch self {
        case .urlInvalida: return "La URL del supervisor no es válida"
        case .respuesta(let codigo): return "El supervisor respondió \(codigo)"
        case .sinJPEG: return "No se pudo comprimir el frame a JPEG"
        }
    }
}

// MARK: - Cliente

/// Habla con el servicio supervisor (docs/protocolo.md).
///
/// Regla de oro: esto **nunca** bloquea el pipeline de video. Si falla, la app
/// sigue mostrando el resultado local de YOLO.
actor ClienteSupervisor {
    private let sesion: URLSession
    private let decodificador: JSONDecoder

    init() {
        let configuracion = URLSessionConfiguration.ephemeral
        configuracion.timeoutIntervalForRequest = 12
        configuracion.waitsForConnectivity = false
        sesion = URLSession(configuration: configuracion)

        let decodificador = JSONDecoder()
        decodificador.keyDecodingStrategy = .convertFromSnakeCase
        self.decodificador = decodificador
    }

    func salud(url: URL) async throws -> SaludSupervisor {
        var peticion = URLRequest(url: url)
        peticion.timeoutInterval = 4
        let (datos, respuesta) = try await sesion.data(for: peticion)
        guard let http = respuesta as? HTTPURLResponse else { throw ErrorSupervisor.urlInvalida }
        guard (200...299).contains(http.statusCode) else { throw ErrorSupervisor.respuesta(http.statusCode) }
        return try decodificador.decode(SaludSupervisor.self, from: datos)
    }

    /// Envía un evento y espera la descripción (o el resultado por reglas).
    func enviar(
        url: URL,
        meta: DatosEvento,
        imagen: CGImage
    ) async throws -> AnalisisRemoto {
        guard let jpeg = imagen.jpeg() else { throw ErrorSupervisor.sinJPEG }

        let limite = "----Vigia8\(UUID().uuidString)"
        var cuerpo = Data()
        func texto(_ cadena: String) { cuerpo.append(Data(cadena.utf8)) }

        texto("--\(limite)\r\n")
        texto("Content-Disposition: form-data; name=\"meta\"\r\n\r\n")
        texto(meta.json)
        texto("\r\n--\(limite)\r\n")
        texto("Content-Disposition: form-data; name=\"frame\"; filename=\"frame.jpg\"\r\n")
        texto("Content-Type: image/jpeg\r\n\r\n")
        cuerpo.append(jpeg)
        texto("\r\n--\(limite)--\r\n")

        var peticion = URLRequest(url: url)
        peticion.httpMethod = "POST"
        peticion.setValue("multipart/form-data; boundary=\(limite)", forHTTPHeaderField: "Content-Type")
        peticion.httpBody = cuerpo
        peticion.timeoutInterval = 12

        let (datos, respuesta) = try await sesion.data(for: peticion)
        guard let http = respuesta as? HTTPURLResponse else { throw ErrorSupervisor.urlInvalida }
        guard (200...299).contains(http.statusCode) else { throw ErrorSupervisor.respuesta(http.statusCode) }
        return try decodificador.decode(AnalisisRemoto.self, from: datos)
    }

    /// Sube el clip MP4 del evento (docs/protocolo.md §4).
    func subirClip(base: URL, eventoID: String, camara: String, datos: Data) async throws {
        var componentes = URLComponents(
            url: base.appendingPathComponent("api/v1/evidencia/\(eventoID)"),
            resolvingAgainstBaseURL: false
        )
        componentes?.queryItems = [URLQueryItem(name: "camara_id", value: camara)]
        guard let url = componentes?.url else { throw ErrorSupervisor.urlInvalida }

        let limite = "----Vigia8\(UUID().uuidString)"
        var cuerpo = Data()
        func texto(_ cadena: String) { cuerpo.append(Data(cadena.utf8)) }

        texto("--\(limite)\r\n")
        texto("Content-Disposition: form-data; name=\"clip\"; filename=\"clip.mp4\"\r\n")
        texto("Content-Type: video/mp4\r\n\r\n")
        cuerpo.append(datos)
        texto("\r\n--\(limite)--\r\n")

        var peticion = URLRequest(url: url)
        peticion.httpMethod = "POST"
        peticion.setValue(
            "multipart/form-data; boundary=\(limite)",
            forHTTPHeaderField: "Content-Type"
        )
        peticion.httpBody = cuerpo
        peticion.timeoutInterval = 30

        let (_, respuesta) = try await sesion.data(for: peticion)
        guard let http = respuesta as? HTTPURLResponse else { throw ErrorSupervisor.urlInvalida }
        guard (200...299).contains(http.statusCode) else {
            throw ErrorSupervisor.respuesta(http.statusCode)
        }
    }

    /// Escucha el canal de alertas. Se reconecta con backoff exponencial.
    func alertas(url: URL) -> AsyncStream<AnalisisRemoto> {
        AsyncStream { continuacion in
            let tarea = Task { [decodificador] in
                var espera: UInt64 = 1
                while !Task.isCancelled {
                    let socket = URLSession.shared.webSocketTask(with: url)
                    socket.resume()
                    defer { socket.cancel(with: .goingAway, reason: nil) }
                    do {
                        while !Task.isCancelled {
                            let mensaje = try await socket.receive()
                            guard case .string(let textoCrudo) = mensaje,
                                  let datos = textoCrudo.data(using: .utf8),
                                  let objeto = try? JSONSerialization.jsonObject(with: datos) as? [String: Any],
                                  let tipo = objeto["tipo"] as? String else { continue }
                            if tipo == "enriquecido" {
                                if let analisis = try? decodificador.decode(AnalisisRemoto.self, from: datos) {
                                    continuacion.yield(analisis)
                                }
                            }
                        }
                    } catch {
                        if Task.isCancelled { break }
                        try? await Task.sleep(nanoseconds: espera * 1_000_000_000)
                        espera = min(espera * 2, 30)
                    }
                }
                continuacion.finish()
            }
            continuacion.onTermination = { _ in tarea.cancel() }
        }
    }
}

// MARK: - Metadatos del evento

/// Construye el JSON de `MetaEvento` que espera el supervisor.
struct DatosEvento {
    let eventoID: String
    let camara: String
    let clase: String
    let confianza: Float
    let cajaNormalizada: CGRect
    let detecciones: Int
    let riesgo: String
    let fps: Double

    var json: String {
        let objeto: [String: Any] = [
            "evento_id": eventoID,
            "camara_id": camara,
            "ts_dispositivo": ISO8601DateFormatter().string(from: Date()),
            "clase": clase,
            "confianza": Double(confianza),
            "bbox_norm": [
                Double(cajaNormalizada.minX),
                Double(cajaNormalizada.minY),
                Double(cajaNormalizada.maxX),
                Double(cajaNormalizada.maxY),
            ],
            "detecciones_en_frame": detecciones,
            "riesgo_preliminar": riesgo,
            "fps_actual": fps,
        ]
        guard let datos = try? JSONSerialization.data(withJSONObject: objeto),
              let texto = String(data: datos, encoding: .utf8) else { return "{}" }
        return texto
    }

    static func nuevoID() -> String {
        let formato = DateFormatter()
        formato.dateFormat = "yyyyMMdd_HHmmss_SSS"
        return "evt_\(formato.string(from: Date()))"
    }
}
