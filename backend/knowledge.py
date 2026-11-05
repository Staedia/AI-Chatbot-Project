"""Backward-compatible storage and retrieval facade."""
from __future__ import annotations
import json
import tempfile
from pathlib import Path
from typing import Protocol
from backend.models import Entry, ProductData, PolicyData, Retrieval, CONFLICT
from backend.matching import tokens, STOP, ALIASES
from backend.pipeline import retrieve, evidence_message

DEFAULT_PATH = Path(__file__).with_name("data") / "knowledge.json"
MAX_FILE_BYTES = 512_000

class KnowledgeStore:
    """Single-writer local JSON store. Atomic replacement avoids partially written reads."""
    def __init__(self, path: Path = DEFAULT_PATH):
        self.path = Path(path)

    def list(self) -> list[Entry]:
        with self.path.open('rb') as file:
            raw = file.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError('Knowledge file exceeds 512 KB')
        values = json.loads(raw)
        if not isinstance(values, list) or len(values) > 200:
            raise ValueError('Knowledge file must contain at most 200 entries')
        entries = [Entry.checked(value) for value in values]
        if len({entry.id for entry in entries}) != len(entries):
            raise ValueError('Entry IDs must be unique')
        return entries

    def save(self, entries: list[Entry]):
        # Validate the entire candidate before touching the existing file.
        validated = [Entry.checked(entry.model_dump()) for entry in entries]
        if len(validated) > 200 or len({e.id for e in validated}) != len(validated):
            raise ValueError('Too many entries or duplicate IDs')
        raw = json.dumps([e.model_dump(mode='json') for e in validated], ensure_ascii=False, indent=2).encode('utf-8')
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError('Knowledge file exceeds 512 KB')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
                temporary = Path(file.name)
                file.write(raw)
            temporary.replace(self.path)
        finally:
            if temporary and temporary.exists():
                temporary.unlink()

    def add(self, entry: Entry):
        entries = self.list()
        if any(e.id == entry.id for e in entries):
            raise ValueError('Entry already exists; use edit')
        self.save([*entries, entry])

    def edit(self, entry: Entry):
        entries = self.list()
        if not any(e.id == entry.id for e in entries):
            raise ValueError('Entry does not exist')
        self.save([entry if e.id == entry.id else e for e in entries])

    def delete(self, entry_id: str):
        entries = self.list()
        if not any(e.id == entry_id for e in entries):
            raise ValueError('Entry does not exist')
        self.save([e for e in entries if e.id != entry_id])


class Retriever(Protocol):
    def search(self, question: str, history: list[dict]) -> Retrieval: ...


class LexicalRetriever:
    def __init__(self, store: KnowledgeStore):
        self.store = store

    def search(self, question: str, history: list[dict]) -> Retrieval:
        return retrieve(self.store.list(), question, history)



