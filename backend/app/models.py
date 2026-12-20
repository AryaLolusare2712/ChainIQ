from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer,
                        JSON, Numeric, String, Text, UniqueConstraint, func, text)
from sqlalchemy.orm import DeclarativeBase, mapped_column


class Base(DeclarativeBase):
    pass


class Record(Base):
    __abstract__ = True
    id = mapped_column(Integer, primary_key=True)
    created_at = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"))


class User(Record):
    __tablename__ = "users"
    email = mapped_column(String(191), unique=True, nullable=False)
    password_hash = mapped_column(String(255), nullable=False)
    role = mapped_column(String(255), nullable=False)


class Supplier(Record):
    __tablename__ = "suppliers"
    code = mapped_column(String(191), unique=True, nullable=False)
    name = mapped_column(String(255), nullable=False)
    location = mapped_column(String(255), nullable=False)
    contact_email = mapped_column(String(255), nullable=True)
    active = mapped_column(Boolean, server_default=text('1'), nullable=False)


class Product(Record):
    __tablename__ = "products"
    sku = mapped_column(String(191), unique=True, nullable=False)
    name = mapped_column(String(255), nullable=False)
    category = mapped_column(String(255), nullable=False)
    price = mapped_column(Numeric(14, 2), nullable=False)


class Warehouse(Record):
    __tablename__ = "warehouses"
    code = mapped_column(String(191), unique=True, nullable=False)
    name = mapped_column(String(255), nullable=False)
    location = mapped_column(String(255), nullable=False)


class Order(Record):
    __tablename__ = "orders"
    number = mapped_column(String(191), unique=True, nullable=False)
    supplier_id = mapped_column(ForeignKey("suppliers.id"), index=True, nullable=False)
    status = mapped_column(String(255), nullable=False)
    ordered_at = mapped_column(DateTime, index=True, nullable=False)


class OrderItem(Record):
    __tablename__ = "order_items"
    __table_args__ = (UniqueConstraint('order_id', 'product_id'), CheckConstraint('quantity > 0 AND unit_price >= 0'),)
    order_id = mapped_column(ForeignKey("orders.id"), index=True, nullable=False)
    product_id = mapped_column(ForeignKey("products.id"), index=True, nullable=False)
    quantity = mapped_column(Integer, nullable=False)
    unit_price = mapped_column(Numeric(14, 2), nullable=False)


class Shipment(Record):
    __tablename__ = "shipments"
    tracking_number = mapped_column(String(191), unique=True, nullable=False)
    order_id = mapped_column(ForeignKey("orders.id"), index=True, nullable=False)
    origin = mapped_column(String(255), nullable=False)
    destination = mapped_column(String(255), nullable=False)
    transport_mode = mapped_column(String(255), nullable=False)
    distance_km = mapped_column(Numeric(14, 4), nullable=False)
    status = mapped_column(String(255), nullable=False)
    expected_at = mapped_column(DateTime, index=True, nullable=False)
    delivered_at = mapped_column(DateTime, index=True, nullable=True)


class ShipmentEvent(Record):
    __tablename__ = "shipment_events"
    shipment_id = mapped_column(ForeignKey("shipments.id"), index=True, nullable=False)
    occurred_at = mapped_column(DateTime, index=True, nullable=False)
    status = mapped_column(String(255), nullable=False)
    location = mapped_column(String(255), nullable=False)


class Inventory(Record):
    __tablename__ = "inventory"
    __table_args__ = (UniqueConstraint('warehouse_id', 'product_id'), CheckConstraint('quantity >= 0'),)
    warehouse_id = mapped_column(ForeignKey("warehouses.id"), index=True, nullable=False)
    product_id = mapped_column(ForeignKey("products.id"), index=True, nullable=False)
    quantity = mapped_column(Integer, nullable=False)


class InventoryMovement(Record):
    __tablename__ = "inventory_movements"
    external_key = mapped_column(String(36), unique=True, nullable=True)
    inventory_id = mapped_column(ForeignKey("inventory.id"), index=True, nullable=False)
    quantity_delta = mapped_column(Integer, nullable=False)
    reason = mapped_column(String(255), nullable=False)
    occurred_at = mapped_column(DateTime, index=True, nullable=False)


class DemandObservation(Record):
    __tablename__ = "demand_observations"
    __table_args__ = (UniqueConstraint('product_id', 'day'), CheckConstraint('quantity >= 0'),)
    product_id = mapped_column(ForeignKey("products.id"), index=True, nullable=False)
    day = mapped_column(Date, index=True, nullable=False)
    quantity = mapped_column(Integer, nullable=False)


class SupplierMetric(Record):
    __tablename__ = "supplier_metrics"
    __table_args__ = (UniqueConstraint('supplier_id', 'as_of'),)
    supplier_id = mapped_column(ForeignKey("suppliers.id"), index=True, nullable=False)
    as_of = mapped_column(Date, index=True, nullable=False)
    on_time_rate = mapped_column(Numeric(14, 4), nullable=False)
    average_delay_days = mapped_column(Numeric(14, 4), nullable=False)
    defect_rate = mapped_column(Numeric(14, 4), nullable=False)
    fulfillment_rate = mapped_column(Numeric(14, 4), nullable=False)
    cancellation_rate = mapped_column(Numeric(14, 4), nullable=False)


class SupplierQuality(Record):
    __tablename__ = "supplier_quality"
    __table_args__ = (UniqueConstraint("supplier_id", "day", name="uq_supplier_quality_day"),
                      CheckConstraint("inspected > 0 AND defective >= 0 AND defective <= inspected",
                                      name="ck_supplier_quality_counts"))
    supplier_id = mapped_column(ForeignKey("suppliers.id"), index=True, nullable=False)
    day = mapped_column(Date, nullable=False)
    inspected = mapped_column(Integer, nullable=False)
    defective = mapped_column(Integer, nullable=False)


class ModelVersion(Record):
    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint('task', 'version'),)
    task = mapped_column(String(255), nullable=False)
    version = mapped_column(String(255), nullable=False)
    artifact_uri = mapped_column(String(255), nullable=False)
    metrics = mapped_column(JSON, nullable=False)


class Prediction(Record):
    __tablename__ = "ml_predictions"
    __table_args__ = (CheckConstraint('(shipment_id IS NULL) <> (supplier_id IS NULL)'),)
    model_version_id = mapped_column(ForeignKey("model_versions.id"), index=True, nullable=False)
    shipment_id = mapped_column(ForeignKey("shipments.id"), index=True, nullable=True)
    supplier_id = mapped_column(ForeignKey("suppliers.id"), index=True, nullable=True)
    features = mapped_column(JSON, nullable=False)
    result = mapped_column(JSON, nullable=False)


class Forecast(Record):
    __tablename__ = "demand_forecasts"
    __table_args__ = (CheckConstraint('horizon_days > 0 AND predicted_quantity >= 0'),)
    model_version_id = mapped_column(ForeignKey("model_versions.id"), index=True, nullable=False)
    product_id = mapped_column(ForeignKey("products.id"), index=True, nullable=False)
    as_of = mapped_column(Date, index=True, nullable=False)
    horizon_days = mapped_column(Integer, nullable=False)
    predicted_quantity = mapped_column(Numeric(14, 4), nullable=False)
    input_snapshot = mapped_column(JSON, nullable=True)


class Recommendation(Record):
    __tablename__ = "ai_recommendations"
    user_id = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    prediction_id = mapped_column(ForeignKey("ml_predictions.id"), index=True, nullable=True)
    forecast_id = mapped_column(ForeignKey("demand_forecasts.id"), index=True, nullable=True)
    body = mapped_column(Text, nullable=False)


class Alert(Record):
    __tablename__ = "alerts"
    source_key = mapped_column(String(191), unique=True, nullable=True)
    category = mapped_column(String(255), nullable=False)
    severity = mapped_column(String(255), nullable=False)
    description = mapped_column(Text, nullable=False)
    shipment_id = mapped_column(ForeignKey("shipments.id"), index=True, nullable=True)
    supplier_id = mapped_column(ForeignKey("suppliers.id"), index=True, nullable=True)
    product_id = mapped_column(ForeignKey("products.id"), index=True, nullable=True)
    resolved_at = mapped_column(DateTime, index=True, nullable=True)



class LoginSession(Record):
    __tablename__ = "login_sessions"
    token_id = mapped_column(String(36), unique=True, nullable=False)
    user_id = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    expires_at = mapped_column(DateTime, index=True, nullable=False)


class Conversation(Record):
    __tablename__ = "ai_conversations"
    user_id = mapped_column(ForeignKey("users.id"), index=True, nullable=False)


class AssistantTurn(Record):
    __tablename__ = "ai_turns"
    conversation_id = mapped_column(ForeignKey("ai_conversations.id"), index=True, nullable=False)
    question = mapped_column(Text, nullable=False)
    intent = mapped_column(String(32), nullable=False)
    answer = mapped_column(JSON, nullable=False)



class AuthThrottle(Base):
    __tablename__ = "auth_throttles"
    bucket_key = mapped_column(String(64), primary_key=True)
    window_id = mapped_column(BigInteger, nullable=False, index=True)
    attempts = mapped_column(Integer, nullable=False)


class AuthAttempt(Base):
    __tablename__ = "auth_attempts"
    id = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    bucket_key = mapped_column(ForeignKey("auth_throttles.bucket_key", ondelete="CASCADE"), index=True, nullable=False)
    occurred_ms = mapped_column(BigInteger, nullable=False)

