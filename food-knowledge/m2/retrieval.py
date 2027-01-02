"""M2 混合检索器：实体链接 + 图谱遍历 + 关键词检索 + 版本/授权过滤。

只读访问 SQLite，不修改原始知识库；所有返回事实均携带 evidence_id 与时效状态。
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / 'data' / 'db' / 'food_kg.sqlite'

# 红线 1：来源/授权/权属不清的语料不接入。这里仅允许知识库内已登记的证据类型。
DEFAULT_ALLOWED_SOURCE_TYPES = ('ontology', 'dataset', 'guideline', 'literature', 'manual')
DEMO_SOURCE_TYPES = ('demo_synthetic',)
POLICY_VERSION = 'M2-v1.0'
DATASET_MANIFEST_ID = 'DB_MANIFEST'
PREFIX_STOPWORDS = set('的了和与及或在有是对把被从按请问查看含每个种中上下的为以到给')
FOOD_SUFFIX_CHARS = set('汁片干粉酱饼汤酒糖茶派卷粥饭菜糕肉奶')


@dataclass
class RetrievalPolicy:
    as_of: str | None = None                       # YYYY-MM-DD，用于法规/指南时效判定
    allowed_source_types: tuple[str, ...] = DEFAULT_ALLOWED_SOURCE_TYPES
    include_demo: bool = False                     # 演示合成数据默认不进入事实回答
    min_trust_tier: int | None = None              # 1 最高，5 最低
    max_facts: int = 50
    caller: str = 'local-cli'


@dataclass
class RetrievalResult:
    question: str
    policy: RetrievalPolicy
    entities: list[dict[str, Any]] = field(default_factory=list)
    foodon: list[dict[str, Any]] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)
    chunks: list[dict[str, Any]] = field(default_factory=list)
    ambiguous: list[dict[str, Any]] = field(default_factory=list)
    stats: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    scope: dict[str, Any] = field(default_factory=dict)


def _effective_status(effective_from: str | None, effective_to: str | None, as_of: str | None) -> tuple[str, bool]:
    """返回 (时效状态, 是否过期)。无时效字段视为未标注时效，不冒充现行。"""
    if not as_of:
        return ('未指定基准日', False)
    if effective_from and as_of < effective_from:
        return ('未生效', False)
    if effective_to and as_of > effective_to:
        return ('历史版本', True)
    if effective_from or effective_to:
        return ('现行', False)
    return ('未标注时效', False)


class HybridRetriever:
    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB
        if not self.db_path.exists():
            raise FileNotFoundError(f'知识库不存在：{self.db_path}')
        self.conn = sqlite3.connect(self.db_path.as_uri() + '?mode=ro', uri=True)
        self.conn.row_factory = sqlite3.Row
        self._terms: list[tuple[str, str, str]] = []
        self._build_term_index()

    def _build_term_index(self) -> None:
        """建立术语->实体索引，供最长匹配扫描（避免中文分词依赖）。"""
        terms: set[tuple[str, str, str]] = set()
        for r in self.conn.execute('SELECT entity_id,name_zh,name,aliases_json FROM entity'):
            for value in (r['name_zh'], r['name']):
                if value:
                    terms.add((str(value), r['entity_id'], 'name'))
            try:
                for a in json.loads(r['aliases_json'] or '[]'):
                    if a:
                        terms.add((str(a), r['entity_id'], 'alias'))
            except json.JSONDecodeError:
                pass
        for r in self.conn.execute("SELECT foodon_id,label,synonyms_json FROM foodon_class WHERE in_subset=1 OR foodon_id IN (SELECT foodon_id FROM entity WHERE foodon_id IS NOT NULL)"):
            if r['label']:
                terms.add((str(r['label']), r['foodon_id'], 'foodon_label'))
            try:
                for s in json.loads(r['synonyms_json'] or '[]'):
                    if s:
                        terms.add((str(s), r['foodon_id'], 'foodon_synonym'))
            except json.JSONDecodeError:
                pass
        self._terms = sorted(terms, key=lambda x: -len(x[0]))

    def find_mentioned_entities(self, text: str) -> list[dict[str, Any]]:
        """按最长匹配找出问题中出现的所有实体/别名。"""
        found: dict[str, dict[str, Any]] = {}
        for term, entity_id, match_type in self._terms:
            idx = text.find(term)
            if idx < 0 or entity_id in found:
                continue
            prev = text[idx - 1] if idx > 0 else ''
            nxt = text[idx + len(term)] if idx + len(term) < len(text) else ''
            # 不把「火星苹果」这类未登记复合词误链接到「苹果」，也不把「苹果汁」误当「苹果」
            if prev and '\u4e00' <= prev <= '\u9fff' and prev not in PREFIX_STOPWORDS:
                continue
            if match_type.startswith('foodon') and nxt and '\u4e00' <= nxt <= '\u9fff' and nxt not in PREFIX_STOPWORDS:
                continue
            if nxt in FOOD_SUFFIX_CHARS:
                continue
            found[entity_id] = {'term': term, 'entity_id': entity_id, 'match_type': match_type}
        out: list[dict[str, Any]] = []
        for eid, hit in found.items():
            rows = self.link_entity(hit['term'])
            for r in rows:
                if r['entity_id'] == eid:
                    d = dict(r)
                    d['match_type'] = hit['match_type']
                    d['score'] = 1.0 if hit['match_type'] in ('name', 'alias') else 0.9
                    out.append(d)
                    break
        out.sort(key=lambda x: (-x['score'], -len(x.get('term', '')), x['entity_id']))
        return out

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> 'HybridRetriever':
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ---- 1) 标准类与别名链接 -------------------------------------------------
    def lookup_foodon(self, term: str) -> list[dict[str, Any]]:
        t = term.strip()
        if not t:
            return []
        rows = self.conn.execute(
            'SELECT foodon_id,label,definition,parents_json,synonyms_json,iri,in_subset '
            'FROM foodon_class WHERE foodon_id=? OR lower(label)=lower(?) LIMIT 5',
            (t, t),
        ).fetchall()
        out = [dict(r) for r in rows]
        if out:
            return out
        # 仅在小规模同义标签中做精确匹配，避免全表模糊扫描 29,255 行
        like = f'%"{t}"%'
        for r in self.conn.execute(
            'SELECT foodon_id,label,definition,parents_json,synonyms_json,iri,in_subset '
            'FROM foodon_class WHERE synonyms_json LIKE ? LIMIT 10', (like,)
        ):
            d = dict(r)
            try:
                syns = json.loads(d['synonyms_json'] or '[]')
            except json.JSONDecodeError:
                syns = []
            if any(t.lower() == str(s).lower() for s in syns):
                out.append(d)
        return out

    def link_entity(self, term: str) -> list[dict[str, Any]]:
        t = term.strip()
        if not t:
            return []
        exact: list[dict[str, Any]] = []
        for r in self.conn.execute(
            'SELECT e.entity_id,e.kind,e.name,e.name_zh,e.foodon_id,e.aliases_json,'
            'f.label AS foodon_label FROM entity e '
            'LEFT JOIN foodon_class f ON f.foodon_id=e.foodon_id '
            'WHERE e.name_zh=? OR e.name=? OR e.entity_id=? OR e.foodon_id=? '
            'OR lower(e.name_zh)=lower(?) OR lower(e.name)=lower(?)',
            (t, t, t, t, t, t),
        ):
            d = dict(r)
            d['match_type'] = 'exact'
            d['score'] = 1.0
            exact.append(d)
        if exact:
            return exact
        like = f'%"{t}"%'
        for r in self.conn.execute(
            'SELECT e.entity_id,e.kind,e.name,e.name_zh,e.foodon_id,e.aliases_json,'
            'f.label AS foodon_label FROM entity e '
            'LEFT JOIN foodon_class f ON f.foodon_id=e.foodon_id '
            'WHERE e.aliases_json LIKE ? OR lower(f.label)=lower(?)',
            (like, t.lower()),
        ):
            d = dict(r)
            try:
                aliases = json.loads(d['aliases_json'] or '[]')
            except json.JSONDecodeError:
                aliases = []
            is_exact_alias = any(t.lower() == str(a).lower() for a in aliases) or (
                (d.get('foodon_label') or '').lower() == t.lower()
            )
            d['match_type'] = 'alias' if is_exact_alias else 'substring'
            d['score'] = 0.9 if is_exact_alias else 0.6
            exact.append(d)
        # 去重并排序
        seen: set[str] = set()
        uniq: list[dict[str, Any]] = []
        for d in sorted(exact, key=lambda x: (-x['score'], x['entity_id'])):
            if d['entity_id'] not in seen:
                seen.add(d['entity_id'])
                uniq.append(d)
        return uniq

    # ---- 2) 关键词/证据全文检索（混合检索的词汇通道） --------------------------
    def keyword_search(self, query: str, policy: RetrievalPolicy, limit: int = 20) -> list[dict[str, Any]]:
        terms = [x for x in re.split(r'[\s,，。？?；;：:、/()（）]+', query) if len(x) >= 2]
        if not terms:
            return []
        hits: dict[int, dict[str, Any]] = {}
        for term in terms:
            like = f'%{term}%'
            sql = (
                'SELECT t.triplet_id,t.subject_id,t.predicate,t.object_id,t.object_value,'
                't.amount,t.unit,t.version AS triplet_version,t.trust_score,t.evidence_id,'
                's.name_zh AS subject_zh,o.name_zh AS object_zh,'
                'e.source_type,e.source_name,e.citation,e.url,e.checksum,e.trust_tier,'
                'e.version AS evidence_version,e.effective_from,e.effective_to,'
                'g.guideline_id,g.title AS guideline_title,g.version AS guideline_version,'
                'g.effective_from AS g_from,g.effective_to AS g_to,g.issuer'
                ' FROM triplet t'
                ' JOIN entity s ON s.entity_id=t.subject_id'
                ' LEFT JOIN entity o ON o.entity_id=t.object_id'
                ' JOIN evidence e ON e.evidence_id=t.evidence_id'
                ' LEFT JOIN guideline g ON g.guideline_id=e.guideline_id'
                ' WHERE (s.name_zh LIKE ? OR s.name LIKE ? OR s.aliases_json LIKE ?'
                '        OR o.name_zh LIKE ? OR o.name LIKE ?'
                '        OR e.source_name LIKE ? OR e.citation LIKE ?'
                '        OR g.title LIKE ? OR t.object_value LIKE ?)'
            )
            for r in self.conn.execute(sql, (like,) * 9):
                d = dict(r)
                d['score'] = d.get('score', 0) + 1
                hits[d['triplet_id']] = d
        return self._apply_policy(list(hits.values()), policy)[:limit]

    # ---- 3) 图谱事实遍历（带证据、版本、时效、信任过滤） ----------------------
    def search_triplets(
        self,
        entity_ids: list[str] | None = None,
        predicates: list[str] | None = None,
        policy: RetrievalPolicy | None = None,
    ) -> list[dict[str, Any]]:
        policy = policy or RetrievalPolicy()
        sql = (
            'SELECT t.triplet_id,t.subject_id,t.predicate,t.object_id,t.object_value,'
            't.amount,t.unit,t.version AS triplet_version,t.trust_score,t.evidence_id,'
            's.name_zh AS subject_zh,s.name AS subject_en,'
            'o.name_zh AS object_zh,o.name AS object_en,'
            'e.source_type,e.source_name,e.citation,e.url,e.checksum,e.trust_tier,'
            'e.version AS evidence_version,e.effective_from,e.effective_to,'
            'g.guideline_id,g.title AS guideline_title,g.version AS guideline_version,'
            'g.effective_from AS g_from,g.effective_to AS g_to,g.issuer,g.source_url'
            ' FROM triplet t'
            ' JOIN entity s ON s.entity_id=t.subject_id'
            ' LEFT JOIN entity o ON o.entity_id=t.object_id'
            ' JOIN evidence e ON e.evidence_id=t.evidence_id'
            ' LEFT JOIN guideline g ON g.guideline_id=e.guideline_id'
            ' WHERE 1=1'
        )
        params: list[Any] = []
        if entity_ids:
            ph = ','.join('?' for _ in entity_ids)
            sql += f' AND t.subject_id IN ({ph})'
            params.extend(entity_ids)
        if predicates:
            ph = ','.join('?' for _ in predicates)
            sql += f' AND t.predicate IN ({ph})'
            params.extend(predicates)
        rows = [dict(r) for r in self.conn.execute(sql, params)]
        return self._apply_policy(rows, policy)

    def _apply_policy(self, rows: list[dict[str, Any]], policy: RetrievalPolicy) -> list[dict[str, Any]]:
        allowed = set(policy.allowed_source_types) | (set(DEMO_SOURCE_TYPES) if policy.include_demo else set())
        out: list[dict[str, Any]] = []
        for d in rows:
            if d['source_type'] not in allowed:
                continue
            if policy.min_trust_tier is not None and d['trust_tier'] > policy.min_trust_tier:
                continue
            g_from = d.get('g_from') or d.get('effective_from')
            g_to = d.get('g_to') or d.get('effective_to')
            status, expired = _effective_status(g_from, g_to, policy.as_of)
            d['effective_status'] = status
            d['expired'] = expired
            is_demo_guideline = '[DEMO]' in str(d.get('source_name') or '') or '[DEMO]' in str(d.get('guideline_title') or '')
            d['is_demo'] = d['source_type'] in DEMO_SOURCE_TYPES or is_demo_guideline
            if policy.as_of and status in ('历史版本', '未生效'):
                continue  # 标准时效规则：基准日下只返回现行或未标注时效条目
            d['citation'] = {
                'evidence_id': d['evidence_id'],
                'source_type': d['source_type'],
                'source_name': d['source_name'],
                'citation': d['citation'],
                'url': d['url'] or d.get('source_url'),
                'checksum': d['checksum'],
                'trust_tier': d['trust_tier'],
                'trust_score': d['trust_score'],
                'version': d.get('guideline_version') or d.get('evidence_version') or d.get('triplet_version'),
                'effective_from': g_from,
                'effective_to': g_to,
                'effective_status': status,
                'expired': expired,
                'is_demo': d['is_demo'],
            }
            out.append(d)
        out.sort(key=lambda x: (x['is_demo'], x['expired'], x['trust_tier'], -x['trust_score'], x['subject_id']))
        return out[: policy.max_facts]

    # ---- 4) 歧义隔离区、证据统计 ---------------------------------------------
    def get_ambiguous(self, term: str | None = None) -> list[dict[str, Any]]:
        if term:
            rows = self.conn.execute(
                'SELECT raw_subject,raw_object,predicate,evidence_id,reason FROM ambiguous_observation'
            )
            return [dict(r) for r in rows if r['raw_subject'] in term or r['raw_object'] in term]
        else:
            rows = self.conn.execute(
                'SELECT raw_subject,raw_object,predicate,evidence_id,reason FROM ambiguous_observation'
            )
        return [dict(r) for r in rows]

    def evidence_stats(self) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                'SELECT e.source_type, COUNT(DISTINCT e.evidence_id) AS evidence_count, '
                'COUNT(t.triplet_id) AS triplet_count '
                'FROM evidence e LEFT JOIN triplet t ON t.evidence_id=e.evidence_id '
                'GROUP BY e.source_type ORDER BY triplet_count DESC'
            )
        ]

    # ---- 5) 统一检索入口 -----------------------------------------------------
    def retrieve(self, question: str, policy: RetrievalPolicy | None = None) -> RetrievalResult:
        policy = policy or RetrievalPolicy()
        res = RetrievalResult(question=question, policy=policy)
        res.scope = {
            'db': str(self.db_path.name),
            'as_of': policy.as_of,
            'allowed_source_types': list(policy.allowed_source_types),
            'include_demo': policy.include_demo,
            'min_trust_tier': policy.min_trust_tier,
            'policy_version': POLICY_VERSION,
        }
        # 歧义隔离优先：命中隔离区即不进入主图检索
        res.ambiguous = self.get_ambiguous(question)
        if res.ambiguous:
            res.warnings.append('命中歧义隔离区：相关观测不进入主图，不作为事实回答。')
            return res
        # 标准类 ID / 标签链接
        for token in re.findall(r'FOODON_\d+', question, flags=re.I):
            res.foodon.extend(self.lookup_foodon(token))
        res.entities = self.find_mentioned_entities(question)
        food_ids = [e['entity_id'] for e in res.entities if e['kind'] == 'Food']
        nutrient_ids = [e['entity_id'] for e in res.entities if e['kind'] == 'Nutrient']
        if food_ids:
            res.facts = self.search_triplets(entity_ids=food_ids, policy=policy)
            if nutrient_ids:
                extra = self.search_triplets(entity_ids=food_ids, predicates=['contains_nutrient'], policy=policy)
                res.facts = [f for f in (res.facts + extra) if
                             f['object_id'] in nutrient_ids or
                             f['predicate'] != 'contains_nutrient']
                uniq: dict[int, dict[str, Any]] = {}
                for f in res.facts:
                    uniq[f['triplet_id']] = f
                res.facts = list(uniq.values())
        if not res.facts:
            kw = self.keyword_search(question, policy)
            if kw:
                res.facts = kw
        if any(k in question for k in ('统计', '证据数', '来源类型')):
            res.stats = self.evidence_stats()
        if policy.as_of:
            expired = [f for f in res.facts if f['expired']]
            if expired:
                res.warnings.append(f'已按基准日 {policy.as_of} 排除/标记 {len(expired)} 条历史版本证据。')
        return res

    def dataset_manifest_citation(self) -> dict[str, Any]:
        import hashlib
        h = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        return {
            'evidence_id': DATASET_MANIFEST_ID,
            'source_type': 'dataset',
            'source_name': f'{self.db_path.name} · 证据表统计',
            'citation': 'SQLite evidence/triplet 表汇总统计（只读查询）',
            'url': None,
            'checksum': h,
            'trust_tier': 1,
            'trust_score': 1.0,
            'version': 'M1-2026-12-31',
            'effective_from': None,
            'effective_to': None,
            'effective_status': '未标注时效',
            'expired': False,
            'is_demo': False,
        }
