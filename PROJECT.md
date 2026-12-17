# StockSense AI | Demo and interview guide

## Which version to open

For a quick demo, open StockSense.html in Chrome. It uses browser storage for one shop. Use Settings to export sales or back up your records. Storage may reset if you move the file, use a private window or clear the browser. Avoid sensitive data on shared devices. This edition uses seven-day sales plus reorder thresholds for purchases. Evaluation is a separate read-only ML study.

For the full application use StartWindows.bat with Python 3.12. Keep its terminal open and visit http://localhost:8000. Create a local account. The two editions use separate databases. The server adds authentication, employee roles, multi-user inventory, trained models, invoice OCR, offline sale retries, budget optimisation, reports, weather and Copilot. Optional Google and Gemini integrations require the owner's configuration. See README.md. No cloud account is required for the local core.

## 90-second demonstration

1. Show the empty dashboard. Add a product you have on hand, including its cost, sale price, quantity and reorder level.
2. Record a sale using Billing. Print that individual receipt and show how units and gross profit change. A recorded payment is bookkeeping only.
3. Add a customer in Khata. Record a credit sale and a partial payment. Show how revenue differs from cash collected.
4. In the full app, use Planner to compare shortage coverage with gross-margin optimisation using the same budget. On new accounts the system uses thresholds until enough history exists.
5. Select Evaluation, switch products and inspect the last orange bar. Explain the gap between the forecast and actual sales. The sales in this study never enter live stock.

## Reproducing the benchmark

D. Chen (2015), [Online Retail](https://doi.org/10.24432/C5BW33), UCI Machine Learning Repository. Original dataset licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). StockSense filters and aggregates weekly product counts and adds predictions and error metrics. Raw customer records are excluded.

Download the [original archive](https://archive.ics.uci.edu/static/public/352/online+retail.zip). In an extracted project with requirements installed, run "python benchmark_uci.py PATH_TO_ZIP". It regenerates benchmark.json. Model versions can affect results.

We took 26 complete seven-day periods ending 8 December 2011. We kept positive-price, positive-quantity UK transactions with numeric-leading product codes and removed cancellations. The 50 products were chosen by volume from items selling in at least 18 of the first 22 weeks. Three subsequent rolling weeks selected each product's method by mean absolute error. The final week was held out. We compared Ridge and Extra Trees against repeating the previous week and a trailing three-week mean.

| Method | Weighted absolute percentage error | Mean absolute error per product |
|---|---:|---:|
| Repeat previous week | 44.75% | 260.46 units |
| Per-product selection | 43.40% | 252.64 units |

The difference is 1.34 percentage points using unrounded values. WAPE is the sum of absolute forecast errors divided by total units sold. This is one high-volume sample during a holiday season at a UK online retailer. It does not prove an improvement at Indian shops, an increase in profit or reduction in waste. Returns were excluded, and missing sales can conceal stockouts.

## Engineering discussion

FastAPI checks the account and role before processing requests. Shop-scoped SQL transactions couple stock changes, receipts and credit records. SQLite is the default. PostgreSQL is optional. Offline bills use unique references so retries do not duplicate a sale. The planner uses integer programming for the margin objective. Large histories, stockouts, open registration and single-date expiry per product are deployment limitations.

## CV wording

Built a retail inventory and billing application with FastAPI, SQL, offline sale retries and budget-constrained replenishment. Evaluated weekly demand forecasting on 50 UCI retail products, reducing one-week WAPE from 44.75% to 43.40% versus a prior-week baseline.
