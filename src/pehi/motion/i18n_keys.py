"""Clés i18n des libellés du catalogue motion (résolues via ``pehi.i18n.tr``)."""

from __future__ import annotations


def label_key(item: str, kind: str) -> str:
    return f"motion.{kind}.{item}.label"


def description_key(item: str, kind: str) -> str:
    return f"motion.{kind}.{item}.description"
