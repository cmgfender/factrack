// Factrack brand tokens for SwiftUI (iOS, tvOS, macOS).
// Generated from tokens.json; keep both in step.
import SwiftUI
#if canImport(UIKit)
import UIKit
#elseif canImport(AppKit)
import AppKit
#endif

public enum FactrackBrand {
    public static let signal = Color(hex: 0xFF4A2B)
    public static let signalLight = Color(hex: 0xFF7A3D)
    /// Accent text and buttons on light backgrounds.
    public static let signalText = Color(hex: 0xD63A1C)
    /// Accent on dark backgrounds (use ink for text on top of it).
    public static let signalBright = Color(hex: 0xFF6A4D)
    public static let ink = Color(hex: 0x16110F)
    public static let blush = Color(hex: 0xFFD9CC)

    // Adaptive colours: light and dark values switch with the system appearance.
    public static let background = Color(light: 0xFFFFFF, dark: 0x0D0B0A)
    public static let surface = Color(light: 0xFAF7F6, dark: 0x16110F)
    public static let text = Color(light: 0x16110F, dark: 0xF5F0EE)
    public static let muted = Color(light: 0x6B5F5A, dark: 0xB8ACA7)
    /// Accent text, links and buttons: signal-text on light, signal-bright on dark.
    public static let accent = Color(light: 0xD63A1C, dark: 0xFF6A4D)
    /// Label colour on top of `accent`.
    public static let accentInk = Color(light: 0xFFFFFF, dark: 0x16110F)
    /// The on-screen note card. tvOS apps are usually dark, so this is ink there.
    public static let noteCard = Color(light: 0xFFFFFF, dark: 0x16110F)
    public static let noteText = Color(light: 0x16110F, dark: 0xF5F0EE)

    public static let gradient = LinearGradient(
        colors: [signalLight, signal], startPoint: .topLeading, endPoint: .bottomTrailing)

    /// Manrope if the app bundles it (OFL, Google Fonts), otherwise the system font.
    public static func display(_ size: CGFloat) -> Font {
        .custom("Manrope-ExtraBold", size: size, relativeTo: .title)
    }
    public static func ui(_ size: CGFloat) -> Font {
        .custom("Manrope-Medium", size: size, relativeTo: .body)
    }
}

extension Color {
    init(hex: UInt32) {
        self.init(.sRGB,
                  red: Double((hex >> 16) & 0xFF) / 255,
                  green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255,
                  opacity: 1)
    }
}

extension Color {
    init(light: UInt32, dark: UInt32) {
        #if canImport(UIKit)
        self.init(UIColor { $0.userInterfaceStyle == .dark ? UIColor(Color(hex: dark)) : UIColor(Color(hex: light)) })
        #elseif canImport(AppKit)
        self.init(NSColor(name: nil) { $0.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? NSColor(Color(hex: dark)) : NSColor(Color(hex: light)) })
        #else
        self.init(hex: light)
        #endif
    }
}
