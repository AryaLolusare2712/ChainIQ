from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))
from train_delay import FEATURES, split


def test_split_and_dispatch_features():
    rows = pd.read_csv(ROOT / "ml/datasets/olist_shipments.csv.gz",
                       parse_dates=["ordered", "dispatch", "delivered", "promised"])
    train, validation, test = split(rows)
    assert train.delivered.max() < validation.dispatch.min()
    assert validation.delivered.max() < test.dispatch.min()
    assert rows.order_id.is_unique
    assert rows.late.eq(rows.delivered.gt(rows.promised)).all()
    assert FEATURES == ["processing_days", "promised_transit_days"]
    assert (rows.processing_days - (rows.dispatch - rows.ordered).dt.total_seconds() / 86400).abs().max() < 1e-9
    assert (rows.promised_transit_days - (rows.promised - rows.dispatch).dt.total_seconds() / 86400).abs().max() < 1e-9
