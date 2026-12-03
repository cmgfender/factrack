# Generates the Factrack (Playhead) brand kit SVG masters.
import os, json
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.transformPen import TransformPen

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SIGNAL, SIGNAL2, INK, WHITE, BLUSH = '#ff4a2b', '#ff7a3d', '#16110f', '#ffffff', '#ffd9cc'
def w(path, s):
    p = os.path.join(OUT, path); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w').write(s)

# --- wordmark: Manrope 800 outlined, tracking -0.03em ---
F = TTFont(os.environ.get('MANROPE_800', 'Manrope-ExtraBold.ttf'))
gs, cmap, hmtx = F.getGlyphSet(), F.getBestCmap(), F['hmtx']
UPM = F['head'].unitsPerEm
def word_path(text, track=-0.03):
    x, parts = 0, []
    for ch in text:
        g = cmap[ord(ch)]
        pen = SVGPathPen(gs)
        gs[g].draw(TransformPen(pen, (1, 0, 0, -1, x, 0)))
        parts.append(pen.getCommands())
        x += hmtx[g][0] + track * UPM
    x -= track * UPM
    bp = BoundsPen(gs); xmin = 1e9; ymin = 1e9; ymax = -1e9
    x2 = 0
    for ch in text:
        g = cmap[ord(ch)]; b = BoundsPen(gs); gs[g].draw(b)
        if b.bounds:
            ymin = min(ymin, b.bounds[1]); ymax = max(ymax, b.bounds[3])
        x2 += hmtx[g][0] + track * UPM
    return ' '.join(parts), x, ymin, ymax
WP, WW, WYMIN, WYMAX = word_path('factrack')
# wordmark viewBox in font units: x 0..WW, y -WYMAX..-WYMIN
def wordmark_svg(fill):
    h = WYMAX - WYMIN
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {-WYMAX:.0f} {WW:.0f} {h:.0f}" '
            f'width="{WW/h*100:.0f}" height="100" role="img" aria-label="Factrack"><path fill="{fill}" d="{WP}"/></svg>\n')

# --- the mark (100 grid) ---
def tag(x, y, w_, h, f, notch=7):
    return (f'<rect x="{x}" y="{y}" width="{w_}" height="{h}" rx="{h*.28:.2f}" fill="{f}"/>'
            f'<path d="M{x+w_/2-notch*.72:.2f} {y+h-1}L{x+w_/2:.2f} {y+h+notch}L{x+w_/2+notch*.72:.2f} {y+h-1}Z" fill="{f}"/>')
def glyph(fg, track_opacity=.45, lines=None):
    s = (f'<line x1="18" y1="70" x2="82" y2="70" stroke="{fg}" stroke-opacity="{track_opacity}" stroke-width="6" stroke-linecap="round"/>'
         f'<line x1="18" y1="70" x2="56" y2="70" stroke="{fg}" stroke-width="6" stroke-linecap="round"/>'
         f'<circle cx="56" cy="70" r="7" fill="{fg}"/>' + tag(36, 26, 40, 26, fg))
    if lines:
        s += f'<rect x="43" y="33" width="24" height="4.5" rx="2.25" fill="{lines}"/><rect x="43" y="41" width="15" height="4.5" rx="2.25" fill="{lines}" opacity=".55"/>'
    return s
GRAD = f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{SIGNAL2}"/><stop offset="1" stop-color="{SIGNAL}"/></linearGradient></defs>'
def mark_tile(rx=22, grad=True, lines=False, size=None):
    bg = 'url(#g)' if grad else SIGNAL
    wh = f' width="{size}" height="{size}"' if size else ''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"{wh} role="img" aria-label="Factrack">'
            f'{GRAD if grad else ""}<rect width="100" height="100" rx="{rx}" fill="{bg}"/>{glyph(WHITE, lines=SIGNAL if lines else None)}</svg>\n')
def mark_glyph(fg):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="14 20 72 58" role="img" aria-label="Factrack">{glyph(fg)}</svg>\n'

# --- lockup: tile + wordmark ---
def lockup(ink, bg=None):
    h = WYMAX - WYMIN; s = 44 / (1440 / 1.0)  # scale so cap/x-height reads well next to a 64px tile
    s = 52 / h
    ww = WW * s; tile = 64; gap = 18; W = tile + gap + ww; H = 64
    ty = (H - h * s) / 2 + WYMAX * s
    bgr = f'<rect width="{W+48:.0f}" height="{H+48}" fill="{bg}"/>' if bg else ''
    off = 24 if bg else 0
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W+2*off:.0f} {H+2*off}" role="img" aria-label="Factrack">{bgr}{GRAD}'
            f'<g transform="translate({off},{off})"><rect width="64" height="64" rx="14" fill="url(#g)"/>'
            f'<g transform="scale(.64)">{glyph(WHITE)}</g>'
            f'<path fill="{ink}" transform="translate({tile+gap},{ty:.2f}) scale({s:.5f})" d="{WP}"/></g></svg>\n')

w('logo/factrack-mark.svg', mark_tile())
w('logo/factrack-mark-flat.svg', mark_tile(grad=False))
w('logo/factrack-glyph-signal.svg', mark_glyph(SIGNAL))
w('logo/factrack-glyph-white.svg', mark_glyph(WHITE))
w('logo/factrack-glyph-ink.svg', mark_glyph(INK))
w('logo/factrack-wordmark-ink.svg', wordmark_svg(INK))
w('logo/factrack-wordmark-white.svg', wordmark_svg(WHITE))
w('logo/factrack-lockup-light.svg', lockup(INK))
w('logo/factrack-lockup-dark.svg', lockup(WHITE))
w('web/favicon.svg', mark_tile(rx=24, grad=False))

# --- tvOS layers: "Ember" (chosen 2026-12-03). A glowing orange note in a dark room,
# with the playhead dot below it. 400x240 design grid; rendered at 1x/2x/App Store.
TW, TH = 400, 240
def grain(seed, n, col, op, W=TW, H=TH):
    s = seed; out = ''
    for _ in range(n):
        s = s*16807 % 2147483647; x = s % W; s = s*16807 % 2147483647; y = s % H
        out += f'<circle cx="{x}" cy="{y}" r=".7" fill="{col}" opacity="{op}"/>'
    return out
TV_BACK = ('<defs><radialGradient id="eb" cx=".5" cy=".38" r=".75"><stop offset="0" stop-color="#4a1a0e"/>'
           '<stop offset=".55" stop-color="#1a0d09"/><stop offset="1" stop-color="#0b0706"/></radialGradient></defs>'
           f'<rect width="{TW}" height="{TH}" fill="url(#eb)"/>{grain(7, 260, "#ffb08a", .12)}')
TV_MID = ('<defs><radialGradient id="eg" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#ff5a2e" stop-opacity=".55"/>'
          '<stop offset="1" stop-color="#ff5a2e" stop-opacity="0"/></radialGradient></defs>'
          '<ellipse cx="200" cy="118" rx="150" ry="95" fill="url(#eg)"/><ellipse cx="200" cy="186" rx="70" ry="9" fill="#000" opacity=".45"/>')
EMBER_NOTE = 'M155.6 62H244.4Q272 62 272 89.6V126.4Q272 154 244.4 154H213.248L200.0 168.72L186.752 154H155.6Q128 154 128 126.4V89.6Q128 62 155.6 62Z'
def ember_note(fill='url(#et)', rim=True, line='#fff', dot='#fff'):
    d = ('<defs><linearGradient id="et" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff9a5a"/><stop offset=".5" stop-color="#ff5a30"/>'
         '<stop offset="1" stop-color="#e2381a"/></linearGradient><linearGradient id="eh" x1="0" y1="0" x2="0" y2="1">'
         '<stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>')
    t = f'<path d="{EMBER_NOTE}" fill="{fill}"/>'
    if rim: t += f'<path d="{EMBER_NOTE}" fill="none" stroke="url(#eh)" stroke-width="2.5"/>'
    return (d + t + f'<rect x="152" y="88" width="78" height="11" rx="5.5" fill="{line}"/>'
            f'<rect x="152" y="110" width="50" height="11" rx="5.5" fill="{line}" opacity=".6"/><circle cx="200" cy="182" r="7" fill="{dot}"/>')
TV_FRONT = ember_note()
def tv_layer(content):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {TW} {TH}">{content}</svg>\n'
w('tvos/layers/back.svg', tv_layer(TV_BACK))
w('tvos/layers/middle.svg', tv_layer(TV_MID))
w('tvos/layers/front.svg', tv_layer(TV_FRONT))
w('tvos/layers/flat.svg', tv_layer(TV_BACK + TV_MID + TV_FRONT))

# --- top shelf (1920x720 and wide 2320x720) ---
def top_shelf(W):  # dark, to match the Ember icon
    H = 720; s = 120 / (WYMAX - WYMIN)
    line_y = 430; x0, x1 = 120, W - 120; ph = x0 + (x1 - x0) * .58
    tags = glow = ''
    for frac, sc, op in [(.16, .55, .35), (.36, .7, .5), (.58, 1.0, 1), (.8, .62, .3)]:
        cx = x0 + (x1 - x0) * frac; tw, th = 300 * sc, 160 * sc
        ty_ = line_y - 60*sc - th - 40*sc
        tags += f'<g opacity="{op}">{tag(cx-tw/2, ty_, tw, th, "url(#ng)" if sc == 1.0 else "#ff6a4d", notch=26*sc)}</g>'
        if sc == 1.0:
            tags += f'<rect x="{cx-tw/2+48}" y="{ty_+44}" width="184" height="22" rx="11" fill="#fff"/><rect x="{cx-tw/2+48}" y="{ty_+88}" width="116" height="22" rx="11" fill="#fff" opacity=".55"/>'
            glow = f'<ellipse cx="{cx}" cy="{ty_+th/2}" rx="560" ry="330" fill="url(#gl)"/>'
        tags += f'<rect x="{cx-3}" y="{line_y-14}" width="6" height="28" rx="3" fill="#fff" opacity="{op*.6:.2f}"/>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}"><defs>'
            '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1c120e"/><stop offset="1" stop-color="#0b0706"/></linearGradient>'
            '<radialGradient id="gl"><stop offset="0" stop-color="#ff4a2b" stop-opacity=".42"/><stop offset=".5" stop-color="#ff4a2b" stop-opacity=".12"/><stop offset="1" stop-color="#ff4a2b" stop-opacity="0"/></radialGradient>'
            f'<linearGradient id="ng" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{SIGNAL2}"/><stop offset="1" stop-color="{SIGNAL}"/></linearGradient></defs>'
            f'<rect width="{W}" height="{H}" fill="url(#bg)"/>{glow}{tags}'
            f'<line x1="{x0}" y1="{line_y}" x2="{x1}" y2="{line_y}" stroke="#fff" stroke-opacity=".16" stroke-width="14" stroke-linecap="round"/>'
            f'<line x1="{x0}" y1="{line_y}" x2="{ph:.0f}" y2="{line_y}" stroke="#ff6a4d" stroke-width="14" stroke-linecap="round"/>'
            f'<circle cx="{ph:.0f}" cy="{line_y}" r="22" fill="#fff" stroke="#ff6a4d" stroke-width="6"/>'
            f'<path fill="#f5f0ee" transform="translate({x0},{line_y+80+WYMAX*s:.1f}) scale({s:.5f})" d="{WP}"/></svg>\n')
w('tvos/top-shelf.svg', top_shelf(1920))
w('tvos/top-shelf-wide.svg', top_shelf(2320))

# --- iOS / generic app icon (square, full bleed, OS applies the mask) ---
# The iOS icon is the Ember tvOS icon cropped square around the note (same art in light and dark).
IOS_VB = '85 10 230 230'
w('icons/app-icon.svg', f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{IOS_VB}">{TV_BACK}{TV_MID}{TV_FRONT}</svg>\n')

# --- README headers + social preview ---
def header(W, H, ink, bg, sub, tagline=True):
    h = WYMAX - WYMIN; s = 96 / h; ww = WW * s; tile = 120; gap = 32
    total = tile + gap + ww; x = (W - total) / 2; y = H / 2 - (30 if tagline else 0)
    t = (f'<text x="{W/2}" y="{y+tile/2+70}" text-anchor="middle" font-family="Manrope, Inter, -apple-system, Segoe UI, sans-serif" font-weight="500" font-size="30" fill="{sub}">The story behind every scene. An open trivia track for movies and TV.</text>') if tagline else ''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">{GRAD}<rect width="{W}" height="{H}" fill="{bg}"/>'
            f'<g transform="translate({x:.1f},{y-tile/2:.1f})"><rect width="{tile}" height="{tile}" rx="27" fill="url(#g)"/><g transform="scale(1.2)">{glyph(WHITE)}</g>'
            f'<path fill="{ink}" transform="translate({tile+gap},{(tile-h*s)/2+WYMAX*s:.2f}) scale({s:.5f})" d="{WP}"/></g>{t}</svg>\n')
w('readme/header-light.svg', header(1280, 400, INK, WHITE, '#6b5f5a'))
w('readme/header-dark.svg', header(1280, 400, WHITE, '#0d0d10', '#b8aca7'))
w('social/social-preview.svg', header(1280, 640, WHITE, INK, '#d9ccc7'))
print('ok', WW, WYMIN, WYMAX)

# --- iOS dark and tinted app icons (iOS 18+ appearances) ---
DARKBG = '<defs><linearGradient id="d" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2a201c"/><stop offset="1" stop-color="#120e0c"/></linearGradient></defs>'
w('icons/app-icon-dark.svg', f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{IOS_VB}">{TV_BACK}{TV_MID}{TV_FRONT}</svg>\n')
w('icons/app-icon-tinted.svg', f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{IOS_VB}"><rect x="0" y="0" width="{TW}" height="{TH}" fill="#000"/>'
  + ember_note(fill='#fff', rim=False, line='#000', dot='#fff') + '</svg>\n')
w('logo/factrack-mark-dark.svg', f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" role="img" aria-label="Factrack">{DARKBG}'
  f'<rect width="100" height="100" rx="22" fill="url(#d)"/>{glyph("#ff6a4d", track_opacity=.4)}</svg>\n')
# favicon that follows the browser theme
w('web/favicon.svg', '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><style>.t{fill:#ff4a2b}.g{fill:#fff;stroke:#fff}'
  '@media (prefers-color-scheme: dark){.t{fill:#ff6a4d}.g{fill:#16110f;stroke:#16110f}}</style>'
  '<rect class="t" width="100" height="100" rx="24"/>'
  + glyph('#fff').replace('fill="#fff"', 'class="g"').replace('stroke="#fff"', 'class="g"') + '</svg>\n')
