import itertools, sys
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from compare import OTFont, charsets
OTLP=sys.argv[2] if len(sys.argv)>2 else 'tengtelcOTL.ttf'; REB=sys.argv[1]
o=TTFont(OTLP); r=TTFont(REB)
ocm=o.getBestCmap(); rcm=r.getBestCmap()
base={n:rcm[cp] for cp,n in ocm.items() if cp in rcm}
DEC={'ROOMEN':'uniE020.dec','ARDA':'uniE021.dec','SILME':'uniE024.dec','SILMENUQ':'uniE025.dec','AARE':'uniE026.dec','AARENUQ':'uniE027.dec'}
SUF={'open':'dec_open','flat':'dec_flat'}
def o2r(n):
    b,_,s=n.partition('.')
    if b in DEC: return DEC[b] if not s else DEC[b].replace('.dec','.dec_'+s)
    if b in base: return base[b]+('.'+s if s else '')
    if b.isupper() and b.lower() in base: return base[b.lower()]+'.dec'+('_'+s if s else '')
    return n
class OTLFont(OTFont):
    def shape(self,t,f=None):
        out,adv=super().shape(t,f); return [(o2r(g),x,y,c) for g,x,y,c in out],adv
otl=OTLFont(OTLP); reb=OTFont(REB)
bases,tehtar,punct=charsets('tengtelc.ttf')
SIX=[0xE020,0xE021,0xE024,0xE025,0xE026,0xE027]
follow=['', '', '', '', '',' ']
def key(res): return [(g,x,y) for g,x,y,c in res[0] if not g.endswith('.hidden')], res[1]
tot=bad=plain_dis=0; shown=0; badk={}
for b in SIX:
    for k in (0,1,2):
        for ts in itertools.product(tehtar, repeat=k):
            for fo in follow:
                t=chr(b)+''.join(ts)+fo
                tot+=1
                pa=key(otl.shape(t,{})); pb=key(reb.shape(t,{}))
                if pa!=pb: plain_dis+=1; continue
                da=key(otl.shape(t,{'ss01':True})); db=key(reb.shape(t,{'ss04':True}))
                if da!=db:
                    bad+=1; kk=(hex(b),)+tuple(hex(ord(x)) for x in ts)
                    badk.setdefault(hex(b),0); badk[hex(b)]+=1
                    if shown<8: shown+=1; print(' '.join('%04X'%ord(c) for c in t)); print('   OTL',da); print('   REB',db)
print('strings',tot,'plain disagree (skipped)',plain_dis,'decorated mismatches',bad, badk)
