"""Import glyphs from other fonts into a built Tengwar Telcontar OpenType font.

python3 additions.py in.ttf out.ttf additions.json

additions.json:
{
  "imports": [
    {"source": "path/to/font.ttf",        (relative to the json file)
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
import sys, json, os, copy, re
from fontTools.ttLib import TTFont
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib.tables._g_l_y_f import Glyph

src_path, dst_path, spec_path = sys.argv[1:4]
spec = json.load(open(spec_path))
base_dir = os.path.dirname(os.path.abspath(spec_path))

font = TTFont(src_path)
glyf, hmtx = font['glyf'], font['hmtx']
order = font.getGlyphOrder()
report = []

for imp in spec.get('imports', []):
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

# glyphs built from pieces of existing ones (boolean operations on the outlines):
# "constructed": {"new": {"advance": n, "pieces": [{"glyph": g | "rect": box | "poly": [[x, y], ...], "offset": [dx, dy],
#                 "inside": box | [box, ...], "outside": box | [box, ...],
#                 "transform": [xx, xy, yx, yy, dx, dy]}, ...]}}     box = [x0, y0, x1, y1]
# The pieces are united; "inside"/"outside" clip a piece to / away from boxes; "transform"
# then scales and moves the clipped piece.
def _constructed():
    import pathops
    from fontTools.pens.transformPen import TransformPen as _TP
    from fontTools.pens.cu2quPen import Cu2QuPen
    def box(b):
        p = pathops.Path(); x0, y0, x1, y1 = b
        p.moveTo(x0, y0); p.lineTo(x1, y0); p.lineTo(x1, y1); p.lineTo(x0, y1); p.close()
        return p
    def poly(pts):
        p = pathops.Path(); p.moveTo(*pts[0])
        for q in pts[1:]:
            p.lineTo(*q)
        p.close()
        return p
    gs = font.getGlyphSet()
    for dst, c in spec.get('constructed', {}).items():
        acc = None
        for pc in c['pieces']:
            p = pathops.Path()
            dx, dy = pc.get('offset', (0, 0))
            if 'glyph' in pc:
                gs[pc['glyph']].draw(_TP(p.getPen(), (1, 0, 0, 1, dx, dy)))
            elif 'rect' in pc:
                p = box(pc['rect'])
            elif 'poly' in pc:
                p = poly(pc['poly'])
            p.simplify()
            def boxes(b):          # a box, a polygon ({"poly": [[x, y], ...]}) or a list of them
                if isinstance(b, dict):
                    return poly(b['poly'])
                if isinstance(b[0], (int, float)):
                    return box(b)
                u = boxes(b[0])
                for bb in b[1:]:
                    u = pathops.op(u, boxes(bb), pathops.PathOp.UNION)
                return u
            if 'inside' in pc:
                p = pathops.op(p, boxes(pc['inside']), pathops.PathOp.INTERSECTION)
            if 'outside' in pc:
                p = pathops.op(p, boxes(pc['outside']), pathops.PathOp.DIFFERENCE)
            if 'transform' in pc:  # applied after clipping: [xx, xy, yx, yy, dx, dy]
                q = pathops.Path()
                p.draw(_TP(q.getPen(), tuple(pc['transform'])))
                q.simplify()
                p = q
            acc = p if acc is None else pathops.op(acc, p, pathops.PathOp.UNION)
        acc.simplify()
        pen = TTGlyphPen(None)
        acc.draw(Cu2QuPen(pen, 1.0, reverse_direction=False))
        g = pen.glyph()
        if dst not in glyf.glyphs:
            order.append(dst); font.setGlyphOrder(order); glyf.glyphOrder = order
        glyf.glyphs[dst] = g
        g.recalcBounds(glyf)
        hmtx.metrics[dst] = (c['advance'], getattr(g, 'xMin', 0))
        if re.fullmatch(r'uni[0-9A-F]{4}', dst):      # a new character: map it
            for t in font['cmap'].tables:
                if t.isUnicode():
                    t.cmap[int(dst[3:], 16)] = dst
        report.append('constructed %s from %s' % (dst, ', '.join(p.get('glyph', 'shape') for p in c['pieces'])))


_constructed()

# composite copies of a glyph, moved and with their own advance:
# "composites": {"new": {"base": "glyph", "offset": [dx, dy], "advance": n}}
from fontTools.ttLib.tables._g_l_y_f import GlyphComponent
for dst, c in spec.get('composites', {}).items():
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
