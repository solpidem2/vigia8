import AVFoundation
import CoreGraphics
import CoreVideo
import Foundation
import UIKit

/// Fuente de video usando la cámara del iPhone (trasera o frontal).
///
/// Misma interfaz que `FuenteMJPEG`: entrega `CGImage` y el JPEG del frame en la
/// cola de captura. Se limita a ~10 fps para no saturar el A11 y porque el
/// detector está pensado para ese ritmo.
final class FuenteCamara: NSObject {
    var alRecibir: ((CGImage, Data) -> Void)?
    var alFallar: ((String) -> Void)?
    var alProgreso: ((Int) -> Void)?

    private let colaSesion = DispatchQueue(label: "vigia.camara.sesion", qos: .userInitiated)
    private let colaDatos = DispatchQueue(label: "vigia.camara.datos", qos: .userInitiated)
    private var sesion: AVCaptureSession?
    private var salida: AVCaptureVideoDataOutput?
    private var activa = false
    private var contador = 0
    private var ultimoFrame: CFAbsoluteTime = 0

    // MARK: - Ciclo de vida

    func iniciar(posicion: AVCaptureDevice.Position) {
        detener()
        activa = true

        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            configurar(posicion: posicion)
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { [weak self] concedido in
                guard let self else { return }
                guard concedido else {
                    self.fallar("Permiso de cámara denegado")
                    return
                }
                DispatchQueue.main.async {
                    guard self.activa else { return }
                    self.configurar(posicion: posicion)
                }
            }
        default:
            fallar("Permiso de cámara denegado (Ajustes → Vigía 8 → Cámara)")
        }
    }

    func detener() {
        activa = false
        colaSesion.async { [weak self] in
            guard let self else { return }
            self.salida?.setSampleBufferDelegate(nil, queue: nil)
            self.sesion?.stopRunning()
            self.salida = nil
            self.sesion = nil
        }
    }

    // MARK: - Configuración

    private func configurar(posicion: AVCaptureDevice.Position) {
        colaSesion.async { [weak self] in
            guard let self, self.activa else { return }

            guard let dispositivo = AVCaptureDevice.default(
                .builtInWideAngleCamera,
                for: .video,
                position: posicion
            ) else {
                self.fallar("No se encontró la cámara solicitada en este dispositivo")
                return
            }

            let sesion = AVCaptureSession()
            sesion.beginConfiguration()
            if sesion.canSetSessionPreset(.hd1280x720) {
                sesion.sessionPreset = .hd1280x720
            }

            do {
                let entrada = try AVCaptureDeviceInput(device: dispositivo)
                guard sesion.canAddInput(entrada) else {
                    sesion.commitConfiguration()
                    self.fallar("No se pudo añadir la cámara a la sesión")
                    return
                }
                sesion.addInput(entrada)

                let salida = AVCaptureVideoDataOutput()
                salida.alwaysDiscardsLateVideoFrames = true
                salida.videoSettings = [
                    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA
                ]
                guard sesion.canAddOutput(salida) else {
                    sesion.commitConfiguration()
                    self.fallar("No se pudo configurar la salida de video de la cámara")
                    return
                }
                sesion.addOutput(salida)

                if let conexion = salida.connection(with: .video) {
                    if conexion.isVideoOrientationSupported {
                        conexion.videoOrientation = .portrait
                    }
                    if conexion.isVideoMirroringSupported {
                        conexion.isVideoMirrored = (posicion == .front)
                    }
                }

                salida.setSampleBufferDelegate(self, queue: colaDatos)
                sesion.commitConfiguration()
                self.sesion = sesion
                self.salida = salida
                sesion.startRunning()
            } catch {
                sesion.commitConfiguration()
                self.fallar("No se pudo iniciar la cámara: \(error.localizedDescription)")
            }
        }
    }

    private func fallar(_ mensaje: String) {
        DispatchQueue.main.async { [weak self] in
            self?.alFallar?(mensaje)
        }
    }

    // MARK: - Conversión de frames

    private static func imagen(de buffer: CVPixelBuffer) -> CGImage? {
        CVPixelBufferLockBaseAddress(buffer, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }

        let ancho = CVPixelBufferGetWidth(buffer)
        let alto = CVPixelBufferGetHeight(buffer)
        guard let base = CVPixelBufferGetBaseAddress(buffer) else { return nil }
        let bytesPorFila = CVPixelBufferGetBytesPerRow(buffer)

        let espacioColor = CGColorSpaceCreateDeviceRGB()
        let bitmapInfo = CGImageAlphaInfo.premultipliedFirst.rawValue
            | CGBitmapInfo.byteOrder32Little.rawValue
        guard let contexto = CGContext(
            data: base,
            width: ancho,
            height: alto,
            bitsPerComponent: 8,
            bytesPerRow: bytesPorFila,
            space: espacioColor,
            bitmapInfo: bitmapInfo
        ) else { return nil }
        return contexto.makeImage()
    }
}

// MARK: - Delegate

extension FuenteCamara: AVCaptureVideoDataOutputSampleBufferDelegate {
    func captureOutput(
        _ output: AVCaptureOutput,
        didOutput sampleBuffer: CMSampleBuffer,
        from connection: AVCaptureConnection
    ) {
        guard let buffer = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }

        // ~10 fps: el stream de la cámara puede ir a 30 fps, pero el detector y
        // el buffer de clips están dimensionados para 10.
        let ahora = CFAbsoluteTimeGetCurrent()
        if ahora - ultimoFrame < 0.09 { return }
        ultimoFrame = ahora

        guard let imagen = Self.imagen(de: buffer),
              let jpeg = imagen.jpeg(calidad: 0.8) else { return }

        contador += 1
        let numero = contador
        alRecibir?(imagen, jpeg)
        DispatchQueue.main.async { [weak self] in
            self?.alProgreso?(numero)
        }
    }
}
