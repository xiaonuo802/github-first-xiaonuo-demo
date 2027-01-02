"""M2 命令行入口：python -m m2.cli "苹果的膳食纤维含量是多少" [--as-of YYYY-MM-DD] [--json]"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))

from m2.answer import AnswerBuilder
from m2.audit import AuditLog
from m2.retrieval import HybridRetriever


def main() -> None:
    p = argparse.ArgumentParser(description='食品知识 M2 检索问答（带出处、时效与审计）')
    p.add_argument('question', nargs='?', help='自然语言问题')
    p.add_argument('--as-of', default=None, help='时效基准日 YYYY-MM-DD（用于法规/指南版本过滤）')
    p.add_argument('--purpose', choices=('general', 'compliance'), default='general',
                   help='用途；compliance 启用红线 4 严格校验')
    p.add_argument('--include-demo', action='store_true', help='允许演示合成证据（仅教学）')
    p.add_argument('--min-tier', type=int, default=None, help='最大可信等级（1 最高，5 最低）')
    p.add_argument('--caller', default=os.environ.get('M2_CALLER', 'local-cli'), help='调用主体（记入审计）')
    p.add_argument('--audit-log', default=None, help='审计日志路径（默认 food-knowledge/m2/logs/audit.jsonl）')
    p.add_argument('--no-audit', action='store_true', help='不写审计日志（仅调试）')
    p.add_argument('--json', dest='json_output', action='store_true', help='输出完整 JSON')
    args = p.parse_args()

    if not args.question:
        p.print_help()
        raise SystemExit(2)
    with HybridRetriever() as r:
        builder = AnswerBuilder(r, AuditLog(args.audit_log))
        ans = builder.answer(
            args.question,
            as_of=args.as_of,
            purpose=args.purpose,
            include_demo=args.include_demo,
            min_trust_tier=args.min_tier,
            caller=args.caller,
            write_audit=not args.no_audit,
        )
    if args.json_output:
        print(json.dumps({
            'question': ans.question,
            'intent': ans.intent,
            'status': ans.status,
            'answer': ans.answer,
            'citations': ans.citations,
            'warnings': ans.warnings,
            'decision_usable': ans.decision_usable,
            'refusal_reasons': ans.refusal_reasons,
            'audit': {k: v for k, v in ans.audit.items() if k != 'answer'},
        }, ensure_ascii=False, indent=2))
    else:
        print(ans.answer)
        print()
        print(f"状态：{ans.status} | 可追溯出处：{len(ans.citations)} 条 | "
              f"可用于合规决策：{'是' if ans.decision_usable else '否'}")
        if ans.warnings:
            print('提示：' + '；'.join(ans.warnings))
        if ans.refusal_reasons:
            print('拒绝原因：' + '；'.join(ans.refusal_reasons))
        print(f"审计记录：{ans.audit.get('record_hash', '')[:16]}...")


if __name__ == '__main__':
    main()
