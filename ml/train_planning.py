"""Train weekly-origin planning models from Olist orders and item lines."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (accuracy_score, classification_report, f1_score, mean_absolute_error,
                             root_mean_squared_error)
from sklearn.inspection import permutation_importance
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier, XGBRegressor

from app.planning_features import DEMAND_FEATURES, LEVELS, RISK_FEATURES, demand_features, risk_features

ROOT = Path(__file__).resolve().parents[1]
VALID = pd.Timestamp("2017-11-01")
TEST = pd.Timestamp("2018-04-01")
END = pd.Timestamp("2018-08-31")
START = pd.Timestamp("2017-03-01")
DAYS = pd.date_range(START - pd.Timedelta(days=56), END)


def read_sources(orders_path, items_path):
    date_cols = ["order_purchase_timestamp", "order_delivered_customer_date", "order_estimated_delivery_date"]
    orders = pd.read_csv(orders_path, usecols=["order_id", *date_cols], parse_dates=date_cols)
    items = pd.read_csv(items_path, usecols=["order_id", "order_item_id", "product_id", "seller_id"])
    if orders.order_id.duplicated().any() or items.duplicated(["order_id", "order_item_id"]).any():
        raise ValueError("Duplicate source identifier")
    lines = items.merge(orders, on="order_id", validate="many_to_one")
    demand = lines.groupby(["product_id", lines.order_purchase_timestamp.dt.normalize()]).size().rename("quantity")
    # Select the catalog using only purchases known before the first forecast.
    catalog = demand[demand.index.get_level_values(1) < START].groupby(level=0).sum().nlargest(100).index
    demand = demand.loc[catalog].unstack(fill_value=0).reindex(columns=DAYS, fill_value=0)
    # A multi-seller order has one customer delivery timestamp; attribution is ambiguous.
    sellers = items[["order_id", "seller_id"]].drop_duplicates()
    single = sellers[~sellers.order_id.duplicated(keep=False)]
    delivered = single.merge(orders, on="order_id").dropna()
    delivered = delivered[delivered.order_delivered_customer_date >= delivered.order_purchase_timestamp]
    delivered["day"] = delivered.order_delivered_customer_date.dt.normalize()
    due = delivered.order_estimated_delivery_date.dt.normalize() + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
    delivered["delay"] = ((delivered.order_delivered_customer_date - due).dt.total_seconds() / 86400).clip(lower=0)
    delivered["late"] = delivered.delay.gt(0).astype(int)
    daily = delivered.groupby(["seller_id", "day"]).agg(count=("late", "size"), late=("late", "sum"), delay=("delay", "sum"))
    return demand, daily


def samples(demand, daily):
    rows = {task: [] for task in ["supplier-risk", "demand-7", "demand-30", "demand-90"]}
    matrices = [daily[c].unstack(fill_value=0).reindex(columns=DAYS, fill_value=0) for c in ["count", "late", "delay"]]
    counts, late, delay = [frame.to_numpy() for frame in matrices]
    units = demand.to_numpy()
    for i in range(55, len(DAYS), 7):
        origin = DAYS[i]
        past = slice(i-55, i+1)
        if i + 28 < len(DAYS):
            future = slice(i+1, i+29)
            for j in np.flatnonzero(counts[:, future].sum(axis=1) >= 1):
                features = risk_features(counts[j, past], late[j, past], delay[j, past])
                if features is None:
                    continue
                rate = late[j, future].sum() / counts[j, future].sum()
                label = int(rate > 0.05) + int(rate > 0.15)
                rows["supplier-risk"].append(dict(entity=matrices[0].index[j], origin=origin,
                    end=DAYS[i+28], target=label, **features))
        for h in (7, 30, 90):
            if i+h >= len(DAYS):
                continue
            for j, product in enumerate(demand.index):
                rows[f"demand-{h}"].append(dict(entity=product, origin=origin, end=DAYS[i+h],
                    target=units[j, i+1:i+h+1].sum(), **demand_features(units[j, past])))
    return {task: pd.DataFrame(records) for task, records in rows.items()}


def evaluate(y, pred, risk):
    if risk:
        return dict(accuracy=accuracy_score(y, pred), macro_f1=f1_score(y, pred, labels=[0,1,2], average="macro"),
                    classes=classification_report(y, pred, labels=[0,1,2], target_names=LEVELS,
                                                  output_dict=True, zero_division=0))
    nonzero = y > 0
    return dict(mae=mean_absolute_error(y, pred), rmse=root_mean_squared_error(y, pred),
                mape_percent=float(np.mean(np.abs(y[nonzero]-pred[nonzero])/y[nonzero])*100) if nonzero.any() else None,
                mape_nonzero_rows=int(nonzero.sum()))


def train(task, rows, source_hashes):
    risk = task == "supplier-risk"
    features = RISK_FEATURES if risk else DEMAND_FEATURES
    training = rows[rows.end < VALID]
    validation = rows[(rows.origin >= VALID) & (rows.end < TEST)]
    test = rows[rows.origin >= TEST]
    tree = dict(n_estimators=90, random_state=42, n_jobs=2)
    if risk:
        candidates = {"Logistic": make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced")),
                      "RandomForest": RandomForestClassifier(**tree, min_samples_leaf=8, class_weight="balanced"),
                      "XGBoost": XGBClassifier(**tree, max_depth=3, learning_rate=.06)}
    else:
        candidates = {"Linear": LinearRegression(), "RandomForest": RandomForestRegressor(**tree, min_samples_leaf=15),
                      "XGBoost": XGBRegressor(**tree, max_depth=3, learning_rate=.06)}
    report = dict(task=task, source_sha256=source_hashes, features=features, eligible_from=str(TEST.date()),
                  splits={}, validation={})
    for key, part in zip(["train", "validation", "test"], [training, validation, test]):
        report["splits"][key] = dict(rows=len(part), entities=int(part.entity.nunique()),
                                      first_origin=str(part.origin.min().date()), last_origin=str(part.origin.max().date()),
                                      last_label_day=str(part.end.max().date()))
    for name, model in candidates.items():
        model.fit(training[features], training.target)
        report["validation"][name] = evaluate(validation.target, model.predict(validation[features]).clip(min=0), risk)
    winner = (max(candidates, key=lambda n: report["validation"][n]["macro_f1"]) if risk else
              min(candidates, key=lambda n: report["validation"][n]["mae"]))
    model = candidates[winner]
    report.update(winner=winner, test=evaluate(test.target, model.predict(test[features]).clip(min=0), risk))
    if risk:
        importance = permutation_importance(model, validation[features], validation.target, scoring="f1_macro",
                                            n_repeats=5, random_state=42)
        report["validation_permutation_importance"] = dict(zip(features, importance.importances_mean))
    else:
        h = int(task.split("-")[1])
        report["test_recent_rate_baseline"] = evaluate(test.target, test.units_28d.to_numpy()*h/28, False)
    directory = ROOT / "ml/saved_models"
    with NamedTemporaryFile(dir=directory, delete=False) as temp:
        joblib.dump(model, temp, compress=3)
    artifact = Path(temp.name)
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    version = task + "-" + digest[:16]
    artifact.replace(directory / (version + ".joblib"))
    report.update(version=version, sha256=digest)
    (directory / (version + ".json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(task, winner, report["test"]["macro_f1" if risk else "mae"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("orders", type=Path)
    parser.add_argument("items", type=Path)
    args = parser.parse_args()
    demand, daily = read_sources(args.orders, args.items)
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in [args.orders, args.items]}
    for task, rows in samples(demand, daily).items():
        rows.to_csv(ROOT / "ml/datasets" / (task+".csv.gz"), index=False, compression={"method":"gzip","mtime":0})
        train(task, rows, hashes)

