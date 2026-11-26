"""
Modular domain-knowledge library for DataForge.
Each domain module describes schemas, scenarios, behavioural rules,
and temporal dependencies while delegating execution to core services.
"""

from .ecommerce import ECOMMERCE_SCENARIOS, ECOMMERCE_RELATIONAL_PRESET
from .ott import OTT_TEMPLATES, OTT_RELATIONAL_PRESET, OTT_SCENARIOS

__all__ = [
    "ECOMMERCE_SCENARIOS",
    "ECOMMERCE_RELATIONAL_PRESET",
    "OTT_TEMPLATES",
    "OTT_RELATIONAL_PRESET",
    "OTT_SCENARIOS",
]
