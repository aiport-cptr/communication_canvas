import SwiftUI

@main
struct CommunicationCanvasApp: App {
    @StateObject private var model = AppViewModel()

    var body: some Scene {
        WindowGroup("Communication Canvas") {
            ContentView()
                .environmentObject(model)
                .onAppear { model.start() }
        }
        .defaultSize(width: 1180, height: 760)
        .windowResizability(.contentMinSize)
    }
}
