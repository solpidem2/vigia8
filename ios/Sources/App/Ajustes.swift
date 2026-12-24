import Foundation
import SwiftUI

/// Origen del video que analiza la app.
enum FuenteVideo: String, CaseIterable, Identifiable {
    case ip
    case trasera
    case delantera

    var id: String { rawValue }

    var titulo: String {
        switch self {
        case .ip: return "Cámara IP (gateway MJPEG)"
        case .trasera: return "Cámara trasera del iPhone"
        case .delantera: return "Cámara frontal del iPhone"
        }
    }
}

/// Ajustes persistidos en `UserDefaults`. Todo se configura desde la app: no hay
/// claves escritas en el código ni en el repositorio.
@MainActor
final class Ajustes: ObservableObject {
    private enum Clave {
        static let urlSupervisor = "vigia.urlSupervisor"
        static let urlMJPEG = "vigia.urlMJPEG"
        static let camara = "vigia.camara"
        static let fuente = "vigia.fuente"
        static let intervalo = "vigia.intervalo"
        static let umbral = "vigia.umbral"
        static let enriquecer = "vigia.enriquecer"
    }

    private let almacen = UserDefaults.standard

    /// Base del supervisor, sin barra final. Ej. `http://192.168.1.40:8080`.
    @Published var urlSupervisor: String {
        didSet { almacen.set(urlSupervisor, forKey: Clave.urlSupervisor) }
    }

    /// Endpoint MJPEG del gateway go2rtc. Ej.
    /// `http://192.168.1.40:1984/api/stream.mjpeg?src=cam01`.
    @Published var urlMJPEG: String {
        didSet { almacen.set(urlMJPEG, forKey: Clave.urlMJPEG) }
    }

    @Published var camara: String {
        didSet { almacen.set(camara, forKey: Clave.camara) }
    }

    /// Fuente de video: cámara IP (gateway MJPEG) o cámara del iPhone.
    @Published var fuente: FuenteVideo {
        didSet { almacen.set(fuente.rawValue, forKey: Clave.fuente) }
    }

    /// Detecta 1 de cada N frames. El mailbox de 1 ya descarta frames viejos si
    /// la inferencia va lenta, así que 1 da la mejor cadencia percibida.
    @Published var intervalo: Int {
        didSet { almacen.set(intervalo, forKey: Clave.intervalo) }
    }

    @Published var umbral: Double {
        didSet { almacen.set(umbral, forKey: Clave.umbral) }
    }

    /// Si está activo, se pide la descripción al supervisor.
    @Published var enriquecer: Bool {
        didSet { almacen.set(enriquecer, forKey: Clave.enriquecer) }
    }

    init() {
        urlSupervisor = almacen.string(forKey: Clave.urlSupervisor) ?? "http://192.168.1.40:8080"
        urlMJPEG = almacen.string(forKey: Clave.urlMJPEG) ?? ""
        camara = almacen.string(forKey: Clave.camara) ?? "cam01"
        fuente = FuenteVideo(rawValue: almacen.string(forKey: Clave.fuente) ?? "") ?? .ip
        intervalo = almacen.object(forKey: Clave.intervalo) as? Int ?? 1
        umbral = almacen.object(forKey: Clave.umbral) as? Double ?? 0.25
        enriquecer = almacen.object(forKey: Clave.enriquecer) as? Bool ?? true
    }

    var urlSalud: URL? { URL(string: urlSupervisor.trimmingCharacters(in: .whitespaces) + "/api/v1/health") }
    var urlEventos: URL? { URL(string: urlSupervisor.trimmingCharacters(in: .whitespaces) + "/api/v1/eventos") }
    var urlAlertas: URL? {
        let base = urlSupervisor.trimmingCharacters(in: .whitespaces)
        guard var componentes = URLComponents(string: base) else { return nil }
        componentes.scheme = componentes.scheme == "https" ? "wss" : "ws"
        componentes.path = "/ws/alertas"
        componentes.queryItems = [URLQueryItem(name: "camara_id", value: camara)]
        return componentes.url
    }
    var urlStream: URL? { URL(string: urlMJPEG.trimmingCharacters(in: .whitespaces)) }
}
