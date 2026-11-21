import AVFoundation
import CoreGraphics
import Foundation
import ImageIO

/// Graba un clip corto alrededor de un evento.
///
/// Mantiene los últimos `capacidad` frames **en JPEG comprimido** (unos 2 MB en
/// total, no 150 MB de píxeles) porque el iPhone 8 tiene 2 GB de RAM y el jetsam
/// no perdona. Al guardar, decodifica y escribe un MP4 H.264.
final class GrabadorClip {
    private let cola = DispatchQueue(label: "vigia.grabador", qos: .utility)
    private var anillo: [Data] = []
    private let capacidad = 40          // ~4 s de pre-roll a 10 fps
    private let fps: Int32 = 10
    private let carpeta: URL

    init() {
        let documentos = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        carpeta = documentos.appendingPathComponent("clips", isDirectory: true)
        try? FileManager.default.createDirectory(at: carpeta, withIntermediateDirectories: true)
    }

    /// Alimenta el buffer. No bloquea: si el disco va lento, se descarta lo viejo.
    func agregar(_ jpeg: Data) {
        cola.async { [weak self] in
            guard let self else { return }
            self.anillo.append(jpeg)
            if self.anillo.count > self.capacidad {
                self.anillo.removeFirst(self.anillo.count - self.capacidad)
            }
        }
    }

    var cantidadEnBuffer: Int {
        cola.sync { anillo.count }
    }

    /// Vacía el buffer ante un aviso de memoria. Se vuelve a llenar solo.
    func limpiar() {
        cola.async { [weak self] in
            self?.anillo.removeAll(keepingCapacity: false)
        }
    }

    /// Escribe el clip y llama a `completion` en la cola principal.
    func guardar(eventoID: String, completion: @escaping (URL?) -> Void) {
        cola.async { [weak self] in
            guard let self else {
                DispatchQueue.main.async { completion(nil) }
                return
            }
            let fotogramas = self.anillo
            guard let primero = fotogramas.first,
                  let fuente = CGImageSourceCreateWithData(primero as CFData, nil),
                  let muestra = CGImageSourceCreateImageAtIndex(fuente, 0, nil)
            else {
                DispatchQueue.main.async { completion(nil) }
                return
            }

            let ancho = muestra.width
            let alto = muestra.height
            let destino = self.carpeta.appendingPathComponent("\(eventoID).mp4")
            try? FileManager.default.removeItem(at: destino)
            let url = self.escribir(
                fotogramas: fotogramas,
                ancho: ancho,
                alto: alto,
                destino: destino
            )
            DispatchQueue.main.async { completion(url) }
        }
    }

    private func escribir(fotogramas: [Data], ancho: Int, alto: Int, destino: URL) -> URL? {
        guard let escritor = try? AVAssetWriter(outputURL: destino, fileType: .mp4) else {
            return nil
        }

        let ajustes: [String: Any] = [
            AVVideoCodecKey: AVVideoCodecType.h264,
            AVVideoWidthKey: ancho,
            AVVideoHeightKey: alto,
            AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: 2_000_000],
        ]
        let entrada = AVAssetWriterInput(mediaType: .video, outputSettings: ajustes)
        entrada.expectsMediaDataInRealTime = false

        let adaptador = AVAssetWriterInputPixelBufferAdaptor(
            assetWriterInput: entrada,
            sourcePixelBufferAttributes: [
                kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
                kCVPixelBufferWidthKey as String: ancho,
                kCVPixelBufferHeightKey as String: alto,
            ]
        )

        guard escritor.canAdd(entrada) else { return nil }
        escritor.add(entrada)
        guard escritor.startWriting() else { return nil }
        escritor.startSession(atSourceTime: .zero)

        let escala = CMTimeScale(fps)
        var indice: Int64 = 0
        for datos in fotogramas {
            guard let origen = CGImageSourceCreateWithData(datos as CFData, nil),
                  let imagen = CGImageSourceCreateImageAtIndex(origen, 0, nil),
                  let reserva = adaptador.pixelBufferPool,
                  let buffer = Self.pixelBuffer(imagen, reserva: reserva, ancho: ancho, alto: alto)
            else { continue }

            while !entrada.isReadyForMoreMediaData {
                Thread.sleep(forTimeInterval: 0.01)
            }
            let tiempo = CMTime(value: indice, timescale: escala)
            adaptador.append(buffer, withPresentationTime: tiempo)
            indice += 1
        }

        guard indice > 0 else {
            escritor.cancelWriting()
            return nil
        }

        entrada.markAsFinished()
        let semaforo = DispatchSemaphore(value: 0)
        escritor.finishWriting { semaforo.signal() }
        semaforo.wait()

        return escritor.status == .completed ? destino : nil
    }

    /// CGImage → CVPixelBuffer BGRA usando el pool del adaptador.
    private static func pixelBuffer(
        _ imagen: CGImage,
        reserva: CVPixelBufferPool,
        ancho: Int,
        alto: Int
    ) -> CVPixelBuffer? {
        var creado: CVPixelBuffer?
        guard CVPixelBufferPoolCreatePixelBuffer(nil, reserva, &creado) == kCVReturnSuccess,
              let buffer = creado
        else { return nil }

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

        contexto.draw(imagen, in: CGRect(x: 0, y: 0, width: ancho, height: alto))
        return buffer
    }
}
