"""M2 语料适配器单元测试：授权分级、现行版本、四要素输出、脱敏边界。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))

from m2.corpus_adapter import CorpusAdapter, CorpusPolicy


class CorpusAdapterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = CorpusAdapter()

    def test_a_current_and_four_elements(self) -> None:
        items = self.adapter.search('食品生产经营者', CorpusPolicy(as_of='2026-12-27'))
        self.assertEqual(len(items), 1)
        it = items[0]
        for key in ('答案片段', '权威出处', '现行状态', '适用范围'):
            self.assertIn(key, it)
        self.assertEqual(it['权威出处']['slice_sha256'], 'a' * 64)
        self.assertEqual(it['现行状态']['validity_status'], '现行')
        c = self.adapter.to_citation(it)
        self.assertEqual(c['checksum'], 'a' * 64)
        self.assertEqual(c['trust_tier'], 1)

    def test_b_catalog_only_no_fulltext(self) -> None:
        items = self.adapter.search('SYN-GB-0000', CorpusPolicy(as_of='2026-12-27'))
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]['适用范围']['不含全文'])
        self.assertEqual(items[0]['权威出处']['slice_version'], 'W05-v1.0-20261227')

    def test_pending_standard_not_current(self) -> None:
        items = self.adapter.search('SYN-GB-9999', CorpusPolicy(as_of='2026-12-27'))
        self.assertEqual(items, [])
        row = next(r for r in self.adapter.slices if r['slice_id'] == 'DEMO-SLICE-B02')
        ok, status = CorpusAdapter.is_current(row, '2026-12-27')
        self.assertFalse(ok)
        self.assertEqual(status, '已发布待实施')

    def test_c_requires_authorized_domain(self) -> None:
        self.assertEqual(self.adapter.search('处罚文书', CorpusPolicy(as_of='2026-12-27')), [])
        items = self.adapter.search('处罚文书', CorpusPolicy(
            as_of='2026-12-27', allowed_levels=('A', 'B', 'C'), authorized_domain=True))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['适用范围']['auth_level'], 'C')

    def test_d_and_unclean_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'slices.jsonl'
            rows = [
                dict(self.adapter.slices[0], slice_id='DEMO-D', auth_level='D'),
                dict(self.adapter.slices[0], slice_id='DEMO-UNCLEAN', clean_check='REVIEW'),
            ]
            p.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n', encoding='utf-8')
            a = CorpusAdapter(p)
            self.assertEqual(a.search('食品生产经营者', CorpusPolicy(as_of='2026-12-27')), [])


if __name__ == '__main__':
    unittest.main()
