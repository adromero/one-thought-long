"""Phase 0 acceptance: every instrument test must pass. Slow; run with `pytest -m slow`."""
import pytest

from civ.instruments import run_all


@pytest.mark.slow
def test_instruments_pass(config, tmp_path):
    report = run_all(config, str(tmp_path / "instruments.db"))
    assert report["positive"]["pass"], report["positive"]["checks"]
    for neg in report["negative"]:
        assert neg["pass"], (neg["seed"], neg["checks"])
    assert report["divergence_sensitivity"]["pass"], report["divergence_sensitivity"]["counts"]
