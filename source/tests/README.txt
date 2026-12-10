Comparison harness (Linux): shapes text with the original Graphite font
through libgraphite2 and with the OpenType font through HarfBuzz
(pip package uharfbuzz), then compares glyphs and positions.

  python3 runtests.py ORIGINAL.ttf CONVERTED.ttf pos 3000   every option
  python3 twotest.py  ORIGINAL.ttf CONVERTED.ttf pos        exhaustive <=2 tehtar
  python3 bigtest.py  ORIGINAL.ttf CONVERTED.ttf pos 30000 23 None 5
  python3 combos.py   ORIGINAL.ttf CONVERTED.ttf            option combinations
  python3 hbversions.py CONVERTED.ttf 3000                   hb-shape vs uharfbuzz
