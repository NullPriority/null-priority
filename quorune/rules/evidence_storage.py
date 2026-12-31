from __future__ import annotations

"""Lossless JSON storage for the existing expanded evidence documents."""

from collections.abc import Mapping
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any


EVIDENCE_SHARD_FORMAT = 'sharded-v1'
DEFAULT_EVIDENCE_SHARD_COUNT = 5
_EVIDENCE_MANIFEST_FIELDS = frozenset({
    'format', 'document', 'declaration_count', 'shard_count', 'shards',
})
_EVIDENCE_SHARD_ENTRY_FIELDS = frozenset({'path', 'count', 'sha256'})


class EvidenceStorageError(ValueError):
    """An evidence storage envelope is malformed or ambiguous."""


def unpack_evidence_document(value):
    if not isinstance(value, Mapping):
        raise EvidenceStorageError('Evidence document must be an object')
    if 'storage_schema_version' not in value:
        return dict(value)
    version = value['storage_schema_version']
    fields = {'storage_schema_version', 'document', 'groups'}
    if version == 2:
        fields.add('test_ids')
    if type(version) is not int or version not in (1, 2) or set(value) != fields:
        raise EvidenceStorageError('Unsupported evidence storage envelope')

    test_ids = None
    referenced_test_ids = set()
    if version == 2:
        test_ids = value['test_ids']
        if (not isinstance(test_ids, list)
                or any(type(test_id) is not str for test_id in test_ids)
                or len(set(test_ids)) != len(test_ids)):
            raise EvidenceStorageError('Invalid evidence test identity table')
    document, groups = value['document'], value['groups']
    if (not isinstance(document, Mapping) or 'declarations' in document
            or 'storage_schema_version' in document or not isinstance(groups, list)):
        raise EvidenceStorageError('Invalid evidence document metadata or groups')
    rows = []
    for group in groups:
        if (not isinstance(group, Mapping) or set(group) != {'common', 'references'}
                or not isinstance(group['common'], Mapping)
                or {'evidence_class', 'test_id'} & set(group['common'])
                or not isinstance(group['references'], list) or not group['references']):
            raise EvidenceStorageError('Invalid evidence metadata group')
        # JSON scalar metadata is immutable. Copy independent flat arrays at
        # C speed; retain a defensive deep copy for any other metadata shape.
        scalars, arrays, nested = {}, {}, {}
        for key, item in group['common'].items():
            if item is None or type(item) in (str, int, float, bool):
                scalars[key] = item
            elif isinstance(item, list) and all(x is None or type(x) in (str, int, float, bool) for x in item):
                arrays[key] = item
            else:
                nested[key] = item
        for reference in group['references']:
            if (not isinstance(reference, list) or len(reference) != 3
                    or type(reference[0]) is not int or reference[0] < 0
                    or type(reference[1]) is not str):
                raise EvidenceStorageError('Invalid evidence reference')
            position, evidence_class, test = reference
            if test_ids is None:
                if type(test) is not str:
                    raise EvidenceStorageError('Invalid evidence test identity')
                test_id = test
            else:
                if type(test) is not int or not 0 <= test < len(test_ids):
                    raise EvidenceStorageError('Invalid evidence test identity reference')
                referenced_test_ids.add(test)
                test_id = test_ids[test]
            rows.append((position, {**scalars, **{key: list(item) for key, item in arrays.items()},
                **{key: deepcopy(item) for key, item in nested.items()},
                'evidence_class': evidence_class, 'test_id': test_id}))
    if test_ids is not None and len(referenced_test_ids) != len(test_ids):
        raise EvidenceStorageError('Evidence test identity table includes unreferenced entries')
    rows.sort(key=lambda row: row[0])
    if [position for position, _row in rows] != list(range(len(rows))):
        raise EvidenceStorageError('Evidence ordinals must be unique and contiguous')
    return {**deepcopy(dict(document)), 'declarations': [row for _position, row in rows]}


def pack_evidence_document(value):
    document = unpack_evidence_document(value)
    declarations = document.pop('declarations', None)
    if not isinstance(declarations, list):
        raise EvidenceStorageError('Evidence declarations must be a list')
    groups, positions = [], {}
    test_positions = {}
    for position, row in enumerate(declarations):
        if (not isinstance(row, Mapping) or type(row.get('evidence_class')) is not str
                or type(row.get('test_id')) is not str):
            raise EvidenceStorageError('Evidence declaration must include its class and test')
        common = {key: item for key, item in row.items()
            if key not in {'evidence_class', 'test_id'}}
        key = json.dumps(common, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        if key not in positions:
            positions[key] = len(groups)
            copied_common = {name: deepcopy(item) for name, item in common.items()}
            groups.append({'common': copied_common, 'references': []})
        test_index = test_positions.setdefault(row['test_id'], len(test_positions))
        groups[positions[key]]['references'].append([position, row['evidence_class'], test_index])
    return {'storage_schema_version': 2, 'document': document, 'groups': groups,
        'test_ids': list(test_positions)}


@lru_cache(maxsize=16)
def _expanded_evidence_text(text):
    """Cache only immutable, content-addressed storage expansion, never trust."""
    return json.dumps(unpack_evidence_document(json.loads(text)),
        ensure_ascii=False, separators=(',', ':'))


def _resolve_shard_path(manifest_path: Path, rel_path: Any) -> Path:
    if type(rel_path) is not str or not rel_path or '\\' in rel_path:
        raise EvidenceStorageError(f'Invalid evidence shard path: {rel_path!r}')
    posix = PurePosixPath(rel_path)
    if posix.is_absolute() or '..' in posix.parts or posix.parts != tuple(p for p in posix.parts if p and p != '.'):
        raise EvidenceStorageError(f'Unsafe evidence shard path: {rel_path!r}')
    base_dir = manifest_path.parent.resolve()
    resolved = (base_dir / Path(*posix.parts)).resolve()
    try:
        resolved.relative_to(base_dir)
    except ValueError as exc:
        raise EvidenceStorageError(f'Evidence shard path escapes manifest directory: {rel_path!r}') from exc
    return resolved


def _parse_evidence_manifest(manifest_bytes: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(manifest_bytes.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EvidenceStorageError(f'Malformed evidence manifest JSON: {exc}') from exc
    if not isinstance(manifest, Mapping):
        raise EvidenceStorageError('Evidence manifest must be a JSON object')
    if manifest.get('format') != EVIDENCE_SHARD_FORMAT:
        raise EvidenceStorageError(
            f'Unsupported evidence manifest format: expected {EVIDENCE_SHARD_FORMAT!r}, '
            f'got {manifest.get("format")!r}'
        )
    if set(manifest) != _EVIDENCE_MANIFEST_FIELDS:
        raise EvidenceStorageError('Invalid evidence manifest fields')
    document = manifest['document']
    if (not isinstance(document, Mapping) or 'declarations' in document
            or 'storage_schema_version' in document or 'format' in document):
        raise EvidenceStorageError('Invalid evidence manifest document metadata')
    declaration_count = manifest['declaration_count']
    shard_count = manifest['shard_count']
    shards = manifest['shards']
    if (type(declaration_count) is not int or declaration_count < 0
            or type(shard_count) is not int or shard_count < 0
            or not isinstance(shards, list) or len(shards) != shard_count):
        raise EvidenceStorageError('Invalid evidence manifest shard counts')
    seen_paths: set[str] = set()
    total = 0
    for entry in shards:
        if not isinstance(entry, Mapping) or set(entry) != _EVIDENCE_SHARD_ENTRY_FIELDS:
            raise EvidenceStorageError('Invalid evidence shard entry')
        rel_path = entry['path']
        count = entry['count']
        digest = entry['sha256']
        if type(rel_path) is not str or not rel_path or rel_path in seen_paths:
            raise EvidenceStorageError(f'Duplicate or invalid evidence shard path: {rel_path!r}')
        if type(count) is not int or count <= 0:
            raise EvidenceStorageError(f'Evidence shard {rel_path!r} must have positive count')
        if type(digest) is not str or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise EvidenceStorageError(f'Invalid sha256 digest for evidence shard {rel_path!r}')
        seen_paths.add(rel_path)
        total += count
    if total != declaration_count:
        raise EvidenceStorageError(
            f'Evidence manifest declaration_count {declaration_count} does not match shard sum {total}'
        )
    return dict(manifest)


def _read_evidence_bundle(path: str | Path) -> tuple[bytes, tuple[tuple[str, bytes], ...]]:
    manifest_path = Path(path)
    manifest_bytes = manifest_path.read_bytes()
    manifest = _parse_evidence_manifest(manifest_bytes)
    shard_entries: list[tuple[str, bytes]] = []
    for entry in manifest['shards']:
        rel_path = entry['path']
        shard_path = _resolve_shard_path(manifest_path, rel_path)
        if not shard_path.is_file():
            raise FileNotFoundError(f'Missing evidence shard: {shard_path}')
        shard_entries.append((rel_path, shard_path.read_bytes()))
    return manifest_bytes, tuple(shard_entries)


def _checked_shards(manifest, shard_entries):
    """Yield the exact same digest-checked UTF-8 bytes for both decoding paths."""
    expected_shards = manifest['shards']
    if len(shard_entries) != len(expected_shards):
        raise EvidenceStorageError('Evidence shard bundle count does not match manifest')
    for entry, (rel_path, raw_bytes) in zip(expected_shards, shard_entries):
        if rel_path != entry['path']:
            raise EvidenceStorageError(
                f'Evidence shard order mismatch: expected {entry["path"]!r}, got {rel_path!r}'
            )
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha != entry['sha256']:
            raise EvidenceStorageError(
                f'Evidence shard {rel_path!r} sha256 mismatch: expected {entry["sha256"]}, got {actual_sha}'
            )
        try:
            text = raw_bytes.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise EvidenceStorageError(f'Evidence shard {rel_path!r} is not valid UTF-8: {exc}') from exc
        yield entry, text


def _decode_evidence_bundle(
    manifest_bytes: bytes,
    shard_entries: tuple[tuple[str, bytes], ...],
    *,
    use_cache: bool = True,
) -> dict[str, Any]:
    manifest = _parse_evidence_manifest(manifest_bytes)
    declarations: list[Any] = []
    for entry, text in _checked_shards(manifest, shard_entries):
        rel_path = entry['path']
        if use_cache:
            shard_doc = json.loads(_expanded_evidence_text(text))
        else:
            shard_doc = unpack_evidence_document(json.loads(text))
        if not isinstance(shard_doc, dict) or set(shard_doc) != {'declarations'}:
            raise EvidenceStorageError(f'Evidence shard {rel_path!r} must contain only declarations')
        rows = shard_doc['declarations']
        if not isinstance(rows, list) or len(rows) != entry['count']:
            raise EvidenceStorageError(
                f'Evidence shard {rel_path!r} count mismatch: expected {entry["count"]}, '
                f'got {len(rows) if isinstance(rows, list) else type(rows).__name__}'
            )
        declarations.extend(rows)
    if len(declarations) != manifest['declaration_count']:
        raise EvidenceStorageError('Assembled evidence declaration count does not match manifest')
    return {**deepcopy(dict(manifest['document'])), 'declarations': declarations}


def read_evidence_document(path: str | Path) -> dict[str, Any]:
    manifest_bytes, shard_entries = _read_evidence_bundle(path)
    return _decode_evidence_bundle(manifest_bytes, shard_entries)


def render_evidence_shards(
    value: Mapping[str, Any],
    *,
    shard_dir_name: str,
    shard_count: int = DEFAULT_EVIDENCE_SHARD_COUNT,
) -> tuple[str, list[tuple[str, str]]]:
    if type(shard_count) is not int or shard_count < 1:
        raise EvidenceStorageError('shard_count must be a positive integer')
    document = unpack_evidence_document(value)
    declarations = document.pop('declarations', None)
    if not isinstance(declarations, list):
        raise EvidenceStorageError('Evidence declarations must be a list')
    if 'format' in document or 'storage_schema_version' in document:
        raise EvidenceStorageError('Evidence document metadata contains reserved storage fields')
    actual_shards = min(shard_count, len(declarations)) if declarations else 0
    shards_meta: list[dict[str, Any]] = []
    shard_files: list[tuple[str, str]] = []
    if actual_shards:
        q, r = divmod(len(declarations), actual_shards)
        start = 0
        for index in range(actual_shards):
            end = start + q + (1 if index < r else 0)
            chunk = declarations[start:end]
            shard_text = evidence_document_text({'declarations': chunk})
            rel_path = f'{shard_dir_name}/shard-{index:02d}.json'
            digest = hashlib.sha256(shard_text.encode('utf-8')).hexdigest()
            shards_meta.append({
                'count': len(chunk),
                'path': rel_path,
                'sha256': digest,
            })
            shard_files.append((rel_path, shard_text))
            start = end
    manifest = {
        'declaration_count': len(declarations),
        'document': document,
        'format': EVIDENCE_SHARD_FORMAT,
        'shard_count': actual_shards,
        'shards': shards_meta,
    }
    manifest_text = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + '\n'
    return manifest_text, shard_files


def write_evidence_document(
    path: str | Path,
    value: Mapping[str, Any],
    *,
    shard_count: int = DEFAULT_EVIDENCE_SHARD_COUNT,
) -> dict[str, Any]:
    manifest_path = Path(path)
    shard_dir_name = f'{manifest_path.stem}-shards'
    shard_dir = manifest_path.parent / shard_dir_name
    manifest_text, shard_files = render_evidence_shards(
        value, shard_dir_name=shard_dir_name, shard_count=shard_count,
    )
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    expected_names = set()
    if shard_files:
        shard_dir.mkdir(parents=True, exist_ok=True)
        for rel_path, shard_text in shard_files:
            shard_path = _resolve_shard_path(manifest_path, rel_path)
            shard_path.write_text(shard_text, encoding='utf-8', newline='\n')
            expected_names.add(shard_path.name)
    if shard_dir.is_dir():
        for existing in sorted(shard_dir.iterdir()):
            if existing.is_file() and existing.name not in expected_names:
                existing.unlink()
        if not expected_names:
            shard_dir.rmdir()
    manifest_path.write_text(manifest_text, encoding='utf-8', newline='\n')
    return json.loads(manifest_text)


def evidence_document_text(value):
    stored = pack_evidence_document(value)

    def encoded(item, *, pretty=False):
        return json.dumps(item, ensure_ascii=False, sort_keys=True,
            **({'indent': 2} if pretty else {'separators': (',', ':')}))

    # Keep one compact group per line so the packed evidence stays reviewable
    # without adding indentation to every reference.
    document = encoded(stored['document'], pretty=True).replace('\n', '\n  ')
    groups = ['    ' + encoded(group) for group in stored['groups']]
    body = '[\n' + ',\n'.join(groups) + '\n  ]' if groups else '[]'
    test_ids = encoded(stored['test_ids'], pretty=True).replace('\n', '\n  ')
    return ('{\n  "document": ' + document + ',\n  "groups": ' + body
        + ',\n  "storage_schema_version": ' + str(stored['storage_schema_version'])
        + ',\n  "test_ids": ' + test_ids + '\n}\n')
