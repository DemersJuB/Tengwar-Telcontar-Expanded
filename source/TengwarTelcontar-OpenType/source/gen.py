"""Generate OpenType feature code (FEA) for Tengwar Telcontar from the decompiled
Graphite program (decomp.json, produced by decomp.py).

The Graphite passes are re-expressed as ordered OpenType lookups:

  pass 0  -> ZWJ/ZWNJ handling, decorated tengwar (ss04/ss05), marked osse (ss09/ss10)
  pass 1  -> right-glyph changes, left-glyph changes (x2), tehta pipeline
  pass 2  -> f+i ligature, underline (ss11)
  pass 3-5 -> GPOS (see genpos.py)
"""
import json, sys, os
from collections import OrderedDict, defaultdict
from fontTools.ttLib import TTFont

FONT = sys.argv[1] if len(sys.argv) > 1 else 'tengtelc.ttf'
font = TTFont(FONT)
ORDER = font.getGlyphOrder() + ['uniE050.silme.ss03', 'uniE051.silme.ss03']   # + glyph copies added by build.py
# additions (glyphs imported from other fonts): decorated letters that behave like plain ones
ADD = json.load(open(os.environ['ADDITIONS'])) if os.environ.get('ADDITIONS') else {}
DECOR = {d: v['alias'] for d, v in ADD.get('decorated', {}).items()}       # new glyph -> plain glyph
DECOR_INV = {p: d for d, p in DECOR.items()}                               # plain glyph -> new glyph
DECOR_EXCL = {}                                                            # (pass, rule) -> glyphs
for e in ADD.get('decorated_exclude', []):
    for ri in e['rules']:
        DECOR_EXCL.setdefault((e['pass'], ri), set()).update(DECOR if e['glyphs'] == 'all' else e['glyphs'])
ORDER = ORDER + list(DECOR)
NEW_EXTRA = [g for g in ADD.get('new_glyphs', []) if g not in ORDER]   # other imported glyphs
ORDER = ORDER + NEW_EXTRA
GSET = set(ORDER)
# extended-stem tengwar that connect to the right exactly like their short-stem letter
CONR_LIKE = ADD.get('conr_like', {})
RULE_LIKE = ADD.get('rule_like', [])                                       # ext -> short
silf = font['Silf'].silfs[0]
LIN = silf.classes.linear
NONLIN = silf.classes.nonLinear
NLIN = len(LIN)
M = json.load(open('decomp.json'))


def cls_glyphs(i):
    if i < NLIN:
        return list(LIN[i])
    d = NONLIN[i - NLIN]
    return [g for g, _ in sorted(d.items(), key=lambda kv: kv[1])]


def cls_map(i, o):
    if i < NLIN:
        mm = {g: k for k, g in enumerate(LIN[i])}
    else:
        mm = dict(NONLIN[i - NLIN])
    out = cls_glyphs(o)
    return {g: out[k] for g, k in mm.items() if k < len(out)}


# ---------------------------------------------------------------- rule model
class Rule:
    def __init__(self, pi, R, cols):
        self.pass_ = pi
        self.index = R['index']
        self.pre = R['pre']
        self.sortkey = R['sortkey']
        self.slots = [frozenset(g for c in cs for g in cols[c]) for cs in R['slots']]
        self.colslots = [tuple(cs) for cs in R['slots']]
        self.cond = ' ; '.join(str(a) for op, a in R['constraint'] if op in ('RET', 'PENDING', 'CNTXT'))
        # actions per slot (index into full slot list, i.e. pre included)
        self.act = {}
        slot = self.pre
        self.ret = None
        self.deletes = False
        for op, a in R['action']:
            if op in ('NEXT', 'COPYNEXT'):
                slot += 1
            elif op == 'NEXT_N':
                slot += a
            elif op == 'PUT':
                self.act[slot] = ('put', cls_glyphs(a)[0])
            elif op == 'SUBS':
                off, i, o = a
                self.act[slot] = ('map', cls_map(i, o), off)
            elif op == 'COPY':
                self.act[slot] = ('copy', a)
            elif op == 'DELETE':
                self.act[slot] = ('del',)
                self.deletes = True
            elif op == 'INSERT':
                self.act.setdefault('ins', []).append(slot)
            elif op == 'RET':
                self.ret = int(a) if a.lstrip('-').isdigit() else None
        self.end = slot
        self._restrict_decorated()
        self._extend_conr()
        self._extend_like()

    def _extend_like(self):
        """rule_like: rules that produce one of the given glyphs also apply to further glyphs,
        wherever the glyph they behave like stands in the rule."""
        for spec in RULE_LIKE:
            outs = set()
            for k, a in self.act.items():
                if isinstance(k, int) and a[0] == 'map':
                    outs |= set(a[1].values())
                elif isinstance(k, int) and a[0] == 'put':
                    outs.add(a[1])
            if not outs & set(spec['targets']):
                continue
            for k in range(len(self.slots)):
                add = {n for n, o in spec['like'].items() if o in self.slots[k] and n in GSET}
                if add:
                    self.slots[k] = self.slots[k] | frozenset(add)

    def _extend_conr(self):
        """conr_like: wherever a rule gives the short-stem letter its right-joining form,
        give the extended-stem letter its own (otherwise unused) right-joining form."""
        for k, a in list(self.act.items()):
            if not isinstance(k, int) or k >= len(self.slots) or a[0] != 'map':
                continue
            mp = dict(a[1])
            add = {e for e, p in CONR_LIKE.items()
                   if p in self.slots[k] and mp.get(p) == p + '.conr' and e + '.conr' in GSET}
            if add:
                for e in add:
                    mp[e] = e + '.conr'
                self.act[k] = ('map', mp) + tuple(a[2:])
                self.slots[k] = self.slots[k] | frozenset(add)

    def _restrict_decorated(self):
        """A decorated addition leaves a rule if the rule would give its plain letter a
        form that has no decorated version (joins, ligatures), or if the rule is listed in
        decorated_exclude_rules. Maps are extended plain->variant  =>  decorated->variant."""
        if not DECOR:
            return
        drop = set(DECOR_EXCL.get((self.pass_, self.index), ()))
        for k, a in list(self.act.items()):
            if not isinstance(k, int) or k >= len(self.slots):
                continue
            ds = [d for d in DECOR if d in self.slots[k]]
            if not ds:
                continue
            if a[0] == 'map':
                mp = dict(a[1])
                for d in ds:
                    p = DECOR[d]
                    if p in mp and mp[p] != p:
                        if mp[p] in DECOR_INV:
                            mp[d] = DECOR_INV[mp[p]]
                        else:
                            drop.add(d)
                self.act[k] = ('map', mp) + tuple(a[2:])
            elif a[0] == 'put':
                drop.update(ds)
        if drop:
            self.slots = [x - drop for x in self.slots]

    @property
    def prio(self):
        return (-self.sortkey, self.index)

    def resume(self):
        """slot index (full indexing) where graphite resumes, ignoring deletions"""
        return self.end + (self.ret or 0)

    def __repr__(self):
        return 'r%d.%d' % (self.pass_, self.index)


def load_pass(pi):
    P = M['passes'][pi]
    cols = {int(k): v for k, v in P['columns'].items()}
    if pi in (0, 1):      # decorated additions join every class of their plain letter
        cols = {c: v + [d for d, p in DECOR.items() if p in v] for c, v in cols.items()}
    rules = [Rule(pi, R, cols) for R in P['rules']]
    rules.sort(key=lambda r: r.prio)
    return rules, {c: frozenset(v) for c, v in cols.items()}


P0, C0 = load_pass(0)
P1, C1 = load_pass(1)
P2, C2 = load_pass(2)
R1 = {r.index: r for r in P1}
R0 = {r.index: r for r in P0}
R2 = {r.index: r for r in P2}

# ---------------------------------------------------------------- feature conditions
# Graphite feature settings -> OpenType feature tags.
# 'base' = always on (registered in rlig/ccmp), 'calt' = default-on optional.
COND_P1 = {}
for r in P1:
    c = r.cond
    if c == '' or 'feat_205' in c:
        tag = 'base'           # feat 205 (Prefer low S-hook) has identical branches
    elif c == '(feat_201@0 == 2)':
        tag = 'ss01'           # connect tengwar: whenever possible
    elif 'feat_201@0 == 1' in c:
        tag = 'calt'           # connect tengwar: sometimes (default)
    elif c == '(feat_202@0 == 0)':
        tag = 'silme_left'     # tehta on silme: to the left (default)
    elif 'feat_202@0 == 3' in c:
        tag = 'ss03'           # tehta on silme: to the right
    elif c == 'feat_204@0':
        tag = 'base'           # descending W (default on; ss06 reverts)
    elif c == '(feat_206@0 == 1)':
        tag = 'ss07'
    elif 'feat_206@0 == 2' in c:
        tag = 'ss08'
    elif c == '(feat_207@0 == 1)':
        tag = 'osse_final'     # handled in pass-0 emulation (ss09)
    elif c == 'feat_101@0':
        tag = 'calt'           # connect Latin (default on)
    elif c == '(feat_102@0 == 1)':
        tag = 'ss13'
    elif c.endswith('(feat_102@0 == 3))'):
        tag = 'ss15'
    elif c.endswith('(feat_102@0 == 2))'):
        tag = 'ss14'
    else:
        raise ValueError(c)
    COND_P1[r.index] = tag

# variants: which condition tags are active in each lookup variant (cumulative with calt)
VARIANTS = OrderedDict([
    # Each optional variant carries the always-on rules it competes with, but not the
    # calt rules, so that turning calt off works together with any stylistic set.
    # (ss01 rules are a superset of the calt connection rules.)
    ('ss01', {'base', 'ss01', 'silme_left'}),
    ('ss03', {'base', 'ss03'}),
    ('ss07', {'base', 'ss07', 'silme_left'}),
    ('ss08', {'base', 'ss08', 'silme_left'}),
    ('ss13', {'base', 'ss13', 'silme_left'}),
    ('ss14', {'base', 'ss14', 'silme_left'}),
    ('ss15', {'base', 'ss15', 'silme_left'}),
    ('calt', {'base', 'calt', 'silme_left'}),
    ('base', {'base', 'silme_left'}),
])

# ---------------------------------------------------------------- FEA emission helpers
classes = OrderedDict()   # frozenset -> name


GSUB_CLASS_ALIAS = ADD.get('gsub_class_alias', {})      # new glyph -> glyph whose classes it joins


def gclass(gs):
    gs = set(gs)
    gs |= {n for n, a in GSUB_CLASS_ALIAS.items() if a in gs}
    gs = frozenset(g for g in gs if g in GSET)
    if not gs:
        return None
    if len(gs) == 1:
        return next(iter(gs))
    if gs not in classes:
        classes[gs] = '@C%d' % len(classes)
    return classes[gs]


def sortg(gs):
    idx = {g: i for i, g in enumerate(ORDER)}
    return sorted(gs, key=lambda g: idx[g])


lookups = OrderedDict()   # name -> list of lines
lookup_flags = {}
single_maps = {}          # frozenset(items) -> lookup name


def single_lookup(mapping, hint='S'):
    mapping = {a: b for a, b in mapping.items() if a in GSET and b in GSET and a != b}
    key = frozenset(mapping.items())
    if not mapping:
        return None
    if key in single_maps:
        return single_maps[key]
    name = '%s_%d' % (hint, len(single_maps))
    single_maps[key] = name
    lines = ['    sub %s by %s;' % (a, b) for a, b in sorted(mapping.items(), key=lambda kv: ORDER.index(kv[0]))]
    lookups[name] = lines
    return name


def slot_action_map(rule, s, inset):
    """dict glyph->glyph for the action at slot s restricted to glyphs in inset"""
    a = rule.act.get(s)
    if a is None:
        return None
    if a[0] == 'put':
        return {g: a[1] for g in inset}
    if a[0] == 'map':
        mp, off = a[1], a[2]
        if off != 0:
            raise NotImplementedError('map with offset')
        return {g: mp[g] for g in inset if g in mp}
    raise NotImplementedError(a)


def ctx(sets):
    out = []
    for s in sets:
        n = gclass(s)
        if n is None:
            return None
        out.append(n)
    return out


def chain_rule(back, inp, look, lks, ignore=False):
    """inp: list of glyphsets; lks: list of lookup names (or None) per input"""
    b = ctx(back); i = ctx(inp); l = ctx(look)
    if b is None or i is None or l is None:
        return None
    parts = []
    parts += b
    for k, n in enumerate(i):
        parts.append(n + "'" + ((' lookup ' + lks[k]) if (lks and lks[k]) else ''))
    parts += l
    return ('    ignore sub ' if ignore else '    sub ') + ' '.join(parts) + ';'


# ---------------------------------------------------------------- glyph categories
TEH_RAW = C1[68] | C1[69] | C1[71]
NORMS = frozenset().union(*[C1[c] for c in range(89, 109)])
ZWJH = 'uni200D.hidden'

# ================================================================ PASS 0
fea_features = defaultdict(list)   # tag -> [lookup names]


def add_lookup(name, lines, feats, flag=None):
    lookups[name] = lines
    if flag:
        lookup_flags[name] = flag
    for f in feats:
        fea_features[f].append(name)


# Graphite only joins ZWJ + carrier when adjacent; HarfBuzz would skip a second ZWJ
# while matching the ligature, so hide a ZWJ that is followed by another ZWJ first.
add_lookup('p0_zwj_double', ["    sub uni200D' uni200D by uni200D.hidden;"], ['ccmp'])
add_lookup('p0_zwj_carrier', ['    sub uni200D uniE02C by uniE02C.tehta;'], ['ccmp'])
add_lookup('p0_hide', ['    sub uni200D by uni200D.hidden;', '    sub uni200C by uni200C.hidden;'], ['ccmp'])

# additions: character variants (cvXX) for glyph variants the original only reached through
# stylistic sets or not at all; applied before everything else, so the variant then goes
# through the same joining/tehta rules as when a stylistic set chose it.
CV_FEATS = ADD.get('character_variants', {})
for tag, cv in CV_FEATS.items():
    alts = {g: v for g, v in cv['alternates'].items() if g in GSET}
    if all(len(v) == 1 for v in alts.values()):
        lines = ['    sub %s by %s;' % (g, v[0]) for g, v in alts.items()]
    else:
        lines = ['    sub %s from [%s];' % (g, ' '.join(v)) for g, v in alts.items()]
    add_lookup('p0_' + tag, lines, ['x' + tag])
    globals().setdefault('SS_RENAME_EXTRA', {})['x' + tag] = tag
    if tag.startswith('ss'):      # the same kind of choice offered as a stylistic set
        globals().setdefault('SS_NAMES_EXTRA', {})[tag] = cv['name']

# additions: ligatures that normally need a ZWJ, made automatic by a feature. The feature
# inserts the (hidden) joiner after the first tengwa and its tehtar, so everything after
# this point behaves exactly as if the ZWJ had been typed.
for zi, z in enumerate(ADD.get('zwj_ligatures', [])):
    first = frozenset(z['first']); second = frozenset(z['second'])
    if 'name' in z:        # a stylistic set of its own: its name in the UI
        globals().setdefault('SS_NAMES_EXTRA', {})[z['feature']] = z['name']
    ins = 'ZWJINS_%d' % zi
    if 'replace' in z:
        # a typed ZWJ is consumed together with this second letter (ccmp: ZWJ + long carrier ->
        # its .tehta form, which becomes .lig after a letter), so give the second letter that
        # form directly instead of inserting a joiner
        lookups[ins] = ['    sub %s by %s;' % (a, b) for a, b in sorted(z['replace'].items())]
        lines = []
        for k in range(4, 0, -1):
            lines.append(chain_rule([first] + [TEH_RAW] * k, [second], [], [ins]))
        lines.append(chain_rule([first], [second], [], [ins]))
        add_lookup('p0_zwjlig%d' % zi, lines, ['x' + z['feature']])
        SS_RENAME_EXTRA = globals().setdefault('SS_RENAME_EXTRA', {})
        SS_RENAME_EXTRA['x' + z['feature']] = z['feature']
        continue
    lookups[ins] = ['    sub %s by %s %s;' % (g, g, ZWJH) for g in sortg(first | TEH_RAW)]
    lines = [chain_rule([], [first | TEH_RAW], [{ZWJH}], None, ignore=True)]
    # leftmost ligature wins: if the first letter is already the second half of a stacked
    # ligature, leave it alone
    for st in ADD.get('stack_ligatures', []):
        if st['second'] in first:
            for zz in ([], [{ZWJH}]):
                lines.append(chain_rule([{st['first']}] + zz, [{st['second']}], [second], None, ignore=True))
                for k in range(1, 5):
                    lines.append(chain_rule([{st['first']}] + zz + [{st['second']}] + [TEH_RAW] * (k - 1), [TEH_RAW], [second], None, ignore=True))
    for k in range(4, 0, -1):
        lines.append(chain_rule([first] + [TEH_RAW] * (k - 1), [TEH_RAW], [second], [ins]))
    lines.append(chain_rule([], [first], [second], [ins]))
    add_lookup('p0_zwjlig%d' % zi, lines, ['x' + z['feature']])
    SS_RENAME_EXTRA = globals().setdefault('SS_RENAME_EXTRA', {})
    SS_RENAME_EXTRA['x' + z['feature']] = z['feature']

r0 = R0[0]
decmap = dict(r0.act[0][1])
decmap.update(ADD.get('decorate', {}))
DEC = single_lookup(decmap, 'DEC')
add_lookup('p0_dec_all', ['    sub %s by %s;' % (a, b) for a, b in decmap.items()], ['ss05'])
prevset = C0[3] | C0[4] | C0[5] | C0[6] | C0[7]
lines = [chain_rule([prevset], [frozenset(decmap)], [], None, ignore=True),
         chain_rule([prevset, {ZWJH}], [frozenset(decmap)], [], None, ignore=True),
         chain_rule([], [frozenset(decmap)], [], [DEC])]
add_lookup('p0_dec_init', lines, ['ss04'])

add_lookup('p0_osse_all', ['    sub uniE032 by uniE032.desc;'], ['ss10'])
# word final: pass-1 rules 85-92 revert the mark when a tengwa follows
lines = []
for idx in range(85, 93):
    r = R1[idx]
    lines.append(chain_rule([], [{'uniE032'}], r.slots[1:], None, ignore=True))
lines.append("    sub uniE032' by uniE032.desc;")
add_lookup('p0_osse_final', lines, ['ss09'])

# additions: stacked ligatures - two letters sharing one extended stem, the second letter's
# bowl drawn above the first's. The first letter becomes its extended-stem form, the second
# a bowl-only glyph (zero advance) that keeps its own tehtar. Formed when the letters are
# typed with a ZWJ between them (always) or next to each other (with the given feature).
STACKS = [z for z in ADD.get('stack_ligatures', []) if all(g in GSET for g in (z['first'], z['second'], z['first_to'], z['second_to']))]
if STACKS:
    zl, dl = [], []
    zfirst = frozenset(g for zz in ADD.get('zwj_ligatures', []) for g in zz['first']) | TEH_RAW
    zsecond = frozenset(g for zz in ADD.get('zwj_ligatures', []) for g in zz['second'])
    for z in STACKS:
        if z['first'] in zsecond:      # leftmost ligature wins
            ign = "    ignore sub @ZF %s %s' %s;" % (ZWJH, z['first'], z['second'])
            zl.append("    ignore sub @ZF %s %s' %s' %s';" % (ZWJH, z['first'], ZWJH, z['second']))
            dl.append(ign)
    for z in STACKS:
        a = single_lookup({z['first']: z['first_to']}, 'K')
        b = single_lookup({z['second']: z['second_to']}, 'K')
        zl.append("    sub %s' lookup %s %s' %s' lookup %s;" % (z['first'], a, ZWJH, z['second'], b))
        dl.append("    sub %s' lookup %s %s' lookup %s;" % (z['first'], a, z['second'], b))
    zl = [l.replace('@ZF', gclass(zfirst)) for l in zl]
    dl = [l.replace('@ZF', gclass(zfirst)) for l in dl]
    add_lookup('p0_stack_zwj', zl, ['rlig'])
    add_lookup('p0_stack', dl, ['x' + STACKS[0].get('feature', 'dlig')])
    globals().setdefault('SS_RENAME_EXTRA', {})['x' + STACKS[0].get('feature', 'dlig')] = STACKS[0].get('feature', 'dlig')

# ================================================================ PASS 1
def is_mrule(r):
    s0 = r.slots[r.pre]
    return s0 <= (TEH_RAW | NORMS)


TRULES = [r for r in P1 if not is_mrule(r) and COND_P1[r.index] != 'osse_final']
MRULES = [r for r in P1 if is_mrule(r)]

# ---- right-slot modifications (slot > pre)
RIGHT_MAPS = defaultdict(set)    # position class -> glyph images
right_image = {}                 # glyph -> set of glyphs it may become in p1_right


def emit_right(variant_tags):
    lines = []
    modset = set()
    for r in TRULES:
        if COND_P1[r.index] not in variant_tags:
            continue
        for s in range(r.pre + 1, len(r.slots)):
            a = r.act.get(s)
            if a and a[0] in ('map', 'put'):
                mp = slot_action_map(r, s, r.slots[s])
                lk = single_lookup(mp, 'R')
                modset |= set(r.slots[s])
                for g, h in mp.items():
                    right_image.setdefault(g, set()).add(h)
    for r in TRULES:
        if COND_P1[r.index] not in variant_tags:
            continue
        for s in range(r.pre + 1, len(r.slots)):
            if not (r.slots[s] & modset):
                continue
            a = r.act.get(s)
            back, look = r.slots[:s], r.slots[s + 1:]
            if a and a[0] in ('map', 'put'):
                mp = slot_action_map(r, s, r.slots[s])
                lk = single_lookup(mp, 'R')
                if lk:
                    lines.append(chain_rule(back, [r.slots[s]], look, [lk]))
                else:
                    lines.append(chain_rule(back, [r.slots[s]], look, None, ignore=True))
            else:
                lines.append(chain_rule(back, [r.slots[s]], look, None, ignore=True))
    return [l for l in lines if l]


for v, tags in VARIANTS.items():
    feats = ['rlig'] if v == 'base' else [v]
    add_lookup('p1_right_' + v, emit_right(tags), feats)


def img(gs, imap):
    out = set(gs)
    for g in gs:
        out |= imap.get(g, set())
    return frozenset(out)


# ---- left-slot (slot0) modifications, two iterations
left_image = {}
resume0_outputs = set()


def emit_left(variant_tags, restrict=None):
    lines = []
    for r in TRULES:
        if COND_P1[r.index] not in variant_tags:
            continue
        s = r.pre
        a = r.act.get(s)
        inset = r.slots[s]
        if restrict is not None:
            inset = inset & restrict
            if not inset:
                continue
        back = r.slots[:s]
        # lookahead glyphs may already carry right-side changes (p1_right) and, because
        # optional variants run as separate lookups, left-side changes of later positions
        look = [img(img(x, right_image), left_image_pre) for x in r.slots[s + 1:]]
        if a and a[0] in ('map', 'put'):
            mp = slot_action_map(r, s, inset)
            lk = single_lookup(mp, 'L')
            for g, h in mp.items():
                left_image.setdefault(g, set()).add(h)
                if r.resume() <= r.pre:
                    resume0_outputs.add(h)
            if lk:
                lines.append(chain_rule(back, [inset], look, [lk]))
            else:
                lines.append(chain_rule(back, [inset], look, None, ignore=True))
        else:
            lines.append(chain_rule(back, [inset], look, None, ignore=True))
    return [l for l in lines if l]


# dry run: collect every slot-0 mapping so lookahead classes can include converted glyphs
left_image_pre = {}
for r in TRULES:
    a = r.act.get(r.pre)
    if a and a[0] in ('map', 'put'):
        for g, h in slot_action_map(r, r.pre, r.slots[r.pre]).items():
            left_image_pre.setdefault(g, set()).add(h)
# second-order images (a glyph converted twice)
for g in list(left_image_pre):
    for h in list(left_image_pre[g]):
        left_image_pre[g] |= left_image_pre.get(h, set())
# iteration 1 for every variant first (collects the outputs of rules that resume on slot 0),
# then register both iterations of a variant next to each other so that an optional
# variant finishes before the default variants see its intermediate glyphs.
_it1 = OrderedDict((v, emit_left(tags)) for v, tags in VARIANTS.items())
R0OUT = frozenset(resume0_outputs)
for v, tags in VARIANTS.items():
    feats = ['rlig'] if v == 'base' else [v]
    add_lookup('p1_left_' + v, _it1[v], feats)
    add_lookup('p1_left2_' + v, emit_left(tags, R0OUT), feats)

add_lookup('p1_w_straight', ['    sub uniE031.desc by uniE031;'], ['ss06'])

# ---- tehta pipeline
TENGWA = R1[96].slots[0]          # precontext class of the conversion rules
NORMMAP = R1[96].act[1][1]        # M93_8 raw -> .norm


def mrule_lines(rules, look_transform=None, back_transform=None):
    lines = []
    for r in rules:
        s = r.pre
        a = r.act.get(s)
        back = [back_transform(x) if back_transform else x for x in r.slots[:s]]
        look = [look_transform(x) if look_transform else x for x in r.slots[s + 1:]]
        if a and a[0] in ('map', 'put'):
            mp = slot_action_map(r, s, r.slots[s])
            lk = single_lookup(mp, 'T')
            if lk:
                lines.append(chain_rule(back, [r.slots[s]], look, [lk]))
    return [l for l in lines if l]


# M1: raw -> norm
# Graphite treats a hidden ZWJ as an ordinary glyph, so a tehta right after it keeps its
# spacing form. HarfBuzz would skip the joiner during context matching; block that explicitly.
add_lookup('p1_tehta_norm', [chain_rule([{ZWJH}], [TEH_RAW], [], None, ignore=True)] +
           mrule_lines([R1[i] for i in (93, 94, 95, 96)]), ['rlig'])

# M2: reorder lowers before uppers (stable) using temporary ligature glyphs
UPPER = frozenset().union(*[C1[c] for c in (90, 91, 92, 93, 94, 95, 97, 100, 102, 106, 107)])
LOWER = frozenset().union(*[C1[c] for c in (89, 96, 101, 103, 104, 105, 108)])
U0 = sortg(UPPER & frozenset(NORMMAP.values()))
L0 = sortg(LOWER & frozenset(NORMMAP.values()))
TEMPS = {}
for u in U0:
    for l in L0:
        TEMPS[(u, l)] = 'swap.%s.%s' % (u.replace('.norm', ''), l.replace('.norm', ''))
lig = ['    sub %s %s by %s;' % (u, l, t) for (u, l), t in TEMPS.items()]
mul = ['    sub %s by %s %s;' % (t, l, u) for (u, l), t in TEMPS.items()]
for k in range(3):
    add_lookup('p1_swap_lig%d' % k, lig, ['rlig'])
    add_lookup('p1_swap_mul%d' % k, mul, ['rlig'])

# M3: variants (single-slot tehta rules other than conversion and doubles)
VAR_RULES = [r for r in MRULES if r.index not in (93, 94, 95, 96, 97, 98, 99) and not r.deletes]


def base_final(x):
    # lookahead bases are already fully processed in OT: add left/right images
    return img(img(x, right_image), left_image)


for k in range(2):
    add_lookup('p1_tehta_var%d' % k, mrule_lines(VAR_RULES, look_transform=base_final), ['rlig'])

# M4: doubled tehtar (ligatures)
lines = []
for r in MRULES:
    # rule 152 (narrow+narrow -> double_narrow) never fires for <=2 tehtar in Graphite:
    # the narrowing rules resume past the slot, so the pair is never re-examined.
    if r.deletes and r.index != 152:
        out = r.act[0][1]
        for a in sortg(r.slots[0]):
            for b in sortg(r.slots[1]):
                lines.append('    sub %s %s by %s;' % (a, b, out))
add_lookup('p1_tehta_double', lines, ['rlig'])

# additions: further tehta ligatures (e.g. two narrow o-tehtar -> the double narrow o)
for ti, tl in enumerate(ADD.get('tehta_ligatures', [])):
    add_lookup('p1_tehta_lig%d' % ti, ['    sub %s by %s;' % (' '.join(tl['seq']), tl['to'])], ['rlig'])

# M5 (additions): narrow forms of further tehtar, used wherever a model tehta takes its
# narrow form (same rules, same priorities: where the model takes another form, so does
# nothing here).
NARROW_NEW = {}
for grp in ADD.get('narrow_tehtar', []):
    NARROW_NEW.update(grp['map'])


def aug_narrow(x):
    return frozenset(x) | frozenset(nn for n, nn in NARROW_NEW.items() if n in x)


for gi, grp in enumerate(ADD.get('narrow_tehtar', [])):
    like = frozenset(grp['like'])
    tgt = frozenset(g for g in grp['map'] if g in GSET)
    nlk = single_lookup(grp['map'], 'N')
    lines = []
    for r in VAR_RULES:
        s = r.pre
        if not (r.slots[s] & like):
            continue
        mp = slot_action_map(r, s, r.slots[s] & like) or {}
        back = [aug_narrow(x) for x in r.slots[:s]]
        look = [aug_narrow(base_final(x)) for x in r.slots[s + 1:]]
        narrow = bool(mp) and all(v.endswith('narrow') for v in mp.values())
        lines.append(chain_rule(back, [tgt], look, [nlk] if narrow else None, ignore=not narrow))
    add_lookup('p1_tehta_narrow_add%d' % gi, [l for l in lines if l], ['rlig'])

# ================================================================ PASS 2
r = R2[0]
m0 = slot_action_map(r, 0, r.slots[0]); m1 = slot_action_map(r, 1, r.slots[1])
add_lookup('p2_fi', [chain_rule([], [r.slots[0], r.slots[1]], [], [single_lookup(m0, 'F'), single_lookup(m1, 'F')])], ['rlig'])

# ================================================================ additions: narrow-tehta rules from OTL
NRO = ADD.get('narrow_rules_otl')
if NRO:
    tmap = {a: b for a, b in NRO['map'].items() if a in GSET and b in GSET}
    lk = single_lookup(tmap, 'NO')
    tset = gclass(frozenset(tmap))
    lines = []
    for r in NRO['rules']:
        back = [frozenset(g for g in r['back'] if g in GSET)]
        look = [frozenset(g for g in r['look'] if g in GSET)] if r['look'] else []
        tg = frozenset(t for t in r.get('targets', tmap) if t in tmap)
        lines.append(chain_rule(back, [tg], look, [lk]))
    add_lookup('p1_tehta_narrow_otl', lines, ['rlig'], flag='UseMarkFilteringSet ' + tset)

# ================================================================ additions: tehtar that take another
# form on particular tengwar (other tehtar on the same tengwa may stand between)
for ti, tc in enumerate(ADD.get('tehta_contextual', [])):
    bases = frozenset(g for g in tc['bases'] if g in GSET)
    tmap = {a: b for a, b in tc['map'].items() if a in GSET and b in GSET}
    anyt = NORMS | frozenset(NARROW_NEW.values()) | frozenset(tmap.values()) | frozenset(g for g in tc.get('between', []) if g in GSET)
    lk = single_lookup(tmap, 'TC')
    lines = [chain_rule([bases] + [anyt] * k, [frozenset(tmap)], [], [lk]) for k in (3, 2, 1, 0)]
    add_lookup('p2_tehta_context%d' % ti, lines, ['rlig'])

# ================================================================ additions: sarince joins
# a tengwa takes its sarince-joining form (and sarince possibly another form) when sarince
# follows; tehtar in between are skipped, a ZWJ may intervene
for si, sj in enumerate(ADD.get('sarince_joins', [])):
    lmap = {a: b for a, b in sj['letters'].items() if a in GSET and b in GSET}
    if not lmap:
        continue
    lk = single_lookup(lmap, 'SJ')
    sar = sj.get('sarince')
    src = gclass(frozenset(lmap))
    lines = []
    for zw in ('', ' ' + ZWJH):
        if sar:
            sl = single_lookup({'uniE058': sar}, 'SJ')
            lines.append("    sub %s' lookup %s%s uniE058' lookup %s;" % (src, lk, zw and zw + "'", sl))
        else:
            lines.append("    sub %s' lookup %s%s uniE058;" % (src, lk, zw))
    add_lookup('p2_sarince_join%d' % si, lines, ['rlig'], flag='IgnoreMarks')

# ================================================================ additions: stacked ligatures + sarince
# the stem letter takes the form that joins sarince when sarince follows the ligature
for zi, z in enumerate(STACKS):
    if 'conr' not in z or z['conr'] not in GSET:
        continue
    c = single_lookup({z['first_to']: z['conr']}, 'K')
    sar = z.get('sarince')
    lines = []
    for zw1 in ('', ' ' + ZWJH):
        for zw2 in ('', ' ' + ZWJH):
            if sar:
                h = single_lookup({'uniE058': sar}, 'K')
                lines.append("    sub %s' lookup %s%s %s'%s uniE058' lookup %s;" % (z['first_to'], c, zw1 and zw1 + "'", z['second_to'], zw2 and zw2 + "'", h))
            else:
                lines.append("    sub %s' lookup %s%s %s%s uniE058;" % (z['first_to'], c, zw1, z['second_to'], zw2))
    add_lookup('p2_stack_conr%d' % zi, lines, ['rlig'], flag='IgnoreMarks')

# ================================================================ additions: contextual glyphs
# e.g. sarince after roomen/arda (tehtar in between are skipped; a ZWJ may intervene)
for ci, c in enumerate(ADD.get('contextual', [])):
    after = frozenset(g for g in c['after'] if g in GSET)
    tgt = frozenset([c['glyph']])
    lk = single_lookup({c['glyph']: c['variant']}, 'X')
    add_lookup('p2_context%d' % ci, [chain_rule([after], [tgt], [], [lk]),
                                     chain_rule([after, {ZWJH}], [tgt], [], [lk])],
               ['rlig'], flag='IgnoreMarks')
# additional stylistic sets (published tag given directly)
for tag, ss in ADD.get('stylistic_sets', {}).items():
    add_lookup('p2_' + tag, ['    sub %s by %s;' % kv for kv in ss['map'].items()], ['x' + tag])
    if 'tehtar_after' in ss:        # tehtar on the new forms take other (e.g. narrow) forms
        ta = ss['tehtar_after']
        after = frozenset(ta['after'])
        tmap = {a: b for a, b in ta['map'].items() if a in GSET and b in GSET}
        anyt = NORMS | frozenset(tmap.values()) | frozenset(NARROW_NEW.values())
        lk = single_lookup(tmap, 'TA')
        lines = [chain_rule([after] + [anyt] * k, [frozenset(tmap)], [], [lk]) for k in (2, 1, 0)]
        add_lookup('p2_%s_tehtar' % tag, lines, ['x' + tag])

# ================================================================ tehta on silme: to the right (ss03)
# Graphite attaches tehtar on silme differently under this setting (pass 4). Give the two
# silme-tehta forms distinct glyphs so one GPOS lookup can choose the anchors.
SS03_COPIES = {'uniE050.silme': 'uniE050.silme.ss03', 'uniE051.silme': 'uniE051.silme.ss03'}
add_lookup('p2_ss03_copies', ['    sub %s by %s;' % kv for kv in SS03_COPIES.items()], ['ss03'])

# ================================================================ underline (ss11)
UL_T = C2[1]                      # tengwar that get an underline segment
UL_M = C2[3] | frozenset(SS03_COPIES.values())   # tehtar inside a run
ULMAP = R2[16].act[1][1]          # tengwa -> uline segment (M100_16)
ULMAP = {g: ULMAP[g] for g in UL_T if g in ULMAP}
# additions: new tengwar forms underline like the glyph they replace; new tehtar join runs
UL_LIKE = dict(ADD.get('underline_like', {}))
for n, nn in NARROW_NEW.items():
    UL_LIKE.setdefault(nn, n)
UL_OWN = ADD.get('underline_own', {})          # new form -> its own new segment glyph
for g, like in UL_LIKE.items():
    if like in ULMAP:
        ULMAP[g] = UL_OWN.get(g, ULMAP[like])
        UL_T = UL_T | {g}
    if like in UL_M:
        UL_M = UL_M | {g}
ULINES = frozenset(ULMAP.values()) | {'uline_start'}
END = 'uline_end'
lines = []
for g in sortg(UL_T):
    pass
mult_end = ['    sub %s by %s %s;' % (g, g, END) for g in sortg(UL_T | UL_M | {ZWJH})]
lookups['UL_END'] = mult_end
mult_cont = ['    sub %s by %s %s;' % (g, ULMAP[g], g) for g in sortg(ULMAP)]
lookups['UL_CONT'] = mult_cont
mult_start = ['    sub %s by uline_start %s %s;' % (g, ULMAP[g], g) for g in sortg(ULMAP)]
lookups['UL_START'] = mult_start
RUN = UL_T | UL_M
TM = UL_M
# Graphite's underline patterns cover a tengwa with up to three tehtar and one ZWJ.
lookup_flags_ul = 'UseMarkFilteringSet @UL_TEHTAR'
end_rules = [
    chain_rule([UL_T, TM, TM, TM, {END}], [TM], [], None, ignore=True),  # a 4th tehta is outside the run
    chain_rule([UL_T, TM, TM, TM], [TM], [], None, ignore=True),
    chain_rule([UL_T, TM, TM], [TM], [TM], ['UL_END']),          # ...so the run ends after the 3rd
    chain_rule([], [RUN], [TM], None, ignore=True),
    chain_rule([], [RUN], [{ZWJH}], None, ignore=True),
    chain_rule([], [RUN | {ZWJH}], [UL_T], None, ignore=True),
    chain_rule([], [UL_T], [], ['UL_END']),
    chain_rule([UL_T], [TM], [], ['UL_END']),
    chain_rule([UL_T, TM], [TM], [], ['UL_END']),
    chain_rule([UL_T, TM, TM], [TM], [], ['UL_END']),
] + [chain_rule([UL_T] + [TM] * k, [{ZWJH}], [], ['UL_END']) for k in (3, 2, 1, 0)]
add_lookup('p2_uline_end', end_rules, ['ss11'])
cont = []
for k in (3, 2, 1, 0):
    for z in ([{ZWJH}], []):
        cont.append(chain_rule([UL_T] + [TM] * k + z, [frozenset(ULMAP)], [], ['UL_CONT']))
add_lookup('p2_uline', cont + [chain_rule([], [frozenset(ULMAP)], [], ['UL_START'])], ['ss11'])
UL_TEHTAR = TM
# additions: a segment variant when a given mark follows the tengwa (e.g. a gap for the ring
# under a digit): "underline_mark_variants": [{"segment", "base", "mark", "variant"}, ...]
UL_MV = ADD.get('underline_mark_variants', [])
UL_MARKVAR = sorted({e['mark'] for e in UL_MV})
if UL_MV:
    add_lookup('p2_uline_markvar',
               ["    sub %s' %s %s by %s;" % (e['segment'], e['base'], e['mark'], e['variant']) for e in UL_MV],
               ['ss11'], 'UseMarkFilteringSet @UL_MARKVAR')

# ================================================================ write
# internal tags -> published stylistic sets (contiguous), with UI names
SS_RENAME = {'ss01': 'ss01', 'ss03': 'ss02', 'ss04': 'ss03', 'ss05': 'ss04', 'ss06': 'ss05',
             'ss07': 'ss06', 'ss08': 'ss07', 'ss09': 'ss08', 'ss10': 'ss09', 'ss11': 'ss10',
             'ss13': 'ss11', 'ss14': 'ss12', 'ss15': 'ss13'}
for _t in ADD.get('stylistic_sets', {}):
    SS_RENAME['x' + _t] = _t
SS_RENAME.update(globals().get('SS_RENAME_EXTRA', {}))
SS_NAMES = {
    'ss01': 'Connect tengwar whenever possible',
    'ss02': 'Tehta on silme to the right',
    'ss03': 'Decorated tengwar word-initially',
    'ss04': 'Decorated tengwar everywhere',
    'ss05': 'Straight (non-descending) W-tengwa',
    'ss06': 'WH-tengwa as reversed romen',
    'ss07': 'WH-tengwa as mirrored hyarmen',
    'ss08': 'Marked osse at word end',
    'ss09': 'Marked osse everywhere',
    'ss10': 'Underline tengwar',
    'ss11': 'Latin: round r after o',
    'ss12': 'Latin: round r after b, o, p',
    'ss13': 'Latin: round r everywhere',
}
SS_NAMES.update({t: v['name'] for t, v in ADD.get('stylistic_sets', {}).items()})
SS_NAMES.update(globals().get('SS_NAMES_EXTRA', {}))
# additions: the order and names the stylistic sets are published with (fonts menus list
# them by number): entry i becomes ss(i+1), taking over the set first published as "from"
PUB = ADD.get('published_stylistic_sets')
if PUB:
    _remap = {e['from']: 'ss%02d' % (i + 1) for i, e in enumerate(PUB)}
    SS_RENAME = {k: _remap.get(v, v) for k, v in SS_RENAME.items()}
    SS_NAMES = {_remap[e['from']]: e['name'] for e in PUB}
NEW_GLYPHS = sorted(TEMPS.values()) + list(DECOR) + NEW_EXTRA


def write(path):
    out = ['# Generated by gen.py from the Graphite tables of Tengwar Telcontar 0.08', '']
    out.append('languagesystem DFLT dflt;')
    out.append('languagesystem latn dflt;')
    out.append('')
    for gs, name in classes.items():
        out.append('%s = [%s];' % (name, ' '.join(sortg(gs))))
    out.append('@UL_TEHTAR = [%s];' % ' '.join(sortg(UL_TEHTAR)))
    if UL_MARKVAR:
        out.append('@UL_MARKVAR = [%s];' % ' '.join(UL_MARKVAR))
    out.append('')
    for name, lines in lookups.items():
        out.append('lookup %s {' % name)
        if name in lookup_flags:
            out.append('    lookupflag %s;' % lookup_flags[name])
        out += lines
        out.append('} %s;' % name)
        out.append('')
    if CV_FEATS:      # Access All Alternates: every variant, for glyph palettes
        out.append('feature aalt {')
        for tag in CV_FEATS:
            if tag.startswith('cv'):
                out.append('    feature %s;' % tag)
        out.append('} aalt;')
    for tag, lks in fea_features.items():
        tag2 = SS_RENAME.get(tag, tag)
        assert not (PUB and tag.startswith(('ss', 'xss')) and tag not in SS_RENAME), tag
        out.append('feature %s {' % tag2)
        if tag2 in SS_NAMES:
            out.append('    featureNames { name "%s"; };' % SS_NAMES[tag2])
        if tag2 in CV_FEATS and tag2.startswith('cv'):
            out.append('    cvParameters { FeatUILabelNameID { name "%s"; }; };' % CV_FEATS[tag2]['name'])
        for l in lks:
            out.append('    lookup %s;' % l)
        out.append('} %s;' % tag2)
    open(path, 'w').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    write('gsub.fea')
    json.dump({'new_glyphs': NEW_GLYPHS, 'copies': SS03_COPIES,
               'ulines': sorted(ULINES), 'ul_tengwar': sortg(ULMAP)}, open('gsub_meta.json', 'w'))
    print('lookups', len(lookups), 'classes', len(classes), 'temps', len(TEMPS))
