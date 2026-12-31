# food-knowledge：食品知识建模 + AI 接入（M0 骨架 / M1 真实数据）

> 配套方案：[食品知识建模与AI接入-技术方案.md](../食品知识建模与AI接入-技术方案.md)
> 当前进度：**M0 骨架完成，M1 已接入 USDA FDC + Open Food Facts 真实数据**（尚未接 AI 问答）。

## 目录

```
food-knowledge/
├── contracts/schema.sql              # 8 类实体 + 7 类关系 + 证据/版本/信任/歧义表
├── ontology/foodon_classes.jsonl     # FoodOn 标准类 29,255 条
├── data/
│   ├── db/food_kg.sqlite             # SQLite 知识库（已填充真实数据）
│   └── raw/fdc|off/                  # 原始数据集与 API 响应缓存（含校验信息）
├── pipeline/
│   ├── 01_extract_foodon.py          # 解析 foodon-base.owl -> JSONL
│   ├── 02_init_db.py                 # 建库 + 导入 FoodOn 标准类
│   ├── 03_load_m1_sample.py          # 22 示例食物 + 教学虚构指南与歧义样本
│   ├── 04_fetch_fdc.py               # [可选] API 探测并缓存 FDC 候选
│   ├── 05_load_fdc_real.py           # 用 USDA FDC 真实值替换全部演示成分
│   ├── 06_load_off.py                # 接入 OFF 作为加工食品的第二证据
│   └── query_demo.py                 # 7 组验收查询 -> docs/m0_m1_query_report.txt
└── docs/
    ├── SOURCES.md                    # 数据来源、精确 FDC ID 映射与许可
    ├── m0_m1_query_report.txt        # 最新查询验收报告
    ├── fdc_foundation_list.txt       # Foundation 340 条清单
    └── off_load_report.txt           # OFF 精确条码核对报告
```

## 复现步骤

```powershell
$py = 'C:\Users\HW\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
& $py pipeline\01_extract_foodon.py
& $py pipeline\02_init_db.py
& $py pipeline\03_load_m1_sample.py
& $py pipeline\05_load_fdc_real.py
& $py pipeline\06_load_off.py
& $py pipeline\query_demo.py
```

`data/raw/fdc/` 中的两个官方 ZIP 与 `data/raw/off/` 中的 API 缓存已就位，重跑不需要重新下载；`04_fetch_fdc.py` 仅用于重新探测 API 候选（DEMO_KEY 有限流）。

## 当前数据状态

| 表 | 行数 | 说明 |
|---|---:|---|
| `foodon_class` | 29,255 | FoodOn 标准类（CC-BY-4.0） |
| `entity` | 51 | 22 个 Food + 对应 FoodOnClass + 7 种营养素；`fdc_id` 已填真实 ID |
| `evidence` | 32 | 1 本体 + 28 数据集（22 FDC + 6 OFF）+ 2 演示指南 + 1 歧义示例 |
| `guideline` | 2 | 两版 `[DEMO]` 虚构指南，仅用于演示版本过滤 |
| `triplet` | 186 | 22 `is_a` + 158 真实成分（128 FDC + 30 OFF）+ 6 演示指南关系 |
| `trust_signal` | 32 | 独立于图重建的可信度表（仿 FoodAtlas TrustBase） |
| `ambiguous_observation` | 1 | 歧义隔离示例，不进入主图 |

## 验收亮点（见 `docs/m0_m1_query_report.txt`）
1. 按 `FOODON_00002473` 查到 `apple`；标准类共 29,255
2. 中文别名链接：西红柿→番茄、土豆→马铃薯、芝士→奶酪、牛乳→牛奶
3. 苹果成分查询返回 **USDA Foundation 真实分析值**（如膳食纤维 2.08 g/100g，tier=1，score=1.0）
4. 按日期 `2026-06-01` 只命中 2026 版示例指南（版本过滤生效）
5. **多证据交叉印证**：面包/蛋白质 = 12.3 g/100g（FDC tier1）vs 8.1 g/100g（OFF tier2，社区数据）
6. 歧义观测隔离，不污染主图

> ⚠️ 仅剩的 `demo_synthetic` 是两版 `[DEMO]` 虚构指南（用于版本过滤演示），**不是官方膳食指南**；所有成分值均已替换为 USDA FDC / Open Food Facts 真实数据。来源、精确映射与许可见 `docs/SOURCES.md`。
