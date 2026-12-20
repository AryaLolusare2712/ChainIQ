import numpy as np

RISK_FEATURES = ["deliveries_28d", "late_rate_28d", "previous_late_rate", "mean_delay_days"]
DEMAND_FEATURES = ["units_7d", "units_28d", "previous_units_28d", "active_days_28d"]
LEVELS = ["Low", "Medium", "High"]


def risk_features(count, late, delay):
    recent = count[-28:].sum()
    previous = count[:-28].sum()
    if recent < 5 or previous < 5:
        return None
    return dict(zip(RISK_FEATURES, map(float, (
        recent, late[-28:].sum() / recent, late[:-28].sum() / previous,
        delay[-28:].sum() / recent))))


def demand_features(units):
    return dict(zip(DEMAND_FEATURES, map(float, (
        units[-7:].sum(), units[-28:].sum(), units[:-28].sum(), np.count_nonzero(units[-28:])))))
