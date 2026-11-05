"""Local-only development CLI. No knowledge management HTTP endpoints exist."""
import argparse
import json
import sys
from pathlib import Path

from backend.knowledge import DEFAULT_PATH, Entry, KnowledgeStore, LexicalRetriever


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--file', type=Path, default=DEFAULT_PATH)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list')
    for command in ('add', 'edit'):
        sub.add_parser(command).add_argument('entry_file', type=Path)
    sub.add_parser('delete').add_argument('id')
    sub.add_parser('search').add_argument('question')
    args = parser.parse_args(argv)
    store = KnowledgeStore(args.file)
    try:
        if args.command == 'list':
            print(json.dumps([e.model_dump(mode='json') for e in store.list()], ensure_ascii=True, indent=2))
        elif args.command == 'search':
            print(LexicalRetriever(store).search(args.question, []).model_dump_json(indent=2))
        elif args.command == 'delete':
            store.delete(args.id)
            print('Entry deleted.')
        else:
            with args.entry_file.open('rb') as file:
                raw = file.read(8193)
            if len(raw) > 8192:
                raise ValueError('Entry input exceeds 8 KB')
            getattr(store, args.command)(Entry.checked(json.loads(raw)))
            print('Entry saved.')
    except (OSError, ValueError):
        print('Knowledge operation failed: check file path, schema, IDs, and size limits.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
