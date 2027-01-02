"""M2 实验室语料适配器：按 A/B/C/D 授权级别与现行版本规则受控检索。

依据：
- 中国食品安全语料体系《授权链与现行版本清单》与 W03/W04/W05 阶段报告
- TC609-5-2025-01《高质量数据集 建设指南》第8章
- GB/T 48563-2026 元数据框架、TC609-6-2025-01 使用控制与存证审计

重要边界：本模块**不复制、不打包**实验室原始语料；仅在显式指定路径且授权放行时只读访问。
红线 1：来源、授权或权属不清的语料不接入、不标注、不挂牌；G1 授权准入未放行时不得启动 W06 全量试标。
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SAMPLE_SLICES = ROOT / 'm2' / 'samples' / 'lab_slice_sample.jsonl'

VALID_AUTH_LEVELS = ('A', 'B', 'C', 'D')
# 现行状态不得以发布年份判断：以实施日期已到且未被替代为准
NON_CURRENT_STATUSES = ('待实施', '已发布待实施', '已废止', '废止', '失效', '暂缓')


@dataclass
class CorpusPolicy:
    as_of: str | None = None                     # YYYY-MM-DD
    allowed_levels: tuple[str, ...] = ('A', 'B')
    authorized_domain: bool = False              # C 类仅在授权运营域内可用
    require_clean_check: bool = True
    max_results: int = 20


class CorpusAdapter:
    """只读加载 21 字段《切片库.jsonl》并提供受控检索。"""

    REQUIRED_FIELDS = (
        'slice_id', 'trial_id', 'category', 'auth_level', 'source_sample_id',
        'source_sha256', 'fragment_sha256', 'slice_type', 'section_path', 'slice_seq',
        'validity_status', 'effective_date', 'text', 'char_len', 'slice_sha256',
        'catalog_codes', 'key_codes', 'summary_candidate', 'tag_candidates',
        'slice_version', 'clean_check',
    )

    def __init__(self, slices_path: Path | str | None = None) -> None:
        self.slices_path = Path(slices_path) if slices_path else DEFAULT_SAMPLE_SLICES
        if not self.slices_path.exists():
            raise FileNotFoundError(f'切片库不存在：{self.slices_path}')
        self.slices: list[dict[str, Any]] = []
        with self.slices_path.open('r', encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                missing = [f for f in ('slice_id', 'auth_level', 'text', 'slice_sha256', 'validity_status') if f not in row]
                if missing:
                    raise ValueError(f'切片缺少必需字段 {missing}: {row.get("slice_id", "<unknown>")}')
                self.slices.append(row)

    @staticmethod
    def is_current(slice_row: dict[str, Any], as_of: str | None) -> tuple[bool, str]:
        """返回 (可作现行依据, 现行状态说明)。"""
        status = str(slice_row.get('validity_status') or '').strip()
        eff = str(slice_row.get('effective_date') or '').strip()
        if status in NON_CURRENT_STATUSES:
            return False, status
        if as_of and eff and eff > as_of:
            return False, '待实施（基准日未生效）'
        if status == '现行':
            return True, '现行'
        return (True, '现行') if not status else (False, status)

    def allowed(self, slice_row: dict[str, Any], policy: CorpusPolicy) -> tuple[bool, str]:
        level = str(slice_row.get('auth_level') or '').strip().upper()
        if level not in VALID_AUTH_LEVELS:
            return False, '授权级别未登记（D 类处置）'
        if level == 'D':
            return False, 'D 类禁止入库'
        if level not in policy.allowed_levels:
            return False, f'{level} 类未放行'
        if level == 'C' and not policy.authorized_domain:
            return False, 'C 类仅可在授权运营域「一授权一调用」，不得落原文或建镜像'
        if policy.require_clean_check and str(slice_row.get('clean_check') or '').upper() != 'PASS':
            return False, '清洗抽检未通过'
        ok, status = self.is_current(slice_row, policy.as_of)
        if not ok:
            return False, f'非现行版本（{status}），不得作为当前合规判定依据'
        return True, status

    def search(self, query: str, policy: CorpusPolicy | None = None) -> list[dict[str, Any]]:
        policy = policy or CorpusPolicy()
        terms = [t for t in re.split(r'[\s,，。？?；;：:、/()（）]+', query) if len(t) >= 2]
        if not terms:
            return []
        out: list[dict[str, Any]] = []
        for row in self.slices:
            ok, status = self.allowed(row, policy)
            if not ok:
                continue
            haystack = ' '.join(str(row.get(k) or '') for k in
                                ('text', 'section_path', 'summary_candidate', 'key_codes', 'catalog_codes', 'tag_candidates'))
            score = sum(1 for t in terms if t in haystack)
            if score <= 0:
                continue
            # 四要素：答案片段 + 权威出处 + 现行状态 + 适用范围
            out.append({
                '答案片段': row['text'],
                '权威出处': {
                    'source_sample_id': row.get('source_sample_id'),
                    'official_ref': row.get('official_ref'),
                    'source_sha256': row.get('source_sha256'),
                    'fragment_sha256': row.get('fragment_sha256'),
                    'slice_sha256': row.get('slice_sha256'),
                    'slice_version': row.get('slice_version'),
                    'section_path': row.get('section_path'),
                },
                '现行状态': {
                    'validity_status': status,
                    'effective_date': row.get('effective_date'),
                    'as_of': policy.as_of,
                },
                '适用范围': {
                    'auth_level': row.get('auth_level'),
                    'slice_type': row.get('slice_type'),
                    'catalog_codes': row.get('catalog_codes'),
                    'key_codes': row.get('key_codes'),
                    'category': row.get('category'),
                    '不含全文': row.get('slice_type') == '存目元数据切片' or row.get('auth_level') == 'B',
                },
                'score': score,
            })
        out.sort(key=lambda x: -x['score'])
        return out[: policy.max_results]

    def to_citation(self, item: dict[str, Any]) -> dict[str, Any]:
        """转换为 M2 AnswerBuilder 可用的统一出处结构。"""
        src = item['权威出处']
        scope = item['适用范围']
        status = item['现行状态']
        return {
            'evidence_id': str(src['slice_sha256'])[:32],
            'source_type': 'corpus_slice',
            'source_name': f"{scope['auth_level']} 类语料 · {src.get('source_sample_id') or src.get('official_ref') or '权威出处'}",
            'citation': item['答案片段'][:240] + ('…' if len(item['答案片段']) > 240 else ''),
            'url': src.get('official_ref'),
            'checksum': src.get('slice_sha256'),
            'trust_tier': 1 if scope['auth_level'] == 'A' else 2,
            'trust_score': 1.0 if scope['auth_level'] == 'A' else 0.8,
            'version': src.get('slice_version'),
            'effective_from': status.get('effective_date'),
            'effective_to': None,
            'effective_status': status.get('validity_status'),
            'expired': False,
            'is_demo': False,
        }


def load_index_csv(path: Path | str) -> list[dict[str, str]]:
    with Path(path).open('r', encoding='utf-8-sig', newline='') as fh:
        return list(csv.DictReader(fh))


def load_heldout_lab(path: Path | str) -> list[dict[str, Any]]:
    """读取实验室 30 题 held-out 集（仅用于受控评测，不进入训练/提示词调优）。"""
    return json.loads(Path(path).read_text(encoding='utf-8'))
