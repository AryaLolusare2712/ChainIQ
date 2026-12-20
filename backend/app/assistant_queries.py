"""Bounded read templates. User text supplies bound identifiers only."""
import re
from dataclasses import dataclass, field
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from .dependencies import now
from .models import Forecast, Inventory, ModelVersion, Order, OrderItem, Prediction, Product, Shipment, Supplier

READ_ROLES = {"Admin", "Analyst", "Supply Chain Manager", "Procurement Manager"}
PERMISSIONS = {"spend": {"Admin", "Procurement Manager"}}


@dataclass
class Evidence:
    facts: list[dict] = field(default_factory=list)
    predictions: list[dict] = field(default_factory=list)
    options: list[dict] = field(default_factory=list)

    def add(self, section, source, message, **values):
        rows = getattr(self, section)
        key = ("F" if section == "facts" else "P") + str(len(rows) + 1)
        rows.append(dict(ref=key, source=source, text=message, **values))
        return key

    def suggest(self, text, *refs):
        self.options.append(dict(text=text, evidence=list(refs)))


def route(question, previous=None):
    q = question.strip().rstrip("?.!")
    if previous and re.fullmatch(r"(why|what should (?:we|i) do(?: next)?|explain(?: that)?|what do you recommend)", q, re.I):
        return previous
    match = re.search(r"\bcompare\s+(.+?)\s+(?:and|with|vs\.?)\s+(.+)$", q, re.I)
    if match:
        return "compare", list(match.groups())
    match = re.search(r"\bshipment\s+(?:#\s*)?([\w-]+)", q, re.I)
    if match and (any(c.isdigit() for c in match[1]) or "-" in match[1]):
        return "shipment", [match[1]]
    if re.search(r"\bspend(?:ing)?\b|purchase order value", q, re.I):
        return "spend", []
    if re.search(r"\b(open|active|pending|in transit|undelivered)\b.*\b(shipments?|deliveries|shipping)\b|\b(shipments?|deliveries)\b.*\b(open|active|pending|in transit|undelivered)\b", q, re.I):
        return "open_shipments", []
    if re.search(r"\b(open|active|pending|outstanding)\b.*\b(orders?|purchases?)\b|\b(orders?|purchases?)\b.*\b(open|active|pending|outstanding)\b", q, re.I):
        return "open_orders", []
    if re.search(r"shortage|stockout", q, re.I):
        return "shortages", []
    if re.search(r"forecast|demand|sales outlook|future sales", q, re.I):
        return "forecast", [next((h for h in (7, 30, 90) if re.search(rf"\b{h}[- ]?days?\b", q, re.I)), 30)]
    if re.search(r"inventory|stock|on hand|stock levels", q, re.I):
        return "inventory", []
    if re.search(r"supplier.*risk|risk.*supplier", q, re.I):
        return "risk", ["High"] if re.search(r"high[- ]risk|highest risk", q, re.I) else []
    if re.search(r"delay|late|on.time|supplier.*performance|best suppliers|worst suppliers", q, re.I):
        return "delays", []
    if re.search(r"this month|summary|summari[sz]e|overview", q, re.I):
        return "summary", []
    if re.search(r"password|credential|secret|api.key", q, re.I):
        raise HTTPException(422, "That request is not supported")
    return "help", []


def supplier_match(value):
    token = re.sub(r"^supplier\s+#?", "", value.strip(), flags=re.I)
    if token.isdecimal() and len(token) <= 10:
        return Supplier.id == int(token)
    return (Supplier.code == token) | (Supplier.name == token) | (Supplier.name == value.strip())


def retrieve(db, role, intent, args):
    if role not in PERMISSIONS.get(intent, READ_ROLES):
        raise HTTPException(403, "This report is unavailable for your role")
    e = Evidence()
    if intent == "help":
        return e
    if intent == "open_shipments":
        rows = db.execute(select(Shipment.tracking_number, Shipment.status, Shipment.expected_at)
                          .where(Shipment.delivered_at.is_(None)).order_by(Shipment.expected_at, Shipment.id).limit(10))
        for row in rows:
            e.add("facts", "shipments", f"{row.tracking_number}: {row.status}, expected {row.expected_at} UTC.")
    elif intent == "open_orders":
        rows = db.execute(select(Order.number, Order.status, Order.ordered_at)
                          .where(Order.status.in_(["Pending", "Confirmed", "Processing", "Shipped"]))
                          .order_by(Order.ordered_at, Order.id).limit(10))
        for row in rows:
            e.add("facts", "orders", f"{row.number}: {row.status}, ordered {row.ordered_at} UTC.")
    elif intent == "shipment":
        key = args[0]
        condition = Shipment.id == int(key) if key.isdecimal() and len(key) <= 10 else Shipment.tracking_number == key
        row = db.execute(select(Shipment.id, Shipment.tracking_number, Shipment.status, Shipment.expected_at)
                         .where(condition)).one_or_none()
        if row is None:
            raise HTTPException(404, "Shipment not found")
        fact = e.add("facts", "shipments", f"{row.tracking_number} is {row.status}. Expected delivery: {row.expected_at} UTC.")
        p = db.execute(select(Prediction.id, Prediction.result, Prediction.features, Prediction.created_at)
                       .join(ModelVersion).where(Prediction.shipment_id == row.id, ModelVersion.task == "shipment-delay")
                       .order_by(Prediction.id.desc()).limit(1)).first()
        if p:
            result = p.result
            pred = e.add("predictions", "ml_predictions", f"Dispatch-time delay probability {result['delay_probability']:.1%}; "
                         f"{result['risk_level']} risk at the model's operating threshold of {result['threshold']:.1%}. "
                         f"Inputs included {p.features['promised_transit_days']:.2f} promised transit days. "
                         f"Model {result['model_version']}, recorded {p.created_at} UTC.", prediction_id=p.id, signals={"delay_probability": result["delay_probability"], "threshold": result["threshold"]})
            e.suggest("Check the carrier's latest delivery estimate before acting on the dispatch-time score.", fact, pred)
        else:
            e.suggest("Request a dispatch-time prediction if the shipment is still open.", fact)
    elif intent in {"delays", "compare"}:
        late = func.sum(func.if_(Shipment.delivered_at > Shipment.expected_at, 1, 0))
        base = (select(Supplier.id, Supplier.code, func.count(Shipment.id).label("total"), late.label("late"))
                .outerjoin(Order, Order.supplier_id == Supplier.id)
                .outerjoin(Shipment, (Shipment.order_id == Order.id) & Shipment.delivered_at.is_not(None))
                .group_by(Supplier.id, Supplier.code))
        if intent == "compare":
            rows = []
            for token in args:
                found = db.execute(base.where(supplier_match(token)).limit(2)).all()
                if len(found) != 1:
                    raise HTTPException(422, "Use two unique supplier codes or IDs")
                rows.extend(found)
        else:
            rows = db.execute(base.having(func.count(Shipment.id) > 0)
                              .order_by((late / func.count(Shipment.id)).desc(), Supplier.id).limit(5)).all()
        for r in rows:
            ref = e.add("facts", "suppliers/orders/shipments", f"{r.code}: {int(r.late)} late out of {r.total} completed deliveries.", signals={"late": int(r.late), "completed": r.total})
            if r.late:
                e.suggest("Review late deliveries with this supplier and confirm upcoming commitments.", ref)
    elif intent == "risk":
        ranked = select(Prediction.supplier_id, Prediction.id, Prediction.result,
                        func.row_number().over(partition_by=Prediction.supplier_id,
                            order_by=(Prediction.result["as_of"].as_string().desc(), Prediction.id.desc())).label("rn")
                        ).join(ModelVersion).where(ModelVersion.task == "supplier-risk").subquery()
        query = (select(ranked.c.id, ranked.c.result, Supplier.code).join(Supplier, Supplier.id == ranked.c.supplier_id)
                          .where(ranked.c.rn == 1))
        if args:
            query = query.where(ranked.c.result["risk_level"].as_string() == args[0])
        rows = db.execute(query.order_by(func.field(ranked.c.result["risk_level"].as_string(),
                          "High", "Medium", "Low"), Supplier.id).limit(5))
        for r in rows:
            ref = e.add("predictions", "ml_predictions", f"{r.code}: {r.result['risk_level']} predicted delivery risk "
                        f"for the 28 days after {r.result['as_of']} ({r.result['model_version']}).", prediction_id=r.id, signals={"risk": r.result["risk_level"]})
            e.suggest("Compare the risk estimate with recent delivery records before changing supplier allocation.", ref)
    elif intent in {"inventory", "shortages", "forecast"}:
        stock = select(Inventory.product_id, func.sum(Inventory.quantity).label("units")).group_by(Inventory.product_id).subquery()
        if intent == "inventory":
            rows = db.execute(select(Product.sku, stock.c.units).outerjoin(stock, stock.c.product_id == Product.id)
                              .order_by(Product.id).limit(10))
            for sku, units in rows:
                e.add("facts", "products/inventory", f"{sku}: " + ("no inventory balance recorded." if units is None else f"{units} units on hand."))
        else:
            horizon = args[0] if intent == "forecast" else 30
            ranked = select(Forecast.id, Forecast.product_id, Forecast.as_of, Forecast.predicted_quantity,
                            ModelVersion.version, func.row_number().over(partition_by=Forecast.product_id,
                            order_by=(Forecast.as_of.desc(), Forecast.id.desc())).label("rn")).join(ModelVersion).where(
                            Forecast.horizon_days == horizon).subquery()
            query = select(Product.sku, ranked, stock.c.units).join(Product, Product.id == ranked.c.product_id).outerjoin(
                    stock, stock.c.product_id == ranked.c.product_id).where(ranked.c.rn == 1)
            if intent == "shortages":
                query = query.where(ranked.c.as_of == now().date()-timedelta(days=1), ranked.c.predicted_quantity > stock.c.units)
            for r in db.execute(query.order_by(ranked.c.predicted_quantity.desc(), ranked.c.id).limit(5)):
                ref = e.add("predictions", "demand_forecasts", f"{r.sku}: predicted demand of {r.predicted_quantity:g} units "
                            f"for {horizon} days after {r.as_of} ({r.version}).", forecast_id=r.id, signals={"units": float(r.predicted_quantity), "horizon": horizon})
                if r.units is not None:
                    fact = e.add("facts", "inventory", f"{r.sku}: {r.units} units on hand.", signals={"units": int(r.units)})
                    e.suggest("Check open replenishment orders before adjusting stock.", fact, ref)
    else:
        start = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if intent == "spend":
            value = db.scalar(select(func.sum(OrderItem.quantity * OrderItem.unit_price)).join(Order)
                              .where(Order.ordered_at >= start, Order.status != "Cancelled"))
            e.add("facts", "orders/order_items", f"Non-cancelled purchase order value since {start.date()}: {value or 0}.")
        elif intent == "summary":
            count = db.scalar(select(func.count(Order.id)).where(Order.ordered_at >= start))
            deliveries = db.execute(select(func.count(Shipment.id), func.sum(func.if_(Shipment.delivered_at > Shipment.expected_at, 1, 0)))
                                    .where(Shipment.delivered_at >= start)).one()
            e.add("facts", "orders/shipments", f"Since {start.date()}: {count} purchase orders placed, "
                  f"{deliveries[0]} deliveries completed, {int(deliveries[1] or 0)} late.")
        else:
            raise HTTPException(422, "Unsupported report")
    return e


