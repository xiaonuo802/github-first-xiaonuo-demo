# 数据来源与许可清单

> 获取日期：2026-12-31。原始文件缓存于 `data/raw/`，处理脚本见 `pipeline/`。

## 已接入数据

| 数据 | 来源与版本 | 许可 | 用途 | 体量 / 校验 |
|---|---|---|---|---|
| FoodOn 标准类 | `FoodOntology/foodon` — `foodon-base.owl`（release 2026-09-20） | **CC-BY-4.0**（署名） | L0 标准分类骨架、29,255 个 `FOODON_*` 类、标签/定义/父节点/同义词 | 32,772,233 B；`foodon-base.owl` |
| USDA FoodData Central — Foundation Foods | `FoodData_Central_foundation_food_json_2025-04-24.zip`（340 种，分析值） | **美国联邦公共领域** | 16 个示例食物的 100g 营养成分（蛋白质/脂肪/碳水/膳食纤维/钠/钙/维C） | 462,497 B；SHA-256 存入 `evidence.checksum` |
| USDA FoodData Central — SR Legacy | `FoodData_Central_sr_legacy_food_json_2021-10-28.zip`（7,793 种） | **美国联邦公共领域** | 补足 Foundation 未覆盖的 6 种食物（番茄、鸡肉、鸡蛋、三文鱼、大豆、咖啡） | 12,566,612 B；SHA-256 存入 `evidence.checksum` |
| Open Food Facts | API v2，按精确条码人工核对 6 种加工食品（面包、奶酪、酸奶、橄榄油、橙汁、糖） | **ODbL 1.0**（数据库）+ **DbCL 1.0**（单条内容）+ **CC-BY-SA 3.0**（图片） | 第二证据来源（second attestation），演示多来源交叉印证与可信度分级 | `data/raw/off/*.json` 缓存；产品 URL 与 checksum 存入 `evidence` |

### 许可合规要点
- **FoodOn**：公开引用需署名 FoodOn 项目（CC-BY-4.0）。
- **USDA FDC**：公共领域，无商用限制，推荐作为主证据（trust_tier 1–2）。
- **Open Food Facts**：ODbL 要求**显著署名**（如「Contains data from Open Food Facts, available under ODbL」）与**相同方式共享**（若公开发布改编数据库）；生产规模应改用官方 nightly Parquet/JSONL 导出，而非持续调用 API。详见 https://world.openfoodfacts.org/data 。
- **FoodAtlas 预构建 KG 数据为 CC BY-NC 4.0（非商用）**：本项目只借鉴其架构，未引入其数据；若未来接入，商业用途须避开。

## 仍为演示数据（已明确标记）

| 数据 | 标记 | 说明 |
|---|---|---|
| 2 版示例膳食指南 `GL_DEMO_2020` / `GL_DEMO_2026` | `demo_synthetic`，`trust_tier=5`，`trust_score=0.2` | **虚构条款，非任何官方指南**，仅用于演示版本过滤；标题带 `[DEMO]` |
| 1 条歧义观测 | `demo_synthetic` | `西红柿炒蛋 → 维生素C`，进隔离表不进主图 |

> 全部 10 条演示成分值已由 USDA FDC 真实数据替换；`demo_synthetic` 在 `triplet` 表中已无成分记录。

## 精确映射表（22 种示例食物 → FDC ID）

| 实体 | FDC ID | 数据集 | FDC 描述 |
|---|---:|---|---|
| 苹果 | 1750340 | Foundation | Apples, fuji, with skin, raw |
| 番茄 | 170457 | SR Legacy | Tomatoes, red, ripe, raw, year round average |
| 香蕉 | 1105314 | Foundation | Bananas, ripe and slightly ripe, raw |
| 大米 | 2512381 | Foundation | Rice, white, long grain, unenriched, raw |
| 面包 | 335240 | Foundation | Bread, whole-wheat, commercially prepared |
| 鸡肉 | 171052 | SR Legacy | Chicken, broilers or fryers, meat only, raw |
| 鸡蛋 | 171287 | SR Legacy | Egg, whole, raw, fresh |
| 牛奶 | 746782 | Foundation | Milk, whole, 3.25% milkfat, with added vitamin D |
| 奶酪 | 328637 | Foundation | Cheese, cheddar |
| 三文鱼 | 175167 | SR Legacy | Fish, salmon, Atlantic, farmed, raw |
| 马铃薯 | 2346401 | Foundation | Potatoes, russet, without skin, raw |
| 胡萝卜 | 2258586 | Foundation | Carrots, mature, raw |
| 西兰花 | 747447 | Foundation | Broccoli, raw |
| 大豆 | 174270 | SR Legacy | Soybeans, mature seeds, raw |
| 橙汁 | 2003597 | Foundation | Orange juice, no pulp, not fortified, not from concentrate, refrigerated |
| 咖啡 | 171890 | SR Legacy | Beverages, coffee, brewed, prepared with tap water |
| 橄榄油 | 748608 | Foundation | Oil, olive, extra virgin |
| 酸奶 | 2259793 | Foundation | Yogurt, plain, whole milk |
| 大蒜 | 1104647 | Foundation | Garlic, raw |
| 小麦面粉 | 790018 | Foundation | Flour, wheat, all-purpose, unenriched, unbleached |
| 白砂糖 | 746784 | Foundation | Sugars, granulated |
| 牛肉馅 | 2514743 | Foundation | Beef, ground, 90% lean meat / 10% fat, raw |

## 未接入但可选（M1+ 扩展）
- 中文食品法规库（如 `zzbangwei/foodreg-base`）——用于把 `[DEMO]` 指南替换为真实条款
- 正式文献抽取管线（仿 FoodAtlas `backend/ie/`：PubMed/PMC → BioBERT → LLM 四元组）
