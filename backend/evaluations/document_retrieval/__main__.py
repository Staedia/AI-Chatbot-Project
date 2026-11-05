"""Evidence-only evaluation: no app settings, dotenv, provider or model imports."""
import argparse
import hashlib
import json
import statistics
from pathlib import Path
from unittest.mock import patch

from backend.knowledge import KnowledgeStore, DEFAULT_PATH
from backend.pipeline import retrieve, evidence_message
from backend.evaluations.document_retrieval.baseline_documents import select_documents as baseline

ROOT = Path(__file__).parent
FIXTURES = {'forma': DEFAULT_PATH,
            'electronics': ROOT.parents[1] / 'experiments/fixtures/electronics.json',
            'courses': ROOT.parents[1] / 'experiments/fixtures/courses.json'}


def evaluate(cases):
    rows = []
    for case in cases:
        entries = KnowledgeStore(FIXTURES[case['fixture']]).list()
        by_id = {e.id: e for e in entries}
        expected, allowed = set(case['expected']), set(case['allowed'])
        assert expected <= allowed <= by_id.keys(), case['id']
        for arm in ('baseline', 'candidate'):
            if arm == 'baseline':
                # Scoped, sequential offline injection. The actual orchestration is
                # identical; only the frozen document selector differs.
                with patch('backend.pipeline.select_documents', baseline):
                    result = retrieve(entries, case['question'], [])
            else:
                result = retrieve(entries, case['question'], [])
            selected = {e.id for e in result.entries}
            documents = {e.id for e in result.entries if e.category != 'product'}
            expected_docs = {id for id in expected if by_id[id].category != 'product'}
            payload = evidence_message(result)['content']
            rows.append({'id': case['id'], 'fixture': case['fixture'], 'split': case['split'],
                'arm': arm, 'question': case['question'], 'expected': sorted(expected),
                'selected': sorted(selected), 'missing': sorted(expected - selected),
                'document_hits': len(expected_docs & documents), 'expected_documents': len(expected_docs),
                'returned_documents': len(documents), 'irrelevant_documents': sorted(documents - allowed),
                'combined_hits': len(expected & selected), 'expected_entries': len(expected),
                'context_characters': len(payload), 'context_utf8_bytes': len(payload.encode('utf-8')),
                'record_characters': sum(len(e.model_dump_json()) for e in result.entries),
                'truncated': result.truncated, 'reason': result.reason})
    return rows


def summarize(rows):
    summary = []
    for split in sorted({r['split'] for r in rows}):
        for arm in ('baseline', 'candidate'):
            group = [r for r in rows if r['arm'] == arm and r['split'] == split]
            expected = sum(r['expected_documents'] for r in group)
            returned = sum(r['returned_documents'] for r in group)
            combined = sum(r['expected_entries'] for r in group)
            irrelevant = sum(len(r['irrelevant_documents']) for r in group)
            summary.append({'split': split, 'arm': arm, 'cases': len(group),
                'document_recall': sum(r['document_hits'] for r in group) / expected if expected else None,
                'combined_evidence_recall': sum(r['combined_hits'] for r in group) / combined if combined else None,
                'irrelevant_documents': irrelevant, 'returned_documents': returned,
                'irrelevant_document_fraction': irrelevant / returned if returned else 0,
                'mean_context_characters': round(statistics.mean(r['context_characters'] for r in group), 1),
                'max_context_characters': max(r['context_characters'] for r in group),
                'mean_context_utf8_bytes': round(statistics.mean(r['context_utf8_bytes'] for r in group), 1)})
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', choices=['development', 'reserved', 'all'], default='development')
    parser.add_argument('--output', type=Path, default=Path('.qa/document-retrieval/results.json'))
    args = parser.parse_args(argv)
    cases = json.loads((ROOT / 'cases.json').read_text())
    rows = evaluate([c for c in cases if args.split == 'all' or c['split'] == args.split])
    artifact = {'evaluation': 'offline_evidence_only', 'model_calls': 0,
        'case_sha256': hashlib.sha256((ROOT / 'cases.json').read_bytes()).hexdigest(),
        'baseline_selector_sha256': hashlib.sha256((ROOT / 'baseline_documents.py').read_bytes()).hexdigest(),
        'fixture_sha256': {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in FIXTURES.items()},
        'limitations': ['Expected IDs are independently annotated, not inferred from either selector.',
            'Reserved paraphrases were written before evaluation; they are a small authored set, not blind external data.',
            'Recall and irrelevance are evidence labels, not answer-quality scores.',
            'Context size is serialized evidence including metadata, not total prompt tokens.'],
        'summary': summarize(rows), 'rows': rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(artifact['summary'], indent=2))
    print('Evidence report:', args.output)


if __name__ == '__main__':
    main()
