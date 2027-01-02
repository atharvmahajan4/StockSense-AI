# StockSense AI

**Retail operations and demand intelligence | FastAPI · Inventory · Machine learning**

StockSense combines shop management with data-driven replenishment: record purchases and sales, monitor stock and expiry dates, manage customer credit, and use historical sales to estimate demand.

[Hosted application](https://stocksense-launch.onrender.com/) · [Demo and interview guide](PROJECT.md) · [Indian retail evaluation](INDIA.md)

## Engineering highlights

- Inventory and billing workflows with barcode scanning, supplier records, customer credit and receipts.
- Demand forecasting with rolling historical validation and baseline comparison; replenishment recommendations depend on available sales history.
- Separate historical evaluation data from live shop transactions.
- Role-based access, local SQLite or optional PostgreSQL, backup and recovery workflows.
- English/Hindi-oriented retail experience, charts, CSV/Excel data exchange and optional AI-assisted reports.

**Stack:** Python · FastAPI · SQLite/PostgreSQL · scikit-learn · JavaScript · Docker

**Review note:** This is a portfolio project. Historical forecast results do not establish performance in every shop; hosted and physical-device integrations depend on configuration.

## User and setup guide

**[Open StockSense AI ↗](https://stocksense-launch.onrender.com/)**

Sign in or create a shop to manage inventory, record sales and explore demand forecasts. The first visit after a period of inactivity may take about a minute.

See [Indian kirana evaluation](INDIA.md) for reproducible historical results.

Windows par Python 3.11 or 3.12 install karo. ZIP extract karke StartWindows.bat double-click karo. First run needs internet for Python packages. Keep terminal open. Visit http://localhost:8000 if the tab does not open. Ctrl+C stops the server.

Manual start from extracted directory
    python -m pip install -r requirements.txt
    python -m uvicorn app:app --host 127.0.0.1

Create a shop account with a fresh local password. Email is a login identifier only. No verification or recovery yet. Inventory → Add product → enter prices in rupees and whole units → Billing → choose product → Add to bill → Record sale. Check Receipts and Overview. Quick Restock assumes unchanged unit cost. Use Purchases for supplier records and updated costs. Gross profit excludes expenses. Receipts record sales only, without GST calculations or payment processing.

Data stays in stock.sqlite next to app.py. Keep it private and back it up with the server stopped. Run one local server. Refresh after changes on another tab. Do not expose publicly. This prototype has no production abuse controls or managed backups.

## Optional Google signup
Create a Web application OAuth client in Google Cloud with http://localhost:8000 as authorized JavaScript origin. Configure consent and test users if applicable. Save only the Web Client ID in google-client.txt and restart. Alternatively in Windows Command Prompt in the extracted folder run

    set "GOOGLE_CLIENT_ID=YOUR_WEB_CLIENT_ID"
    StartWindows.bat

No client secret required. Google creates a separate My shop workspace even if a matching local email exists. Requires internet. Live Google flow pending verification.
https://developers.google.com/identity/gsi/web/guides/verify-google-id-token

## Backend tests in development
    python -m pip install httpx
    python test_stock.py

## Forecasting research
UCI Online Retail https://archive.ics.uci.edu/dataset/352/online+retail is UK online retail, useful for testing pipeline logic only. An aggregated UCI historical benchmark is included separately from live records. The planner fits models on demand. Stockouts and missed sales may bias estimates. Keep benchmark data separate from shop transactions.

## Upgrade from 0.1–0.6
Stop the old server first. Keep a backup of the old stock.sqlite. Extract this release into a fresh folder. Before the first launch, copy your previous stock.sqlite into the new StockSense folder alongside app.py. Existing rows are kept and new tables are created on startup. Do not overwrite a database with new transactions. No test data ships in the ZIP.

## Purchases and Khata
1. Inventory mein product banao. Supplier se aane wale units ko opening stock mein mat gino.
2. Purchases mein supplier add karo, product select karo, quantity aur unit cost daalo. Save purchase adds stock once and recalculates weighted average cost rounded to paise. Quick Restock dobara mat karo.
3. Khata mein customer add karo. Billing mein product add karke Payment dropdown mein customer select karo. Record sale deducts stock and adds the full amount to Khata.
4. Khata mein payment record karo. An account can receive partial payments up to the amount owed. Receipts preserve the original sale type even after repayment. Sales include credit transactions, so revenue differs from cash collected.

Single currency INR. Supplier payments, credit terms, payment gateway and mixed tender are not implemented. Use fictional contacts for initial testing.

## Version 0.3
Use localhost:8000. Inventory → Add product → Scan barcode, read photo or enter the code. Existing items can be linked by clicking Link code. Use the second scanner beside the stock filters to search. Billing → scan to add one unit per successful scan. A USB keyboard-style scanner can type the code followed by Enter. Check quantity before recording. Codes identify your own saved products only. Camera permission is optional. Processing is local in the browser using ZXing (see THIRD_PARTY.md).

Overview supports 7/30 days and sales/gross profit. Hover, tap or tab over bars to inspect amounts. Negative amounts appear orange using absolute height. Theme persists in your browser.

Tested with generated EAN-13 imagery and a simulated camera feed, plus supplier, ledger and inventory checks. Physical cameras, Windows launcher and live Google credentials still need device-specific checks. Keep google-client.txt and stock.sqlite private when sharing your project.

## 0.4 guide
Windows 64-bit Python 3.11 or 3.12 recommended. First install includes local OCR models and may take several minutes. The photos go to the local FastAPI process. No external OCR API or paid key required.

- Files → Template → Excel or CSV. Enter new products, rupee prices and whole units. Use text for barcodes to preserve zeros. Keep all headers. Import previews up to 1,000 rows, rejects duplicate names or codes and rolls back the entire import if one row fails. Download inventory or itemised sales from Files. A spreadsheet is not a full database backup.
- Files → Invoice scanner. Use a straight, printed English JPG/PNG with rows like "Rice 5 42.00 210.00" (name, units, unit cost, optional amount). Review line by line, including tax, discounts and totals yourself. Match to existing products and confirm the supplier. Recognition can miss or misread lines. Invoice header, taxes and amounts are not automatically reconciled. Rescanning the same file creates a new draft. Never confirm the same purchase twice.
- Reports → set one expiry per item. Separate batches require separately named items. Save each date before editing the next. A date before today's server date blocks the sale. Restocking preserves that date. Check it before receiving new stock. Review inactive stock after 30 days. Old products start tracking age on upgrade. Use Print / PDF in the browser.
- Planner → set a budget. Suggested units use recorded average costs, not live quotes. For 4–11 weeks the forecast selects the smaller absolute error on the last complete seven days between a three-week mean and prior week. This single comparison is not a validated ML model. Replenishment uses forecast + alert level minus stock. Without history only the alert level applies. The original shortage mode is a heuristic. Server and browser should use the same time zone.

## PostgreSQL option
SQLite remains the default. For an empty, separate PostgreSQL database with table creation privileges, set the STOCKSENSE_POSTGRES environment variable to its connection URI before starting. Keep secrets outside this folder. Tables are created automatically. This does not transfer SQLite data. Unset the variable and restart to use your original SQLite file. Do not run test_stock.py with any production credentials.

## Verification
Local SQLite and isolated PostgreSQL API tests passed. Chromium tested with a synthetic two-row invoice, simulated camera, and generated barcode. Physical devices, real supplier layouts and live Google sign-in need separate checks. For local use only.

## 0.5 • Shop Copilot and forecasting

- Copilot → try “Aaj kitna profit hua?”, “Top products 30 days”, “Kitna udhaar baki hai?” or “₹5000 mein kya kharidu?”. A local character TF-IDF model matches a question to predefined read-only reports. Check the source and dates shown. Answers are in English. This is a limited intent assistant with no external LLM calls. It may misunderstand unfamiliar questions. It never places an order.
- Planner → enter a budget to train on your recorded sales. For separate evaluation open “Test a historical CSV”. This mode does not require sharing a database or entering fake receipts. Use a UTF-8 CSV smaller than 4 MB. Header must be date,product,units with YYYY-MM-DD, product name and whole units sold that day. Maximum 50,000 rows and 250 products. Each row adds units. Include zero-sales boundary dates. Files are processed in memory on the app server and never merged into shop data. Do not upload customer details.
- The newest completed day ends the last week. For CSV, the last date in the file is treated as complete. The system uses up to 26 weeks. Missing days count as zero. Partial weeks are dropped. No stockout, festival or weather corrections. Sales may understate true demand.
- With 12 complete weeks (9 if at least 10 products qualify) and positive training sales before the last four weeks, Ridge, Extra Trees, Random Forest and Huber Gradient Boosting train across eligible products within one shop or one CSV. Inputs include four weekly lags, differences, mean, range and zero counts. Each week only uses earlier training weeks. Three rolling prediction weeks choose the lowest average absolute error against last-week and three-week baselines. A separate fourth week shows actual versus predicted demand. Models refit with the full available history for the next week. One holdout week is limited evidence. No claim of real-world performance is made.
- /health shows service and configuration flags only. A configured client ID does not prove that Google sign-in works. Automated tests cover locally signed tokens, issuer/audience mismatch and expiry. Real sign-in requires your Google Web OAuth client with the exact origin for this deployment.

## Packaging and hosting

- Source root is the folder containing Dockerfile. Exclude local databases, credentials and private files from any repository. The optional local google-client.txt file is excluded from this build.
- For Docker Compose create a private .env file with DB_PASSWORD set to a long random alphanumeric value. Optionally set GOOGLE_CLIENT_ID. Run docker compose up --build. Open http://localhost:8000. This uses a separate PostgreSQL database and a named Docker volume. Back it up before changing the service.
- For a Render test deployment use this folder as the repository root. render.yaml requests a free web instance. The blueprint requests a new free PostgreSQL database with private connectivity. It expires after 30 days. Export test data before expiry. Do not use for permanent records. Add GOOGLE_CLIENT_ID in Render after obtaining the service URL. Register the exact HTTPS origin in Google. Cloud mode needs RENDER_EXTERNAL_HOSTNAME or STOCKSENSE_HOST and uses secure cookies. Check /health and sign in on the live host. OCR and model training can exceed a small instance's memory. No paid resources have been provisioned.
- CI definition runs checks and builds the image on a GitHub runner. Docker and hosted CI were not run in this environment. The local test suite covers API workflows, synthetic data, offline Google token validation and forecast leakage checks. No cloud service is connected to this ZIP. Before public use add managed backups, verified accounts, monitoring and shared rate limiting across workers. Current throttles are per process.

## 0.6 • Start here

- Windows par ZIP extract karke StartWindows.bat kholo. Python 3.12 x64 and internet are needed on first install. For upgrades, stop the old server and back up its stock.sqlite before copying it into the new folder. Finish pending bills first. Never copy a live database.
- Team → Create login. Use a new login identifier for each employee. Cashiers see the product catalogue without costs and their own paid bills. Managers have operations access. Accountants can read reports, export files and receive payments. Only the owner manages access. Disable signs out that employee. For email accounts, change the initial password under Sync. Account email addresses are not verified.
- Billing → Record sale. When disconnected, keep the already-loaded page open. Sync shows outstanding bills, using local browser storage on the same device. Pending bills are not encrypted on disk. Use a trusted device. Opening the site from scratch still needs the server. Successful reconnection retries matching-account sales using unique IDs. Server time at sync is the receipt timestamp. Stock, price or access conflicts need review. Check existing receipts before removing a pending copy. A removed unsynced sale must be entered again if still required.
- Planner → Get forecast. Enter an Indian city. Only the city and its coordinates go to Open-Meteo. Review its commercial terms before business use. Indian holiday dates are calendar estimates. Enter a manual demand adjustment for a local event. The live weather is context, not a trained causal effect. No forecast is fabricated if history is missing.
- Planner → Maximise potential gross margin. The integer model maximises listed price less average cost for each purchased unit within the budget and forecast-plus-buffer shortfall. It assumes full sale of purchased units. Excludes carrying cost, supplier pack rules, returns and expiry losses. Shortage mode remains available.
- Optional Gemini explanation. Set GEMINI_API_KEY and GEMINI_MODEL through the server environment, never inside uploaded files. Cloud mode also requires STOCKSENSE_ENABLE_GEMINI=1. A local report is shown first. The separate Gemini button asks before sending up to 2,200 characters of that report to Google. Charges may apply. Keep this disabled on public deployments with open registration. Live Gemini and Google login were not tested with personal credentials.
- Hosting files are included. This is a development build. Docker, CI, Render deployment and physical device compatibility are not verified. An optional uploader in the release ZIP uses the packaged source archive only. It requires GitHub CLI login as atharvmahajan4 and creates a private StockSense-AI repo. It does not provision cloud resources or upload your database.

## Shop operations update

- Billing uses integer paise. The flat discount is applied before optional additional GST. Set GST to zero for inclusive prices. Receipts are sales summaries. UPI and card selections record the mode, without charging the customer. Record a partial sale by selecting a customer and entering the amount received now. Later Khata collections are allocated oldest outstanding bill first.
- Owner returns restore stock and restate the original bill and its reporting date. Use only for resellable stock. Settle external refunds independently. Older bills lack unit cost snapshots. Paid-down credit bills require manual reconciliation. Discounted and taxed bills allow full cancellation only. Product profit covers bills with saved costs. Net figures subtract only recorded expenses.
- Use Inventory → + Batch to create a separately named stock row with its own expiry and optional distinct barcode. Do not record the same opening stock again through Purchases. Stock at risk is not a booked write-off.
- Existing purchases without payment records are excluded from dues. Blank supplier payment means paid in full. Prior payment methods remain unspecified.
- Files → Encrypted shop backup creates an owner-only snapshot. Keep its password separate. For local disaster recovery, install the dependencies in a fresh Python 3.12 checkout without a configured remote database. Before starting the app run `python restore.py path/to/file.ssbackup`. Use owner@backup.local and the backup password locally. Staff credentials, sessions, pending device bills and recovery codes are excluded. The restored local database is unencrypted. Keep it private. This never overwrites an existing stock.sqlite or restores to production.
- Set up a single-use recovery code in Sync before losing a password. New codes invalidate old ones and expire after 90 days. Google logins use Google recovery.
- Weather uses Open-Meteo with MET Norway Locationforecast as a secondary source. The latter shows maxima of the remaining sampled values for each India-local day, with no rain percentage. MET Norway data licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), aggregated from https://api.met.no/. A browser retry may send city/coordinates directly to Open-Meteo. A festival scenario is a manual assumption.
