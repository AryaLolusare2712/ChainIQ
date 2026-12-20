import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.planning_features import demand_features, risk_features

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("task", ["supplier-risk", "demand-7", "demand-30", "demand-90"])
def test_planning_time_boundaries(task):
    rows = pd.read_csv(ROOT / "ml/datasets" / (task + ".csv.gz"), parse_dates=["origin", "end"])
    report = json.loads(next((ROOT / "ml/saved_models").glob(task + "-*.json")).read_text())
    assert not rows.duplicated(["entity", "origin"]).any()
    horizon = 28 if task == "supplier-risk" else int(task.split("-")[1])
    assert (rows.end - rows.origin).dt.days.eq(horizon).all()
    splits = report["splits"]
    assert splits["train"]["last_label_day"] < splits["validation"]["first_origin"]
    assert splits["validation"]["last_label_day"] < splits["test"]["first_origin"]
    assert "target" not in report["features"]


def test_windows_and_minimum_history():
    units = np.arange(56)
    features = demand_features(units)
    assert features["units_7d"] == sum(range(49, 56))
    assert features["previous_units_28d"] == sum(range(28))
    assert risk_features(np.zeros(56), units, units) is None
    result = risk_features(np.ones(56), np.r_[np.zeros(28), np.ones(28)], np.ones(56))
    assert result["late_rate_28d"] == 1 and result["previous_late_rate"] == 0
