"""Fetch USDA FoodData Central (Foundation Foods) candidates for the 22 sample foods.

Caches raw JSON under data/raw/fdc/ so reruns do not consume API quota.
Uses DEMO_KEY (USDA public demo key, rate-limited).
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data' / 'raw' / 'fdc'
REPORT = ROOT / 'docs' / 'fdc_candidates.txt'
API_KEY = 'DEMO_KEY'

# entity_id -> FDC search query
QUERIES = {
    'food_apple': 'apples, raw, with skin',
    'food_tomato': 'tomatoes, red, ripe, raw',
    'food_banana': 'bananas, raw',
    'food_rice': 'rice, white, long-grain, regular, raw',
    'food_bread': 'bread, whole-wheat, prepared from recipe',
    'food_chicken': 'chicken, broilers or fryers, meat only, raw',
    'food_egg': 'egg, whole, raw, fresh',
    'food_milk': 'milk, whole, 3.25% milkfat, with added vitamin D',
    'food_cheese': 'cheese, cheddar',
    'food_salmon': 'salmon, atlantic, farmed, raw',
    'food_potato': 'potatoes, raw, skin',
    'food_carrot': 'carrots, raw',
    'food_broccoli': 'broccoli, raw',
    'food_soybean': 'soybeans, mature seeds, raw',
    'food_orange_juice': 'orange juice, raw',
    'food_coffee': 'coffee, brewed, prepared with tap water',
    'food_olive_oil': 'oil, olive, salad or cooking',
    'food_yogurt': 'yogurt, plain, whole milk',
    'food_garlic': 'garlic, raw',
    'food_wheat_flour': 'wheat flour, white, all-purpose, unenriched',
    'food_sugar': 'sugars, granulated',
    'food_beef': 'beef, ground, 85% lean meat / 15% fat, raw',
}


def fetch(eid: str, q: str) -> dict:
    RAW.mkdir(parents=True, exist_ok=True)
    cache = RAW / f'{eid}.json'
    if cache.exists():
        return json.loads(cache.read_text(encoding='utf-8'))
    params = {'query': q, 'dataType': 'Foundation', 'pageSize': 5, 'api_key': API_KEY}
    url = 'https://api.nal.usda.gov/fdc/v1/foods/search?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': 'food-knowledge-research/0.1'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    time.sleep(0.4)
    return data


def main() -> None:
    lines = []
    ok = 0
    for eid, q in QUERIES.items():
        try:
            d = fetch(eid, q)
            lines.append(f'=== {eid} | query="{q}" | totalHits={d.get("totalHits")} ===')
            for f in d.get('foods', [])[:3]:
                vals = {n['nutrientName']: n.get('value', n.get('amount'))
                        for n in f.get('foodNutrients', [])
                        if n['nutrientName'] in ('Protein', 'Fiber, total dietary')}
                lines.append(f"  fdcId={f['fdcId']} | {f['description']} | {vals}")
            ok += 1
        except Exception as exc:
            lines.append(f'=== {eid} ERROR: {exc} ===')
    REPORT.write_text('\n'.join(lines), encoding='utf-8')
    print(f'FETCHED={ok}/{len(QUERIES)} REPORT={REPORT}')


if __name__ == '__main__':
    main()
