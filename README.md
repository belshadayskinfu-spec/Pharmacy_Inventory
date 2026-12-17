# Pharmacy Inventory (desktop app)

A desktop program for pharmacy stock: add products, record sales, add stock when deliveries arrive, and see what needs reordering or is close to expiry. It opens like any normal program on **Windows and Mac**, with no terminal, no browser and no internet needed.

This is a demo with sample data. It has no login, so anyone using the computer can see and change the stock.

## For users

Download the app for your computer from the **Releases** page of this repository:

- **Windows:** `Pharmacy-Inventory.exe`. Double-click it. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**.
- **Mac:** `Pharmacy-Inventory-Mac.zip`. Double-click the zip, then right-click (or Control-click) **Inventory.py** and choose **Open with **, then **Choose python launcher** again. If your Mac refuses, go to **System Settings > Privacy & Security** and click **Open Anyway**. This is only needed the first time.

The warnings appear because the app is not signed with a paid developer certificate yet. Your data is stored on your own computer, in the `PharmacyInventory` folder of your user data (`%APPDATA%` on Windows, `~/Library/Application Support` on Mac).

Use **File > Load sample data** to try it with made-up products.

## Features

- Product list with search and filters (low or out of stock, expiring soon or expired)
- Colour and text status for each product
- Sell, add stock, add and remove products from buttons (double-click a row to sell)
- Blocks selling more than is in stock, and blocks selling expired products
- Sales history with today's revenue and profit; reset either daily total while keeping every sale record
- Business analytics with 14-day sales and profit charts and top-selling products
- Export the stock list to CSV
- Automated tests for the stock rules and the window

## For developers

Run from source (needs Python 3.10+ with Tkinter, which comes with the python.org installers):

```bash
python3 main.py
```

Run the tests:

```bash
pip install -r requirements.txt
python -m pytest
```

### How the Windows and Mac apps are built

PyInstaller can only build for the system it runs on, so the workflow in `.github/workflows/build.yml` builds on a Windows machine and a Mac machine at GitHub:

1. Push the code to GitHub. The **Actions** tab starts "Build desktop apps" automatically.
2. When it finishes (a few minutes), open the run and download the Windows and Mac files under **Artifacts**.
3. To publish them for users, tag a release: `git tag v1.0.0 && git push origin v1.0.0`. The files then appear on the **Releases** page.

The Mac build runs on Apple Silicon (M1 and newer). Older Intel Macs need a separate build.

## Project layout

```
main.py        the window and buttons (Tkinter)
inventory.py   stock rules and database queries, no window code
tests/         automated tests
.github/       automatic Windows and Mac builds
```

## Known limits

- No user accounts or permissions
- One price per product and no batch tracking (a real pharmacy needs expiry per batch)
- Not code-signed, so Windows and Mac show a first-run warning
- Tkinter looks plainer than a modern web interface

## Roadmap

- Login with staff roles
- Batch and expiry tracking per delivery
- Supplier and purchase order tracking
- Printable reorder list
- Amharic interface
- Code signing
