# Indian kirana backtest

## v0.9 paired evaluation

Both engines see the same past observations. Compare forecasts for periods 10–12 only, when the new pooled model has sufficient data. The upgrade.wape array lists v0.9 then v0.8. Jain weekly scored 21.526% vs 21.635% over 81 forecasts. Mukesh monthly scored 26.244% vs 22.606% over 93. These compare the whole policy including earlier eligibility. They cannot isolate the effect of either new model. The same datasets were previously examined. Test on new stores before claiming generalization.

Random Forest and Huber Gradient Boosting model demand relative to the prior four-period mean floored at one. Predictions are rescaled to units. Model selection uses three past validation periods followed by a separate audit period. At least ten eligible products allow earlier comparison after nine weeks. Otherwise twelve are required.

## v0.8 archive

Download these public case-study workbooks into one folder. Use the listed filenames and compare SHA-256 with india.json. From the project directory with requirements installed, run `python validate_india.py FOLDER`. This regenerates india.json. The Evaluation tab embeds the published snapshot.

* [Jain.xlsx](https://github.com/t6harsh/Sales-forecasting-Project/blob/main/Data.xlsx) · Weeks 1–12. The report mentions 30 products. All 12 sheets contain 27 consistent names totaling 8,408 sold.
* [Mukesh.xlsx](https://github.com/23f2004695/Sales-and-Inventory-Performance-Analysis-of-Mukesh-Kirana-Store/blob/main/data/mukesh-kirana-sales-inventory-2024.xlsx) · January–December 2024. One closing stock discrepancy. Recorded sales were retained.

Each forecast uses only past sales, beginning with four observations. For periods 5–12 the engine selects between the previous observation and a three-period average. Compare with always repeating the previous observation. WAPE sums absolute errors and divides by total recorded sales. Large-volume products count more. MAE averages absolute errors across item-periods. Sales can understate demand during stockouts.

|Store|Forecasts|WAPE|Repeat WAPE|MAE|Repeat MAE|
|---|---:|---:|---:|---:|---:|
|Jain weekly|216|23.594%|25.102%|5.866|6.241|
|Mukesh monthly|248|22.511%|24.834%|39.891|44.008|

The monthly exercise changes the time step. Keep scores separate. In each series StockSense won five of eight periods. One store per frequency cannot establish general performance.

The separate period-12 audit allows Ridge and Extra Trees alongside simple methods. Masking the final target leaves method and audit prediction unchanged. Jain scored 22.816% versus 24.110%, Mukesh 19.170% versus 15.753%. This overlaps the rolling test. Live ML needs 12 historical weeks plus at least week 13 for scoring. These are historical case studies with no independent store verification or live trial.
