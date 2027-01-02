"""Step 2: Initialize SQLite schema and load the FOODON class skeleton."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data' / 'db' / 'food_kg.sqlite'
SCHEMA = ROOT / 'contracts' / 'schema.sql'
CLASSES = ROOT / 'ontology' / 'foodon_classes.jsonl'

SUBSET_KEYWORDS = (
    'apple', 'banana', 'orange', 'tomato', 'potato', 'carrot', 'broccoli', 'garlic',
    'rice', 'wheat', 'flour', 'bread', 'sugar', 'olive oil', 'cheese', 'yogurt',
    'milk', 'egg', 'chicken', 'beef', 'pork', 'salmon', 'fish', 'soybean', 'coffee',
    'tea', 'peanut', 'nuts', 'fruit', 'vegetable', 'meat', 'dairy', 'cereal',
    'beverage', 'food product', 'ingredient',
)


def main() -> None:
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()  # M0 冷启动重建
    conn = sqlite3.connect(DB)
    conn.execute('PRAGMA foreign_keys = ON')
    conn.executescript(SCHEMA.read_text(encoding='utf-8'))

    rows = []
    subset_count = 0
    with CLASSES.open(encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            label_l = r['label'].lower()
            in_subset = 1 if any(k in label_l for k in SUBSET_KEYWORDS) else 0
            subset_count += in_subset
            rows.append((
                r['foodon_id'], r['label'], r['definition'],
                json.dumps(r['parents'], ensure_ascii=False),
                json.dumps(r['synonyms'], ensure_ascii=False),
                r['iri'], in_subset,
            ))
    conn.executemany(
        'INSERT INTO foodon_class (foodon_id,label,definition,parents_json,synonyms_json,iri,in_subset) '
        'VALUES (?,?,?,?,?,?,?)', rows
    )
    conn.execute(
        'INSERT INTO ingest_log (stage,source,row_count,note) VALUES (?,?,?,?)',
        ('L0_foodon', 'FoodOntology/foodon foodon-base.owl (CC-BY-4.0)', len(rows),
         f'subset_flagged={subset_count}'),
    )
    conn.commit()

    total = conn.execute('SELECT COUNT(*) FROM foodon_class').fetchone()[0]
    sub = conn.execute('SELECT COUNT(*) FROM foodon_class WHERE in_subset=1').fetchone()[0]
    check = conn.execute('SELECT foodon_id,label FROM foodon_class WHERE foodon_id=?', ('FOODON_00002473',)).fetchone()
    print(f'DB={DB}')
    print(f'FOODON_CLASSES={total} SUBSET={sub}')
    print(f'CHECK_FOODON_00002473={check}')
    conn.close()


if __name__ == '__main__':
    main()
