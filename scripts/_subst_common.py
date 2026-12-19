#!/usr/bin/env python3
"""
変電所空き容量 取り込みの共通処理（関西・中部・中国・北海道・九州で共用）
======================================================================
各社の update_*.py から呼ばれる。2026-12-10 に次の3点を共通化した。

1. 非公開の扱い
   空容量(当該設備)が「-」等で公開されていない設備は、旧値を残さず
   「非公開」（available_capacity_mw / ランク / 連系可否 = null）にする。
   旧値を残すと、過去に入った別の列の数字がランクとして出続けるため。

2. 同じ変電所に複数の行がある場合の選び方
   高圧6kV連系が前提なので、二次電圧が 6kV級(10kV未満) の行を最優先、
   次に 30kV未満、その他の順。同じ区分の中では空容量が大きい行を採る。
   （以前は 30kV未満の中で最大を採っていたため、22kV側の値が出る例があった）

3. 同名の変電所が別の地区ファイルにある場合
   名前だけで決めず、地図上でいちばん近い「その地区に確実に属する変電所」
   を持つ地区ファイルの行を採る。

4. 公式CSV側の名前にだけ電圧が付いている場合（2026-12-10 追加）
   地図側が「岸井」、公式CSV側が「岸井(6kV)」「岸井(22kV)」のように分かれて
   いると名前が一致せず旧値のまま残る。完全一致する行が無いときに限り、
   末尾の「(…kV…)」を外した名前で照合し、2 の順で行を選ぶ。
"""

import csv
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

UNDISCLOSED_NOTE = "空き容量（当該設備）は電力会社が非公開としている設備です"
STALE_NOTE_PREFIXES = ("空き容量（当該設備）は電力会社が非公開", "空き容量データ未公開")
RANK_NOTE = ("空き0以下=0表示(D)。上位系考慮の空きが公開の会社: 上位に空きあり→自局20MW以上S/それ未満A、上位に空きなし→B。"
             "上位系が非公開の会社・設備: 自局の空きで S>=20, A>=10, B>=5, C>=1 (2026-12-19ひろ社長決定)")
# 空容量(上位系等考慮) を公式CSVで公開している会社（中部・東北・北陸は非公開）
UPPER_PUBLIC = {"関西電力送配電", "九州電力送配電", "中国電力ネットワーク",
                "北海道電力ネットワーク", "東京電力パワーグリッド"}
DATE_RE = re.compile(r'(20\d\d)年\s*(\d{1,2})月\s*(\d{1,2})日')
VOLT_SUFFIX_RE = re.compile(r'\(\d+(?:\.\d+)?kV[^()]*\)$')


def rank_from_mw(mw):
    if mw is None:
        return None
    if mw >= 20:
        return 'S'
    if mw >= 10:
        return 'A'
    if mw >= 5:
        return 'B'
    if mw >= 1:
        return 'C'
    return 'D'


def rank_rule(company, mw, upper):
    """ランクの決め方（2026-12-19 ひろ社長決定）
    ・自局の空きが0以下 → 'D'（画面では黒地の「0」）
    ・上位系考慮の空きが公開されている会社で、その値がある設備
        上位に空きあり(>0) → 自局20MW以上は S、それ未満は A
        上位に空きなし(<=0) → B
    ・上位系が非公開（中部・東北・北陸、または値が「-」）→ 従来どおり自局の空きだけで S/A/B/C
    """
    if mw is None:
        return None
    if mw <= 0:
        return 'D'
    if company in UPPER_PUBLIC and upper is not None:
        if upper > 0:
            return 'S' if mw >= 20 else 'A'
        return 'B'
    r = rank_from_mw(mw)
    return 'C' if r == 'D' else r  # 0超1未満は「0」ではなく C


def _as_int(v):
    return int(v) if (v is not None and float(v).is_integer()) else v


def _read_rows(path: Path):
    with open(path, 'rb') as fb:
        enc = 'utf-8-sig' if fb.read(3) == b'\xef\xbb\xbf' else 'cp932'
    with open(path, encoding=enc, errors='replace') as fh:
        return list(csv.reader(fh))


def _file_date(rows, date_word="更新"):
    """先頭数行から「YYYY年M月D日」を拾う。返り値 (表示用文字列, 比較用タプル)"""
    for r in rows[:3]:
        m = DATE_RE.search(','.join(r))
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return f"{y}年{mo}月{d}日{date_word}", (y, mo, d)
    return None, None


def voltage_class(row):
    """2=6kV級(二次10kV未満) / 1=30kV未満 / 0=それ以外・不明"""
    v2 = row.get('v2')
    if v2 is None:
        return 0
    if v2 < 10:
        return 2
    if v2 < 30:
        return 1
    return 0


def load_candidates(csv_dir: Path, short_name, to_num, date_word="更新"):
    """全CSVを読み、短縮名 → 候補行のリスト を返す"""
    by_name = defaultdict(list)
    file_dates = {}
    skipped = []
    for path in sorted(Path(csv_dir).glob("*.csv")):
        rows = _read_rows(path)
        date_str, date_key = _file_date(rows, date_word)
        file_dates[path.name] = (date_str, date_key)
        header_idx = next((i for i, r in enumerate(rows) if r and '変電所名' in ','.join(r)), None)
        if header_idx is None:
            print(f"  ⚠️ ヘッダなし: {path.name}")
            skipped.append(path.name)
            continue
        header = rows[header_idx]
        col = {name: i for i, name in enumerate(header)}
        name_i = col.get('変電所名')
        v1_i = next((i for n, i in col.items() if '一次' in n), None)
        v2_i = next((i for n, i in col.items() if '二次' in n or '(二' in n), None)
        units_i = col.get('台数')
        cap_i = next((i for n, i in col.items() if '設備容量' in n), None)
        op_i = next((i for n, i in col.items() if '運用容量値' in n), None)
        avail_i = next((i for n, i in col.items() if '空容量' in n and '当該' in n), None)
        if avail_i is None:
            avail_i = next((i for n, i in col.items() if '空容量' in n and '上位' not in n), None)
        upper_i = next((i for n, i in col.items() if '空容量' in n and '上位' in n), None)
        if name_i is None or avail_i is None:
            print(f"  ⚠️ 空容量列が見つからず: {path.name}")
            skipped.append(path.name)
            continue
        count = 0
        for r in rows[header_idx + 1:]:
            if len(r) <= max(name_i, avail_i) or not r[name_i].strip():
                continue
            name = short_name(r[name_i])
            if not name:
                continue

            def num(i):
                return to_num(r[i]) if (i is not None and i < len(r)) else None
            by_name[name].append({
                'name': name, 'v1': num(v1_i), 'v2': num(v2_i), 'units': num(units_i),
                'capacity_mw': num(cap_i), 'op_capacity_mw': num(op_i),
                'available_capacity_mw': num(avail_i),
                'upper_mw': num(upper_i), 'has_upper_col': upper_i is not None,
                'src': path.name, 'date': date_str,
            })
            count += 1
        print(f"  ✅ {path.name}: {count}行（{date_str or '日付表記なし'}）")
    if skipped:
        # 読めないファイルを黙って飛ばすと、その地区が旧値のまま残る。必ず止める。
        raise SystemExit(f"読み取れないCSVがあります（列名の変更の可能性）: {skipped}")
    # 完全一致が無い名前に限り、末尾の電圧表記を外した名前でも引けるようにする
    by_base = defaultdict(list)
    for name, cands in by_name.items():
        base = VOLT_SUFFIX_RE.sub('', name)
        if base and base != name:
            by_base[base].extend(cands)
    merged = dict(by_name)
    fallback_names = set()
    for base, cands in by_base.items():
        if base not in merged:
            merged[base] = cands
            fallback_names.add(base)
    return merged, file_dates, fallback_names


def _dist(a, b):
    """緯度経度の近似距離(km)"""
    (lng1, lat1), (lng2, lat2) = a, b
    x = (lng2 - lng1) * 111.32 * math.cos(math.radians((lat1 + lat2) / 2))
    y = (lat2 - lat1) * 110.57
    return math.hypot(x, y)


def _best_in(cands):
    return max(cands, key=lambda c: c['available_capacity_mw']
               if c['available_capacity_mw'] is not None else -1)


def select_rows(feats, by_name, short_name):
    """各変電所に採用する行を決める。返り値: {feature index: row}, 未マッチ名, 近接判定した名"""
    chosen, unmatched, pending = {}, [], []
    anchors = defaultdict(list)  # 地区ファイル → その地区に確実に属する変電所の座標
    for i, f in enumerate(feats):
        cands = by_name.get(short_name(f['properties']['name']))
        if not cands:
            unmatched.append(f['properties']['name'])
            continue
        top = max(voltage_class(c) for c in cands)
        tops = [c for c in cands if voltage_class(c) == top]
        files = {c['src'] for c in tops}
        if len(files) == 1:
            chosen[i] = _best_in(tops)
            anchors[tops[0]['src']].append(tuple(f['geometry']['coordinates'][:2]))
        else:
            pending.append((i, tops))
    by_proximity = []
    for i, tops in pending:
        here = tuple(feats[i]['geometry']['coordinates'][:2])
        files = sorted({c['src'] for c in tops})
        dists = {s: min((_dist(here, a) for a in anchors.get(s, [])), default=float('inf')) for s in files}
        if all(d == float('inf') for d in dists.values()):
            print(f"  ⚠️ 同名の判定で基準点なし（先頭の地区を採用）: {feats[i]['properties']['name']}")
        src = min(files, key=lambda s: dists[s])
        chosen[i] = _best_in([c for c in tops if c['src'] == src])
        by_proximity.append({
            'name': feats[i]['properties']['name'], 'chosen_file': src,
            'km': {s: (round(d, 1) if d != float('inf') else None) for s, d in dists.items()},
        })
    return chosen, unmatched, by_proximity


def run(company, label, source, csv_dir, short_name, to_num, substations: Path, log_prefix,
        date_word="更新"):
    print(f"⚡ {label} 変圧器CSV読み込み")
    by_name, file_dates, fallback_names = load_candidates(csv_dir, short_name, to_num, date_word)
    keys = sorted({k for _, k in file_dates.values() if k})
    print(f"  変電所ユニーク数: {len(by_name)}")

    db = json.loads(substations.read_text())
    feats = [f for f in db["features"] if f["properties"].get("company") == company]
    print(f"\n対象: {len(feats)}件（{company}）")
    old_dist = Counter(f["properties"].get("estimated_cost_rank") for f in feats)

    chosen, unmatched, by_proximity = select_rows(feats, by_name, short_name)
    by_base_name = [feats[i]["properties"]["name"] for i in chosen
                    if short_name(feats[i]["properties"]["name"]) in fallback_names]
    if by_base_name:
        print(f"  電圧表記を外した名前で照合: {len(by_base_name)}件 {by_base_name}")
    updated, undisclosed, rank_changes = 0, [], []
    for i, row in chosen.items():
        p = feats[i]["properties"]
        old_mw, old_rank = p.get("available_capacity_mw"), p.get("estimated_cost_rank")
        detail = ''
        if row.get('v1') and row.get('v2'):
            detail = f"{int(row['v1'])}/{row['v2']:.3g}kV"
        if row.get('units'):
            detail += f" {int(row['units'])}台"
        if row.get('capacity_mw') and row.get('op_capacity_mw') is not None:
            detail += f" 設備{int(row['capacity_mw'])}MW 運用{int(row['op_capacity_mw'])}MW"
        head = f"【公式データ {label} {row.get('date') or '日付表記なし'}】予想潮流等情報CSVより。"
        new_mw = row["available_capacity_mw"]
        if company in UPPER_PUBLIC and row.get('has_upper_col'):
            # 上位系考慮の空きも同じ行から毎回取り直す（古い値でランクを付けないため）
            up = _as_int(row.get('upper_mw'))
            if up is None:
                p.pop("upper_considered_mw", None)
            else:
                p["upper_considered_mw"] = up
        if new_mw is None:
            p["available_capacity_mw"] = None
            p["estimated_cost_rank"] = None
            if "rank" in p:
                p["rank"] = None
            p["can_connect_2mw"] = None
            p["data_note"] = UNDISCLOSED_NOTE
            p["notes"] = f"{head}{detail} 空容量(当該設備)は非公開".replace('。 ', '。')
            undisclosed.append({"name": p["name"], "old_mw": old_mw, "old_rank": old_rank})
            new_rank = None
        else:
            new_mw = int(new_mw) if float(new_mw).is_integer() else new_mw
            new_rank = rank_rule(company, new_mw, p.get("upper_considered_mw"))
            p["available_capacity_mw"] = new_mw
            p["estimated_cost_rank"] = new_rank
            p["can_connect_2mw"] = new_mw >= 2
            if str(p.get("data_note", "")).startswith(STALE_NOTE_PREFIXES):
                p.pop("data_note")  # 値が公開されたので「非公開／未公開」の注記を外す
            p["notes"] = f"{head}{detail} 空容量(当該設備){new_mw}MW"
            updated += 1
        if old_rank != new_rank:
            rank_changes.append((p["name"], old_mw, old_rank, new_mw, new_rank))

    if not keys:
        dsd = None
    else:
        def fmt(k):
            return f"{k[0]}年{k[1]}月{k[2]}日"
        dsd = f"{fmt(keys[-1])}{date_word}"
        if len(keys) > 1:
            dsd = (f"{fmt(keys[-1])}時点の公開版（更新日は地区により異なる。"
                   f"最新は{keys[-1][1]}月{keys[-1][2]}日、最も古い地区は{fmt(keys[0])}）")
    meta = db.setdefault("metadata", {})
    prev = meta.setdefault("company_data_updates", {}).get(company, {})
    meta["company_data_updates"][company] = {
        "last_updated": datetime.now().strftime("%Y-%m-%d"),
        "data_source_date": dsd or prev.get("data_source_date"),  # 日付が拾えない時は旧表記を残す
        "source": prev.get("source") or source,
        "rank_thresholds": RANK_NOTE,
        "status": "confirmed" if dsd else prev.get("status"),
    }
    meta["last_updated"] = datetime.now().strftime("%Y-%m-%d")
    tmp = substations.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=1))
    tmp.replace(substations)  # 書き込み途中で壊れないよう、書き終えてから差し替える

    new_dist = Counter(f["properties"].get("estimated_cost_rank") for f in feats)
    print(f"更新: {updated}件 / 非公開: {len(undisclosed)}件 / 未マッチ: {len(unmatched)}件 / "
          f"ランク変更: {len(rank_changes)}件 / 同名を位置で判定: {len(by_proximity)}件")
    print("旧ランク分布:", dict(old_dist))
    print("新ランク分布:", dict(new_dist))
    print("\n--- ランク変更サンプル ---")
    for name, om, orank, nm, nrank in rank_changes[:15]:
        print(f"  {name}: {om}MW/{orank} → {nm}MW/{nrank}")
    print("\n--- 未マッチサンプル ---")
    print(" ", unmatched[:20])
    log_path = Path(substations).parent / "scripts" / f"update_log_{log_prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    log_path.write_text(json.dumps({
        "updated_at": datetime.now().isoformat(), "company": company,
        "updated": updated, "no_data": len(undisclosed), "undisclosed": undisclosed,
        "unmatched": unmatched, "by_proximity": by_proximity, "by_base_name": by_base_name,
        "old_dist": dict(old_dist), "new_dist": dict(new_dist),
        "rank_changes": [{"name": n, "old_mw": om, "old_rank": orank, "new_mw": nm, "new_rank": nr}
                         for n, om, orank, nm, nr in rank_changes],
    }, ensure_ascii=False, indent=2))
    print(f"\n変更ログ: {log_path}")
