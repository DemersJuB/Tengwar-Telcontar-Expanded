"""Differential test: Graphite (original font) vs HarfBuzz OpenType (converted font)."""
import random, sys, itertools
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from grshape import GrFont

# Graphite feature settings  ->  OpenType feature settings
FEATMAP = {
    (201, 2): {'ss01': True},
    (201, 0): {'calt': False},
    (202, 3): {'ss02': True},
    (203, 1): {'ss03': True},
    (203, 2): {'ss04': True},
    (204, 0): {'ss05': True},
    (206, 1): {'ss06': True},
    (206, 2): {'ss07': True},
    (207, 1): {'ss08': True},
    (207, 2): {'ss09': True},
    (208, 1): {'ss10': True},
    (101, 0): {'calt': False},
    (102, 1): {'ss11': True},
    (102, 2): {'ss12': True},
    (102, 3): {'ss13': True},
}

overhang_cases = []
HIDDEN = {'uni200D.hidden', 'uni200C.hidden', 'uni200D', 'uni200C'}


class OTFont:
    def __init__(self, path):
        blob = hb.Blob.from_file_path(path)
        self.face = hb.Face(blob)
        self.font = hb.Font(self.face)
        self.order = TTFont(path).getGlyphOrder()

    def shape(self, text, feats=None):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        buf.flags = hb.BufferFlags.PRESERVE_DEFAULT_IGNORABLES
        hb.shape(self.font, buf, feats or {})
        out = []
        x = 0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            out.append((self.order[info.codepoint], x + pos.x_offset, pos.y_offset, info.cluster))
            x += pos.x_advance
        return out, x


def otfeats(grfeats):
    d = {}
    for k, v in (grfeats or {}).items():
        d.update(FEATMAP[(k, v)])
    return d


def norm(seq, positions=True):
    res = []
    for g, x, y, c in seq:
        if g in HIDDEN:
            g = '<zw>'
            if positions:
                continue
        g = g.replace('.silme.ss03', '.silme')
        res.append((g, x, y) if positions else g)
    return res


def diff(gr, ot, texts, grfeats=None, positions=False, tol=1, limit=20, quiet=False):
    bad = []
    of = otfeats(grfeats)
    for t in texts:
        a, aadv = gr.shape(t, grfeats)
        b, badv = ot.shape(t, of)
        if positions:
            na, nb = norm(a, True), norm(b, True)
            ok = len(na) == len(nb) and all(p[0] == q[0] and abs(p[1] - q[1]) <= tol and abs(p[2] - q[2]) <= tol
                                            for p, q in zip(na, nb)) and abs(aadv - badv) <= tol
            if not ok:
                # tolerate mark reordering if positions agree as a multiset
                ok = len(na) == len(nb) and sorted(na) == sorted(nb) and abs(aadv - badv) <= tol
        else:
            na, nb = norm(a, False), norm(b, False)
            ok = na == nb
        if not ok and positions and not t.startswith(' '):
            # Graphite shifts the first cluster of a segment right when an attached mark
            # would hang left of x=0 (engine behaviour, not font logic). Re-test after a space.
            a2, aadv2 = gr.shape(' ' + t, grfeats)
            b2, badv2 = ot.shape(' ' + t, of)
            na2, nb2 = norm(a2, True), norm(b2, True)
            if len(na2) == len(nb2) and abs(aadv2 - badv2) <= tol and (
                    all(p[0] == q[0] and abs(p[1] - q[1]) <= tol and abs(p[2] - q[2]) <= tol for p, q in zip(na2, nb2))
                    or sorted(na2) == sorted(nb2)):
                ok = True
                overhang_cases.append(t)
        if not ok:
            bad.append((t, na, nb, aadv, badv))
    if not quiet:
        for t, na, nb, aadv, badv in bad[:limit]:
            print(' '.join('%04X' % ord(c) for c in t))
            print('   GR:', na, aadv if positions else '')
            print('   OT:', nb, badv if positions else '')
    return bad


# ---------------------------------------------------------------- corpora
def charsets(path):
    cmap = TTFont(path).getBestCmap()
    tehtar = [chr(c) for c in range(0xE040, 0xE05B) if c in cmap]
    bases = [chr(c) for c in range(0xE000, 0xE040) if c in cmap]
    punct = [chr(c) for c in range(0xE060, 0xE080) if c in cmap]
    return bases, tehtar, punct


def random_text(rng, bases, tehtar, punct, n=6):
    out = []
    for _ in range(rng.randint(1, n)):
        r = rng.random()
        if r < 0.08:
            out.append(' ')
        elif r < 0.12:
            out.append(rng.choice(punct))
        elif r < 0.16:
            out.append('‍')
        elif r < 0.17:
            out.append('‌')
        elif r < 0.18:
            out.append('◌')
        else:
            out.append(rng.choice(bases))
            k = rng.choices([0, 1, 2, 3, 4], [40, 40, 15, 4, 1])[0]
            for _ in range(k):
                out.append(rng.choice(tehtar))
    return ''.join(out)


if __name__ == '__main__':
    gr = GrFont(sys.argv[1]); ot = OTFont(sys.argv[2])
    bases, tehtar, punct = charsets(sys.argv[1])
    rng = random.Random(1)
    texts = [random_text(rng, bases, tehtar, punct) for _ in range(3000)]
    b = diff(gr, ot, texts)
    print('mismatches', len(b), 'of', len(texts))
