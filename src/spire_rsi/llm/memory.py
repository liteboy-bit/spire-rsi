"""Bounded, provenance-aware strategic memory.

Only the offline feedback loop promotes a candidate to active memory.  The
online strategic LLM may *propose* a candidate, but it never gets to rewrite
the active store directly.  Retrieval is deterministic, bounded by item count
and characters, and filters expired or retired entries.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from typing import Any

MEMORY_KINDS = frozenset(
    {"run_fact", "episode_summary", "strategic_lesson", "skill_card"}
)
ACTIVE_STATUSES = frozenset({"active"})
CANDIDATE_STATUSES = frozenset({"candidate"})


@dataclass(frozen=True)
class MemoryItem:
    item_id: str
    kind: str
    text: str
    act: int | None = None
    archetype: str | None = None
    trigger: str | None = None
    tags: tuple[str, ...] = ()
    confidence: float = 0.5
    provenance: str = ""
    evidence: tuple[str, ...] = ()
    revision: int = 0
    created_step: int = 0
    expires_step: int | None = None
    status: str = "candidate"

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["tags"] = list(self.tags)
        payload["evidence"] = list(self.evidence)
        return payload


@dataclass(frozen=True)
class MemoryQuery:
    kind: str | None = None
    act: int | None = None
    archetype: str | None = None
    trigger: str | None = None
    tags: tuple[str, ...] = ()
    step: int | None = None
    limit: int = 8
    max_chars: int = 2400


class MemoryStore:
    """Append-only candidate store plus explicit promotion/retirement."""

    def __init__(self, items: Iterable[MemoryItem] = ()) -> None:
        self._items: dict[str, MemoryItem] = {}
        self._next_id = 1
        for item in items:
            self.add(item)

    def __len__(self) -> int:
        return len(self._items)

    def add(self, item: MemoryItem) -> MemoryItem:
        if item.kind not in MEMORY_KINDS:
            raise ValueError(f"unknown memory kind {item.kind!r}")
        if item.status not in ACTIVE_STATUSES | CANDIDATE_STATUSES | {"retired"}:
            raise ValueError(f"unknown memory status {item.status!r}")
        text = " ".join(str(item.text).split())
        if not text:
            raise ValueError("memory text must not be empty")
        if not item.item_id:
            item = replace(item, item_id=f"mem-{self._next_id:06d}")
        if item.item_id in self._items:
            raise ValueError(f"duplicate memory id {item.item_id!r}")
        self._items[item.item_id] = replace(
            item, text=text[:2000], confidence=float(item.confidence)
        )
        try:
            suffix = int(item.item_id.rsplit("-", 1)[-1])
            self._next_id = max(self._next_id, suffix + 1)
        except (ValueError, IndexError):
            pass
        return self._items[item.item_id]

    def propose(
        self,
        text: str,
        *,
        kind: str = "strategic_lesson",
        act: int | None = None,
        archetype: str | None = None,
        trigger: str | None = None,
        tags: Iterable[str] = (),
        confidence: float = 0.35,
        provenance: str = "online_llm",
        evidence: Iterable[str] = (),
        step: int = 0,
        expires_step: int | None = None,
    ) -> MemoryItem:
        normalized = " ".join(str(text).split())[:2000]
        for existing in self._items.values():
            if existing.kind == kind and existing.text == normalized:
                return existing
        return self.add(
            MemoryItem(
                item_id="",
                kind=kind,
                text=normalized,
                act=act,
                archetype=archetype,
                trigger=trigger,
                tags=tuple(str(tag) for tag in tags),
                confidence=max(0.0, min(1.0, float(confidence))),
                provenance=provenance,
                evidence=tuple(str(value) for value in evidence),
                created_step=int(step),
                expires_step=expires_step,
                status="candidate",
            )
        )

    def promote(
        self, item_id: str, *, evidence: Iterable[str] = (), confidence: float | None = None
    ) -> MemoryItem:
        item = self._get(item_id)
        merged_evidence = tuple(dict.fromkeys((*item.evidence, *map(str, evidence))))
        updated = replace(
            item,
            status="active",
            revision=item.revision + 1,
            evidence=merged_evidence,
            confidence=(
                max(0.0, min(1.0, float(confidence)))
                if confidence is not None
                else item.confidence
            ),
        )
        self._items[item_id] = updated
        return updated

    def retire(self, item_id: str) -> MemoryItem:
        item = self._get(item_id)
        updated = replace(item, status="retired", revision=item.revision + 1)
        self._items[item_id] = updated
        return updated

    def _get(self, item_id: str) -> MemoryItem:
        try:
            return self._items[item_id]
        except KeyError as exc:
            raise KeyError(f"unknown memory item {item_id!r}") from exc

    def active_items(self, *, step: int | None = None) -> tuple[MemoryItem, ...]:
        items = []
        for item in self._items.values():
            if item.status != "active":
                continue
            if step is not None and item.expires_step is not None and step >= item.expires_step:
                continue
            items.append(item)
        return tuple(items)

    def candidates(self) -> tuple[MemoryItem, ...]:
        return tuple(
            item for item in self._items.values() if item.status == "candidate"
        )

    def retrieve(self, query: MemoryQuery) -> tuple[MemoryItem, ...]:
        scored: list[tuple[float, MemoryItem]] = []
        query_tags = {str(tag).lower() for tag in query.tags}
        for item in self._items.values():
            if item.status != "active":
                continue
            if query.step is not None and item.expires_step is not None:
                if query.step >= item.expires_step:
                    continue
            if query.kind is not None and item.kind != query.kind:
                continue
            if query.act is not None and item.act is not None and item.act != query.act:
                continue
            if (
                query.archetype is not None
                and item.archetype is not None
                and item.archetype.lower() != query.archetype.lower()
            ):
                continue
            if (
                query.trigger is not None
                and item.trigger is not None
                and item.trigger != query.trigger
            ):
                continue
            item_tags = {str(tag).lower() for tag in item.tags}
            if query_tags and not (query_tags & item_tags):
                continue
            score = float(item.confidence)
            if query.kind is not None and item.kind == query.kind:
                score += 0.4
            if query.act is not None and item.act == query.act:
                score += 0.3
            if (
                query.archetype
                and item.archetype
                and item.archetype.lower() == query.archetype.lower()
            ):
                score += 0.2
            if query.trigger and item.trigger == query.trigger:
                score += 0.3
            score += 0.1 * len(query_tags & item_tags)
            score += min(0.1, max(0.0, 1.0 - abs(item.created_step - (query.step or 0)) / 10000.0))
            scored.append((score, item))
        scored.sort(key=lambda pair: (-pair[0], pair[1].item_id))
        selected: list[MemoryItem] = []
        used_chars = 0
        for _, item in scored:
            cost = len(item.text) + 80
            if len(selected) >= query.limit or used_chars + cost > query.max_chars:
                continue
            selected.append(item)
            used_chars += cost
        return tuple(selected)

    def report(self) -> dict[str, Any]:
        counts = Counter(item.status for item in self._items.values())
        kinds = Counter(item.kind for item in self._items.values())
        return {
            "size": len(self._items),
            "statuses": dict(sorted(counts.items())),
            "kinds": dict(sorted(kinds.items())),
            "active_ids": [item.item_id for item in self.active_items()],
            "candidate_ids": [item.item_id for item in self.candidates()],
        }

    def to_dicts(self) -> list[dict[str, Any]]:
        return [item.as_dict() for item in self._items.values()]
