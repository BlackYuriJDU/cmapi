"""#256: TierCatalog.compare and the fact quotaBelowRequested, with the use the pods request now.

A key whose new hard is below what the pods request now is below_used. A key that the change lowers and whose use could
not be read is unknown_lowered and counts as below: an approval fact that cannot be read must not open the gate it guards.
"""
from __future__ import annotations

import pytest

from cmapi.core.tiers import TierCatalog
from conftest import EX

ENVS = {"rnd", "dev", "qa", "uat", "prod"}


@pytest.fixture(scope="module")
def cat() -> TierCatalog:
    return TierCatalog.load(EX / "config" / "tiers.yaml", ENVS)


def down(cat, used):
    return cat.compare("prod", "large", cat.quota_for("prod", "large"), "small", cat.quota_for("prod", "small"), used)


def test_a_decrease_above_the_use_is_not_below(cat):
    ch = down(cat, {"requests.cpu": "1", "requests.memory": "1Gi", "pods": "3"})
    assert ch.below_used == [] and ch.unknown_lowered == []
    assert ch.facts()["quotaBelowRequested"] is False


def test_a_decrease_below_the_use_is_below(cat):
    ch = down(cat, {"requests.cpu": "12", "requests.memory": "1Gi", "pods": "3"})
    assert ch.below_used == ["requests.cpu"] and ch.facts()["quotaBelowRequested"] is True


def test_a_decrease_whose_use_is_unknown_counts_as_below(cat):
    ch = down(cat, None)
    assert ch.below_used == [] and set(ch.unknown_lowered) == set(cat.sizable)
    assert ch.facts()["quotaBelowRequested"] is True


def test_a_key_the_use_does_not_report_is_unknown(cat):
    ch = down(cat, {"requests.cpu": "1", "requests.memory": "1Gi"})
    assert ch.unknown_lowered == ["pods"] and ch.facts()["quotaBelowRequested"] is True


def test_a_raise_whose_use_is_unknown_is_not_below(cat):
    ch = cat.compare("prod", "small", cat.quota_for("prod", "small"), "large", cat.quota_for("prod", "large"), None)
    assert ch.unknown_lowered == [] and ch.facts()["quotaBelowRequested"] is False


def test_the_same_quota_whose_use_is_unknown_is_not_below(cat):
    small = cat.quota_for("prod", "small")
    assert cat.compare("prod", "small", small, "small", small, None).facts()["quotaBelowRequested"] is False
