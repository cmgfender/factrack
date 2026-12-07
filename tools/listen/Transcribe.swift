// Transcribe an audio file with Apple's on-device SpeechAnalyzer and print JSON lines:
// {"start": seconds, "end": seconds, "text": "..."} per final result.
// Build: swiftc -O -parse-as-library Transcribe.swift -o transcribe   (macOS 26+ SDK)
// Run:   ./transcribe input.m4a > out.jsonl
import Foundation
import AVFoundation
import Speech

@main
struct Transcribe {
    static func main() async throws {
        let args = CommandLine.arguments
        guard args.count >= 2 else { FileHandle.standardError.write("usage: transcribe <audio>\n".data(using: .utf8)!); exit(2) }
        let url = URL(fileURLWithPath: args[1])
        let locale = Locale(identifier: args.count > 2 ? args[2] : "en-US")
        let transcriber = SpeechTranscriber(locale: locale,
                                            transcriptionOptions: [],
                                            reportingOptions: [],
                                            attributeOptions: [.audioTimeRange])
        if let req = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
            try await req.downloadAndInstall()
        }
        let analyzer = SpeechAnalyzer(modules: [transcriber])
        let file = try AVAudioFile(forReading: url)
        let started = Date()
        let collector = Task {
            for try await r in transcriber.results {
                let text = String(r.text.characters)
                let s = r.range.start.seconds, e = r.range.end.seconds
                let obj: [String: Any] = ["start": s, "end": e, "text": text]
                let data = try JSONSerialization.data(withJSONObject: obj)
                print(String(data: data, encoding: .utf8)!)
                fflush(stdout)
            }
        }
        try await analyzer.start(inputAudioFile: file, finishAfterFile: true)
        try await collector.value
        FileHandle.standardError.write("done in \(Int(Date().timeIntervalSince(started))) s\n".data(using: .utf8)!)
    }
}
