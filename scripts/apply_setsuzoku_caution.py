#!/usr/bin/env python3
"""
接続検討逼迫の「公開用 控えめ注記」を substations.json に付与
================================================================
congestion_intel.json（社内限定・機微な交渉詳細）から、
"どの変電所が実際には逼迫していたか" の事実だけを取り出し、
substations.json の該当変電所に公開安全な汎用注記フラグ setsuzoku_caution を付ける。

★公開してよいのは「接続検討で上位系統逼迫が確認された地点」という事実と汎用注意文のみ。
  金額（負担金）・工期の具体値・案件名・住所・取引先名などの機微情報は一切転記しない。
  （機微な詳細は従来どおり congestion_intel.json の社内限定レイヤーでのみ表示）

公式の増強要マップ（kansai_reinforce 等）とは別物：あちらは電力会社の公開情報、
こちらは自社の接続検討回答から得た逼迫実績の「要確認」注意喚起。

データ更新（update_*.py）の後に実行すること。
使い方: python3 scripts/apply_setsuzoku_caution.py
"""

import json
import unicodedata
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SUBS = BASE / "substations.json"
INTEL = BASE / "congestion_intel.json"

# 公開してよい汎用注意文（severity別。具体の金額・工期・案件名は入れない）
NOTE_HIGH = ("接続検討で上位系統の逼迫が確認された地点です。公式の空き容量が良好でも、"
             "連系には大規模な系統増強（高額負担金・長工期）を要する可能性があります。"
             "連系可否は必ず接続検討でご確認ください。")
NOTE_MED = ("接続検討で上位系統に制約の可能性が確認された地点です。"
            "公式の空き容量が良好でも、連系には系統増強を要する場合があります。"
            "連系可否は接続検討でご確認ください。")


def sn(s):
    s = unicodedata.normalize('NFKC', str(s))
    for a, b in (('変電所', ''), ('開閉所', ''), ('　', ''), (' ', ''),
                 ('髙', '高'), ('﨑', '崎'), ('ケ', 'ヶ')):
        s = s.replace(a, b)
    # 末尾の (6kV) や （１） 等の括弧注記を除去
    import re
    s = re.sub(r'[（(][^）)]*[）)]', '', s)
    return s.strip()


def main():
    db = json.loads(SUBS.read_text())
    intel = json.loads(INTEL.read_text())

    # (company, 正規化名) → severity（high優先）
    want = {}
    for c in intel.get('cases', []):
        sev = c.get('severity')
        if sev == 'resolved':
            continue  # 解消済みは注記しない
        if c.get('public_caution') is False:
            continue  # 上位系統逼迫に当たらない／紐付けが確定していない事例は公開注記しない
        ls = c.get('linked_substation') or {}
        if not isinstance(ls, dict):
            continue
        name = ls.get('name')
        comp = c.get('company')
        if not name or not comp:
            continue
        key = (comp, sn(name))
        # high を medium より優先
        if key not in want or (sev == 'high' and want[key] != 'high'):
            want[key] = sev

    # 既存の setsuzoku_caution を一旦クリア（再適用のため）
    for f in db['features']:
        f['properties'].pop('setsuzoku_caution', None)

    matched, unmatched = 0, []
    for (comp, nm), sev in want.items():
        hit = None
        for f in db['features']:
            p = f['properties']
            if p.get('company') == comp and sn(p.get('name', '')) == nm:
                hit = p
                break
        if hit is None:
            unmatched.append((comp, nm))
            continue
        hit['setsuzoku_caution'] = {
            'severity': sev,
            'note': NOTE_HIGH if sev == 'high' else NOTE_MED,
        }
        matched += 1

    SUBS.write_text(json.dumps(db, ensure_ascii=False, indent=1))
    print(f"接続検討 要確認フラグ: 付与 {matched}件 / 未マッチ {len(unmatched)}件")
    for comp, nm in unmatched:
        print(f"  未マッチ: {comp} / {nm}")


if __name__ == '__main__':
    main()
