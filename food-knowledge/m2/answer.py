"""M2 回答生成与红线校验：确定性模板 + 权威出处 + 审计留痕。

不依赖外部大模型，离线可复现；每条事实必须能回溯到 evidence_id。
"""
from __future__ import annotations

import re
from datetime import date
from dataclasses import dataclass
from typing import Any

from .audit import AuditLog
from .retrieval import DEFAULT_ALLOWED_SOURCE_TYPES, RetrievalPolicy, RetrievalResult, HybridRetriever

POLICY_VERSION = 'M2-v1.0'


@dataclass
class Answer:
    question: str
    answer: str
    intent: str
    citations: list[dict[str, Any]]
    warnings: list[str]
    status: str                 # ANSWERED | PARTIAL | REFUSED
    decision_usable: bool       # 红线 4：能否用于监管/企业合规决策
    refusal_reasons: list[str]
    audit: dict[str, Any]
    retrieval: RetrievalResult


def parse_as_of(question: str) -> str | None:
    m = re.search(r'(20\d{2})-(\d{2})-(\d{2})', question)
    if m:
        return m.group(0)
    m = re.search(r'(20\d{2})年(\d{1,2})月(\d{1,2})日', question)
    if m:
        return f'{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}'
    return None


def detect_intent(question: str) -> str:
    q = question.lower()
    if any(k in q for k in ('demo_synthetic', '演示数据', '演示合成', 'demo 数据')):
        return 'demo_query'
    if any(k in q for k in ('统计', '证据数', '来源类型', '多少条证据')):
        return 'evidence_stats'
    has_nutrient = any(k in q for k in ('含量', '营养', '成分', '蛋白质', '脂肪', '碳水', '膳食纤维', '钠', '钙', '维生素'))
    strict_version = any(k in q for k in ('指南', '生效', '有效', '废止', 'governed_by', 'as_of', '适用', '哪个版本', '哪个版本的'))
    if strict_version:
        return 'guideline_version'
    if has_nutrient:
        return 'nutrient_query'
    if '版本' in q:
        return 'guideline_version'
    if re.search(r'FOODON_\d+', question, re.I) or any(k in q for k in ('标准类', '是什么', '别名', '链接')):
        return 'entity_link'
    return 'general_query'


class AnswerBuilder:
    def __init__(self, retriever: HybridRetriever, audit: AuditLog | None = None) -> None:
        self.retriever = retriever
        self.audit = audit or AuditLog()

    def answer(
        self,
        question: str,
        *,
        as_of: str | None = None,
        purpose: str = 'general',
        include_demo: bool = False,
        min_trust_tier: int | None = None,
        caller: str | None = None,
        write_audit: bool = True,
    ) -> Answer:
        if purpose not in ('general', 'compliance'):
            raise ValueError("purpose must be 'general' or 'compliance'")
        as_of = as_of or parse_as_of(question)
        intent = detect_intent(question)
        if intent == 'guideline_version' and not as_of:
            as_of = date.today().isoformat()  # 时效规则：未指定基准日时优先返回现行版本
        if intent == 'demo_query':
            include_demo = True
        policy = RetrievalPolicy(
            as_of=as_of,
            include_demo=include_demo,
            min_trust_tier=min_trust_tier,
            caller=caller or 'local-cli',
        )
        res = self.retriever.retrieve(question, policy)
        warnings = list(res.warnings)
        refusal_reasons: list[str] = []
        facts = res.facts
        lines: list[str] = []

        if intent == 'demo_query':
            lines.append('演示合成数据边界查询（demo_synthetic）：')
            demo_rows = self.retriever.conn.execute(
                "SELECT evidence_id,source_name,citation,version,note FROM evidence WHERE source_type='demo_synthetic'"
            ).fetchall()
            for row in demo_rows:
                lines.append(f"  - {row['evidence_id']} | {row['source_name']} | {row['citation']} | {row['note']}")
            lines.append('  说明：演示合成数据仅用于教学演示，默认不进入事实回答，不得用于监管或企业合规决策。')
            warnings.append('回答包含 demo_synthetic 演示合成数据，仅用于教学演示，不得用于监管或企业合规决策。')
        elif intent == 'evidence_stats' and res.stats:
            lines.append('证据与三元组统计（按来源类型）：')
            for s in res.stats:
                lines.append(f"  - {s['source_type']}: 证据 {s['evidence_count']} 条，三元组 {s['triplet_count']} 条")
        elif intent == 'guideline_version':
            gl = [f for f in res.facts if f['predicate'] == 'governed_by']
            if gl:
                facts = gl
                lines.append(f"指南版本查询（基准日：{as_of or '未指定'}）：")
                for f in gl:
                    lines.append(
                        f"  - {f['subject_zh']} 适用 v{f.get('guideline_version')}「{f.get('guideline_title')}」"
                        f"（生效 {f.get('g_from') or '未标注'} 至 {f.get('g_to') or '现行'}，"
                        f"时效={f['effective_status']}，出处={f['source_name']}，"
                        f"{'演示合成，非官方指南' if f['is_demo'] else '权威出处'}）"
                    )
            else:
                warnings.append('未检出与基准日匹配的现行指南版本；不推断未载明条款。')
        elif intent == 'nutrient_query':
            nf = [f for f in facts if f['predicate'] == 'contains_nutrient']
            if nf:
                facts = nf
                lines.append('营养成分查询（每条均附权威出处与可信度）：')
                for f in nf:
                    lines.append(
                        f"  - {f['subject_zh']} → {f['object_zh']}: {f['object_value']} "
                        f"| 出处={f['source_name']} (tier={f['trust_tier']}, score={f['trust_score']}, "
                        f"版本={f['citation']['version']}, 时效={f['effective_status']})"
                    )
                # 多证据交叉印证提示
                groups: dict[tuple[str, str], set[str]] = {}
                for f in nf:
                    groups.setdefault((f['subject_zh'], f['object_zh']), set()).add(f['citation']['evidence_id'])
                multi = [k for k, v in groups.items() if len(v) > 1]
                if multi:
                    lines.append('  多证据交叉印证：' + '、'.join(f'{a}/{b}' for a, b in multi))
            else:
                warnings.append('未检出带证据的营养成分事实；不编造数值。')
        elif res.foodon and not res.entities:
            lines.append('FoodOn 标准类查询：')
            for f in res.foodon:
                lines.append(f"  - {f['foodon_id']} -> {f['label']} | parents={f['parents_json']}")
                lines.append('  - 出处：FoodOn foodon-base.owl (CC-BY-4.0, release 2026-09-20)')
        elif res.entities:
            lines.append('实体链接与知识摘要：')
            for e in res.entities[:5]:
                lines.append(
                    f"  - {e['name_zh'] or e['name']} ({e['entity_id']}, {e['kind']})"
                    + (f" -> {e['foodon_id']} [{e['foodon_label']}]" if e.get('foodon_id') else '')
                )
            primary = [e['entity_id'] for e in res.entities if e['kind'] == 'Food'] or [e['entity_id'] for e in res.entities]
            primary_facts = self.retriever.search_triplets(entity_ids=primary, policy=policy)
            for f in primary_facts[:10]:
                lines.append(
                    f"  - {f['subject_zh']} -[{f['predicate']}]-> {f['object_zh'] or f['object_value']} "
                    f"{f['object_value'] or ''} | 出处={f['source_name']} (tier={f['trust_tier']}, "
                    f"时效={f['effective_status']})".rstrip()
                )
            if primary_facts:
                facts = primary_facts
        else:
            warnings.append('未检索到可核验的实体或证据；不编造答案。')

        if res.ambiguous:
            lines.append('歧义隔离提示（不进入主图）：')
            for a in res.ambiguous:
                lines.append(f"  - {a['raw_subject']} -> {a['raw_object']} | 原因={a['reason']}")
        if include_demo and any(f['is_demo'] for f in facts):
            warnings.append('回答包含演示合成/教学示例数据，仅用于教学演示，不得用于监管或企业合规决策。')

        # 出处集合去重
        citations: list[dict[str, Any]] = []
        seen: set[str] = set()
        for f in facts:
            c = f['citation']
            if c['evidence_id'] not in seen:
                seen.add(c['evidence_id'])
                citations.append(c)
        if intent == 'evidence_stats' and res.stats:
            c = self.retriever.dataset_manifest_citation()
            if c['evidence_id'] not in seen:
                citations.append(c)
        if intent == 'demo_query':
            for row in self.retriever.conn.execute(
                "SELECT evidence_id,source_name,citation,url,checksum,trust_tier,version FROM evidence WHERE source_type='demo_synthetic'"
            ):
                if row['evidence_id'] not in seen:
                    citations.append({
                        'evidence_id': row['evidence_id'],
                        'source_type': 'demo_synthetic',
                        'source_name': row['source_name'],
                        'citation': row['citation'],
                        'url': row['url'],
                        'checksum': row['checksum'],
                        'trust_tier': row['trust_tier'],
                        'trust_score': 0.0,
                        'version': row['version'],
                        'effective_from': None,
                        'effective_to': None,
                        'effective_status': '未标注时效',
                        'expired': False,
                        'is_demo': True,
                    })
        if res.foodon and not citations:
            citations.append({
                'evidence_id': 'EV_FOODON',
                'source_type': 'ontology',
                'source_name': 'FoodOn foodon-base.owl',
                'citation': 'FoodOn release 2026-09-20 (CC-BY-4.0)',
                'url': 'http://purl.obolibrary.org/obo/foodon.owl',
                'checksum': None,
                'trust_tier': 1,
                'trust_score': 1.0,
                'version': '2026-09-20',
                'effective_from': None,
                'effective_to': None,
                'effective_status': '未标注时效',
                'expired': False,
                'is_demo': False,
            })

        # 红线校验（建设方案第八节）
        traceable = all(bool(c.get('source_name') and (c.get('citation') or c.get('url') or c.get('checksum'))) for c in citations)
        if not citations:
            refusal_reasons.append('回答无权威出处（红线 4）')
        if not traceable:
            refusal_reasons.append('存在无法回溯到原文/校验值的出处')
        expired_hits = [c for c in citations if c['expired']]
        if purpose == 'compliance' and expired_hits:
            refusal_reasons.append('命中历史版本且用于合规决策（红线 4）')
        if purpose == 'compliance' and any(c['is_demo'] for c in citations):
            refusal_reasons.append('命中演示合成数据且用于合规决策（红线 4）')

        if not citations and res.ambiguous:
            status = 'ANSWERED'
            answer_text = '\n'.join(lines)
        elif not citations:
            status = 'REFUSED'
            answer_text = '回答无权威出处，未找到可溯源证据，按红线要求拒绝给出结论。'
        elif refusal_reasons:
            status = 'REFUSED'
            answer_text = '\n'.join(lines) + '\n\n【合规拒绝】' + '；'.join(refusal_reasons)
        elif expired_hits:
            status = 'PARTIAL'
            answer_text = '\n'.join(lines) + '\n\n【时效提示】结果含历史版本，仅用于追溯/对比，现行结论请核对生效版本。'
        else:
            status = 'ANSWERED'
            answer_text = '\n'.join(lines) if lines else '未检出可核验的事实。'

        audit_rec = {
            'question': question,
            'intent': intent,
            'status': status,
            'purpose': purpose,
            'answer': answer_text,
            'retrieval_scope': res.scope,
            'citation_ids': [c['evidence_id'] for c in citations],
            'hit_versions': sorted({str(c['version']) for c in citations if c.get('version')}),
            'expired_hit_count': len(expired_hits),
            'ambiguous_count': len(res.ambiguous),
            'traceable': traceable,
            'decision_usable': bool(citations) and not refusal_reasons and status != 'REFUSED'
                              and not any(c.get('is_demo') for c in citations),
            'refusal_reasons': refusal_reasons,
            'warnings': warnings,
            'policy_version': POLICY_VERSION,
        }
        if write_audit:
            audit_rec = self.audit.append(audit_rec)
        return Answer(
            question=question,
            answer=answer_text,
            intent=intent,
            citations=citations,
            warnings=warnings,
            status=status,
            decision_usable=bool(audit_rec['decision_usable']),
            refusal_reasons=refusal_reasons,
            audit=audit_rec,
            retrieval=res,
        )
