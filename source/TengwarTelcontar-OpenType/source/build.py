"""Build the OpenType version of Tengwar Telcontar.

python3 build.py in.ttf out.ttf features.fea [extra_glyphs.json]
"""
import sys, json, os
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

src, dst, feapath = sys.argv[1:4]
extra = []
copies = {}
extra_fea, extra_marks = [], []
for p in sys.argv[4:]:
    meta = json.load(open(p))
    base = os.path.dirname(os.path.abspath(p))
    extra_fea += [os.path.join(base, x) for x in meta.get('features', [])]
    extra_marks += meta.get('marks', [])
    extra += meta.get('new_glyphs', [])
    copies.update(meta.get('copies', {}))

f = TTFont(src)
for tag in ('Silf', 'Glat', 'Gloc', 'Feat', 'Sill', 'FFTM'):
    if tag in f:
        del f[tag]

order = f.getGlyphOrder()
new = [g for g in dict.fromkeys(list(copies.values()) + extra) if g not in order]
if new:
    from fontTools.ttLib.tables._g_l_y_f import GlyphComponent
    glyf = f['glyf']; hmtx = f['hmtx']
    for src_name, g in copies.items():           # same outline, same metrics
        comp = GlyphComponent(); comp.glyphName = src_name; comp.x = comp.y = 0; comp.flags = 0x204
        gl = Glyph(); gl.numberOfContours = -1; gl.components = [comp]
        glyf.glyphs[g] = gl
        hmtx.metrics[g] = hmtx.metrics[src_name]
    for g in extra:
        if g not in copies.values():
            glyf.glyphs[g] = Glyph()        # empty outline
            hmtx.metrics[g] = (0, 0)
    order = order + new
    f.setGlyphOrder(order)
    glyf.glyphOrder = order
    f['maxp'].numGlyphs = len(order)
    if f['post'].formatType == 2.0:
        f['post'].extraNames = []
        f['post'].mapping = {}

# Graphite feature labels (name IDs 256+) are obsolete; feaLib adds stylistic-set names.
name = f['name']
name.names = [n for n in name.names if n.nameID < 256]

fea = open(feapath).read()
for x in extra_fea:                      # hand-written additions (see additions.json)
    fea += '\n# ---- %s\n' % os.path.basename(x) + open(x).read()
addOpenTypeFeaturesFromString(f, fea, filename=feapath)
gcd = f['GDEF'].table.GlyphClassDef.classDefs
for g in extra_marks:
    gcd[g] = 3                           # combining mark

# mark the modified version (GPL v3 section 5a)
NOTE = ('Modified 2026-12-09: Graphite smart-font tables converted to OpenType '
        '(GSUB/GPOS/GDEF); behaviour reproduces Tengwar Telcontar 0.08.')
for rec in list(name.names):
    if rec.nameID == 5:
        name.setName(rec.toUnicode().split(';')[0].strip() + '; OpenType conversion',
                     5, rec.platformID, rec.platEncID, rec.langID)
    if rec.nameID == 3:
        name.setName(rec.toUnicode() + ' OpenType', 3, rec.platformID, rec.platEncID, rec.langID)
for plat, enc, lang in ((3, 1, 0x409), (1, 0, 0)):
    name.setName(NOTE, 10, plat, enc, lang)
f.save(dst)
print('saved', dst, 'glyphs', len(order))
