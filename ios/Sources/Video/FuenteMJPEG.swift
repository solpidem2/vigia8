import CoreGraphics
import Foundation
import ImageIO
import UIKit

/// Lee un stream **MJPEG** (el que sirve go2rtc en
/// `/api/stream.mjpeg?src=cam01`) y entrega `CGImage` ya decodificados.
///
/// Se extraen los JPEG por sus marcadores SOI/EOI en lugar de parsear el
/// `multipart`: es más tolerante con cámaras que recortan o reordenan cabeceras.
final class FuenteMJPEG: NSObject {
    /// Se llama en la cola interna del lector con el frame decodificado y su JPEG
    /// original (el JPEG se reutiliza para el buffer de clips, sin recomprimir).
    var alRecibir: ((CGImage, Data) -> Void)?
    /// Se llama en la cola principal con el error si el stream cae.
    var alFallar: ((String) -> Void)?
    /// Se llama en la cola principal con cada fotograma decodificado.
    var alProgreso: ((Int) -> Void)?

    private var sesion: URLSession?
    private var tarea: URLSessionDataTask?
    private var buffer = Data()
    private var contador = 0
    private let cola = DispatchQueue(label: "vigia.mjpeg", qos: .userInitiated)
    private let limiteBuffer = 8 * 1024 * 1024

    func iniciar(url: URL) {
        detener()
        buffer.removeAll(keepingCapacity: true)
        contador = 0

        let configuracion = URLSessionConfiguration.ephemeral
        configuracion.timeoutIntervalForRequest = 15
        configuracion.requestCachePolicy = .reloadIgnoringLocalCacheData
        let sesion = URLSession(configuration: configuracion, delegate: self, delegateQueue: nil)
        self.sesion = sesion

        var peticion = URLRequest(url: url)
        peticion.timeoutInterval = 15
        let tarea = sesion.dataTask(with: peticion)
        self.tarea = tarea
        tarea.resume()
    }

    func detener() {
        tarea?.cancel()
        sesion?.invalidateAndCancel()
        tarea = nil
        sesion = nil
    }

    /// Extrae todos los JPEG completos que haya en el buffer.
    private func extraer() {
        while true {
            guard let inicio = indiceDe(inicioJPEG, desde: buffer.startIndex) else {
                // Sin SOI: descartamos basura para no crecer sin límite.
                if buffer.count > limiteBuffer { buffer.removeAll(keepingCapacity: true) }
                return
            }
            guard let fin = indiceDe(finJPEG, desde: inicio) else {
                if inicio > buffer.startIndex {
                    buffer.removeSubrange(buffer.startIndex..<inicio)
                }
                return
            }
            let recorte = buffer[inicio..<(fin + 2)]
            let datos = Data(recorte)

            if let fuente = CGImageSourceCreateWithData(datos as CFData, nil),
               let imagen = CGImageSourceCreateImageAtIndex(fuente, 0, nil) {
                contador += 1
                let numero = contador
                let callback = alRecibir
                callback?(imagen, datos)
                DispatchQueue.main.async { [weak self] in self?.alProgreso?(numero) }
            }

            buffer.removeSubrange(buffer.startIndex..<(fin + 2))
        }
    }

    private let inicioJPEG: [UInt8] = [0xFF, 0xD8]
    private let finJPEG: [UInt8] = [0xFF, 0xD9]

    private func indiceDe(_ patron: [UInt8], desde: Data.Index) -> Data.Index? {
        guard patron.count <= buffer.count else { return nil }
        var i = desde
        while i + patron.count <= buffer.endIndex {
            if buffer[i] == patron[0] {
                var coincide = true
                for desplazamiento in 1..<patron.count where buffer[i + desplazamiento] != patron[desplazamiento] {
                    coincide = false
                    break
                }
                if coincide { return i }
            }
            i += 1
        }
        return nil
    }
}

extension FuenteMJPEG: URLSessionDataDelegate {
    func urlSession(
        _ session: URLSession,
        dataTask: URLSessionDataTask,
        didReceive response: URLResponse,
        completionHandler: @escaping (URLSession.ResponseDisposition) -> Void
    ) {
        if let http = response as? HTTPURLResponse, !(200...299).contains(http.statusCode) {
            let mensaje = "El stream respondió \(http.statusCode)"
            DispatchQueue.main.async { [weak self] in self?.alFallar?(mensaje) }
            completionHandler(.cancel)
            return
        }
        completionHandler(.allow)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        cola.async { [weak self] in
            guard let self else { return }
            self.buffer.append(data)
            self.extraer()
        }
    }

    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        didCompleteWithError error: Error?
    ) {
        guard let error, (error as NSError).code != NSURLErrorCancelled else { return }
        let mensaje = (error as NSError).localizedDescription
        DispatchQueue.main.async { [weak self] in self?.alFallar?(mensaje) }
    }
}

// MARK: - Utilidades de imagen

extension CGImage {
    /// Convierte a JPEG para enviar al supervisor.
    func jpeg(calidad: CGFloat = 0.8) -> Data? {
        UIImage(cgImage: self).jpegData(compressionQuality: calidad)
    }
}
