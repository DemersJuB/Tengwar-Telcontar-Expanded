import random, sys
from compare import *
gr = GrFont(sys.argv[1]); ot = OTFont(sys.argv[2])
positions = len(sys.argv) > 3 and sys.argv[3] == 'pos'
N = int(sys.argv[4]) if len(sys.argv) > 4 else 3000
bases, tehtar, punct = charsets(sys.argv[1])
rng = random.Random(7)
texts = [random_text(rng, bases, tehtar, punct) for _ in range(N)]
latin_words = ['fit','fifth','office','often','offer','bob','robe','bor','forty','tiff','after','left','soft','gift','fjord','fifi','tt','ftt','ff','fff','hello','world','bright','kilt','fill','thrift','raft','tuft','fluff','buffet','ruby','or','proper','borrow','ebb','tbh','fbk','bk','oh','who','what','avocado','wave','vowel','Tolkien','Telcontar','quote “ok”','‘tis','f’s','T.Av','LaTeX', 'café', 'naïve','é','ö','í','r̃']
lat_rng = random.Random(3)
lat = latin_words + [''.join(lat_rng.choice('abcdefghijklmnopqrstuvwxyz') for _ in range(lat_rng.randint(2,7))) for _ in range(1500)]
settings = [None] + [{k: v} for (k, v) in FEATMAP]
total = 0
for s in settings:
    corpus = lat if s and list(s)[0] in (101, 102) else texts
    if s is None: corpus = texts + lat
    b = diff(gr, ot, corpus, s, positions=positions, limit=3, quiet=False)
    total += len(b)
    print('==> setting', s, otfeats(s), 'mismatches', len(b), '/', len(corpus))
print('TOTAL', total)
