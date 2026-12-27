# Sourcing Intelligence Hub

Upload a purchase register (SAP, Tally or Excel). The site turns it into a work list ranked by rupees: which vendors to talk to,
which price rises to question, which invoices may be paid twice. It also makes an Excel report and slides.

## Run it
Double-click `run.cmd`, or: `pip install -r requirements.txt` then `streamlit run app.py`.

`run.cmd` keeps the registers you open in a `saved` folder here, so you can come back to them. It also remembers which column is
which for each kind of file. Sites hosted for others don't do this: it only happens when `SOURCING_SAVE` names a folder.

## Publish it
Replace everything in the repository with these files, keeping the hidden ones (`.streamlit`, `.devcontainer`, `.gitignore`), and push.
On Streamlit Community Cloud the main file is still `app.py`. Use Python 3.11 or newer. There are no keys or passwords to set.

On a published site nothing is kept: uploads stay in memory for that visit, and notes on vendors go when the page closes.
Don't set `SOURCING_SAVE` there, or one visitor's registers would be offered to the next.

## What changed from the first version
- **Wrong totals fixed.** Grand Total rows doubled the spend, "Rs. 1,200" read as zero, credit notes were missed or added, blank countries counted
  as imports, and a full-year sheet beside its quarters was counted twice.
- **Savings are worked out differently**, so they won't match the old site. The old figure was (simple average price - lowest price) x quantity,
  which counted bulk discounts, market falls and typing errors as savings. See "What the figures mean".
- **Claims taken out** because nothing in the data supported them: "8-12% savings" from auctions, 5% of imports counted as a saving,
  "AI-powered", and the fixed "FY 24-25" title.
- **New:** a work list, a spending map, search, a page for each vendor and item, tracking of prices after you speak to a vendor, dark mode and
  phone layouts.
- **Faster:** the old version read the file again on every dropdown change and rebuilt both reports on every click.
- `app.py` is now split into small files, and versions are pinned: a fresh install of the old one picked up a newer pandas and crashed.

## What the figures mean
- **Spend** is the value column with credit notes taken off. Total rows are left out, and checked against our own sum. A sheet is
  switched off if 90% or more of its lines are already in the other sheets.
- **Unit price** is the price column where price x quantity gives the value (within 1%, or one rupee). Otherwise it is value / quantity, so
  a price in dollars or before tax is never compared with one in rupees.
- **Paid above your own price** looks at each purchase and finds the lowest price already paid for the same item, in the same unit, on
  the same day or in the 90 days before, on an order no bigger. The gap is (price - that price) x quantity. Later prices are never
  used, because a buyer couldn't have known them. Falling markets and bulk discounts don't count.
  - Without dates there is no before and after, so lines are compared inside each sheet named like a quarter or month, or else across
    the whole file. The page says so.
  - Prices over 3 times above or below the item's median are left out as likely typing errors.
  - A code used for more than 3 different descriptions isn't treated as one item: the description has to match too.
- **At most** is the same sum against the lowest price ever paid, at any time and any size. Treat it as out of reach.
- **Price changes** compare each vendor's average price for an item in the latest quarter with its own price the quarter before, times the
  quantity bought now. Vendors are never compared with each other here: buying more from a dear vendor isn't a price rise.
- **Cheaper in India** compares each import with the average Indian price for the item over the same day and the 90 days before.
- **Entered twice** means the same vendor, invoice number, item, quantity, value and date.
- **Since you spoke** compares what a vendor charges after a conversation with its old price, for the items it had charged above your own
  price. The old price is its average over the 90 days up to that day, or its last price before that. Saved is (old price - new price) x
  quantity for every purchase since. Below 1% either way counts as not moved. The change in other vendors' prices for the same items,
  each against its own old price, is shown beside it, because a fall after a call doesn't prove the call caused it. Conversations are kept by vendor in
  `saved/talks.json`, not by file, so next month's export picks them up.
- **Import** means a foreign country we recognise. A blank country is filled from the vendor's other lines, or else shown as unknown.
- **Material type** uses the register's own code first, then words in the category, then words in the description.

What it can't see: quality, delivery, payment terms, freight outside the price, and contracts.

## How it is laid out
| File | Job |
|---|---|
| `app.py` | The site: opening files, choosing columns, remembering |
| `web/` | What the page and the side panel look like and do. No arithmetic on money happens here |
| `sourcing/read.py` | Opens the file, whatever it really is, and finds the table |
| `sourcing/columns.py` | Matches the register's column names to the ones needed. **Add new SAP or Tally names here** |
| `sourcing/numbers.py`, `dates.py`, `places.py` | Reads Indian number formats, dates, countries and states |
| `sourcing/clean.py` | Drops totals and repeats, joins vendor spellings, sorts material types, and logs all of it |
| `sourcing/analyse.py` | Judges every line, then adds the lines up |
| `sourcing/findings.py`, `screen.py` | The sentences, and what each page shows |
| `sourcing/store.py` | Remembers registers on this computer |
| `sourcing/export_excel.py`, `export_ppt.py` | The two reports |

## Tests
`pip install -r requirements-dev.txt`, then `pytest`. All test registers are made up.
- `test_second_opinion.py` checks every figure on 80 random messy registers against `second_opinion.py`, a separate calculator that
  shares no code with the app. **If you change a definition above, change both.**
- `test_figures.py` and `test_traps.py` hold registers with known answers and cases built to fool the rules.
- `test_site.py` draws every page, checks that parts add up to the whole, and that the reports agree with the site.
