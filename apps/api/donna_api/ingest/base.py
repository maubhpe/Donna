"""Shared ingest types. Locators stay vault-pin compatible (c.N / p.N / slide.N)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ChunkPiece:
    locator: str
    text: str
    char_start: int | None = None
    char_end: int | None = None


@dataclass
class IngestResult:
    chunks: list[ChunkPiece] = field(default_factory=list)
    engine: str = "legacy"
    detail: str = ""

    def as_tuples(self) -> list[tuple[str, str, int | None, int | None]]:
        return [(c.locator, c.text, c.char_start, c.char_end) for c in self.chunks]
