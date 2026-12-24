import AVFoundation
import Combine
import CoreGraphics
import Foundation
import UIKit

/// Orquesta todo: stream de video, inferencia local, envío al supervisor y estado
/// que consume la interfaz. Vive en el hilo principal; el trabajo pesado ocurre
/// en `Detector` (actor) y en las colas de red.
@MainActor
final class MotorVigia: ObservableObject {
    let ajustes = Ajustes()

    // Estado que pinta la UI
    @Published var imagenActual: CGImage?
    @Published var detecciones: [Deteccion] = []
    @Published var riesgo = "bajo"
    @Published var motivo = ""
    @Published var descripcion = ""
    @Published var accion = ""
    /// El supervisor avisó de que la descripción no aporta información.
    @Published var descripcionPobre = false
    @Published var estado = "detenido"
    @Published var fps: Double = 0
    @Published var msInferencia: Double = 0
    @Published var frames = 0
    @Published var salud: SaludSupervisor?
    @Published var historial: [AnalisisRemoto] = []
    @Published var aviso: String?

    private let detector = Detector()
    private let cliente = ClienteSupervisor()
    private let fuenteMJPEG = FuenteMJPEG()
    private let fuenteCamara = FuenteCamara()
    private let grabador = GrabadorClip()

    private var tareaDeteccion: Task<Void, Never>?
    private var tareaAlertas: Task<Void, Never>?
    private var contadorFrames = 0
    private var inicioFps = Date()
    private var framesEnVentana = 0
    private var ultimoEnvio = Date.distantPast
    private var diagnosticoModelo = ""
    private var observadorMemoria: NSObjectProtocol?
    /// Cajas del frame anterior para suavizar el parpadeo entre inferencias.
    private var ultimasDetecciones: [Deteccion] = []

    init() {
        // En un iPhone de 2 GB con jetsam cerca, liberar el buffer de clips es la
        // forma más barata de sobrevivir sin que iOS mate la app.
        observadorMemoria = NotificationCenter.default.addObserver(
            forName: UIApplication.didReceiveMemoryWarningNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor in
                self?.grabador.limpiar()
            }
        }
    }

    deinit {
        if let observadorMemoria {
            NotificationCenter.default.removeObserver(observadorMemoria)
        }
    }

    // MARK: - Ciclo de vida

    func iniciar() {
        detener()

        estado = "conectando"
        aviso = nil
        contadorFrames = 0
        frames = 0
        inicioFps = Date()
        framesEnVentana = 0

        switch ajustes.fuente {
        case .ip:
            guard let url = ajustes.urlStream else {
                estado = "configura la URL del stream"
                return
            }

            fuenteMJPEG.alRecibir = { [weak self] imagen, datos in
                Task { @MainActor in self?.recibir(imagen, datos: datos) }
            }
            fuenteMJPEG.alFallar = { [weak self] mensaje in
                Task { @MainActor in
                    self?.estado = "stream caído"
                    self?.aviso = mensaje
                }
            }
            fuenteMJPEG.alProgreso = { [weak self] total in
                Task { @MainActor in self?.frames = total }
            }
            fuenteMJPEG.iniciar(url: url)

        case .trasera, .delantera:
            fuenteCamara.alRecibir = { [weak self] imagen, datos in
                Task { @MainActor in self?.recibir(imagen, datos: datos) }
            }
            fuenteCamara.alFallar = { [weak self] mensaje in
                Task { @MainActor in
                    self?.estado = "cámara no disponible"
                    self?.aviso = mensaje
                }
            }
            fuenteCamara.alProgreso = { [weak self] total in
                Task { @MainActor in self?.frames = total }
            }
            fuenteCamara.iniciar(posicion: ajustes.fuente == .trasera ? .back : .front)
        }

        Task { [weak self] in
            guard let self else { return }
            await self.detector.seleccionarModelo(self.ajustes.modelo.rawValue)
            await self.detector.preparar()
            self.diagnosticoModelo = await self.detector.diagnostico
            await self.consultarSalud()
        }
        escucharAlertas()
    }

    func detener() {
        fuenteMJPEG.detener()
        fuenteCamara.detener()
        tareaDeteccion?.cancel()
        tareaDeteccion = nil
        tareaAlertas?.cancel()
        tareaAlertas = nil
        ultimasDetecciones = []
        detecciones = []
        estado = "detenido"
    }

    // MARK: - Pipeline

    private func recibir(_ imagen: CGImage, datos: Data) {
        if estado != "en vivo" { estado = "en vivo" }
        // El zoom es digital: se recorta el centro y detector/visor/overlay usan
        // el mismo CGImage recortado, así las cajas siguen alineadas.
        let vista = imagenConZoom(imagen)
        imagenActual = vista
        // El JPEG original alimenta el buffer de clips: sin recomprimir.
        grabador.agregar(datos)
        contadorFrames += 1
        framesEnVentana += 1

        // Si el modelo carga pero no hay ni una detección en ~6 s, algo está mal
        // (modelo sin metadatos Vision, umbral altísimo, escena vacía).
        if aviso == nil, contadorFrames > 60, detecciones.isEmpty, !diagnosticoModelo.isEmpty {
            aviso = "0 detecciones · salidas del modelo: \(diagnosticoModelo)"
        }

        if Date().timeIntervalSince(inicioFps) >= 1 {
            fps = Double(framesEnVentana) / Date().timeIntervalSince(inicioFps)
            inicioFps = Date()
            framesEnVentana = 0
            ajustarPorTemperatura()
        }

        let cada = max(1, ajustes.intervalo)
        guard contadorFrames % cada == 0 else { return }
        // Mailbox de 1: si aún hay una inferencia en curso, tiramos este frame.
        guard tareaDeteccion == nil else { return }

        let umbral = Float(ajustes.umbral)
        let iou = Float(ajustes.iou)
        tareaDeteccion = Task { [weak self] in
            guard let self else { return }
            let resultado = await self.detector.analizar(
                vista,
                umbral: umbral,
                iou: iou,
                numeroFotograma: self.contadorFrames
            )
            await self.aplicar(resultado, imagen: vista)
            self.tareaDeteccion = nil
        }
    }

    /// Zoom digital por recorte central (1x = frame completo, 5x = centro).
    private func imagenConZoom(_ imagen: CGImage) -> CGImage {
        let factor = CGFloat(max(1.0, min(6.0, ajustes.zoom)))
        guard factor > 1.01 else { return imagen }
        let anchoOriginal = CGFloat(imagen.width)
        let altoOriginal = CGFloat(imagen.height)
        let ancho = anchoOriginal / factor
        let alto = altoOriginal / factor
        let rect = CGRect(
            x: (anchoOriginal - ancho) / 2,
            y: (altoOriginal - alto) / 2,
            width: ancho,
            height: alto
        ).integral
        let limitado = rect.intersection(
            CGRect(x: 0, y: 0, width: anchoOriginal, height: altoOriginal)
        )
        guard !limitado.isNull, limitado.width >= 1, limitado.height >= 1 else { return imagen }
        return imagen.cropping(to: limitado) ?? imagen
    }

    private func aplicar(_ resultado: AnalisisLocal, imagen: CGImage) async {
        let estabilizadas = estabilizar(resultado.detecciones)
        detecciones = estabilizadas
        riesgo = resultado.riesgo
        motivo = resultado.motivo
        msInferencia = resultado.milisegundos

        guard let principal = estabilizadas.first else { return }
        await talVezEnviar(imagen, principal: principal, riesgoLocal: resultado.riesgo)
    }

    /// Mezcla cada caja con la del frame anterior de la misma clase si se solapan.
    /// Reduce el temblor de las cajas sin añadir apenas retraso.
    private func estabilizar(_ nuevas: [Deteccion]) -> [Deteccion] {
        var resultado: [Deteccion] = []
        for nueva in nuevas {
            if let previa = ultimasDetecciones.first(where: { actual in
                actual.clase == nueva.clase && iou(actual.caja, nueva.caja) > 0.15
            }) {
                let pesoPrevio: CGFloat = 0.35
                let pesoNuevo: CGFloat = 1.0 - pesoPrevio
                let x = previa.caja.minX * pesoPrevio + nueva.caja.minX * pesoNuevo
                let y = previa.caja.minY * pesoPrevio + nueva.caja.minY * pesoNuevo
                let ancho = previa.caja.width * pesoPrevio + nueva.caja.width * pesoNuevo
                let alto = previa.caja.height * pesoPrevio + nueva.caja.height * pesoNuevo
                let caja = CGRect(x: x, y: y, width: ancho, height: alto)
                resultado.append(Deteccion(clase: nueva.clase, confianza: nueva.confianza, caja: caja))
            } else {
                resultado.append(nueva)
            }
        }
        ultimasDetecciones = resultado
        return resultado
    }

    private func iou(_ a: CGRect, _ b: CGRect) -> CGFloat {
        let interX = max(0, min(a.maxX, b.maxX) - max(a.minX, b.minX))
        let interY = max(0, min(a.maxY, b.maxY) - max(a.minY, b.minY))
        let inter = interX * interY
        let union = a.width * a.height + b.width * b.height - inter
        return union > 0 ? inter / union : 0
    }

    private func talVezEnviar(_ imagen: CGImage, principal: Deteccion, riesgoLocal: String) async {
        guard ajustes.enriquecer, let url = ajustes.urlEventos else { return }
        let ahora = Date()
        guard ahora.timeIntervalSince(ultimoEnvio) >= 5 else { return }
        ultimoEnvio = ahora

        let meta = DatosEvento(
            eventoID: DatosEvento.nuevoID(),
            camara: ajustes.camara,
            clase: principal.clase,
            confianza: principal.confianza,
            cajaNormalizada: principal.caja,
            detecciones: detecciones.count,
            riesgo: riesgoLocal,
            fps: fps
        )

        if riesgoLocal != "bajo" {
            guardarYSubirClip(eventoID: meta.eventoID)
        }

        do {
            let analisis = try await cliente.enviar(url: url, meta: meta, imagen: imagen)
            registrar(analisis)
        } catch {
            descripcion = ""
            accion = ""
        }
    }

    /// Escribe el clip del buffer y lo sube. Todo en segundo plano.
    private func guardarYSubirClip(eventoID: String) {
        let camara = ajustes.camara
        guard let base = URL(string: ajustes.urlSupervisor.trimmingCharacters(in: .whitespaces)) else {
            return
        }

        grabador.guardar(eventoID: eventoID) { [weak self] archivo in
            guard let self, let archivo else { return }
            guard let datos = try? Data(contentsOf: archivo) else { return }

            Task {
                defer { try? FileManager.default.removeItem(at: archivo) }
                try? await self.cliente.subirClip(
                    base: base,
                    eventoID: eventoID,
                    camara: camara,
                    datos: datos
                )
            }
        }
    }

    private func registrar(_ analisis: AnalisisRemoto) {
        descripcion = analisis.descripcion
        accion = analisis.accionSugerida
        riesgo = analisis.riesgo
        motivo = analisis.motivo
        descripcionPobre = analisis.descripcionPobre
        historial.insert(analisis, at: 0)
        if historial.count > 20 { historial.removeLast() }
    }

    // MARK: - Supervisor

    func consultarSalud() async {
        guard let url = ajustes.urlSalud else { return }
        do {
            salud = try await cliente.salud(url: url)
        } catch {
            salud = nil
        }
    }

    private func escucharAlertas() {
        guard let url = ajustes.urlAlertas else { return }
        tareaAlertas = Task { [weak self] in
            guard let self else { return }
            let flujo = await self.cliente.alertas(url: url)
            for await analisis in flujo {
                await MainActor.run { self.registrar(analisis) }
            }
        }
    }

    // MARK: - Térmica

    private func ajustarPorTemperatura() {
        switch ProcessInfo.processInfo.thermalState {
        case .serious, .critical:
            if ajustes.intervalo < 4 { ajustes.intervalo = 4 }
            aviso = "iPhone caliente: bajé la frecuencia de análisis"
        default:
            break
        }
    }
}
