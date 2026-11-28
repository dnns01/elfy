"""Helpers for working with message texts."""

from __future__ import annotations

import re


def split_text(text: str, block_length: int, max_word_length: int | None = None) -> list[str]:
    """Split a text into blocks of at most ``block_length`` characters.

    Splits preferably at line breaks, then at whitespace. A "word" that is longer than
    ``max_word_length`` (defaults to half the block length, at most 100) is cut hard.
    """
    text = text.strip()
    if len(text) <= block_length:
        return [text] if text else []

    if max_word_length is None:
        max_word_length = min(block_length // 2, 100)
    min_length = max(block_length - max_word_length, 1)

    blocks: list[str] = []
    rest = text
    while len(rest) > block_length:
        window = rest[: block_length + 1]
        cut = window.rfind("\n")
        if cut < min_length:
            cut = max((m.start() for m in re.finditer(r"\s", window)), default=-1)
        if cut < min_length:
            blocks.append(rest[:block_length])
            rest = rest[block_length:]
        else:
            blocks.append(rest[:cut].rstrip())
            rest = rest[cut:].lstrip()

    if rest:
        blocks.append(rest)

    return blocks
