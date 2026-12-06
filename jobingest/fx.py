"""EUR value of one unit of each currency.

Approximate rates around 2026-08-14 (the export date), hardcoded on purpose: the run is
reproducible and needs no network. They are not authoritative. In production this would be
a dated rates table, so a posting is converted at the rate of the day it was ingested.

The table covers every currency that occurs in the dataset. A currency missing here makes
the salary unknown (null), never a guess. It is also the list of currencies whose amounts
were checked against the period rules in normalize.py: before adding a low-wage currency
(INR, say), check that its monthly salaries don't fall under the hourly cutoff.
"""

EUR_PER_UNIT: dict[str, float] = {
    "EUR": 1.0,
    "USD": 0.86,
    "CAD": 0.63,
    "GBP": 1.16,
    "CHF": 1.07,
    "KYD": 1.03,  # pegged at 1.20 USD
    "ZAR": 0.049,
    "EGP": 0.0178,
    "PHP": 0.0151,
}
