# Factrack brand kit

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="readme/header-dark.png">
  <img alt="Factrack: the story behind every scene" src="readme/header-light.png">
</picture>

The Factrack mark is a **note pinned to the timeline**: a fact that sits at one moment in the film. Everything here has a
light and a dark version.

## Name

- Write **Factrack** in sentences. The logo is lowercase (`factrack`); text is not.
- One title's notes is "a factrack" (lowercase), like "a subtitle track".
- Product names: Factrack for Apple TV, Factrack Server, Factrack Community Notes, the Factrack format.
- Taglines: "The story behind every scene." (app, store) and "An open trivia track for movies and TV." (spec, GitHub, posts).

## Logo files

| Use | Light background | Dark background |
| --- | --- | --- |
| Lockup (mark + name) | [`logo/factrack-lockup-light.svg`](logo/factrack-lockup-light.svg) | [`logo/factrack-lockup-dark.svg`](logo/factrack-lockup-dark.svg) |
| Mark (app-style tile) | [`logo/factrack-mark.svg`](logo/factrack-mark.svg) | same tile, or [`logo/factrack-mark-dark.svg`](logo/factrack-mark-dark.svg) |
| Glyph only (no tile) | [`logo/factrack-glyph-signal.svg`](logo/factrack-glyph-signal.svg) or [`-ink`](logo/factrack-glyph-ink.svg) | [`logo/factrack-glyph-white.svg`](logo/factrack-glyph-white.svg) |
| Wordmark | [`logo/factrack-wordmark-ink.svg`](logo/factrack-wordmark-ink.svg) | [`logo/factrack-wordmark-white.svg`](logo/factrack-wordmark-white.svg) |

PNG exports are in [`logo/png/`](logo/png). The wordmark is outlined Manrope ExtraBold with -3% tracking, so it needs no font.

Give the logo clear space of at least half the tile's width on every side. Don't recolour, rotate, outline or
stretch it, and don't put the orange tile on an orange or busy background.

**Third-party apps:** you're welcome to say your app "works with Factrack" and show the mark next to that text. Please
don't make your app's own icon from the Factrack mark, so people can tell the official apps apart.

## App icons

The app icon is **Ember**: the orange note glowing in a dark room, with the playhead dot below it. It has no letters, and its three tvOS layers (dark room, glow and shadow, note) give it depth when it's focused.

![Ember app icon](tvos/preview/app-icon.png)

| Platform | Files |
| --- | --- |
| Apple TV (layered, parallax) | [`tvos/Assets.xcassets`](tvos/Assets.xcassets): drop the `App Icon & Top Shelf Image.brandassets` folder into the app's asset catalog. It has the 400x240 icon (1x, 2x), the 1280x768 App Store icon (Back, Middle, Front layers), and both Top Shelf images. |
| iPhone and iPad | [`ios/AppIcon.appiconset`](ios/AppIcon.appiconset): one 1024px icon each for light, dark and tinted (iOS 18+). |
| Web | [`web/`](web): `favicon.svg` (follows the browser's light or dark theme), `favicon.ico`, PNGs at 16 to 512, and `apple-touch-icon.png`. |
| GitHub | [`social/social-preview.png`](social/social-preview.png) (repo Settings > Social preview) and the README headers in [`readme/`](readme). |

tvOS has no dark app icon: the system shows the same icon in both modes. Ember is dark by design, so it sits well in both, and the Top Shelf images match it. On iOS the light and dark icons are the same art; the tinted one is the white note on black.

## Colour

Brand fills (the orange, the gradient, the icons) are the same in light and dark. Only surfaces and accent text switch.

| Token | Hex | Use |
| --- | --- | --- |
| Signal | `#ff4a2b` | Icons, the note tag, timeline progress. Not for small text. |
| Signal light | `#ff7a3d` | Top-left stop of the brand gradient (135°). |
| Signal text | `#d63a1c` | Accent text and buttons on light (4.7:1 with white). |
| Signal bright | `#ff6a4d` | Accent on dark (6.6:1 with ink text on it). |
| Ink | `#16110f` | Text, dark surfaces. |
| Blush | `#ffd9cc` | Soft highlight on light. |

| Theme token | Light | Dark |
| --- | --- | --- |
| Background | `#ffffff` | `#0d0b0a` |
| Surface | `#faf7f6` | `#16110f` |
| Surface 2 | `#f3eeec` | `#211a17` |
| Line | `#e8e1de` | `#332824` |
| Text | `#16110f` | `#f5f0ee` |
| Muted text | `#6b5f5a` | `#b8aca7` |
| Accent (text, buttons) | `#d63a1c` | `#ff6a4d` |
| Label on accent | `#ffffff` | `#16110f` |
| Note card | `#ffffff` | `#16110f` |
| Note label | `#d63a1c` | `#ff6a4d` |

All text pairs pass WCAG AA (4.5:1 or better). Ready-made tokens:
[`tokens/tokens.json`](tokens/tokens.json), [`tokens/factrack.css`](tokens/factrack.css) (follows
`prefers-color-scheme`, or set `data-theme="light|dark"`), [`tokens/FactrackBrand.swift`](tokens/FactrackBrand.swift)
(adaptive SwiftUI colours), and named colour sets in `tvos/Assets.xcassets/Brand`.

## Type

- **Manrope** ExtraBold for titles, Medium for UI and notes on TV.
- **Inter** for long text on the web and in docs.
- Both are free on Google Fonts under the SIL Open Font License.

## Notes on screen

A note is a card in the lower left: a short label line in the accent colour ("Note 3 of 19 · From the novella"), then
the fact, under about 30 words. On TV, use the dark note card by default; the white card is for light screens.

## Rebuilding

Everything is drawn in code. `source/gen.py` writes the SVGs (needs `fonttools` and the Manrope ExtraBold TTF),
`source/render.js` exports the PNGs with Playwright. Change a value there, not in the exported files.
The tvOS layer PNGs land in `tvos/png/` (not kept in git); copy them into the asset catalog. Previews of the flat icon
and the Top Shelf image are in [`tvos/preview/`](tvos/preview).
