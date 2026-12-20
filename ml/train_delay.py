"""Run from the repository root with PYTHONPATH=backend."""
import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, f1_score,
                             precision_recall_curve, precision_score, recall_score, roc_auc_score)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from app.shipment_features import FEATURES, dispatch_features

ROOT = Path(__file__).resolve().parents[1]
DATES = ["order_purchase_timestamp", "order_delivered_carrier_date",
         "order_estimated_delivery_date", "order_delivered_customer_date"]


def prepare(source):
    raw = pd.read_csv(source, usecols=["order_id", *DATES], parse_dates=DATES)
    if raw.order_id.isna().any() or raw.order_id.duplicated().any():
        raise ValueError("Expected one row per order")
    rows = raw.dropna().copy()
    rows.columns = [dict(zip(DATES, ["ordered", "dispatch", "promised", "delivered"])).get(c, c)
                    for c in rows.columns]
    # Source promises specify a calendar date. Include its entire final day.
    rows.promised = rows.promised.dt.normalize() + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
    rows = rows[(rows.ordered <= rows.dispatch) & (rows.dispatch <= rows.delivered)
                & (rows.dispatch < rows.promised)].copy()
    features = [dispatch_features(r.ordered, r.dispatch, r.promised) for r in rows.itertuples()]
    rows[FEATURES] = pd.DataFrame(features, index=rows.index)
    rows["late"] = (rows.delivered > rows.promised).astype(int)
    rows = rows.sort_values(["dispatch", "order_id"]).reset_index(drop=True)
    dataset = ROOT / "ml/datasets/olist_shipments.csv.gz"
    dataset.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(dataset, index=False, compression={"method": "gzip", "mtime": 0})
    return rows, {"source_rows": len(raw), "missing_timestamps": int(raw[DATES].isna().any(axis=1).sum()),
                  "eligible": len(rows), "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}


def split(rows):
    validation_at = rows.dispatch.iloc[len(rows) * 6 // 10].normalize()
    test_at = rows.dispatch.iloc[len(rows) * 8 // 10].normalize()
    train = rows[(rows.dispatch < validation_at) & (rows.delivered < validation_at)]
    valid = rows[(rows.dispatch >= validation_at) & (rows.dispatch < test_at) & (rows.delivered < test_at)]
    test = rows[rows.dispatch >= test_at]
    return train, valid, test


def scores(y, probability, threshold):
    predicted = probability >= threshold
    return dict(accuracy=accuracy_score(y, predicted), precision=precision_score(y, predicted, zero_division=0),
                recall=recall_score(y, predicted), f1=f1_score(y, predicted),
                roc_auc=roc_auc_score(y, probability), average_precision=average_precision_score(y, probability))


def train(source):
    rows, profile = prepare(source)
    training, validation, test = split(rows)
    metrics = {"dataset": "Olist orders", "profile": profile, "features": FEATURES,
               "selection": "highest validation average precision; threshold maximizes validation F1",
               "splits": {}, "validation": {}}
    for name, part in zip(["train", "validation", "test"], [training, validation, test]):
        metrics["splits"][name] = dict(rows=len(part), late_rate=part.late.mean(),
                                       first_dispatch=str(part.dispatch.min()), last_dispatch=str(part.dispatch.max()),
                                       last_delivery=str(part.delivered.max()))

    candidates = {
        "LogisticRegression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=500)),
        "RandomForest": RandomForestClassifier(n_estimators=100, min_samples_leaf=60, n_jobs=2, random_state=42),
        "XGBoost": XGBClassifier(n_estimators=150, max_depth=3, learning_rate=0.05, n_jobs=2, random_state=42),
    }
    for name, estimator in candidates.items():
        estimator.fit(training[FEATURES], training.late)
        probability = estimator.predict_proba(validation[FEATURES])[:, 1]
        precision, recall, thresholds = precision_recall_curve(validation.late, probability)
        f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-12)
        threshold = float(thresholds[np.argmax(f1[:-1])])
        metrics["validation"][name] = dict(scores(validation.late, probability, threshold), threshold=threshold)

    winner = max(candidates, key=lambda name: metrics["validation"][name]["average_precision"])
    model = candidates[winner]
    threshold = metrics["validation"][winner]["threshold"]
    metrics.update(winner=winner, threshold=threshold,
                   test=scores(test.late, model.predict_proba(test[FEATURES])[:, 1], threshold))
    directory = ROOT / "ml/saved_models"
    directory.mkdir(parents=True, exist_ok=True)
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(dir=directory, delete=False) as temp:
        joblib.dump(model, temp, compress=3)
    artifact = Path(temp.name)
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    version = "delay-" + digest[:16]
    artifact.replace(directory / (version + ".joblib"))
    metrics.update(version=version, sha256=digest)
    report = directory / (version + ".json")
    report.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(report)
    print(winner, metrics["test"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    train(parser.parse_args().source)
