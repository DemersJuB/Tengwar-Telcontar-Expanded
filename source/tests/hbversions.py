# Compare HarfBuzz 15 (uharfbuzz) with the system HarfBuzz 8.3 (hb-shape) on the OT font.
import random, subprocess, json, sys
from compare import OTFont, charsets, random_text
font = sys.argv[1]
ot = OTFont(font)
bases, tehtar, punct = charsets('tengtelc.ttf')
rng = random.Random(5)
texts = [random_text(rng, bases, tehtar, punct, 6) for _ in range(int(sys.argv[2]))]
open('/tmp/texts.txt', 'w').write('\n'.join(texts) + '\n')
out = subprocess.run(['hb-shape', font, '--text-file=/tmp/texts.txt', '--output-format=json',
                      '--no-glyph-names'], capture_output=True, text=True).stdout.strip().splitlines()
bad = 0
for t, line in zip(texts, out):
    sys_ = json.loads(line)
    x = 0; a = []
    for g in sys_:
        a.append((g['g'], x + g['dx'], g['dy'])); x += g['ax']
    b, _ = ot.shape(t)
    order = ot.order
    bb = [(order.index(g) if isinstance(g, str) else g, xx, yy) for g, xx, yy, c in b]
    if [(p[0], p[1], p[2]) for p in a] != bb:
        bad += 1
        if bad <= 3: print(repr(t), a, bb)
print('hb8.3 vs hb15 differences:', bad, '/', len(texts))
