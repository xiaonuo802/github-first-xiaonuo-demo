# food-knowledge：食品知识建模 + M2 检索问答

> 配套方案：[食品知识建模与AI接入-技术方案.md](../食品知识建模与AI接入-技术方案.md)
> 当前进度：**M0 骨架 + M1 真实数据 + M2 检索问答（贯标版）完成**，规则自检 24/24 通过；正式三维评分与专家复核待授权域内开展。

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
├── m2/                                # M2 检索问答（带出处、时效、红线与审计）
│   ├── retrieval.py                   # 混合检索：实体/别名 + 图谱 + 关键词 + 歧义隔离
│   ├── answer.py                      # 回答生成 + 四要素 + 红线 4 校验
│   ├── audit.py                       # 只追加 JSONL + SHA-256 哈希链
│   ├── corpus_adapter.py              # 实验室语料 A/B/C/D 分级与现行版本适配器
│   ├── cli.py                         # python -m m2.cli "问题" [--as-of ...] [--purpose compliance]
│   ├── evaluate.py                    # 24 题规则自检 -> docs/质量评测报告_M2.md
│   ├── heldout/questions.json         # 隔离评测集（与实验室 30 题分开管理）
│   ├── samples/lab_slice_sample.jsonl # 21 字段切片结构合成示例（不含真实语料）
│   └── tests/test_corpus_adapter.py   # 授权分级/现行版本单元测试
└── docs/
    ├── SOURCES.md                    # 数据来源、精确 FDC ID 映射与许可
    ├── m0_m1_query_report.txt        # 最新查询验收报告
    ├── fdc_foundation_list.txt       # Foundation 340 条清单
    ├── off_load_report.txt           # OFF 精确条码核对报告
    ├── M2_检索问答与贯标说明.md       # M2 架构、标准映射、红线与使用说明
    ├── 元数据与授权链规范.md         # GB/T 48563 元数据 + A/B/C/D 授权链
    └── 质量评测报告_M2.md            # M2 规则自检报告（自动生成）
```

## 复现步骤（已改为相对仓库路径，可在任意机器运行）

```powershell
$py = 'C:\Users\shiyy\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
cd food-knowledge
& $py pipeline\01_extract_foodon.py
& $py pipeline\02_init_db.py
& $py pipeline\03_load_m1_sample.py
& $py pipeline\05_load_fdc_real.py
& $py pipeline\06_load_off.py
& $py pipeline\query_demo.py
& $py -m m2.evaluate
& $py -m unittest discover -s m2\tests -v
```

`data/raw/fdc/` 中的两个官方 ZIP 与 `data/raw/off/` 中的 API 缓存已就位，重跑不需要重新下载；`04_fetch_fdc.py` 仅用于重新探测 API 候选（DEMO_KEY 有限流）。`01_extract_foodon.py` 可通过环境变量 `FOODON_OWL` 指定原始 OWL 路径。

## M2 检索问答示例

```powershell
& $py -m m2.cli "苹果的膳食纤维含量是多少？"
& $py -m m2.cli "按 2026-06-01 时点，牛奶适用哪个版本？" --as-of 2026-06-01 --json
& $py -m m2.cli "按 2023-01-01 用于合规决策，牛奶的示例指南可作现行依据吗？" --purpose compliance
```

每项回答均附**权威出处、现行状态、适用范围与审计哈希**；无权威出处、命中历史版本用于合规决策、或命中演示数据时按红线 4 拒绝。详见 [M2_检索问答与贯标说明.md](docs/M2_检索问答与贯标说明.md)。

## 贯标与合规边界

- 按国家数据局〔2026〕25号、TC609-5-2025-01/04、GB/T 48560—48563-2026 与 TC609-6-2025-01/TC609-4-2026-06 设计；详见 [元数据与授权链规范.md](docs/元数据与授权链规范.md)。
- 本公开仓库仅使用已授权公开的 FoodOn（CC-BY-4.0）、USDA FDC（public domain）、Open Food Facts 数据；**未复制实验室待授权语料**（G1 授权准入未放行、W06 全量试标不得启动、2.8 万关键词原表未提供）。
- `docs/质量评测报告_M2.md` 为离线规则自检，不替代 GB/T 48562-2026 三维评分（各≥90）的专家复核与第三方测评。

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
