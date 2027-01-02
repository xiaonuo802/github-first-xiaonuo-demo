"""M2 审计日志：只追加 JSONL + SHA-256 哈希链，支撑来源可查与责任可追。

依据：建设方案第六节「应用可审计」与 TC609-6-2025-01 存证审计要求。
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AUDIT_LOG = ROOT / 'm2' / 'logs' / 'audit.jsonl'


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def stable_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


class AuditLog:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else DEFAULT_AUDIT_LOG
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.prev_hash = self._last_hash()

    def _last_hash(self) -> str:
        if not self.path.exists():
            return ''
        last = ''
        with self.path.open('r', encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        last = json.loads(line).get('record_hash', '')
                    except json.JSONDecodeError:
                        continue
        return last

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        rec = dict(record)
        rec.setdefault('timestamp', datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds'))
        rec.setdefault('caller', os.environ.get('M2_CALLER', 'local-cli'))
        rec.setdefault('policy_version', 'M2-v1.0')
        rec['answer_sha256'] = sha256_text(str(rec.get('answer', '')))
        payload = stable_json({k: v for k, v in rec.items() if k not in ('prev_hash', 'record_hash', 'seq')})
        rec['prev_hash'] = self.prev_hash
        rec['record_hash'] = sha256_text(self.prev_hash + payload)
        with self.path.open('a', encoding='utf-8', newline='\n') as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
        self.prev_hash = rec['record_hash']
        return rec

    def verify(self) -> tuple[int, list[str]]:
        """校验哈希链完整性，返回 (记录数, 错误列表)。"""
        errors: list[str] = []
        prev = ''
        count = 0
        if not self.path.exists():
            return 0, errors
        with self.path.open('r', encoding='utf-8') as fh:
            for idx, line in enumerate(fh, 1):
                line = line.strip()
                if not line:
                    continue
                count += 1
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError as exc:
                    errors.append(f'line {idx}: invalid JSON ({exc})')
                    continue
                if rec.get('prev_hash') != prev:
                    errors.append(f'line {idx}: prev_hash mismatch')
                payload = stable_json({k: v for k, v in rec.items() if k not in ('prev_hash', 'record_hash', 'seq')})
                expected = sha256_text(prev + payload)
                if rec.get('record_hash') != expected:
                    errors.append(f'line {idx}: record_hash mismatch')
                prev = rec.get('record_hash', '')
        return count, errors
