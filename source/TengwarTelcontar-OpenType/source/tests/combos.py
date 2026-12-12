import random, sys
from compare import *
gr = GrFont(sys.argv[1]); ot = OTFont(sys.argv[2])
bases, tehtar, punct = charsets(sys.argv[1])
rng = random.Random(99)
texts = [random_text(rng, bases, tehtar, punct, 6) for _ in range(1500)]
combos = [{201:2,203:1},{202:3,207:1},{208:1,201:2},{203:2,207:2,206:1},{201:0,202:3,204:0},{208:1,202:3,203:1},{206:2,207:1,201:2}]
for c in combos:
    b = diff(gr, ot, texts, c, positions=True, quiet=True)
    print(c, 'mismatches', len(b))
