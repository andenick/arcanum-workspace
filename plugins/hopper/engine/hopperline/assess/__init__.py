"""Hopper Line — Station 2 (assessor) sub-package.

Modules:
- ``layout``       : swappable layout-detection adapter (this agent, Agent B)
- ``triage``       : PyMuPDF text-layer / scan detection (Agent C)
- ``language``     : language identification (Agent C)
- ``readingorder`` : XY-Cut++ column + reading-order recovery (Agent C)

The composer ``hopperline.assess`` wires these together into a ``PageAssessment``.
"""
