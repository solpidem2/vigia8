import SwiftUI
import UIKit

// MARK: - Vista principal

struct ContenidoView: View {
    @EnvironmentObject private var motor: MotorVigia
    @Environment(\.scenePhase) private var fase
    @State private var mostrarAjustes = false

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()

            VistaVideo(imagen: motor.imagenActual)
                .ignoresSafeArea()

            VistaOverlay(detecciones: motor.detecciones)
                .ignoresSafeArea()
                .allowsHitTesting(false)

            VStack(spacing: 0) {
                BarraSuperior(mostrarAjustes: $mostrarAjustes)
                Spacer(minLength: 0)
                TarjetaEstado()
            }
        }
        .sheet(isPresented: $mostrarAjustes) {
            AjustesView(ajustes: motor.ajustes) {
                motor.detener()
                motor.iniciar()
            }
        }
        .onAppear {
            if motor.estado == "detenido" { motor.iniciar() }
        }
        .onChange(of: fase) { nueva in
            // iOS corta el video en segundo plano: liberamos el socket al salir y
            // reconectamos al volver, en vez de dejar el stream zombi.
            switch nueva {
            case .active:
                if motor.estado == "detenido" { motor.iniciar() }
            case .background:
                motor.detener()
            default:
                break
            }
        }
    }
}

// MARK: - Video

/// Pinta el último frame decodificado. `CALayer.contents` evita crear una
/// `UIImage` por frame (presupuesto de memoria para 2 GB).
struct VistaVideo: UIViewRepresentable {
    var imagen: CGImage?

    func makeUIView(context: Context) -> UIView {
        let vista = UIView()
        vista.backgroundColor = .black
        vista.layer.contentsGravity = .resizeAspect
        vista.layer.masksToBounds = true
        return vista
    }

    func updateUIView(_ vista: UIView, context: Context) {
        guard let imagen else { return }
        vista.layer.contents = imagen
    }
}

// MARK: - Overlay de detecciones

struct VistaOverlay: View {
    let detecciones: [Deteccion]

    var body: some View {
        GeometryReader { geo in
            ForEach(detecciones) { deteccion in
                let caja = CGRect(
                    x: deteccion.caja.minX * geo.size.width,
                    y: deteccion.caja.minY * geo.size.height,
                    width: deteccion.caja.width * geo.size.width,
                    height: deteccion.caja.height * geo.size.height
                )
                let color = colorPara(deteccion.clase)

                Rectangle()
                    .stroke(color, lineWidth: 2)
                    .frame(width: caja.width, height: caja.height)
                    .position(x: caja.midX, y: caja.midY)

                Text("\(deteccion.clase) \(Int(deteccion.confianza * 100))%")
                    .font(.caption2.bold())
                    .padding(.horizontal, 4)
                    .padding(.vertical, 2)
                    .background(color.opacity(0.85))
                    .foregroundStyle(.black)
                    .position(x: caja.midX, y: max(10, caja.minY - 10))
            }
        }
    }

    private func colorPara(_ clase: String) -> Color {
        switch clase {
        case "person": return .green
        case "knife", "baseball bat": return .red
        case "car", "truck", "bus", "motorcycle": return .orange
        default: return .cyan
        }
    }
}

// MARK: - Barra superior

struct BarraSuperior: View {
    @EnvironmentObject private var motor: MotorVigia
    @Binding var mostrarAjustes: Bool

    var body: some View {
        HStack(spacing: 12) {
            Indicador(activo: motor.estado == "en vivo", texto: motor.estado)

            Text(String(format: "%.1f fps", motor.fps))
                .font(.caption.monospacedDigit())
                .foregroundStyle(.white.opacity(0.8))

            Text(String(format: "%.0f ms", motor.msInferencia))
                .font(.caption.monospacedDigit())
                .foregroundStyle(.white.opacity(0.8))

            Spacer()

            EtiquetaSupervisor()
                .environmentObject(motor)

            Button {
                mostrarAjustes = true
            } label: {
                Image(systemName: "gearshape.fill")
                    .font(.title3)
                    .foregroundStyle(.white)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .background(.black.opacity(0.45))
    }
}

struct Indicador: View {
    let activo: Bool
    let texto: String

    var body: some View {
        HStack(spacing: 6) {
            Circle()
                .fill(activo ? Color.green : Color.orange)
                .frame(width: 8, height: 8)
            Text(texto)
                .font(.caption.bold())
                .foregroundStyle(.white)
        }
    }
}

struct EtiquetaSupervisor: View {
    @EnvironmentObject private var motor: MotorVigia

    var body: some View {
        let disponible = motor.salud?.vlmDisponible == true
        HStack(spacing: 4) {
            Image(systemName: disponible ? "brain" : "brain.head.profile")
                .font(.caption2)
            Text(disponible ? "IA local" : "sin IA")
                .font(.caption2.bold())
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(disponible ? Color.blue.opacity(0.85) : Color.gray.opacity(0.6))
        .foregroundStyle(.white)
        .clipShape(Capsule())
    }
}

// MARK: - Tarjeta inferior

struct TarjetaEstado: View {
    @EnvironmentObject private var motor: MotorVigia

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(motor.riesgo.uppercased())
                    .font(.caption.bold())
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(colorRiesgo.opacity(0.9))
                    .foregroundStyle(.black)
                    .clipShape(Capsule())

                if !motor.descripcion.isEmpty {
                    Text("describe: IA local")
                        .font(.caption2)
                        .foregroundStyle(.white.opacity(0.5))
                }
                Spacer()
                Text(String(format: "%.0f det", Double(motor.detecciones.count)))
                    .font(.caption2.monospacedDigit())
                    .foregroundStyle(.white.opacity(0.6))
            }

            if !motor.descripcion.isEmpty {
                Text(motor.descripcion)
                    .font(.callout)
                    .foregroundStyle(.white)
                if motor.descripcionPobre {
                    Label(
                        "descripción poco fiable (modelo pequeño)",
                        systemImage: "exclamationmark.bubble"
                    )
                    .font(.caption2)
                    .foregroundStyle(.orange)
                }
            } else if !motor.motivo.isEmpty {
                Text(motor.motivo)
                    .font(.callout)
                    .foregroundStyle(.white.opacity(0.85))
            }

            if !motor.accion.isEmpty && motor.accion != "Ninguna" {
                Label(motor.accion, systemImage: "exclamationmark.triangle")
                    .font(.caption)
                    .foregroundStyle(.yellow)
            }

            if let aviso = motor.aviso {
                Text(aviso)
                    .font(.caption2)
                    .foregroundStyle(.orange)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(.black.opacity(0.6))
    }

    private var colorRiesgo: Color {
        switch motor.riesgo {
        case "alto": return .red
        case "medio": return .yellow
        default: return .green
        }
    }
}

// MARK: - Ajustes

struct AjustesView: View {
    @ObservedObject var ajustes: Ajustes
    var alGuardar: () -> Void

    @Environment(\.dismiss) private var cerrar

    var body: some View {
        NavigationStack {
            Form {
                Section("Conexiones") {
                    Picker("Fuente de video", selection: $ajustes.fuente) {
                        ForEach(FuenteVideo.allCases) { opcion in
                            Text(opcion.titulo).tag(opcion)
                        }
                    }

                    TextField("Supervisor (http://ip:8080)", text: $ajustes.urlSupervisor)
                        .keyboardType(.URL)
                        .autocorrectionDisabled()
                        .textInputAutocapitalization(.never)

                    if ajustes.fuente == .ip {
                        TextField("Stream MJPEG del gateway", text: $ajustes.urlMJPEG)
                            .keyboardType(.URL)
                            .autocorrectionDisabled()
                            .textInputAutocapitalization(.never)
                    } else {
                        Text("Con la cámara del iPhone no se usa el gateway ni la URL del stream.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }

                    TextField("Identificador de cámara", text: $ajustes.camara)
                        .autocorrectionDisabled()
                        .textInputAutocapitalization(.never)
                }

                Section("Detección") {
                    Stepper("Analizar 1 de cada \(ajustes.intervalo) frames",
                            value: $ajustes.intervalo, in: 1...10)
                    VStack(alignment: .leading) {
                        Text("Confianza mínima: \(ajustes.umbral, specifier: "%.2f")")
                        Slider(value: $ajustes.umbral, in: 0.10...0.90, step: 0.05)
                    }
                    Toggle("Pedir descripción a la IA local", isOn: $ajustes.enriquecer)
                }

                Section("Ayuda") {
                    Text("El supervisor se levanta con: uvicorn app.main:app --host 0.0.0.0 --port 8080")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("El stream sale de go2rtc: http://IP:1984/api/stream.mjpeg?src=NOMBRE")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("Para la cámara del iPhone concede el permiso de Cámara cuando lo pida.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Ajustes")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Aplicar") {
                        cerrar()
                        alGuardar()
                    }
                }
            }
        }
    }
}
