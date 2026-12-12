"""Generate GDEF + GPOS feature code from Graphite passes 3-5 (positioning).

Graphite semantics reproduced:
  pass 3: attachment, first attachment of a mark wins (user[1] flag)  -> 'mark'/'mkmk'
  pass 4: Latin kerning + re-attachments (override pass 3)            -> 'kern', 'mark'
  pass 5: tengwar kerning and mark nudges                              -> 'kern'
"""
import json, re, sys, os
from collections import OrderedDict, defaultdict
from fontTools.ttLib import TTFont

FONT = sys.argv[1] if len(sys.argv) > 1 else 'tengtelc.ttf'
font = TTFont(FONT)
ORDER = font.getGlyphOrder()
IDX = {g: i for i, g in enumerate(ORDER)}
GSET = set(ORDER)
GLAT = font['Glat'].attributes
HMTX = font['hmtx']
M = json.load(open('decomp.json'))
META = json.load(open('gsub_meta.json'))
ADD = json.load(open(os.environ['ADDITIONS'])) if os.environ.get('ADDITIONS') else {}
DECOR = {d: v['alias'] for d, v in ADD.get('decorated', {}).items()}
DECOR_POINTS = {d: {int(k): tuple(x) for k, x in v['points'].items() if x} for d, v in ADD.get('decorated', {}).items()}
# other additions: position like an existing glyph (optionally with their own anchor points)
POS_ALIAS = {g: v['alias'] for g, v in ADD.get('pos_alias', {}).items()}
POS_POINTS = {g: {int(k): tuple(x) for k, x in v.get('points', {}).items()} for g, v in ADD.get('pos_alias', {}).items()}
COPIES = META['copies']                 # original -> ss03 copy
COPY_OF = {v: k for k, v in COPIES.items()}
ULINES = frozenset(META['ulines'])
ORDER = ORDER + list(COPIES.values()) + list(DECOR)
ORDER = ORDER + [g for g in ADD.get('new_glyphs', []) if g not in ORDER]
IDX = {g: i for i, g in enumerate(ORDER)}
GSET = set(ORDER)


def point(g, p):
    if g in DECOR_POINTS:
        return DECOR_POINTS[g].get(p, (0, 0))
    if g in POS_POINTS and p in POS_POINTS[g]:
        return POS_POINTS[g][p]
    if g in POS_ALIAS:
        return point(POS_ALIAS[g], p)
    a = GLAT.get(COPY_OF.get(g, g), {})
    return (a.get(p, 0), a.get(p + 3, 0))


def sortg(gs):
    return sorted(gs, key=lambda g: IDX[g])


class PRule:
    def __init__(self, pi, R, cols):
        self.pass_ = pi
        self.index = R['index']
        self.pre = R['pre']
        self.sortkey = R['sortkey']
        self.slots = [frozenset(g for c in cs for g in cols[c]) for cs in R['slots']]
        self.cond = ' '.join(str(a) for op, a in R['constraint'] if op in ('RET', 'PENDING'))
        if self.cond == '(feat_202@0 == 0)':          # silme tehta to the left: originals only
            pass
        elif 'feat_202@0 == 3' in self.cond:          # to the right: ss03 copies only
            self.slots = [frozenset(COPIES.get(g, g) for g in x) for x in self.slots]
        else:
            self.slots = [x | frozenset(COPIES[g] for g in x if g in COPIES) for x in self.slots]
        self.act = defaultdict(dict)
        slot = self.pre
        for op, a in R['action']:
            if op in ('NEXT', 'COPYNEXT'):
                slot += 1
            elif op == 'DO':
                k, _, v = a.partition(' = ')
                d = self.act[slot]
                if k == 'attach.to':
                    d['to'] = int(v.replace('slot(+', '').replace(')', ''))
                elif k == 'attach.at.x':
                    d['at'] = int(re.sub(r'@0\.attto\.gattr', '', v))
                elif k == 'attach.with.x':
                    d['with'] = int(re.sub(r'@0\.gattr', '', v))
                elif k == 'shift.x':
                    d['sx'] = int(v)
                elif k == 'shift.y':
                    d['sy'] = int(v)
                elif k == 'advance.x':
                    mm = re.match(r'\(@0\.advance\.width\(lvl0\) \+ (-?\d+)\)', v)
                    d['adv'] = int(mm.group(1))
        self.act = {k: v for k, v in self.act.items() if set(v) & {'to', 'sx', 'sy', 'adv'}}
        # decorated additions only take part in attachments whose anchor point they have
        drop = {}
        for s, d in self.act.items():
            if 'to' in d and d['to'] < 0:
                q = s + d['to']
                bad = {g for g in DECOR if g in self.slots[q] and d['at'] not in DECOR_POINTS[g]}
                if bad:
                    drop[q] = drop.get(q, set()) | bad
        for q, bad in drop.items():
            self.slots[q] = self.slots[q] - bad
        ret = [int(a) for op, a in R['action'] if op == 'RET' and a.lstrip('-').isdigit()]
        self.end_rel = slot - self.pre
        self.skip = self.end_rel + (ret[0] if ret else 0)   # resume position relative to start

    @property
    def prio(self):
        return (-self.sortkey, self.index)


def load(pi):
    P = M['passes'][pi]
    cols = {int(k): v for k, v in P['columns'].items()}
    # decorated additions: attachments (passes 3-4) like an ordinary tengwa, kerning like the plain letter
    like = (lambda d: ADD.get('decorated_attach_like', DECOR[d])) if pi in (3, 4) else (lambda d: DECOR[d])
    cols = {c: v + [d for d in DECOR if like(d) in v] for c, v in cols.items()}
    cols = {c: v + [g for g, a in POS_ALIAS.items() if a in v] for c, v in cols.items()}
    rules = [PRule(pi, R, cols) for R in P['rules']]
    rules.sort(key=lambda r: r.prio)
    return rules, {c: frozenset(v) for c, v in cols.items()}


P3, C3 = load(3)
P4, C4 = load(4)
P5, C5 = load(5)

# ---------------------------------------------------------------- GDEF marks
MARKS = set()
for rules in (P3, P4):
    for r in rules:
        for s, d in r.act.items():
            if 'to' in d and d['to'] < 0:
                MARKS |= r.slots[s]
for c in range(40, 55):
    MARKS |= C5[c]
MARKS = frozenset(g for g in MARKS if g in GSET)
MARKS = MARKS | frozenset(COPIES[g] for g in MARKS if g in COPIES)

classes = OrderedDict()


def gclass(gs):
    gs = frozenset(g for g in gs if g in GSET)
    if not gs:
        return None
    if len(gs) == 1:
        return next(iter(gs))
    if gs not in classes:
        classes[gs] = '@PC%d' % len(classes)
    return classes[gs]


lookups = OrderedDict()
lookups_nested = []
markclass_lines = []
attach_lookups = {}
value_lookups = {}


def attach_lookup(kind, at, wi, parents, children):
    key = (kind, at, wi)
    if key in attach_lookups:
        name, ps, cs = attach_lookups[key]
        attach_lookups[key] = (name, ps | parents, cs | children)
        return name
    name = '%s_%d_%d' % (kind, at, wi)
    attach_lookups[key] = (name, set(parents), set(children))
    return name


def value_lookup(sx, sy, adv, targets):
    key = (sx, sy, adv)
    nm = 'V_%s_%s_%s' % tuple(str(v).replace('-', 'm') for v in key)
    value_lookups.setdefault(key, [nm, set()])[1].update(targets)
    return nm


def ctx(sets):
    out = []
    for s in sets:
        n = gclass(s)
        if n is None:
            return None
        out.append(n)
    return out


def chain(back, inp, look, lk, ignore=False):
    b, i, l = ctx(back), ctx([inp]), ctx(look)
    if b is None or i is None or l is None:
        return None
    s = ' '.join(b + [i[0] + "'" + ('' if ignore else ' lookup ' + lk)] + l)
    return ('    ignore pos ' if ignore else '    pos ') + s + ';'


def entries_for(rule, s, d):
    """chain rule(s) applying slot s action d of rule"""
    out = []
    if 'to' in d:
        p = s + d['to']
        if d['to'] > 0:
            return out    # underline: handled separately
        parent_all = rule.slots[p]
        child_set = rule.slots[s]
        for parent_set, kind in ((parent_all - MARKS, 'MB'), (parent_all & MARKS, 'MM')):
            if not parent_set:
                continue
            if kind == 'MM':
                assert d['to'] == -1, (rule.pass_, rule.index, d)
            lk = attach_lookup(kind, d['at'], d['with'], parent_set, child_set)
            sl = list(rule.slots)
            sl[p] = parent_set
            out.append((tuple(sl[:s]), sl[s], tuple(sl[s + 1:]), [lk]))
    vals = (d.get('sx', 0), d.get('sy', 0), d.get('adv', 0))
    if vals != (0, 0, 0):
        lk = value_lookup(*vals, rule.slots[s])
        out.append((tuple(rule.slots[:s]), rule.slots[s], tuple(rule.slots[s + 1:]), [lk]))
    return out


def render(ents):
    lines = []
    for e in ents:
        if e[0] == 'BLOCK':
            back, inp, look = e[1]
            b, i, l = ctx(back), ctx([inp]), ctx(look)
            if b is None or i is None or l is None:
                continue
            lines.append('    ignore pos ' + ' '.join(b + [i[0] + "'"] + l) + ';')
            continue
        back, inp, look, lks = e
        b, i, l = ctx(back), ctx([inp]), ctx(look)
        if b is None or i is None or l is None:
            continue
        lines.append('    pos ' + ' '.join(b + [i[0] + "'" + ''.join(' lookup ' + x for x in lks)] + l) + ';')
    return lines


def merge(a, b):
    """intersect two (back, inp, look) patterns aligned at the input glyph"""
    inp = a[1] & b[1]
    if not inp:
        return None
    ba, bb = a[0][::-1], b[0][::-1]
    back = []
    for k in range(max(len(ba), len(bb))):
        x = ba[k] if k < len(ba) else None
        y = bb[k] if k < len(bb) else None
        z = x & y if (x is not None and y is not None) else (x if y is None else y)
        if not z:
            return None
        back.append(z)
    look = []
    for k in range(max(len(a[2]), len(b[2]))):
        x = a[2][k] if k < len(a[2]) else None
        y = b[2][k] if k < len(b[2]) else None
        z = x & y if (x is not None and y is not None) else (x if y is None else y)
        if not z:
            return None
        look.append(z)
    return (tuple(back[::-1]), inp, tuple(look))


features = defaultdict(list)


def add_lookup(name, lines, feats, flag=None):
    lookups[name] = (lines, flag)
    for f in feats:
        features[f].append(name)


def cond_ok(rule, want):
    c = rule.cond
    if c == '':
        return want == 'base'
    if '(feat_208@0 == 1)' in c:
        return want == 'ss11'
    if '(@0.user[1] == 0)' in c:
        return want == 'base'
    if 'feat_202' in c:
        return want == 'base'       # distinguished by glyph copies (see gen.py ss03)
    raise ValueError(c)


def starts_at_mark(rule):
    return rule.slots[rule.pre] <= MARKS


# ---------------------------------------------------------------- pass 3: first attachment wins
def pass3_lines():
    lines = []
    ordered = [r for r in P3 if not starts_at_mark(r)] + [r for r in P3 if starts_at_mark(r)]
    for r in ordered:
        if not cond_ok(r, 'base'):
            continue
        for s in sorted(r.act):
            lines += entries_for(r, s, r.act[s])
    return lines


P3_LINES = pass3_lines()


# ---------------------------------------------------------------- pass 4/5: last setting wins
def resume_span(r):
    """number of slots (from the rule start) the scan skips after r fires"""
    return r.end_rel


def lastwins_lines(rules, want, block_rules=None, tail=()):
    """For each target slot, emit candidates so that the first OpenType match is the
    rule that fires last in Graphite's scan: rules whose start lies closer to the target
    (fire later) come first; ties by Graphite priority.

    A rule cannot fire if an earlier rule resumed the scan past its start position
    (Graphite 'return 0' after consuming several slots). For such blocked contexts the
    next valid candidates are emitted first."""
    ents = []
    for r in rules:
        if not cond_ok(r, want):
            continue
        for s, d in r.act.items():
            dist = s - r.pre   # distance from rule start to target
            for e in entries_for(r, s, d):
                ents.append((dist, r.prio, r, s, e))
    ents.sort(key=lambda e: (e[0], e[1]))
    out = []
    block_rules = list(block_rules or rules)
    for n, (dist, prio, r, s, e) in enumerate(ents):
        for q in block_rules:
            # t = 0: a higher-priority rule starting at the same slot fires instead of r
            # t > 0: a rule starting t slots earlier resumes the scan past r's start
            ts = ([0] if q.prio < r.prio else []) + list(range(1, max(q.skip, 1)))
            for t in ts:
                b = blocking_context(q, t, r, s)
                if b is None:
                    continue
                b = merge(b, e[:3])          # restrict to this entry's own pattern
                if b is None:
                    continue
                for x in [z[4] for z in ents[n + 1:] if z[2] is not r] + list(tail):
                    m = merge(b, x[:3])
                    if m:
                        out.append(m + (x[3],))
                out.append(('BLOCK', b))
        out.append(e)
    return out


def blocking_context(q, t, r, s):
    """pattern (aligned on r's target slot s) where q starts t slots before r's start"""
    # positions relative to the target: r slot i -> i - s ; q slot j -> (r.pre - t) + (j - q.pre) - s
    pos = {}
    for i, cls in enumerate(r.slots):
        pos[i - s] = cls
    for j, cls in enumerate(q.slots):
        k = (r.pre - t) + (j - q.pre) - s
        if k in pos:
            pos[k] = pos[k] & cls
            if not pos[k]:
                return None
        else:
            pos[k] = cls
    ks = sorted(pos)
    if ks != list(range(ks[0], ks[-1] + 1)) or 0 not in pos:
        return None
    back = tuple(pos[k] for k in ks if k < 0)
    look = tuple(pos[k] for k in ks if k > 0)
    return (back, pos[0], look)


def split_kind(rules, kind):
    out = []
    for r in rules:
        a = {s: d for s, d in r.act.items() if (('to' in d) == (kind == 'attach'))}
        if a:
            rr = PRule.__new__(PRule)
            rr.__dict__.update(r.__dict__)
            rr.act = a
            out.append(rr)
    return out


P4att = [r for r in split_kind(P4, 'attach')]
P4val = [r for r in split_kind(P4, 'value')]
# Pass 4 re-attachments override pass 3. Each mark is attached exactly once in a single
# lookup (pass-4 candidates first) because re-attaching an already-attached parent mark
# is handled differently by different HarfBuzz versions.
ATTACH = lastwins_lines(P4att, 'base', P4, P3_LINES) + P3_LINES
P5ALL = lastwins_lines(P5, 'base', P5)
# vertical nudges of marks (pass 5) are applied together with the attachment of that
# mark, before any child mark attaches (HarfBuzz >= 10 bakes the parent's y offset
# into a child at attach time).
def restrict(e, cls):
    if e[0] == 'BLOCK':
        b = e[1]
        return ('BLOCK', (b[0], b[1] & cls, b[2])) if b[1] & cls else None
    return (e[0], e[1] & cls, e[2], e[3]) if e[1] & cls else None


def pat(e):
    return e[1] if e[0] == 'BLOCK' else e[:3]


YTARGETS = frozenset().union(*[e[1] for e in P5ALL if e[0] != 'BLOCK' and e[1] <= MARKS and
                               re.match(r'V_(m?\d+)_(m?\d+)_', e[3][0]).group(2) != '0'])
FOLD = [x for x in (restrict(e, YTARGETS) for e in P5ALL) if x]
P5REST = [x for x in (restrict(e, frozenset(GSET) - YTARGETS) for e in P5ALL) if x]
combined = []
for a in ATTACH:
    for f in FOLD:
        m = merge(pat(a), pat(f))
        if not m:
            continue
        lks = (a[3] if a[0] != 'BLOCK' else []) + (f[3] if f[0] != 'BLOCK' else [])
        combined.append(m + (lks,) if lks else ('BLOCK', m))
    combined.append(a)
combined += FOLD
# explicit tehta offsets on decorated additions (taken from the source font), tried first
DEC_OFFSETS = defaultdict(dict)        # mark -> {base: (x, y)}
for e in ADD.get('decorated_mark_offsets', []):
    DEC_OFFSETS[e['mark']][e['base']] = tuple(e['offset'])
dec_over = []
for m, bs in DEC_OFFSETS.items():
    name = 'DT_' + m.replace('.', '_')
    for b in bs:
        dec_over.append(((frozenset([b]),), frozenset([m]), (), [name]))
combined = dec_over + combined
FLAG = None
add_lookup('attach', render(combined), ['mark'], FLAG)
add_lookup('p4_kern', render(lastwins_lines(P4val, 'base', P4)), ['kern'], FLAG)
add_lookup('p5_kern', render(P5REST), ['kern'], FLAG)
# underline segments (ss11): zero-width marks drawn at the origin of their tengwa
UL_TENGWAR = frozenset(json.load(open('gsub_meta.json')).get('ul_tengwar', []))
print('folded entries:', len(FOLD), 'combined attach rules:', len(combined))


# ---------------------------------------------------------------- emit nested lookups
def write(path):
    out = []
    # mark classes + attachment lookups
    defs = []
    for (kind, at, wi), (name, parents, children) in attach_lookups.items():
        mc = '@MC_%s' % name
        children = sortg(set(children) & GSET)
        for g in children:
            x, y = point(g, wi)
            defs.append('markClass %s <anchor %d %d> %s;' % (g, x, y, mc))
        body = []
        byanchor = defaultdict(list)
        for g in sortg(set(parents) & GSET):
            byanchor[point(g, at)].append(g)
        for (x, y), gs in byanchor.items():
            tgt = gs[0] if len(gs) == 1 else '[%s]' % ' '.join(gs)
            body.append('    pos %s %s <anchor %d %d> mark %s;' % ('base' if kind == 'MB' else 'mark', tgt, x, y, mc))
        lookups_nested.append((name, body))
    out += defs
    for m, bs in DEC_OFFSETS.items():
        out.append('markClass %s <anchor 0 0> @MC_DT_%s;' % (m, m.replace('.', '_')))
    out.append('@TEHTAR = [%s];' % ' '.join(sortg(MARKS)))
    out.append('')
    for gs, name in classes.items():
        out.append('%s = [%s];' % (name, ' '.join(sortg(gs))))
    out.append('')
    for name, body in lookups_nested:
        out.append('lookup %s {' % name)
        out += body
        out.append('} %s;' % name)
    for m, bs in DEC_OFFSETS.items():
        nm = m.replace('.', '_')
        out.append('lookup DT_%s {' % nm)
        for b, (x, y) in bs.items():
            out.append('    pos base %s <anchor %d %d> mark @MC_DT_%s;' % (b, x, y, nm))
        out.append('} DT_%s;' % nm)
    for (sx, sy, adv), (name, targets) in value_lookups.items():
        out.append('lookup %s {' % name)
        out.append('    pos [%s] <%d %d %d 0>;' % (' '.join(sortg(set(targets) & GSET)), sx, sy, adv))
        out.append('} %s;' % name)
    for name, (lines, flag) in lookups.items():
        out.append('lookup %s {' % name)
        if flag:
            out.append('    lookupflag %s;' % flag)
        out += lines
        out.append('} %s;' % name)
    out.append('')
    for tag, lks in features.items():
        out.append('feature %s {' % tag)
        for l in lks:
            out.append('    lookup %s;' % l)
        out.append('} %s;' % tag)
    # GDEF
    bases = [g for g in ORDER if g not in MARKS]
    out.append('')
    out.append('@GDEF_BASE = [%s];' % ' '.join(bases))
    out.append('@GDEF_MARK = [%s];' % ' '.join(sortg(MARKS)))
    out.append('table GDEF {')
    out.append('    GlyphClassDef @GDEF_BASE, , @GDEF_MARK, ;')
    out.append('} GDEF;')
    open(path, 'w').write('\n'.join(out) + '\n')


if __name__ == '__main__':
    write('gpos.fea')
    print('attach lookups', len(attach_lookups), 'value lookups', len(value_lookups),
          'marks', len(MARKS), {n: len(l[0]) for n, l in lookups.items()})
