"""Regression tests for the live reader and the interval between confirmation attempts."""
from contextlib import closing
from functools import partial

import httpx
import pytest

from cmapi.core.clients.kube import KubeClient
from cmapi.core.plan_read import read_plan
from cmapi.core.sync import DeliveryConfig
from cmapi.jobs.watch_sync import _live


@pytest.mark.parametrize("reply,absent", [
    (httpx.Response(404, text="route unavailable"), False),
    (httpx.Response(404, json={"kind": "Status", "reason": "NotFound"}), False),
    (httpx.Response(404, json={"kind": "Status", "reason": "NotFound",
                               "details": {"name": "old", "kind": "limitranges"}}), True),
], ids=["proxy", "missing-route", "missing-object"])
def test_only_a_named_not_found_confirms_removal(monkeypatch, reply, absent):
    previous = {"old.yaml": "kind: LimitRange\nmetadata: {name: old, namespace: team}"}

    def answer(request):
        assert request.method == "GET"
        assert request.url.path == "/api/v1/namespaces/team/limitranges/old"
        assert not request.url.query
        return reply

    monkeypatch.setattr(httpx, "Client", partial(httpx.Client, transport=httpx.MockTransport(answer)))
    with closing(KubeClient("C", "https://cluster.invalid", "test")) as reader:
        found = read_plan(_live(reader), "team", {}, previous)
    assert found.ok is absent
    if not absent:
        difference, = found.differences
        assert (difference.object, difference.plan, difference.removal) == ("LimitRange/old", "readable", False)


@pytest.mark.parametrize("interval", ["0s", -1])
def test_poll_interval_must_delay_the_next_confirmation(interval):
    with pytest.raises(ValueError, match="syncSignal.pollInterval"):
        DeliveryConfig.from_integrations({"syncSignal": {"pollInterval": interval}})


def test_one_second_is_a_valid_poll_interval():
    assert DeliveryConfig.from_integrations({"syncSignal": {"pollInterval": "1s"}}).poll_seconds == 1
