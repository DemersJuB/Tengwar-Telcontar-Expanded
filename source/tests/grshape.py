"""Minimal ctypes driver for libgraphite2: shape text with Graphite feature settings.

shape(fontpath, text, feats={fid: value}) -> list of (glyphname, x, y, cluster_char_index)
x,y are absolute origins in font units; also returns total advance.
"""
import ctypes, ctypes.util
from functools import lru_cache
from fontTools.ttLib import TTFont

_lib = ctypes.CDLL('libgraphite2.so.3')
L = _lib
L.gr_make_file_face.restype = ctypes.c_void_p
L.gr_make_file_face.argtypes = [ctypes.c_char_p, ctypes.c_uint]
L.gr_make_font.restype = ctypes.c_void_p
L.gr_make_font.argtypes = [ctypes.c_float, ctypes.c_void_p]
L.gr_face_featureval_for_lang.restype = ctypes.c_void_p
L.gr_face_featureval_for_lang.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
L.gr_face_find_fref.restype = ctypes.c_void_p
L.gr_face_find_fref.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
L.gr_fref_set_feature_value.restype = ctypes.c_int
L.gr_fref_set_feature_value.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_void_p]
L.gr_featureval_destroy.argtypes = [ctypes.c_void_p]
L.gr_make_seg.restype = ctypes.c_void_p
L.gr_make_seg.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                          ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
L.gr_seg_first_slot.restype = ctypes.c_void_p
L.gr_seg_first_slot.argtypes = [ctypes.c_void_p]
L.gr_slot_next_in_segment.restype = ctypes.c_void_p
L.gr_slot_next_in_segment.argtypes = [ctypes.c_void_p]
L.gr_slot_gid.restype = ctypes.c_uint16
L.gr_slot_gid.argtypes = [ctypes.c_void_p]
L.gr_slot_origin_X.restype = ctypes.c_float
L.gr_slot_origin_X.argtypes = [ctypes.c_void_p]
L.gr_slot_origin_Y.restype = ctypes.c_float
L.gr_slot_origin_Y.argtypes = [ctypes.c_void_p]
L.gr_slot_before.restype = ctypes.c_int
L.gr_slot_before.argtypes = [ctypes.c_void_p]
L.gr_seg_advance_X.restype = ctypes.c_float
L.gr_seg_advance_X.argtypes = [ctypes.c_void_p]
L.gr_seg_destroy.argtypes = [ctypes.c_void_p]

gr_utf32 = 4


class GrFont:
    def __init__(self, path):
        self.path = path
        self.face = L.gr_make_file_face(path.encode(), 0)
        if not self.face:
            raise RuntimeError('cannot load graphite face')
        tt = TTFont(path)
        self.upem = tt['head'].unitsPerEm
        self.order = tt.getGlyphOrder()
        self.font = L.gr_make_font(float(self.upem), self.face)

    def shape(self, text, feats=None):
        fv = L.gr_face_featureval_for_lang(self.face, 0)
        for fid, val in (feats or {}).items():
            fr = L.gr_face_find_fref(self.face, fid)
            if not fr:
                raise KeyError(fid)
            L.gr_fref_set_feature_value(fr, val, fv)
        codes = [ord(c) for c in text]
        arr = (ctypes.c_uint32 * len(codes))(*codes)
        seg = L.gr_make_seg(self.font, self.face, 0, fv, gr_utf32, arr, len(codes), 0)
        out = []
        s = L.gr_seg_first_slot(seg)
        while s:
            out.append((self.order[L.gr_slot_gid(s)], round(L.gr_slot_origin_X(s)),
                        round(L.gr_slot_origin_Y(s)), L.gr_slot_before(s)))
            s = L.gr_slot_next_in_segment(s)
        adv = round(L.gr_seg_advance_X(seg))
        L.gr_seg_destroy(seg)
        L.gr_featureval_destroy(fv)
        return out, adv


if __name__ == '__main__':
    import sys
    g = GrFont(sys.argv[1])
    print(g.shape(sys.argv[2]))
