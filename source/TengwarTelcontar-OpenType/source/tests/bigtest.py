import random, sys
from compare import *
gr = GrFont(sys.argv[1]); ot = OTFont(sys.argv[2])
positions = sys.argv[3] == 'pos'
N = int(sys.argv[4]); seed = int(sys.argv[5]) if len(sys.argv) > 5 else 11
feat = eval(sys.argv[6]) if len(sys.argv) > 6 else None
bases, tehtar, punct = charsets(sys.argv[1])
rng = random.Random(seed)
texts = [random_text(rng, bases, tehtar, punct, 8) for _ in range(N)]
b = diff(gr, ot, texts, feat, positions=positions, limit=int(sys.argv[7]) if len(sys.argv)>7 else 8)
print('mismatches', len(b), '/', N)
# categorize by max tehtar run
import re
def maxrun(t):
    r=0;m=0
    for c in t:
        if c in tehtar: r+=1; m=max(m,r)
        else: r=0
    return m
from collections import Counter
print('by max tehta run:', Counter(maxrun(x[0]) for x in b), ' corpus:', Counter(maxrun(t) for t in texts))
