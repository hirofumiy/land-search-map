#!/usr/bin/env python3
"""
substations.json 中部電力パワーグリッドエントリ更新スクリプト
====================================================
中部電力PG公式CSV（WebGIS gridmap配信・変電所空容量一覧）から
空容量(当該設備)を取得し、中部エントリ858件を更新する。


ランク変換閾値（2026-06-10 ひろ社長承認）:
  S: 20MW以上 / A: 10〜19 / B: 5〜9 / C: 1〜4 / D: 0以下

使い方:
  python3 scripts/update_chubu.py <csv_dir>
"""

import csv
import json
import sys
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

SUBSTATIONS = Path(__file__).resolve().parent.parent / "substations.json"
COMPANY = "中部電力パワーグリッド"

def rank_from_mw(mw):
    if mw is None: return None
    if mw >= 20: return 'S'
    if mw >= 10: return 'A'
    if mw >= 5:  return 'B'
    if mw >= 1:  return 'C'
    return 'D'

def short_name(s):
    s = unicodedata.normalize('NFKC', s)
    import re as _re
    s = _re.sub(r'[(（][0-9０-９]+[)）]', '', s)
    s = (s.replace('変電所', '').replace('開閉所', '').replace("'", '')
          .replace('⾧', '長').replace('髙', '高').replace('﨑', '崎')
          .replace('ケ', 'ヶ').replace('　', '').replace(' ', '').strip())
    return s

def to_num(s):
    s = str(s).replace(',', '').replace("'", '').strip()
    if s in ('', '-', '−', 'ー', '—', '―', '－', '？'):
        return None
    try:
        return float(s)
    except ValueError:
        return None

def main():
    # 選び方・非公開の扱い・同名変電所の判定は scripts/_subst_common.py に共通化（2026-12-10）
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import _subst_common
    _subst_common.run(COMPANY, "中部電力PG", "変電所空容量・予想潮流一覧表CSV（本店+6エリア）", Path(sys.argv[1]),
                      short_name, to_num, SUBSTATIONS, "chubu")


if __name__ == "__main__":
    main()
