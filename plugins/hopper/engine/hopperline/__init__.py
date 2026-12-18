"""Hopper Line — layered, folder-directed local-VLM document extraction pipeline.

Primary entry point:  python -m hopperline run <folder>

Stations: intake -> assess -> dispatch -> extract -> describe(figures) -> assemble.
See hopperline/README.md for the build spec + module contracts.
"""
from .schema import (
    CONTENT_TYPES, Region, PageAssessment, WorkOrder, ContentBlock, DocManifest, dumps,
)

__all__ = [
    "CONTENT_TYPES", "Region", "PageAssessment", "WorkOrder", "ContentBlock",
    "DocManifest", "dumps",
]
__version__ = "0.0.1"
