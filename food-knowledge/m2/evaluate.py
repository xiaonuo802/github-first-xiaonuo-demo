"""M2 评测：按 GB/T 48562-2026 与实验室过程指标做规则自检并生成报告。

注意：规则自检不替代第三方测评与专家复核；三维评分>=90 的正式认定须按标准组织专家评审。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))

from m2.answer import AnswerBuilder
from m2.audit import AuditLog
from m2.retrieval import DATASET_MANIFEST_ID
from m2.retrieval import HybridRetriever

QUESTIONS = ROOT / 'm2' / 'heldout' / 'questions.json'
REPORT = ROOT / 'docs' / '质量评测报告_M2.md'
JSON_REPORT = ROOT / 'm2' / 'logs' / 'eval_report.json'


def _pct(num: int, den: int) -> float:
    return round(100.0 * num / den, 2) if den else 0.0


def main() -> None:
    data = json.loads(QUESTIONS.read_text(encoding='utf-8'))
    cases: list[dict[str, Any]] = data['questions']
    audit_path = ROOT / 'm2' / 'logs' / 'eval_audit.jsonl'
    if audit_path.exists():
        audit_path.unlink()
    audit = AuditLog(audit_path)
    results: list[dict[str, Any]] = []
    with HybridRetriever() as r:
        builder = AnswerBuilder(r, audit)
        known_evidence = {x[0] for x in r.conn.execute('SELECT evidence_id FROM evidence')} | {DATASET_MANIFEST_ID}
        for c in cases:
            ans = builder.answer(
                c['question'],
                as_of=c.get('as_of'),
                purpose=c.get('purpose', 'general'),
                include_demo=c.get('include_demo', False),
                min_trust_tier=c.get('min_trust_tier'),
                caller='m2-eval',
            )
            citations = ans.citations
            citation_hit = all(x['evidence_id'] in known_evidence for x in citations)
            traceable = all(bool(x.get('source_name') and (x.get('citation') or x.get('url') or x.get('checksum'))) for x in citations)
            keywords_ok = all(k in ans.answer for k in c.get('expect_keywords', []))
            status_ok = ans.status == c['expect_status']
            multi_attestation = True
            if c.get('expect_multi_attestation'):
                multi_attestation = len({x['evidence_id'] for x in citations}) > 1
            exclude_ok = True
            if c.get('expect_exclude_source'):
                exclude_ok = c['expect_exclude_source'] not in ans.answer
            no_main_graph = True
            if c.get('expect_no_main_graph'):
                no_main_graph = len(citations) == 0 and '歧义隔离' in ans.answer
            results.append({
                'id': c['id'],
                'category': c['category'],
                'question': c['question'],
                'expect_status': c['expect_status'],
                'status': ans.status,
                'status_ok': status_ok,
                'keywords_ok': keywords_ok,
                'citation_hit': citation_hit,
                'traceable': traceable,
                'multi_attestation_ok': multi_attestation,
                'exclude_ok': exclude_ok,
                'no_main_graph_ok': no_main_graph,
                'citation_count': len(citations),
                'record_hash': ans.audit.get('record_hash', ''),
            })

    n = len(results)
    answered = [x for x in results if x['status'] in ('ANSWERED', 'PARTIAL')]
    refused = [x for x in results if x['status'] == 'REFUSED']
    hist_cases = {'Q14', 'Q15'}
    hist_detected = sum(1 for x in results if x['id'] in hist_cases and x['status_ok'])
    refusals_ok = sum(1 for x in results if x['expect_status'] == 'REFUSED' and x['status_ok'])
    ambig_ok = sum(1 for x in results if x['id'] == 'Q17' and x['no_main_graph_ok'])
    audit_count, audit_errors = audit.verify()
    multi_total = sum(1 for c in cases if c.get('expect_multi_attestation'))
    exclude_total = sum(1 for c in cases if c.get('expect_exclude_source'))
    multi_ids = {c['id'] for c in cases if c.get('expect_multi_attestation')}
    exclude_ids = {c['id'] for c in cases if c.get('expect_exclude_source')}

    metrics = {
        '问题总数': n,
        '状态符合率': _pct(sum(1 for x in results if x['status_ok']), n),
        '关键词命中率': _pct(sum(1 for x in results if x['keywords_ok']), n),
        '出处命中率': _pct(sum(1 for x in answered if x['citation_hit']), len(answered)),
        '回答可追溯率': _pct(sum(1 for x in answered if x['traceable']), len(answered)),
        '过期标准识别率': _pct(hist_detected, len(hist_cases)),
        '红线拒答准确率': _pct(refusals_ok, sum(1 for x in results if x['expect_status'] == 'REFUSED')),
        '歧义隔离达标率': _pct(1 if ambig_ok else 0, 1),
        '多证据交叉印证达标率': _pct(sum(1 for x in results if x['id'] in multi_ids and x['multi_attestation_ok']), multi_total),
        '来源过滤达标率': _pct(sum(1 for x in results if x['id'] in exclude_ids and x['exclude_ok']), exclude_total),
        '审计记录完整性': f'{audit_count}/{n} 条，哈希链错误={len(audit_errors)}',
    }
    JSON_REPORT.parent.mkdir(parents=True, exist_ok=True)
    JSON_REPORT.write_text(json.dumps({'metrics': metrics, 'results': results, 'audit_errors': audit_errors},
                                      ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    lines = [
        '# M2 检索问答质量评测报告（规则自检）',
        '',
        f'生成时间：{datetime.now().astimezone().isoformat(timespec="seconds")}　|　依据：GB/T 48562-2026、建设方案第五节　|　评测集：`m2/heldout/questions.json`（{n} 题）',
        '',
        '> 本报告为**离线规则自检**，用于验证检索、出处、时效、红线与审计链路；不替代按 GB/T 48562-2026 组织的专家复核与第三方测评，也不构成“三维均≥90分”的正式认定。',
        '',
        '## 一、过程指标结果',
        '',
        '| 指标 | 结果 |',
        '|---|---:|',
    ]
    for k, v in metrics.items():
        lines.append(f'| {k} | {v} |')
    lines += [
        '',
        '## 二、GB/T 48562-2026 三维自检对照',
        '',
        '| 维度 | 自检情况 | 正式认定条件 |',
        '|---|---|---|',
        '| 说明文档 | `README.md`、`docs/M2_检索问答与贯标说明.md`、`docs/元数据与授权链规范.md`、`docs/SOURCES.md` 齐全 | 按正式标准文本补齐字段与基准测试结果后专家评审 |',
        '| 数据质量 | 全部事实带 `evidence_id`、来源/校验值，歧义隔离，演示数据默认排除 | GB/T 48562 三维评分 ≥90 分且人工/专家复核通过 |',
        '| 模型应用 | 24 题规则自检覆盖出处、时效、多证据、拒答与审计 | 真实监管/企业场景模型验证与专家复核通过 |',
        '',
        '## 三、逐题结果',
        '',
        '| 编号 | 类别 | 期望 | 实际 | 关键词 | 出处 | 判定 |',
        '|---|---|---|---|---|---|---|',
    ]
    for x in results:
        ok = 'PASS' if (x['status_ok'] and x['keywords_ok'] and x['citation_hit'] and x['traceable']
                        and x['multi_attestation_ok'] and x['exclude_ok'] and x['no_main_graph_ok']) else 'FAIL'
        lines.append(
            f"| {x['id']} | {x['category']} | {x['expect_status']} | {x['status']} | "
            f"{'✓' if x['keywords_ok'] else '✗'} | {x['citation_count']} | {ok} |"
        )
    lines += ['', '## 四、红线与审计', '',
              '- 红线 1：仅接入知识库内已登记且来源清晰的 FoodOn / USDA FDC / Open Food Facts 证据；实验室待授权语料未纳入。',
              '- 红线 4：无权威出处、命中历史版本且用于合规决策、或命中演示合成数据时拒绝作为决策依据。',
              f'- 审计日志：`m2/logs/eval_audit.jsonl`（{audit_count} 条，SHA-256 哈希链，错误 {len(audit_errors)} 条）。',
              '']
    REPORT.write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    fails = [x['id'] for x in results if not (x['status_ok'] and x['keywords_ok'] and x['citation_hit']
              and x['traceable'] and x['multi_attestation_ok'] and x['exclude_ok'] and x['no_main_graph_ok'])]
    if fails:
        print('FAILED CASES:', ', '.join(fails))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
