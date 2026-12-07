"""Only authored namespace/link facts; no target addresses, rules or host data."""

import copy

import pytest

from tools.nc1_semantics import differences, normalize


@pytest.fixture
def snapshot():
    return {
        "namespaces": {
            "authored-one": {
                "links": [
                    {
                        "ifname": "invented-bridge",
                        "address": "invented-link-identity",
                        "linkinfo": {
                            "info_kind": "bridge",
                            "info_data": {
                                "gc_timer": 244.3,
                                "hello_timer": 0.5,
                                "hello_time": 200,
                                "ageing_time": 30000,
                                "forward_delay": 1500,
                            },
                        },
                    }
                ],
                "addresses": ["authored address"],
                "routes": ["authored route"],
                "rules": ["authored rule"],
            }
        },
        "firewall": {"authored_policy": "deny", "gc_timer": 10},
        "services": ["authored inactive"],
    }


def test_only_observed_countdowns_compare_equal(snapshot):
    newer = copy.deepcopy(snapshot)
    data = newer["namespaces"]["authored-one"]["links"][0]["linkinfo"]["info_data"]
    data.update(gc_timer=12.1, hello_timer=1.9)
    assert normalize(snapshot) == normalize(newer) and not differences(snapshot, newer)
    assert (
        snapshot["namespaces"]["authored-one"]["links"][0]["linkinfo"]["info_data"]["gc_timer"]
        == 244.3
    )


@pytest.mark.parametrize(
    "field", ["hello_time", "ageing_time", "aging_time", "forward_delay", "unexpected"]
)
def test_stable_bridge_configuration_changes_refuse(snapshot, field):
    newer = copy.deepcopy(snapshot)
    newer["namespaces"]["authored-one"]["links"][0]["linkinfo"]["info_data"][field] = 999
    assert differences(snapshot, newer)


@pytest.mark.parametrize(
    "change",
    [
        "link-identity",
        "link-name",
        "link-kind",
        "address",
        "route",
        "rule",
        "namespace-add",
        "namespace-remove",
        "firewall-timer",
        "service",
        "nested-timer",
    ],
)
def test_all_other_changes_remain_visible(snapshot, change):
    newer = copy.deepcopy(snapshot)
    facts = newer["namespaces"]["authored-one"]
    if change == "link-identity":
        facts["links"][0]["address"] = "changed"
    if change == "link-name":
        facts["links"][0]["ifname"] = "changed"
    if change == "link-kind":
        facts["links"][0]["linkinfo"]["info_kind"] = "changed"
    if change == "address":
        facts["addresses"].append("changed")
    if change == "route":
        facts["routes"].append("changed")
    if change == "rule":
        facts["rules"].append("changed")
    if change == "namespace-add":
        newer["namespaces"]["authored-two"] = copy.deepcopy(facts)
    if change == "namespace-remove":
        del newer["namespaces"]["authored-one"]
    if change == "firewall-timer":
        newer["firewall"]["gc_timer"] += 1
    if change == "service":
        newer["services"] = ["changed"]
    if change == "nested-timer":
        facts["links"][0]["linkinfo"]["info_data"]["other"] = {"gc_timer": 1}
    assert differences(snapshot, newer)


@pytest.mark.parametrize("value", ["changed", None, True, -1, float("inf"), float("nan"), {}])
def test_malformed_countdown_fails_closed(snapshot, value):
    snapshot["namespaces"]["authored-one"]["links"][0]["linkinfo"]["info_data"]["gc_timer"] = value
    with pytest.raises(ValueError):
        normalize(snapshot)


def test_nonbridge_matching_names_are_not_ignored(snapshot):
    snapshot["namespaces"]["authored-one"]["links"][0]["linkinfo"]["info_kind"] = (
        "authored-other-kind"
    )
    newer = copy.deepcopy(snapshot)
    newer["namespaces"]["authored-one"]["links"][0]["linkinfo"]["info_data"]["gc_timer"] = 0
    assert differences(snapshot, newer)
