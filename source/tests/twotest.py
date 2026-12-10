import sys
from compare import *
gr = GrFont(sys.argv[1]); ot = OTFont(sys.argv[2])
positions = sys.argv[3] == 'pos'
bases, tehtar, punct = charsets(sys.argv[1])
# exhaustive: base + t1 + t2 + (nothing | next base sample)
nexts = ['', '', '', '', '', '', ' ', '‍']
texts = []
for b in bases + ['◌']:
    for t1 in tehtar:
        for t2 in [''] + tehtar:
            for n in nexts:
                texts.append(b + t1 + t2 + n)
print(len(texts))
bad = diff(gr, ot, texts, None, positions=positions, limit=int(sys.argv[4]) if len(sys.argv)>4 else 10)
print('mismatches', len(bad))
from collections import Counter
print(Counter(tuple(ord(c) for c in x[0][1:3]) for x in bad).most_common(20))
