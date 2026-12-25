# Case study: the drop that the total was hiding

**Data:** three years of orders (January 2024 to 14 December 2026) from *Utsav Retail*, a fictional retailer in Gujarat.
7,491 order lines, 640 customers on file, 20 products. The data is synthetic and generated from a fixed seed; the problems below were planted
in it, which makes it possible to check that the analysis finds what is really there.

**Question:** sales look the same as last year. Is everything fine?

![Report](docs/report.png)

## Answer

No. September to November sales are ₹98.5 L against ₹98.4 L a year earlier (+0.1%), but **dealer sales in Surat fell 64%**, from ₹8.50 L to
₹3.06 L (69 order lines down to 18). Everything else grew 6.1%, which covered the loss.

| # | What to do | Evidence | Estimated profit per year |
|---|---|---|---|
| 1 | Win back Surat dealers | ₹5.96 L below where they would be had they moved like the rest | ₹2.12 – 4.24 L (half or all comes back) |
| 2 | Cap furniture discounts at 20% | 78 lines above 20% lost ₹2.07 L; at 20% the same quantity earns ₹0.58 L | ₹2.07 – 2.65 L (all those sales lost / quantity unchanged) |
| 3 | Call 58 good customers who went quiet | They bought ₹66.8 L in their better year | ₹1.19 – 3.56 L (10 to 30% returns) |
| 4 | Reduce online fashion returns | 16.1% returned against 5.1% overall | ₹0.11 – 0.23 L |

Two smaller findings: 39% of laptop buyers also take a laptop bag (5.8 times more than chance), and October runs 41% above an average month.

## How I got there

1. **Cleaning.** 9 exact duplicates removed, 90 city names in mixed capitals unified, 1 possible typo (`Ahemdabad`) confirmed by hand.
   26 blank channels were left blank, because guessing them would invent facts.
2. **Fair comparison.** December 2026 stops on the 14th, so it is left out. The last three full months are compared with the same months last
   year, because comparing November with August would measure Diwali.
3. **Finding the reason.** Every value of every column, and every pair, is compared with *everything else*. With hundreds of segments something
   always looks odd by luck, so a shuffle test deals the same orders at random into the two periods and asks how often chance produces a gap
   this clear: 3% of the time here.
4. **Unusual month.** March 2026 was 42% below what the season suggests, mainly in electronics. It fits a stock-out; the data cannot prove it.
5. **Forecast.** Five simple models are tested on past months. The best one was off by 9.5% on average, against 14.1% for repeating the
   last value. March 2026 is replaced by its expected value first, so the one-off is not forecast again.

## What I would not claim

* The data shows **where** the drop is, not **why**. Dealers have to be asked: stock, price or a competitor?
* The discount cap pays off even if every one of those sales is lost, because they were made at a loss. The upper figure assumes unchanged quantity, so test it in one channel first.
* The win-back range rests on an assumption (10 to 30% of the buying returns), not on data.
* The model was chosen on the same months its error is measured on. In simulations this makes the stated error only slightly too low (9.2% stated, 9.3% real).
* Return rates and discounts differ between products, so averages across all products can mislead.

## Check the numbers

`sql/analysis.sql` answers the same questions in SQL on `data/orders.csv`, `customers.csv` and `products.csv`.
`tests/test_crosscheck.py` compares the app with pandas, SciPy and that SQL file on every run.
