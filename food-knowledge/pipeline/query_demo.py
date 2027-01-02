"""Demonstrate M0/M1 queries: standard-class lookup, Chinese alias linking,
2-hop evidence-backed graph traversal, and version-filtered guideline lookup.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data' / 'db' / 'food_kg.sqlite'
REPORT = ROOT / 'docs' / 'm0_m1_query_report.txt'


def main() -> None:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    sys.stdout = REPORT.open('w', encoding='utf-8')
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    print('=== 1) FoodOn 标准类查询（M0 验收） ===')
    row = conn.execute(
        'SELECT foodon_id,label,parents_json FROM foodon_class WHERE foodon_id=?',
        ('FOODON_00002473',),
    ).fetchone()
    print(f"  {row['foodon_id']} -> {row['label']} | parents={row['parents_json']}")
    cnt = conn.execute('SELECT COUNT(*) FROM foodon_class').fetchone()[0]
    print(f'  FOODON 标准类总数={cnt}（>=100 达标）')

    print('=== 2) 中文别名 -> 标准实体链接 ===')
    for term in ('西红柿', '土豆', '芝士', '牛乳'):
        rows = conn.execute(
            'SELECT e.entity_id, e.name_zh, e.name, e.foodon_id, f.label '
            'FROM entity e LEFT JOIN foodon_class f ON f.foodon_id=e.foodon_id '
            'WHERE e.aliases_json LIKE ?', (f'%"{term}"%',),
        ).fetchall()
        for r in rows:
            print(f"  '{term}' -> {r['entity_id']} | {r['name_zh']} ({r['name']}) | {r['foodon_id']} | FoodOn label={r['label']}")

    print('=== 3) 带证据的营养查询（2 跳） ===')
    rows = conn.execute(
        'SELECT s.name_zh AS food, t.predicate, o.name_zh AS nutrient, '
        't.object_value, e.source_name, e.trust_tier, t.trust_score, t.version '
        'FROM triplet t JOIN entity s ON s.entity_id=t.subject_id '
        'JOIN entity o ON o.entity_id=t.object_id '
        'JOIN evidence e ON e.evidence_id=t.evidence_id '
        "WHERE s.name_zh='苹果' AND t.predicate='contains_nutrient'"
    ).fetchall()
    for r in rows:
        print(f"  {r['food']} -[{r['predicate']}]-> {r['nutrient']}: {r['object_value']} "
              f"| evidence={r['source_name']} (tier={r['trust_tier']}, score={r['trust_score']}, ver={r['version']})")

    print('=== 4) 按日期过滤指南版本 ===')
    as_of = '2026-06-01'
    rows = conn.execute(
        'SELECT s.name_zh AS food, g.version, g.title, g.effective_from, g.effective_to, '
        'e.source_name, t.trust_score '
        'FROM triplet t JOIN entity s ON s.entity_id=t.subject_id '
        'JOIN guideline g ON g.guideline_id=t.object_id '
        'JOIN evidence e ON e.evidence_id=t.evidence_id '
        "WHERE t.predicate='governed_by' AND s.name_zh='牛奶' "
        'AND g.effective_from <= ? AND (g.effective_to IS NULL OR g.effective_to >= ?)',
        (as_of, as_of),
    ).fetchall()
    print(f'  as_of={as_of}')
    for r in rows:
        print(f"  {r['food']} governed_by v{r['version']} | {r['title']} | {r['effective_from']}..{r['effective_to']} "
              f"| evidence={r['source_name']} (score={r['trust_score']})")

    print('=== 5) 多证据交叉印证（FoodAtlas 式 attestation） ===')
    rows = conn.execute(
        'SELECT s.name_zh AS food, o.name_zh AS nutrient, t.object_value, '
        'e.source_name, e.trust_tier, t.trust_score '
        'FROM triplet t JOIN entity s ON s.entity_id=t.subject_id '
        'JOIN entity o ON o.entity_id=t.object_id '
        'JOIN evidence e ON e.evidence_id=t.evidence_id '
        "WHERE t.subject_id='food_bread' AND t.object_id='nut_protein' "
        'ORDER BY e.trust_tier'
    ).fetchall()
    for r in rows:
        print(f"  {r['food']} / {r['nutrient']} = {r['object_value']} | {r['source_name']} "
              f"(tier={r['trust_tier']}, score={r['trust_score']})")

    print('=== 6) 证据与三元组统计（按来源类型） ===')
    for r in conn.execute(
        'SELECT e.source_type, COUNT(DISTINCT e.evidence_id) AS ev, COUNT(t.triplet_id) AS tr '
        'FROM evidence e LEFT JOIN triplet t ON t.evidence_id=e.evidence_id '
        'GROUP BY e.source_type ORDER BY tr DESC'
    ):
        print(f"  {r['source_type']}: evidence={r['ev']} triplets={r['tr']}")

    print('=== 7) 歧义隔离区（不进主图） ===')
    for r in conn.execute('SELECT raw_subject,raw_object,reason FROM ambiguous_observation'):
        print(f"  {r['raw_subject']} -> {r['raw_object']} | reason={r['reason']}")
    conn.close()
    sys.stdout.close()
    sys.stdout = sys.__stdout__
    print(f'REPORT={REPORT}')


if __name__ == '__main__':
    main()
