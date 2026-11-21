import SwiftUI

@main
struct Vigia8App: App {
    @StateObject private var motor = MotorVigia()

    var body: some Scene {
        WindowGroup {
            ContenidoView()
                .environmentObject(motor)
                .preferredColorScheme(.dark)
        }
    }
}
