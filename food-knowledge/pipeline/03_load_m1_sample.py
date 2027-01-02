"""Step 3: Load 22 sample foods, nutrients, 2 demo guideline versions, evidence & triplets.

IMPORTANT: all numeric composition values and guideline clauses here are
explicitly marked `demo_synthetic` for teaching/validation only.
They are NOT real measurements or official dietary guidelines.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data' / 'db' / 'food_kg.sqlite'

# (entity_id, name_zh, foodon_id, aliases)
FOODS = [
    ('food_apple', '苹果', 'FOODON_00002473', ['apple', '红富士']),
    ('food_tomato', '番茄', 'FOODON_03301453', ['tomato', '西红柿']),
    ('food_banana', '香蕉', 'FOODON_00004183', ['banana']),
    ('food_rice', '大米', 'FOODON_00004327', ['rice', '稻米']),
    ('food_bread', '面包', 'FOODON_03000288', ['bread']),
    ('food_chicken', '鸡肉', 'FOODON_03411457', ['chicken']),
    ('food_egg', '鸡蛋', 'FOODON_00001275', ['chicken egg', '蛋']),
    ('food_milk', '牛奶', 'FOODON_00001042', ['bovine milk', '牛乳']),
    ('food_cheese', '奶酪', 'FOODON_03000287', ['cheese', '芝士']),
    ('food_salmon', '三文鱼', 'FOODON_00003473', ['salmon', '鲑鱼']),
    ('food_potato', '马铃薯', 'FOODON_03315354', ['potato', '土豆']),
    ('food_carrot', '胡萝卜', 'FOODON_00002490', ['carrot', 'carrot root']),
    ('food_broccoli', '西兰花', 'FOODON_00001666', ['broccoli', '绿花椰菜']),
    ('food_soybean', '大豆', 'FOODON_03301415', ['soybean', '黄豆']),
    ('food_orange_juice', '橙汁', 'FOODON_00001001', ['orange juice']),
    ('food_coffee', '咖啡', 'FOODON_00001244', ['coffee', 'coffee beverage']),
    ('food_olive_oil', '橄榄油', 'FOODON_03301826', ['olive oil']),
    ('food_yogurt', '酸奶', 'FOODON_00001014', ['yogurt', '优格']),
    ('food_garlic', '大蒜', 'FOODON_00001895', ['garlic']),
    ('food_wheat_flour', '小麦面粉', 'FOODON_00001210', ['wheat flour', '面粉']),
    ('food_sugar', '白砂糖', 'FOODON_03420108', ['sugar']),
    ('food_beef', '牛肉馅', 'FOODON_00001282', ['ground beef', 'beef']),
]

NUTRIENTS = [
    ('nut_protein', '蛋白质', 'protein'),
    ('nut_fat', '脂肪', 'fat'),
    ('nut_carb', '碳水化合物', 'carbohydrate'),
    ('nut_fiber', '膳食纤维', 'dietary fiber'),
    ('nut_sodium', '钠', 'sodium'),
    ('nut_vitc', '维生素C', 'vitamin C'),
    ('nut_calcium', '钙', 'calcium'),
]

# 演示用成分值（非真实数据）
DEMO_COMPOSITION = [
    ('food_apple', 'nut_fiber', 2.4, 'g/100g'),
    ('food_apple', 'nut_vitc', 4.6, 'mg/100g'),
    ('food_banana', 'nut_carb', 22.8, 'g/100g'),
    ('food_chicken', 'nut_protein', 24.0, 'g/100g'),
    ('food_milk', 'nut_calcium', 120.0, 'mg/100g'),
    ('food_salmon', 'nut_protein', 20.0, 'g/100g'),
    ('food_olive_oil', 'nut_fat', 100.0, 'g/100g'),
    ('food_rice', 'nut_carb', 28.0, 'g/100g'),
    ('food_broccoli', 'nut_vitc', 89.0, 'mg/100g'),
    ('food_egg', 'nut_protein', 13.0, 'g/100g'),
]


def main() -> None:
    conn = sqlite3.connect(DB)
    conn.execute('PRAGMA foreign_keys = ON')

    # 版本化示例指南（明确标为教学虚构）
    conn.executemany(
        'INSERT OR REPLACE INTO guideline (guideline_id,title,version,issuer,effective_from,effective_to,source_url,checksum,note) '
        'VALUES (?,?,?,?,?,?,?,?,?)',
        [
            ('GL_DEMO_2020', '[DEMO] 示例膳食钠摄入指引', '2020', '[DEMO] 教学示例，非官方机构',
             '2020-01-01', '2025-12-31', None, 'demo-sha256-2020', '虚构条款，仅用于演示版本过滤'),
            ('GL_DEMO_2026', '[DEMO] 示例膳食钠摄入指引', '2026', '[DEMO] 教学示例，非官方机构',
             '2026-01-01', None, None, 'demo-sha256-2026', '虚构条款，仅用于演示版本冲突'),
        ],
    )

    # 证据
    conn.executemany(
        'INSERT OR REPLACE INTO evidence (evidence_id,source_type,source_name,citation,url,checksum,trust_tier,guideline_id,version,effective_from,effective_to,note) '
        'VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
        [
            ('EV_FOODON', 'ontology', 'FoodOn foodon-base.owl', 'FoodOn release 2026-09-20 (CC-BY-4.0)',
             'http://purl.obolibrary.org/obo/foodon.owl', None, 1, None, '2026-09-20', None, None,
             '标准分类与标签，权威本体'),
            ('EV_DEMO_COMP', 'demo_synthetic', '教学示例成分表', 'DEMO ONLY - synthetic values',
             None, 'demo-comp-v1', 5, None, 'demo', None, None,
             '虚构成分数值，禁止用于真实营养判断'),
            ('EV_DEMO_GL_2020', 'guideline', '[DEMO] 示例膳食钠摄入指引', 'DEMO v2020',
             None, 'demo-sha256-2020', 5, 'GL_DEMO_2020', '2020', '2020-01-01', '2025-12-31',
             '虚构指南旧版'),
            ('EV_DEMO_GL_2026', 'guideline', '[DEMO] 示例膳食钠摄入指引', 'DEMO v2026',
             None, 'demo-sha256-2026', 5, 'GL_DEMO_2026', '2026', '2026-01-01', None,
             '虚构指南新版'),
            ('EV_DEMO_AMBIG', 'demo_synthetic', '教学示例歧义抽取', 'DEMO ONLY - ambiguous',
             None, 'demo-ambig-v1', 5, None, 'demo', None, None, '复合菜谱歧义示例'),
        ],
    )

    # 信任信号（独立于图重建，仿 FoodAtlas TrustBase）
    conn.executemany(
        'INSERT OR REPLACE INTO trust_signal (evidence_id,score,judge,reason) VALUES (?,?,?,?)',
        [
            ('EV_FOODON', 1.0, 'rule:tier1_ontology', 'OBO Foundry 标准本体，人工维护'),
            ('EV_DEMO_COMP', 0.2, 'rule:demo_synthetic', '合成教学数据，可信度极低'),
            ('EV_DEMO_GL_2020', 0.2, 'rule:demo_synthetic', '合成教学条款'),
            ('EV_DEMO_GL_2026', 0.2, 'rule:demo_synthetic', '合成教学条款'),
            ('EV_DEMO_AMBIG', 0.1, 'rule:ambiguous', '实体歧义未消解'),
        ],
    )

    # FoodOnClass 实体 + Food 实体
    class_entities = []
    food_entities = []
    for eid, zh, fid, aliases in FOODS:
        row = conn.execute('SELECT label FROM foodon_class WHERE foodon_id=?', (fid,)).fetchone()
        if not row:
            raise RuntimeError(f'FoodOn id not found: {fid}')
        class_entities.append((f'fcls_{fid}', 'FoodOnClass', row[0], None, fid, None, None,
                               json.dumps([], ensure_ascii=False), 'FoodOn'))
        food_entities.append((eid, 'Food', row[0], zh, fid, None, None,
                              json.dumps([zh] + aliases, ensure_ascii=False), 'demo_seed'))
    conn.executemany(
        'INSERT OR REPLACE INTO entity (entity_id,kind,name,name_zh,foodon_id,chebi_id,fdc_id,aliases_json,source) '
        'VALUES (?,?,?,?,?,?,?,?,?)', class_entities + food_entities
    )

    # 营养素实体
    conn.executemany(
        'INSERT OR REPLACE INTO entity (entity_id,kind,name,name_zh,foodon_id,chebi_id,fdc_id,aliases_json,source) '
        'VALUES (?,?,?,?,?,?,?,?,?)',
        [(eid, 'Nutrient', en, zh, None, None, None,
          json.dumps([zh, en], ensure_ascii=False), 'demo_seed') for eid, zh, en in NUTRIENTS],
    )

    # 三元组：is_a（带 FoodOn 证据）
    triplets = []
    for eid, _zh, fid, _a in FOODS:
        triplets.append((eid, 'is_a', f'fcls_{fid}', None, None, None, 'EV_FOODON', '2026-09-20', 1.0, 0))
    # 三元组：contains_nutrient（教学合成值）
    for subj, obj, amount, unit in DEMO_COMPOSITION:
        triplets.append((subj, 'contains_nutrient', obj, f'{amount} {unit}', unit, amount,
                         'EV_DEMO_COMP', 'demo', 0.2, 0))
    # 三元组：governed_by（同两种版本，用于演示版本过滤）
    for subj in ('food_milk', 'food_cheese', 'food_bread'):
        triplets.append((subj, 'governed_by', 'GL_DEMO_2020', None, None, None,
                         'EV_DEMO_GL_2020', '2020', 0.2, 0))
        triplets.append((subj, 'governed_by', 'GL_DEMO_2026', None, None, None,
                         'EV_DEMO_GL_2026', '2026', 0.2, 0))
    conn.executemany(
        'INSERT OR REPLACE INTO triplet (subject_id,predicate,object_id,object_value,unit,amount,evidence_id,version,trust_score,ambiguous) '
        'VALUES (?,?,?,?,?,?,?,?,?,?)', triplets
    )

    # 歧义隔离（不进主图）
    conn.execute(
        'INSERT INTO ambiguous_observation (raw_subject,raw_object,predicate,evidence_id,reason) VALUES (?,?,?,?,?)',
        ('西红柿炒蛋', '维生素C', 'contains_nutrient', 'EV_DEMO_AMBIG', '复合菜谱，无法直接归属单一原料'),
    )
    conn.execute(
        'INSERT INTO ingest_log (stage,source,row_count,note) VALUES (?,?,?,?)',
        ('M1_demo_seed', 'demo_synthetic + FoodOn IDs', len(triplets), '22 foods; all values demo_synthetic'),
    )
    conn.commit()

    for t, n in [
        ('foodon_class', 'SELECT COUNT(*) FROM foodon_class'),
        ('entity', 'SELECT COUNT(*) FROM entity'),
        ('evidence', 'SELECT COUNT(*) FROM evidence'),
        ('guideline', 'SELECT COUNT(*) FROM guideline'),
        ('triplet', 'SELECT COUNT(*) FROM triplet'),
        ('trust_signal', 'SELECT COUNT(*) FROM trust_signal'),
        ('ambiguous_observation', 'SELECT COUNT(*) FROM ambiguous_observation'),
    ]:
        print(f'{t}={conn.execute(n).fetchone()[0]}')
    conn.close()


if __name__ == '__main__':
    main()
