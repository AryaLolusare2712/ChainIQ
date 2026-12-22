# ChainIQ - An Intelligent Supply Chain Platform

**AI-powered supply chain intelligence, forecasting, and risk analysis.**

ChainIQ brings procurement, shipment tracking, inventory, and predictive analytics into one workspace. It helps teams monitor operations, estimate shipment delays and supplier risk, forecast demand, and explore evidence-backed reports with an optional Gemini-powered assistant.

![ChainIQ operations dashboard with demonstration data](docs/dashboard.png)

## Features

- **Operations:** Manage suppliers, products, purchase orders, shipments, warehouses, and inventory movements.
- **Predictions:** Estimate shipment delays and supplier risk; forecast demand over 7, 30, and 90 days.
- **Dashboards and alerts:** Explore operational charts, printable reports, and alerts for delays, supplier risk, and shortages.
- **Supply chain assistant:** Query permission-checked reports that distinguish MySQL facts, model predictions, and recommendations.
- **Access control:** JWT authentication and role-based permissions for analysts, procurement managers, supply chain managers, and administrators.

## Technology

| Layer | Technology |
| --- | --- |
| Frontend | React, Vite |
| Backend | Python, FastAPI, SQLAlchemy, Alembic |
| Database | MySQL |
| Machine learning | scikit-learn, XGBoost |
| AI assistant | Google Gemini (optional) |
| Deployment | Docker Compose, Nginx |

## Getting started

Use [Docker Compose](#docker-compose-deployment) for a containerized deployment or follow the local setup below. Docker setup requires a configured `.env` file and an initial administrator; prediction models must be registered before use.

> Models are trained on historical Olist data. Validate predictions against your own operational data before relying on them.

## Local setup

Run from the project root in PowerShell with Python 3.13, Node 24, and MySQL 8.0.16+ or Docker Compose.

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
Copy-Item -LiteralPath .env.example -Destination .env -ErrorAction Stop
```

Copy the environment template only on first setup. Generate a JWT secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and set JWT_SECRET in .env. Set unique database passwords and match the connection URL to the database user, password, host, port, and schema. URL-encode credentials inside the URL. Docker reads the MYSQL variables during volume initialization. With a native server, provision the database and grant the application user access to that database first.

```powershell
# Start your native MySQL server and create the configured database first.
# Once MySQL accepts connections
.venv/Scripts/alembic -c backend/alembic.ini upgrade head
.venv/Scripts/alembic -c backend/alembic.ini check
```

Load synthetic fixtures with the MySQL CLI. Adjust the port for a custom instance.

```powershell
mysql -h 127.0.0.1 -P 3306 -u chainiq -p chainiq -e "source database/seed_data.sql"
```

Start the following in separate terminals.

```powershell
.venv/Scripts/python -m uvicorn app.main:app --app-dir backend --port 8000
npm.cmd --prefix frontend run dev
```

Open http://127.0.0.1:5173 and select **Check connection**. To verify the proxied response and production build:

```powershell
Invoke-RestMethod http://127.0.0.1:5173/api/health
npm.cmd --prefix frontend run build
```

## Schema and verification

SQLAlchemy mappings live in `backend/app/models.py`. Alembic revision `0001` creates 17 domain tables covering users, procurement, shipments, inventory, demand observations, supplier metrics, forecasts, predictions, recommendations, alerts, and model versions. The seed inserts one synthetic supplier, product, and warehouse and supports replay.

For a migration round trip, use a dedicated disposable database. Downgrading removes its application tables and data.

```powershell
.venv/Scripts/alembic -c backend/alembic.ini upgrade head
.venv/Scripts/alembic -c backend/alembic.ini downgrade base
.venv/Scripts/alembic -c backend/alembic.ini upgrade head
.venv/Scripts/alembic -c backend/alembic.ini check
```


## Phase 2 API

Open http://127.0.0.1:8000/docs for request schemas and interactive calls. Sign in with email and password. Paste the access token into **Authorize**. JWTs expire after JWT_EXPIRE_MINUTES (default 30). Logout revokes the current session immediately.

| Role | Access |
|---|---|
| Analyst | Read catalog, orders, shipments, events, performance snapshots and inventory totals |
| Procurement Manager | Analyst access plus supplier, product and purchase-order writes |
| Supply Chain Manager | Analyst access plus dispatch and shipment tracking |
| Admin | All operations and user role assignment |

All users can update their email. Public registration defaults to disabled. For an empty database, create the first admin interactively with docker compose -p supplymind-phase7 exec backend python -m app.bootstrap_admin. The admin can create users and assign roles in Profile & settings. Set ALLOW_PUBLIC_REGISTRATION=true only when open Analyst access is intended. For an existing database with users and no admin, promote a verified account through a trusted MySQL administrator session.

Purchase orders snapshot product prices. Confirm an order before dispatch. Each dispatch ships the full order, and delivery updates both shipment and order in one transaction. Dates without an offset are interpreted as UTC. Supplier deletion deactivates the supplier. Referenced products cannot be deleted.

### Verification

Apply migration 0002 using the upgrade command above. Test requests use real MySQL tables within a transaction rolled back after each test. Use a development database.

```powershell
.venv/Scripts/python -m pip install -r backend/requirements-test.txt
$env:PYTHONPATH = 'backend'
.venv/Scripts/python -m pytest -q tests
```

Phases 1–7 are implemented.

## Phase 3 shipment delay prediction

The training unit is one Olist order handed to a carrier. The prepared dataset contains 95,958 eligible shipments from 99,441 source orders. It excludes missing timestamps, reversed event sequences, and promises already expired at dispatch. Olist promises are interpreted as end-of-day deadlines. Actual customer delivery supplies the label. The two model inputs are order-to-dispatch time and time remaining until the promised deadline, both measured in fractional days. Customer IDs are omitted. [Olist source data](https://github.com/olist/work-at-olist-data/blob/master/datasets/olist_orders_dataset.csv)

Dispatch dates define chronological train, validation and test windows. Rows with delivery outcomes unavailable before the next window are purged. Validation average precision selects the classifier, and validation F1 selects its operating threshold. Only the selected model is scored on the final period. Reported performance applies to eligible historical Olist deliveries. Local carrier performance requires separate evaluation.

The versioned Joblib model and JSON report live in `ml/saved_models`. To register the supplied model on a fresh migrated database:

```powershell
$env:PYTHONPATH = 'backend'
.venv/Scripts/python ml/register_delay.py ml/saved_models/delay-1101d1c5e453a98d.json
```

To rebuild the prepared CSV and train all three candidates:

```powershell
New-Item -ItemType Directory -Force .local | Out-Null
Invoke-WebRequest https://raw.githubusercontent.com/olist/work-at-olist-data/master/datasets/olist_orders_dataset.csv -OutFile .local/olist_orders.csv
$env:PYTHONPATH = 'backend'
.venv/Scripts/python ml/train_delay.py .local/olist_orders.csv
```

Register the JSON path printed by training to serve a newly generated version. The API uses the most recently inserted shipment-delay model registration. All authenticated roles may request a dispatch-time estimate for an undelivered shipment through POST /api/predictions/shipment-delay with `{"shipment_id": 1}` using an existing shipment ID. The response includes the stored prediction ID, probability, operating threshold, risk band and model version. GET /api/predictions/history supports shipment_id, limit and offset. Each successful POST records a new historical prediction.

## Phase 4 supplier risk and demand

Training joins the public [Olist item lines](https://github.com/olist/work-at-olist-data/blob/master/datasets/olist_order_items_dataset.csv) to the Phase 3 source orders. Risk labels describe the share of completed deliveries that arrive late over the next 28 days. Low is at most 5%, medium is over 5% through 15%, and high is over 15%. Multi-seller orders are excluded because customer delivery timestamps cannot distinguish their sellers. The evaluation covers sellers with at least five deliveries per historical 28-day window and at least one in the target period. The API can only check historical activity. Results are conditional on at least one future delivery.

Demand is purchased item count per product, including orders later cancelled. This measures observed purchases and misses unmet demand during stockouts. The training cohort consists of the 100 most-purchased products through February 2017. Each forecast estimates total units in the following 7, 30 or 90 days from the preceding 56 daily observations. The API requires explicit zeroes for observed days without purchases.

Weekly origins use end-of-day data. Training labels end before November 1, 2017, and validation labels end before April 1, 2018. Test origins begin on or after April 1, 2018. Samples crossing either selection boundary are purged. Overlapping windows within each partition make individual errors correlated.

Validation macro-F1 selects among logistic regression, Random Forest and XGBoost for supplier risk. Validation MAE selects among linear regression, Random Forest and XGBoost independently for each demand horizon. Each saved JSON includes split dates, validation comparisons and held-out metrics. Demand MAPE excludes zero actual totals and reports the denominator count. Supplier importance is global permutation importance on validation data. Small or negative values indicate weak evidence for a feature's importance.

### Reproduction and serving

Run from the repository root in PowerShell. The two training commands require the original Olist orders and item files. The prepared datasets, model artifacts and metrics are included.

```powershell
$env:PYTHONPATH = 'backend'
Invoke-WebRequest https://raw.githubusercontent.com/olist/work-at-olist-data/master/datasets/olist_order_items_dataset.csv -OutFile .local/olist_items.csv
.venv/Scripts/python ml/train_planning.py .local/olist_orders.csv .local/olist_items.csv
Get-ChildItem ml/saved_models/demand-*.json | ForEach-Object { .venv/Scripts/python ml/register_delay.py $_.FullName }
.venv/Scripts/python database/seed_planning_demo.py
.venv/Scripts/python -m pytest -q tests
```

The seed creates explicitly synthetic operational history and prints its supplier and product IDs. It is separate from model training. Use those IDs and `"as_of": "2025-12-31"` with the authenticated endpoints below. The default date is yesterday in UTC.

| POST endpoint | Request fields | MySQL output |
|---|---|---|
| /api/predictions/supplier-risk | supplier_id, optional as_of | ml_predictions with class, probabilities, historical features and model version |
| /api/predictions/demand | product_id, optional as_of and horizon_days | demand_forecasts with estimated units and model version per horizon |

Omitting horizon_days saves all three forecasts in one transaction. Insufficient history returns HTTP 409. Existing Phase 1 tables support both endpoints.

## Phase 5 supply chain assistant

Apply migration 0003, start the API and Vite, then open http://127.0.0.1:5173/assistant. Sign in. The browser keeps the access token in memory. Conversations are private to the signed-in account. Select a previous conversation or ask a follow-up such as “What should we do next?”

Set GEMINI_API_KEY in the server's .env and GEMINI_MODEL to a generateContent model enabled for that key, then restart FastAPI. The provider uses the Gemini HTTPS REST API with a server-side key header. [Gemini API keys](https://ai.google.dev/gemini-api/docs/api-key)

POST /api/ai/chat accepts a question and optional conversation_id. GET /api/ai/conversations lists your threads, and GET /api/ai/conversations/{id} returns the latest turns first. History rechecks current report permissions. All registered roles can request operational reports. Purchase spending is restricted to Procurement Manager and Admin.

| Example | Scope |
|---|---|
| Why is shipment #3 at risk? | Shipment status, expected delivery and latest stored dispatch-time prediction |
| Compare supplier 1 and supplier 6 | Observed late and completed deliveries for both suppliers |
| Which suppliers have the highest delays? | Five highest observed late-delivery fractions |
| Which suppliers are high risk? | Up to five latest supplier estimates, ordered by risk |
| What is our inventory situation? | Up to ten SKU balances, including missing balance records |
| Show the 90-day demand forecast | Up to five latest per-product forecasts at the requested horizon (default 30 days) |
| Which products may face shortages next month? | Latest 30-day forecasts issued as of yesterday that exceed recorded on-hand units |
| Summarize this month | Month-to-date orders, completed deliveries and late deliveries |

Each answer contains **MySQL facts**, **ML predictions** and **recommendations**. Evidence IDs connect advice to its sources. An empty section means no evidence of that type was returned. Stock comparisons exclude inbound orders. No matching shortage records can also mean forecasts or inventory balances are missing.

Local routing selects predefined SQLAlchemy read templates and bound parameters. Gemini receives the report type, selected numeric or categorical signals, evidence IDs and permitted advice. Raw questions, account details, SKU and supplier identifiers, and conversation history stay local. Gemini prioritizes evidence and selects advice by ID. If Gemini selects no advice and predefined advice is available, the first predefined recommendation is included with recommendation_source set to local_fallback. The backend validates these references and renders all factual statements directly from query results. Recommendations are advisory and do not modify operational records.

The response's provider field distinguishes Gemini from local reports generated without a key, after a provider error, or after invalid output. The test suite uses an HTTP test double for Gemini and real MySQL for grounding and permissions.

## Phase 6 operations workspace

Apply Alembic revision 0004, run npm ci in frontend, and start FastAPI and Vite using the setup commands above. Open http://127.0.0.1:5173 and sign in. Administrators can provision users. The workspace uses the existing API permissions for procurement, logistics and administration. System status is available before and after sign-in.

The overview and printable report use GET /api/analytics/dashboard. Filters select orders by order date, supplier, included product and shipment status. Monthly shipment activity is grouped by order month. Late shipments include open overdue shipments and completed late deliveries. Risk uses the latest stored date per supplier. The shortage count compares yesterday's 30-day forecasts against recorded inventory. **Reports → Print / save PDF** uses the browser print dialog.

The catalog supports search, paging and linked record details. Procurement roles can maintain suppliers and products, create multi-line purchase orders and update their status. Logistics roles can dispatch confirmed orders and record delivery events. The planning pages show saved model outputs and support new predictions. With the Phase 4 demo seed, use the synthetic supplier or product and the latest completed UTC day as the history date.

Every five minutes the running API evaluates overdue deliveries, predicted shipment delays, supplier deterioration or high risk, 30-day shortages, and order volumes over twice the average of the preceding ten orders. Managers can also select **Check now**. Scans use unique source keys and preserve resolved alerts. Analysts have read access.

### Workflow checks

With the local API, Vite (or Vite preview with the API proxy), MySQL and Phase 4 synthetic fixtures running:

```powershell
$env:PYTHONPATH = 'backend'
.venv/Scripts/python -m pytest -q tests
.venv/Scripts/python tests/browser_workflows.py
npm.cmd --prefix frontend run build
```

The browser check uses installed Edge by default. Set SM_BROWSER to chrome to use installed Chrome. It creates a short-lived admin and scoped catalog and shipment records, verifies committed state and removes those fixtures. Forecast and supplier-risk requests add history for the existing synthetic planning entities.

## Docker Compose deployment

Install Docker Desktop with Compose. In .env, set MYSQL_DATABASE, MYSQL_USER, MYSQL_PASSWORD, MYSQL_ROOT_PASSWORD and JWT_SECRET. Set COMPOSE_DATABASE_URL to a SQLAlchemy URL using host mysql and the same database credentials. URL-encode special characters in the URL password. Set GEMINI_API_KEY and GEMINI_MODEL for the assistant. The local DATABASE_URL is separate.

```powershell
docker compose -p supplymind-phase7 up --build -d
docker compose -p supplymind-phase7 ps
Invoke-RestMethod http://127.0.0.1:8080/api/health
docker compose -p supplymind-phase7 exec backend python /app/ml/register_delay.py /app/ml/saved_models/delay-1101d1c5e453a98d.json
Get-ChildItem ml/saved_models/demand-*.json | ForEach-Object { docker compose -p supplymind-phase7 exec backend python /app/ml/register_delay.py "/app/ml/saved_models/$($_.Name)" }
```

Open http://127.0.0.1:8080. MySQL data persists in the Compose volume. The migration service runs before the API starts. Restart after changing environment values with docker compose -p supplymind-phase7 up -d. Back up the database before upgrading. Model registration uses the shipped artifacts and is required before requesting predictions.


Register the current supplier model after the demand models:

```powershell
docker compose -p supplymind-phase7 exec backend python /app/ml/register_delay.py /app/ml/saved_models/supplier-risk-2d831e226b0d7907.json
```

Supply Chain Managers and Admins can import daily demand on the forecast page. Upload CSV with header day,quantity and one nonnegative integer per completed UTC day, including explicit zeroes. PUT /api/predictions/demand/observations accepts up to 3,660 days per request.

Supplier risk and demand use the latest completed UTC day, evaluated at request time using currently stored records, including corrections. New demand forecasts persist the ordered 56-day input snapshot. Existing forecasts may have no snapshot. Supplier-risk and shipment predictions retain the model input features; historical replay remains unavailable. The new model includes periods with at least one future delivery. Zero-delivery periods have no defined late-rate label. Previous predictions retain their original model version.

Authentication applies persistent 60-second rolling limits per client IP and per IP/account pair before password hashing. A different IP cannot lock an account. Nginx also limits requests per client IP; distributed attempts remain subject to those per-IP limits. Compose trusts forwarding headers only from Nginx at PROXY_FRONTEND_IP on its dedicated proxy network. Nginx overwrites the forwarded client address and applies an additional per-client limit. For concurrent deployments or subnet conflicts, assign each project a non-overlapping PROXY_SUBNET, distinct PROXY_FRONTEND_IP and PROXY_BACKEND_IP inside that subnet, and a different FRONTEND_PORT. These settings are interpolated into both network assignments and the trusted proxy address. Keep the backend private and update the trusted address if the proxy network configuration changes. Expired buckets are removed during scheduled alert scans.

The report prints all matching shipments. The overview lists eight recent shipments. Forecast charts display the latest 30-day forecast for each matching product.







### Supplier-risk model comparison

Run `$env:PYTHONPATH = 'backend'; .venv/Scripts/python ml/evaluation/evaluate_supplier_risk.py` to reproduce the candidate comparison. Validation macro-F1 selects a candidate without tuning on the held-out test period. The validation winner scored 0.335 macro-F1 on the test period versus 0.343 for the currently deployed model. The existing model remains deployed. Results are conditional on future deliveries and overlapping windows are correlated.

### Inventory and supplier quality

Supply Chain Managers and Admins can create warehouses and record inventory movements from a product detail page. Each movement includes an idempotent request ID, is committed with its balance change, and rejects negative stock. A missing balance is displayed as unknown. Procurement Managers and Admins can record daily inspected and defective counts on supplier details. Delivery reliability is calculated from completed shipments. Defect rate uses inspection counts, or the latest legacy supplier metric where no inspections exist.

New demand forecasts store their exact 56 daily inputs with the model version. Older rows remain available with a null snapshot. The supplier-risk model is evaluated on historical Olist data; validate it on the intended business's operational history before relying on its estimates.

The assistant supports predefined reports, including open shipments, outstanding orders, inventory, demand, supplier risk, and delivery performance. It offers supported examples for unrecognized questions. Raw questions remain local.

## License

This project is licensed under the [MIT License](LICENSE).
