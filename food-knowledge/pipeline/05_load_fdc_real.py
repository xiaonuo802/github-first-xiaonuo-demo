"""Step 4 (M1): Replace demo_synthetic composition values with real USDA FoodData Central data.

Sources (both U.S. federal public domain):
- FoodData_Central_foundation_food_json_2025-04-24.zip (340 Foundation Foods, analytical)
- FoodData_Central_sr_legacy_food_json_2021-10-28.zip (7,793 SR Legacy Foods)

Every real triplet carries a per-food evidence row with FDC ID, description,
URL and dataset checksum, plus an independent trust signal.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data' / 'db' / 'food_kg.sqlite'
RAW = ROOT / 'data' / 'raw' / 'fdc'
FOUNDATION_ZIP = RAW / 'foundation_2025-04-24.zip'
SR_ZIP = RAW / 'sr_legacy_2021-10-28.zip'

# entity_id -> (fdcId, dataset_key)
SELECTION = {
    'food_apple':         (1750340, 'foundation'),
    'food_tomato':        (170457,  'sr_legacy'),
    'food_banana':        (1105314, 'foundation'),
    'food_rice':          (2512381, 'foundation'),
    'food_bread':         (335240,  'foundation'),
    'food_chicken':       (171052,  'sr_legacy'),
    'food_egg':           (171287,  'sr_legacy'),
    'food_milk':          (746782,  'foundation'),
    'food_cheese':        (328637,  'foundation'),
    'food_salmon':        (175167,  'sr_legacy'),
    'food_potato':        (2346401, 'foundation'),
    'food_carrot':        (2258586, 'foundation'),
    'food_broccoli':      (747447,  'foundation'),
    'food_soybean':       (174270,  'sr_legacy'),
    'food_orange_juice':  (2003597, 'foundation'),
    'food_coffee':        (171890,  'sr_legacy'),
    'food_olive_oil':     (748608,  'foundation'),
    'food_yogurt':        (2259793, 'foundation'),
    'food_garlic':        (1104647, 'foundation'),
    'food_wheat_flour':   (790018,  'foundation'),
    'food_sugar':         (746784,  'foundation'),
    'food_beef':          (2514743, 'foundation'),
}

NUTRIENT_MAP = {
    'Protein': ('nut_protein', 'G'),
    'Total lipid (fat)': ('nut_fat', 'G'),
    'Carbohydrate, by difference': ('nut_carb', 'G'),
    'Fiber, total dietary': ('nut_fiber', 'G'),
    'Sodium, Na': ('nut_sodium', 'MG'),
    'Calcium, Ca': ('nut_calcium', 'MG'),
    'Vitamin C, total ascorbic acid': ('nut_vitc', 'MG'),
}


def load_dataset(zpath: Path, root_key: str) -> tuple[dict[int, dict], str]:
    checksum = hashlib.sha256(zpath.read_bytes()).hexdigest()
    with zipfile.ZipFile(zpath) as z:
        data = json.loads(z.read(z.namelist()[0]).decode('utf-8-sig'))
    return {f['fdcId']: f for f in data[root_key]}, checksum


def nutrient_info(n: dict) -> tuple[str, str]:
    """Normalize Foundation (flat) and SR Legacy (nested nutrient) formats."""
    if 'nutrientName' in n:
        return n['nutrientName'], (n.get('unitName') or '').upper()
    nu = n.get('nutrient') or {}
    return nu.get('name', ''), (nu.get('unitName') or '').upper()


def nutrient_value(n: dict) -> float | None:
    for key in ('value', 'amount'):
        v = n.get(key)
        if v is not None:
            return float(v)
    return None


def main() -> None:
    foundation, f_hash = load_dataset(FOUNDATION_ZIP, 'FoundationFoods')
    sr, s_hash = load_dataset(SR_ZIP, 'SRLegacyFoods')
    by_id = {**sr, **foundation}
    print(f'FDC_DATASETS foundation={len(foundation)} sr_legacy={len(sr)}')

    conn = sqlite3.connect(DB)
    conn.execute('PRAGMA foreign_keys = ON')

    # 1) 删除演示成分三元组与对应证据/信任信号（保留 is_a / governed_by 与示例指南）
    conn.execute("DELETE FROM triplet WHERE evidence_id='EV_DEMO_COMP'")
    conn.execute("DELETE FROM trust_signal WHERE evidence_id='EV_DEMO_COMP'")
    conn.execute("DELETE FROM evidence WHERE evidence_id='EV_DEMO_COMP'")

    ev_rows, ts_rows, tr_rows = [], [], []
    stats = {'matched': 0, 'missing': 0, 'triplets': 0}
    for eid, (fdc_id, ds) in SELECTION.items():
        food = by_id.get(fdc_id)
        if not food:
            stats['missing'] += 1
            continue
        stats['matched'] += 1
        conn.execute('UPDATE entity SET fdc_id=?, source=? WHERE entity_id=?',
                     (str(fdc_id), 'FoodOn+USDA_FDC', eid))
        ev_id = f'EV_FDC_{fdc_id}'
        ds_name = ('USDA FoodData Central — Foundation Foods (2025-04-24)'
                   if ds == 'foundation' else
                   'USDA FoodData Central — SR Legacy (2021-10-28)')
        tier = 1 if ds == 'foundation' else 2
        score = 1.0 if ds == 'foundation' else 0.9
        checksum = f_hash if ds == 'foundation' else s_hash
        citation = f"{food['description']} | FDC ID {fdc_id} | {ds_name} | public domain"
        url = f'https://fdc.nal.usda.gov/fdc-app.html#/food-details/{fdc_id}/nutrients'
        ev_rows.append((ev_id, 'dataset', ds_name, citation, url, checksum, tier,
                        None, ds + ':2025-04-24' if ds == 'foundation' else ds + ':2021-10-28',
                        None, None, f"per-100g; {food['description']}"))
        ts_rows.append((ev_id, score, 'rule:usda_fdc_dataset',
                        'USDA 联邦公共领域数据集；Foundation 为分析值，SR Legacy 为较早权威汇编'))
        for n in food.get('foodNutrients', []):
            nname, unit = nutrient_info(n)
            mapped = NUTRIENT_MAP.get(nname)
            if not mapped:
                continue
            nut_eid, expect_unit = mapped
            val = nutrient_value(n)
            if val is None or unit != expect_unit:
                continue
            tr_rows.append((eid, 'contains_nutrient', nut_eid, f'{val:g} {unit.lower()}/100g',
                            unit.lower() + '/100g', val, ev_id, ds, score, 0))
            stats['triplets'] += 1

    conn.executemany(
        'INSERT OR REPLACE INTO evidence '
        '(evidence_id,source_type,source_name,citation,url,checksum,trust_tier,guideline_id,version,effective_from,effective_to,note) '
        'VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', ev_rows
    )
    conn.executemany(
        'INSERT OR REPLACE INTO trust_signal (evidence_id,score,judge,reason) VALUES (?,?,?,?)', ts_rows
    )
    conn.executemany(
        'INSERT OR REPLACE INTO triplet '
        '(subject_id,predicate,object_id,object_value,unit,amount,evidence_id,version,trust_score,ambiguous) '
        'VALUES (?,?,?,?,?,?,?,?,?,?)', tr_rows
    )
    conn.execute(
        'INSERT INTO ingest_log (stage,source,row_count,note) VALUES (?,?,?,?)',
        ('M1_real_usda_fdc', 'USDA FDC Foundation 2025-04-24 + SR Legacy 2021-10-28',
         stats['triplets'], f"matched={stats['matched']} missing={stats['missing']}; replaced demo_synthetic values"),
    )
    conn.commit()

    demo_left = conn.execute("SELECT COUNT(*) FROM triplet WHERE evidence_id LIKE 'EV_DEMO%'").fetchone()[0]
    real_cnt = conn.execute("SELECT COUNT(*) FROM triplet WHERE evidence_id LIKE 'EV_FDC_%'").fetchone()[0]
    print(f"STATS={stats} REAL_TRIPLETS={real_cnt} DEMO_TRIPLETS_LEFT={demo_left} (guideline demos only)")
    conn.close()


if __name__ == '__main__':
    main()
