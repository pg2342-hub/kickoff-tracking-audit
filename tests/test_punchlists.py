import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("pl", Path(__file__).resolve().parents[1] / "scripts/punchlists.py")
pl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pl)


def test_grounding_drops_passed_and_unknown_ids():
    a = {"checks": [{"id": "linkedin", "status": "pass"}, {"id": "source_capture", "status": "fail"}]}
    kept, dropped = pl.grounded(a, {"items": [
        {"checks": ["source_capture"], "action": "x", "owner": "onboarding lead", "when": "week 1"},
        {"checks": ["linkedin"], "action": "y", "owner": "onboarding lead", "when": "week 1"},
        {"checks": ["made_up"], "action": "z", "owner": "onboarding lead", "when": "week 1"},
        {"checks": [], "action": "w", "owner": "onboarding lead", "when": "week 1"}]})
    assert [k["action"] for k in kept] == ["x"] and len(dropped) == 3
