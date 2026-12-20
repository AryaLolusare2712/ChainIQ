FEATURES = ["processing_days", "promised_transit_days"]


def dispatch_features(ordered, dispatched, promised):
    return {
        "processing_days": (dispatched - ordered).total_seconds() / 86400,
        "promised_transit_days": (promised - dispatched).total_seconds() / 86400,
    }
