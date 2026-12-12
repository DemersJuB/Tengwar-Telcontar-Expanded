"""Decompile the Graphite Silf table of a font into readable pseudo-GDL.

Usage: python3 decomp.py font.ttf > out.txt
Also writes a JSON model (decomp.json) used by the translator.
"""
import sys, json
from collections import defaultdict
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.S__i_l_f import disassemble

font = TTFont(sys.argv[1])
order = font.getGlyphOrder()
silf = font['Silf'].silfs[0]
feat = font['Feat']
featids = [f for f in feat.features]  # dict fid->Feature, ordering?
# fontTools Feat: features is dict; the binary order is the index used by PUSH_FEAT
FEATORDER = list(feat.features.keys())

lin = silf.classes.linear
nonlin = silf.classes.nonLinear
NLIN = len(lin)

def cls_glyphs(i):
    if i < NLIN:
        return list(lin[i])
    d = nonlin[i - NLIN]
    return [g for g, _ in sorted(d.items(), key=lambda kv: kv[1])]

def cls_map(i):
    """for input (lookup) classes: glyph -> index"""
    if i < NLIN:
        return {g: k for k, g in enumerate(lin[i])}
    return dict(nonlin[i - NLIN])

SLOTATTR = {0: 'advance.x', 1: 'advance.y', 2: 'attach.to', 3: 'attach.at.x', 4: 'attach.at.y',
            5: 'attach.at.gpoint', 6: 'attach.at.xoffset', 7: 'attach.at.yoffset',
            8: 'attach.with.x', 9: 'attach.with.y', 10: 'attach.with.gpoint',
            11: 'attach.with.xoffset', 12: 'attach.with.yoffset', 13: 'attach.level',
            14: 'breakweight', 15: 'component.ref', 16: 'dir', 17: 'insert',
            18: 'pos.x', 19: 'pos.y', 20: 'shift.x', 21: 'shift.y', 22: 'user1',
            23: 'measure.sol', 24: 'measure.eol', 25: 'j.stretch', 26: 'j.shrink',
            27: 'j.step', 28: 'j.weight', 29: 'j.width', 55: 'user'}

METRIC = {0: 'lsb', 1: 'rsb', 2: 'bb.top', 3: 'bb.bottom', 4: 'bb.left', 5: 'bb.right',
          6: 'bb.height', 7: 'bb.width', 8: 'advance.width', 9: 'advance.height',
          10: 'ascent', 11: 'descent'}

def fmt_feat(i):
    fid = FEATORDER[i]
    return 'feat_%s' % str(fid).strip()

def expr(code):
    """Turn a constraint/action stack program into readable lines."""
    ins = disassemble(code)
    out = []
    stack = []
    for s in ins:
        name, _, args = s.partition('(')
        args = [int(a) for a in args.rstrip(')').split(',')] if args else []
        def pop():
            return stack.pop() if stack else '?'
        if name in ('PUSH_BYTE', 'PUSH_BYTE_U', 'PUSH_SHORT', 'PUSH_SHORT_U', 'PUSH_LONG'):
            stack.append(str(args[0]))
        elif name in ('ADD', 'SUB', 'MUL', 'DIV', 'MIN', 'MAX', 'AND', 'OR', 'EQUAL', 'NOT_EQ',
                      'LESS', 'GTR', 'LESS_EQ', 'GTR_EQ', 'BITOR', 'BITAND'):
            b = pop(); a = pop()
            op = {'ADD': '+', 'SUB': '-', 'MUL': '*', 'DIV': '/', 'AND': '&&', 'OR': '||',
                  'EQUAL': '==', 'NOT_EQ': '!=', 'LESS': '<', 'GTR': '>', 'LESS_EQ': '<=',
                  'GTR_EQ': '>=', 'BITOR': '|', 'BITAND': '&'}.get(name)
            if op:
                stack.append('(%s %s %s)' % (a, op, b))
            else:
                stack.append('%s(%s, %s)' % (name.lower(), a, b))
        elif name in ('NEG', 'NOT', 'TRUNC8', 'TRUNC16', 'BITNOT'):
            a = pop(); stack.append('%s(%s)' % (name.lower(), a))
        elif name == 'COND':
            c = pop(); b = pop(); a = pop()
            stack.append('(%s ? %s : %s)' % (a, b, c))
        elif name == 'PUSH_FEAT':
            stack.append('%s@%d' % (fmt_feat(args[0]), args[1]))
        elif name == 'PUSH_SLOT_ATTR':
            stack.append('@%d.%s' % (args[1], SLOTATTR.get(args[0], 'sattr%d' % args[0])))
        elif name == 'PUSH_ISLOT_ATTR':
            stack.append('@%d.%s[%d]' % (args[1], SLOTATTR.get(args[0], 'sattr%d' % args[0]), args[2]))
        elif name in ('PUSH_GLYPH_ATTR_OBS', 'PUSH_GLYPH_ATTR'):
            stack.append('@%d.gattr%d' % (args[1], args[0]))
        elif name in ('PUSH_ATT_TO_GATTR_OBS', 'PUSH_ATT_TO_GLYPH_ATTR'):
            stack.append('@%d.attto.gattr%d' % (args[1], args[0]))
        elif name == 'PUSH_GLYPH_METRIC':
            stack.append('@%d.%s(lvl%d)' % (args[1], METRIC.get(args[0], 'm%d' % args[0]), args[2]))
        elif name == 'PUSH_ATT_TO_GLYPH_METRIC':
            stack.append('@%d.attto.%s(lvl%d)' % (args[1], METRIC.get(args[0], 'm%d' % args[0]), args[2]))
        elif name == 'PUSH_IGLYPH_ATTR':
            stack.append('@%d.gattr%d[%d]' % (args[1], args[0], args[2]))
        elif name == 'PUSH_PROC_STATE':
            stack.append('procstate%d' % args[0])
        elif name == 'CNTXT_ITEM':
            out.append(('CNTXT', args[0]))
            if stack:
                out.append(('PENDING', ' '.join(stack))); stack = []
        elif name == 'POP_RET':
            out.append(('RET', pop()))
        elif name == 'RET_ZERO':
            out.append(('RET', '0'))
        elif name == 'RET_TRUE':
            out.append(('RET', '1'))
        elif name in ('ATTR_SET', 'ATTR_ADD', 'ATTR_SUB'):
            v = pop()
            op = {'ATTR_SET': '=', 'ATTR_ADD': '+=', 'ATTR_SUB': '-='}[name]
            out.append(('DO', '%s %s %s' % (SLOTATTR.get(args[0], 'sattr%d' % args[0]), op, v)))
        elif name in ('IATTR_SET', 'IATTR_ADD', 'IATTR_SUB'):
            v = pop()
            op = {'IATTR_SET': '=', 'IATTR_ADD': '+=', 'IATTR_SUB': '-='}[name]
            out.append(('DO', '%s[%d] %s %s' % (SLOTATTR.get(args[0], 'sattr%d' % args[0]), args[1], op, v)))
        elif name == 'ATTR_SET_SLOT':
            v = pop()
            out.append(('DO', '%s = slot(+%s)' % (SLOTATTR.get(args[0], 'sattr%d' % args[0]), v)))
        elif name == 'IATTR_SET_SLOT':
            v = pop()
            out.append(('DO', '%s[%d] = slot(+%s)' % (SLOTATTR.get(args[0], 'sattr%d' % args[0]), args[1], v)))
        elif name == 'NEXT':
            out.append(('NEXT', None))
        elif name == 'NEXT_N':
            out.append(('NEXT_N', args[0]))
        elif name == 'COPY_NEXT':
            out.append(('COPYNEXT', None))
        elif name in ('PUT_GLYPH_8BIT_OBS', 'PUT_GLYPH'):
            out.append(('PUT', args[0]))
        elif name in ('PUT_SUBS_8BIT_OBS', 'PUT_SUBS'):
            out.append(('SUBS', tuple(args)))
        elif name == 'PUT_COPY':
            out.append(('COPY', args[0]))
        elif name == 'INSERT':
            out.append(('INSERT', None))
        elif name == 'DELETE':
            out.append(('DELETE', None))
        elif name == 'ASSOC':
            out.append(('ASSOC', args))
        elif name == 'NOP':
            pass
        else:
            out.append(('RAW', s))
    if stack:
        out.append(('STACK', ' '.join(stack)))
    return out


def fsm_paths(p):
    """Return dict rule -> list of (avail, [colset per slot], exact)."""
    numRows = p.numRows
    firstSucc = numRows - p.numSuccess
    trans = p.stateTrans
    ncol = p.numColumns
    res = defaultdict(list)
    for si, start in enumerate(p.startStates):
        avail = p.maxRulePreContext - si
        F = [{start: 1}]
        maxd = p.maxRuleContext + avail + 1
        for d in range(maxd):
            nxt = defaultdict(int)
            for s, cnt in F[-1].items():
                if s < len(trans):
                    for c in range(ncol):
                        t = trans[s][c]
                        if t:
                            nxt[t] += cnt
            F.append(dict(nxt))
            if not nxt:
                break
        # find accepts
        acc = defaultdict(lambda: defaultdict(set))  # rule -> depth -> states
        for d, layer in enumerate(F):
            for s in layer:
                if s >= firstSucc:
                    for r in p.rules[s - firstSucc]:
                        acc[r][d].add(s)
        for r, bydepth in acc.items():
            pre = p.rulePreContexts[r]; L = p.ruleSortKeys[r]
            skip = avail - pre
            if skip < 0:
                continue
            n = skip + L
            if n not in bydepth:
                continue
            B = {n: set(bydepth[n])}
            cols = {}
            for k in range(n - 1, -1, -1):
                Bk = set(); ck = set()
                for u in F[k]:
                    if u >= len(trans):
                        continue
                    for c in range(ncol):
                        if trans[u][c] in B[k + 1]:
                            Bk.add(u); ck.add(c)
                B[k] = Bk; cols[k] = ck
            count = sum(F[n][s] for s in bydepth[n])
            prod = 1
            for k in range(n):
                prod *= len(cols[k])
            res[r].append((avail, [frozenset(cols[k]) for k in range(skip, n)], count == prod))
    return res


def colglyphs(p):
    d = defaultdict(list)
    for g, c in p.colMap.items():
        d[c].append(g)
    return d


model = {'features': FEATORDER, 'classes': {i: cls_glyphs(i) for i in range(NLIN + len(nonlin))},
         'passes': []}

out = []
for pi, p in enumerate(silf.passes):
    cg = colglyphs(p)
    paths = fsm_paths(p)
    out.append('=' * 100)
    out.append('PASS %d  maxRuleLoop=%d maxBackup=%d flags=%d collisionThr=%d' % (
        pi, p.maxRuleLoop, p.maxBackup, p.flags, p.collisionThreshold))
    if p.passConstraints:
        out.append('  PASS CONSTRAINT: %s' % expr(p.passConstraints))
    out.append('  columns:')
    for c in sorted(cg):
        gl = cg[c]
        s = ' '.join(gl) if len(gl) < 60 else ' '.join(gl[:40]) + ' ... (%d glyphs)' % len(gl)
        out.append('    col%d: %s' % (c, s))
    # sort rules in graphite priority: sortkey desc then index
    prules = []
    for r in range(p.numRules):
        pats = paths.get(r, [])
        # unify patterns: take only full-avail ones (max precontext) where possible
        full = [pp for (a, pp, ex) in pats if a == p.maxRulePreContext]
        exacts = [ex for (a, pp, ex) in pats if a == p.maxRulePreContext]
        uniq = []
        for pp in (full or [pp for (a, pp, ex) in pats]):
            if pp not in uniq:
                uniq.append(pp)
        # merge to per-slot union
        L = p.ruleSortKeys[r]
        union = [set() for _ in range(L)]
        for pp in uniq:
            for k, cs in enumerate(pp):
                union[k] |= cs
        # exactness check
        prod = 1
        for u in union:
            prod *= 1
        exact = all(len(pp) == L for pp in uniq)
        prules.append(dict(index=r, pre=p.rulePreContexts[r], sortkey=L,
                           slots=[sorted(u) for u in union], exact=exacts,
                           paths=[[sorted(cs) for cs in pp] for pp in uniq],
                           constraint=expr(p.ruleConstraints[r]) if p.ruleConstraints[r] else [],
                           action=expr(p.actions[r]) if p.actions[r] else []))
        out.append('-' * 60)
        out.append('RULE %d  pre=%d len=%d  exact=%s' % (r, p.rulePreContexts[r], L, exacts))
        for k, u in enumerate(union):
            tag = 'pre' if k < p.rulePreContexts[r] else 'slot'
            out.append('   %s[%d]: cols %s' % (tag, k - p.rulePreContexts[r], sorted(u)))
        if len(uniq) > 1:
            for pp in uniq:
                out.append('     path: %s' % [sorted(cs) for cs in pp])
        if p.ruleConstraints[r]:
            out.append('   IF: %s' % expr(p.ruleConstraints[r]))
        out.append('   DO: %s' % expr(p.actions[r]))
    model['passes'].append(dict(index=pi, maxRuleLoop=p.maxRuleLoop, maxBackup=p.maxBackup,
                                maxPre=p.maxRulePreContext,
                                columns={c: cg[c] for c in cg}, rules=prules,
                                passConstraint=expr(p.passConstraints) if p.passConstraints else []))

print('\n'.join(out))
json.dump(model, open('decomp.json', 'w'), indent=1, default=list)


def fmt_classmap(inp, outp):
    m = cls_map(inp)
    o = cls_glyphs(outp)
    pairs = []
    for g, k in sorted(m.items(), key=lambda kv: kv[1]):
        pairs.append('%s>%s' % (g, o[k] if k < len(o) else '?'))
    return ' '.join(pairs)

def pretty_action(act):
    slot = 0
    lines = []
    for op, a in act:
        if op == 'NEXT':
            slot += 1
        elif op == 'NEXT_N':
            slot += a
        elif op == 'COPYNEXT':
            lines.append('  [%d] copy-next' % slot); slot += 1
        elif op == 'PUT':
            lines.append('  [%d] := %s' % (slot, cls_glyphs(a)[0]))
        elif op == 'SUBS':
            off, i, o = a
            lines.append('  [%d] := subst(@%+d) via c%d->c%d {%s}' % (slot, off, i, o, fmt_classmap(i, o)))
        elif op == 'COPY':
            lines.append('  [%d] := copy(@%+d)' % (slot, a))
        elif op == 'INSERT':
            lines.append('  [%d] INSERT' % slot)
        elif op == 'DELETE':
            lines.append('  [%d] DELETE' % slot)
        elif op == 'DO':
            lines.append('  [%d] %s' % (slot, a))
        elif op == 'RET':
            lines.append('  return %s' % a)
        else:
            lines.append('  [%d] %s %s' % (slot, op, a))
    return lines

def pretty_constraint(con):
    lines = []
    ctx = None
    for op, a in con:
        if op == 'CNTXT':
            ctx = a
        elif op == 'PENDING':
            lines.append('  (global) %s' % a)
        elif op == 'RET':
            lines.append('  %s%s' % ('' if ctx is None else 'slot[%d]: ' % ctx, a))
        else:
            lines.append('  %s %s' % (op, a))
    return lines

out2 = []
for P in model['passes']:
    out2.append('=' * 100)
    out2.append('PASS %d' % P['index'])
    for c in sorted(P['columns']):
        gl = P['columns'][c]
        out2.append('  col%d: %s' % (c, ' '.join(gl) if len(gl) < 200 else '<%d glyphs incl %s>' % (len(gl), ' '.join(gl[:20]))))
    # graphite priority: sortkey desc, then index asc
    for R in sorted(P['rules'], key=lambda r: (-r['sortkey'], r['index'])):
        out2.append('-- rule %d (pre %d, len %d)' % (R['index'], R['pre'], R['sortkey']))
        pat = []
        for k, cs in enumerate(R['slots']):
            s = '|'.join('c%d' % c for c in cs)
            if len(cs) == P and False:
                pass
            pat.append(('(%s)' % s) if k < R['pre'] else s)
        out2.append('  MATCH: ' + '  '.join(pat))
        if R['constraint']:
            out2 += ['  IF' + l for l in pretty_constraint(R['constraint'])]
        out2 += pretty_action(R['action'])
open('pretty.txt', 'w').write('\n'.join(out2))
