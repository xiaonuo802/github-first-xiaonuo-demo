"""Step 5 (M1): Add Open Food Facts as a SECOND attestation for processed products.

Demonstrates FoodAtlas-style multi-attestation: the same (food, nutrient) can
carry both a USDA FDC attestation (tier 1-2) and an OFF product attestation
(tier 2, crowdsourced), each with its own evidence_id and trust score.

Note: OFF API is for real product lookups; for production-scale use their
nightly Parquet/JSONL exports instead of repeated API queries. Results are
cached under data/raw/off/.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data' / 'db' / 'food_kg.sqlite'
RAW = ROOT / 'data' / 'raw' / 'off'

# entity_id -> OFF v2 search params (category-focused to avoid random products)
QUERIES = {
    'food_bread': {'categories_tags_en': 'breads', 'page_size': 5},
    'food_cheese': {'categories_tags_en': 'cheeses', 'page_size': 5},
    'food_yogurt': {'categories_tags_en': 'yogurts', 'page_size': 5},
    'food_olive_oil': {'categories_tags_en': 'olive-oils', 'page_size': 5},
    'food_orange_juice': {'categories_tags_en': 'orange-juices', 'page_size': 5},
    'food_coffee': {'categories_tags_en': 'coffees', 'page_size': 5},
    'food_sugar': {'categories_tags_en': 'sugars', 'page_size': 5},
}

# OFF key -> (nutrient entity, target unit, multiplier to target unit)
NUT_MAP = {
    'proteins_100g': ('nut_protein', 'G', 1.0),
    'fat_100g': ('nut_fat', 'G', 1.0),
    'carbohydrates_100g': ('nut_carb', 'G', 1.0),
    'fiber_100g': ('nut_fiber', 'G', 1.0),
    'sodium_100g': ('nut_sodium', 'MG', 1000.0),   # OFF stores sodium in g
    'calcium_100g': ('nut_calcium', 'MG', 1.0),
    'vitamins-vitamin-c_100g': ('nut_vitc', 'MG', 1.0),
}
FIELDS = 'code,product_name,brands,nutriments,quantity,url'

# 人工核对后的精确条码，避免 OFF 类目标签噪声导致错配（例如酸奶类目混入鲜奶酪）
PREFERRED_CODE = {
    'food_bread': '3760049790214',        # Pain De Mie Bio
    'food_cheese': '6111246721261',       # Fromage Blanc Nature
    'food_yogurt': '20047559',            # Yogurt Greek Style
    'food_olive_oil': '6191509900855',    # Organic Extra Virgin Olive Oil
    'food_orange_juice': '3502110006790', # Tropicana 100% orange juice
    'food_sugar': '6111029000118',        # Cosumar sugar cubes
    # food_coffee: OFF 候选均为速溶/菊苣咖啡，与「现煮咖啡」实体不符，故不接入
}


def fetch(eid: str, params: dict) -> dict:
    RAW.mkdir(parents=True, exist_ok=True)
    cache = RAW / f'{eid}.json'
    if cache.exists():
        return json.loads(cache.read_text(encoding='utf-8'))
    p = {**params, 'fields': FIELDS}
    qs = urllib.parse.urlencode(p)
    hosts = ['world.openfoodfacts.org', 'world.openfoodfacts.net']
    last_err = None
    for attempt in range(4):
        host = hosts[attempt % len(hosts)]
        url = f'https://{host}/api/v2/search?{qs}'
        req = urllib.request.Request(url, headers={'User-Agent': 'food-knowledge-research/0.1 (research prototype)'})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.load(resp)
            cache.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            time.sleep(0.6)
            return data
        except Exception as exc:
            last_err = exc
            time.sleep(2 + attempt)
    raise last_err


def main() -> None:
    conn = sqlite3.connect(DB)
    conn.execute('PRAGMA foreign_keys = ON')
    # 幂等重跑：先清理旧的 OFF 证据与三元组
    conn.execute("DELETE FROM triplet WHERE evidence_id LIKE 'EV_OFF_%'")
    conn.execute("DELETE FROM trust_signal WHERE evidence_id LIKE 'EV_OFF_%'")
    conn.execute("DELETE FROM evidence WHERE evidence_id LIKE 'EV_OFF_%'")
    ev_rows, ts_rows, tr_rows = [], [], []
    picked = []

    for eid, params in QUERIES.items():
        pref = PREFERRED_CODE.get(eid)
        if pref is None:
            picked.append((eid, 'SKIPPED_NO_MATCHING_PRODUCT'))
            continue
        try:
            d = fetch(eid, params)
        except Exception as exc:
            picked.append((eid, f'ERROR {exc}'))
            continue
        product = next((c for c in d.get('products', []) if c.get('code') == pref), None)
        if not product:
            picked.append((eid, f'PREFERRED_CODE_NOT_IN_CACHE {pref}'))
            continue
        nut = product.get('nutriments') or {}
        hits = [k for k in NUT_MAP if isinstance(nut.get(k), (int, float)) and nut[k] >= 0]
        if len(hits) < 3:
            picked.append((eid, f'TOO_FEW_NUTRIENTS {len(hits)}'))
            continue
        if not product:
            picked.append((eid, 'NO_SUITABLE_PRODUCT'))
            continue
        code = product['code']
        name = product.get('product_name') or '(unnamed)'
        ev_id = f'EV_OFF_{code}'
        checksum = hashlib.sha256(json.dumps(product, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
        citation = f"{name} | barcode {code} | Open Food Facts (ODbL 1.0 / DbCL 1.0)"
        url = f'https://world.openfoodfacts.org/product/{code}'
        ev_rows.append((ev_id, 'dataset', 'Open Food Facts (crowdsourced product data)',
                        citation, url, checksum, 2, None, 'OFF:2026-12-31', None, None,
                        '第二证据来源；人群众包，需与 USDA FDC 交叉核对'))
        ts_rows.append((ev_id, 0.7, 'rule:off_crowdsourced',
                        'ODbL 开放数据库；具体产品由社区录入，可信度低于 USDA 官方分析值'))
        cnt = 0
        for k, (nut_eid, unit, mult) in NUT_MAP.items():
            val = (product.get('nutriments') or {}).get(k)
            if not isinstance(val, (int, float)):
                continue
            real_val = float(val) * mult
            tr_rows.append((eid, 'contains_nutrient', nut_eid,
                            f'{real_val:g} {unit.lower()}/100g', unit.lower() + '/100g',
                            real_val, ev_id, 'OFF', 0.7, 0))
            cnt += 1
        picked.append((eid, f'{code} | {name} | {cnt} nutrients'))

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
        ('M1_real_openfoodfacts', 'Open Food Facts API v2 (cached)', len(tr_rows),
         f'products={len(ev_rows)}; second attestation for processed products'),
    )
    conn.commit()
    report = ROOT / 'docs' / 'off_load_report.txt'
    lines = [f'{eid}: {info}' for eid, info in picked]
    lines.append(f'OFF_EVIDENCE={len(ev_rows)} OFF_TRIPLETS={len(tr_rows)}')
    report.write_text('\n'.join(lines), encoding='utf-8')
    print(f'REPORT={report}')
    conn.close()


if __name__ == '__main__':
    main()
