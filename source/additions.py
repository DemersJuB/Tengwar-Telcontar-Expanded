"""Import glyphs from other fonts into a built Tengwar Telcontar OpenType font.

python3 additions.py in.ttf out.ttf additions.json <style>

additions.json:
{
  "imports": [
    {"source": "path/to/font.ttf",        (relative to the json file)
     "styles": ["regular"],               (which builds receive these glyphs)
     "scale": 1.0,
     "glyphs": {"uniE070": "U+00F0", ...} (destination glyph -> source glyph name or U+code,
                                           or {"glyph": name, "offset": [dx, dy]})
    }
  ]
}

Existing destination glyphs keep their name (so every GSUB/GPOS rule that refers to them
still applies) and get the source outline and advance width. Destination names that do
not exist yet are created and mapped in cmap when they look like uniXXXX.
TrueType instructions of imported glyphs are dropped: they call the source font's own
hinting functions.
"""
import sys, json, os, copy
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib.tables._g_l_y_f import Glyph

src_path, dst_path, spec_path, style = sys.argv[1:5]
spec = json.load(open(spec_path))
base_dir = os.path.dirname(os.path.abspath(spec_path))

font = TTFont(src_path)
glyf, hmtx = font['glyf'], font['hmtx']
order = font.getGlyphOrder()
report = []

for imp in spec.get('imports', []):
    if style not in imp.get('styles', ['regular', 'bold']):
        continue
    sfont = TTFont(os.path.join(base_dir, imp['source']))
    scmap = sfont.getBestCmap()
    sgs = sfont.getGlyphSet()
    scale = float(imp.get('scale', 1.0))
    for dst, src in imp['glyphs'].items():
        dx = dy = 0
        if isinstance(src, dict):           # {"glyph": name, "offset": [dx, dy]}
            dx, dy = src.get('offset', (0, 0))
            src = src['glyph']
        sname = scmap[int(src[2:], 16)] if src.startswith('U+') else src
        pen = TTGlyphPen(None)
        if scale != 1 or dx or dy:
            sgs[sname].draw(TransformPen(pen, (scale, 0, 0, scale, dx, dy)))
        else:
            sgs[sname].draw(pen)
        g = pen.glyph()                     # outlines only, no instructions
        adv = round(sfont['hmtx'][sname][0] * scale)
        if dst not in glyf.glyphs:
            order.append(dst)
            font.setGlyphOrder(order)
            glyf.glyphOrder = order
            if dst.startswith('uni') and len(dst) == 7:
                for t in font['cmap'].tables:
                    if t.isUnicode():
                        t.cmap[int(dst[3:], 16)] = dst
            action = 'added'
        else:
            action = 'replaced'
        glyf.glyphs[dst] = g
        g.recalcBounds(glyf)
        hmtx.metrics[dst] = (adv, getattr(g, 'xMin', 0))
        report.append('%s %s <- %s:%s (advance %d)' % (action, dst, os.path.basename(imp['source']), sname, adv))

# underline segments for new tengwar forms, drawn in the style of the font's own segments:
# "underline_segments": {"uline_x": [[x0, x1], ...]}  (pieces of the band, rounded ends)
def band_piece(pen, a, b, y0=-319, y1=-244):
    pen.moveTo((a + 61, y0))
    pen.lineTo((a + 52, y0))
    pen.qCurveTo((a + 16, y0), (a, y0 + 3), (a, y0 + 11))
    pen.qCurveTo((a, y0 + 28), (a + 45, y1 - 6), (a + 63, y1 - 1))
    pen.qCurveTo((a + 66, y1), (a + 135, y1))
    pen.lineTo((b - 42, y1))
    pen.qCurveTo((b - 12, y1), (b, y1 - 4), (b, y1 - 12))
    pen.qCurveTo((b, y1 - 29), (b - 45, y0 + 6), (b - 63, y0 + 2))
    pen.qCurveTo((b - 70, y0), (a + 61, y0))
    pen.closePath()


for dst, pieces in spec.get('underline_segments', {}).items():
    if style not in spec.get('underline_styles', ['regular']):
        continue
    pen = TTGlyphPen(None)
    for a, b in pieces:
        band_piece(pen, a, b)
    g = pen.glyph()
    if dst not in glyf.glyphs:
        order.append(dst); font.setGlyphOrder(order); glyf.glyphOrder = order
    glyf.glyphs[dst] = g
    g.recalcBounds(glyf)
    hmtx.metrics[dst] = (0, g.xMin)
    report.append('drew %s %s' % (dst, pieces))

# composite copies of a glyph, moved and with their own advance:
# "composites": {"new": {"base": "glyph", "offset": [dx, dy], "advance": n}}
from fontTools.ttLib.tables._g_l_y_f import GlyphComponent
for dst, c in spec.get('composites', {}).items():
    if style not in c.get('styles', ['regular']):
        continue
    comp = GlyphComponent(); comp.glyphName = c['base']
    comp.x, comp.y = c.get('offset', (0, 0)); comp.flags = 0x4    # ROUND_XY_TO_GRID
    g = Glyph(); g.numberOfContours = -1; g.components = [comp]
    if dst not in glyf.glyphs:
        order.append(dst); font.setGlyphOrder(order); glyf.glyphOrder = order
    glyf.glyphs[dst] = g
    g.recalcBounds(glyf)
    hmtx.metrics[dst] = (c['advance'], g.xMin)
    report.append('composed %s = %s moved by %s (advance %d)' % (dst, c['base'], c.get('offset'), c['advance']))

font['maxp'].numGlyphs = len(order)
font.save(dst_path)
print('\n'.join(report))
