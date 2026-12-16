"""Pharmacy Inventory: a desktop app. Double-click to open, no terminal or browser needed."""
import csv
import os
import sqlite3
import sys
import tkinter as tk
import traceback
from datetime import date, timedelta
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter import font as tkfont

import inventory

APP_NAME = "Pharmacy Inventory"
WARNING_DAYS = 60
COLORS = {
    "canvas": "#111216", "surface": "#1b1c21", "surface_alt": "#22242a",
    "ink": "#f4f0e7", "muted": "#a4a09a", "line": "#34353b",
    "gold": "#d4af68", "gold_dark": "#b9944d", "gold_soft": "#393123",
    "amber": "#3b3020", "amber_ink": "#f0c979", "red": "#3a2424", "red_ink": "#f0a29a",
}
FILTERS = {
    "All products": "all",
    "Needs restock": "low",
    "Expiry alerts": "expiring",
    # Keep the earlier labels working for existing scripts and shortcuts.
    "Low or out of stock": "low",
    "Expiring soon or expired": "expiring",
}


def data_dir():
    """Where the database lives: a per-user folder, so it survives app updates."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    path = os.path.join(base, "PharmacyInventory")
    os.makedirs(path, exist_ok=True)
    return path


def sample_products():
    def days(n):
        return (date.today() + timedelta(days=n)).isoformat()

    return [
        ("Paracetamol 500mg (strip of 10)", "PARA-500", "Pain relief", 240, 50, 4.50, 7.00, days(540)),
        ("Amoxicillin 500mg capsules (10)", "AMOX-500", "Antibiotic", 18, 30, 38.00, 55.00, days(300)),
        ("Oral rehydration salts sachet", "ORS-001", "Rehydration", 90, 40, 6.00, 10.00, days(40)),
        ("Ibuprofen 400mg (strip of 10)", "IBU-400", "Pain relief", 0, 30, 7.00, 12.00, days(420)),
        ("Cetirizine 10mg (strip of 10)", "CET-010", "Allergy", 65, 25, 9.00, 15.00, days(200)),
        ("Zinc sulfate syrup 100ml", "ZINC-100", "Supplement", 12, 15, 42.00, 65.00, days(-20)),
        ("Digital thermometer", "THERM-01", "Equipment", 14, 5, 120.00, 180.00, None),
        ("Surgical gloves (box of 100)", "GLOVE-100", "Supplies", 8, 10, 260.00, 340.00, days(700)),
    ]


class AddProductDialog(tk.Toplevel):
    FIELDS = [
        ("name", "Name", ""),
        ("sku", "SKU (optional, must be unique)", ""),
        ("category", "Category", ""),
        ("quantity", "Quantity in stock", "0"),
        ("reorder_level", "Reorder level", "10"),
        ("cost_price", "Cost price (ETB)", "0"),
        ("unit_price", "Selling price (ETB)", "0"),
        ("expiry_date", "Expiry date (YYYY-MM-DD, optional)", ""),
    ]

    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db
        self.saved = False
        self.title("Add a product")
        self.transient(parent)
        self.resizable(False, False)
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        self.vars = {}
        for row, (key, label, default) in enumerate(self.FIELDS):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            var = tk.StringVar(value=default)
            self.vars[key] = var
            entry = ttk.Entry(body, textvariable=var, width=34)
            entry.grid(row=row, column=1, pady=4)
            if row == 0:
                entry.focus_set()
        buttons = ttk.Frame(body)
        buttons.grid(row=len(self.FIELDS), column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Save product", command=self.save).pack(side="right", padx=8)
        self.bind("<Return>", lambda _e: self.save())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()

    def save(self):
        v = {k: var.get() for k, var in self.vars.items()}
        try:
            inventory.add_product(
                self.db, v["name"], v["sku"], v["category"], v["quantity"], v["reorder_level"],
                v["cost_price"], v["unit_price"], v["expiry_date"],
            )
        except inventory.InventoryError as error:
            messagebox.showerror(APP_NAME, str(error), parent=self)
            return
        self.saved = True
        self.destroy()


class App(tk.Tk):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.title(APP_NAME)
        self.geometry("1240x760")
        self.minsize(1080, 600)
        self.search_var = tk.StringVar()
        self.filter_var = tk.StringVar(value="All products")
        self.status_var = tk.StringVar(value="Ready when you are. Choose a product to sell or add stock.")
        self._style()
        self._build_menu()
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.inventory_page = ttk.Frame(self.notebook)
        self.analytics_page = ttk.Frame(self.notebook)
        self.notebook.add(self.inventory_page, text="Inventory")
        self.notebook.add(self.analytics_page, text="Business analytics")
        self._build_summary()
        self._build_toolbar()
        self._build_table()
        ttk.Label(self.inventory_page, textvariable=self.status_var, padding=(28, 10), style="Muted.TLabel").pack(fill="x")
        self._build_analytics()
        self.notebook.bind("<<NotebookTabChanged>>", self._analytics_tab_selected)
        self.refresh()

    # ----- building the window -------------------------------------------------
    def _style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        self.configure(background=COLORS["canvas"])
        style.configure("TFrame", background=COLORS["canvas"])
        style.configure("Surface.TFrame", background=COLORS["surface"])
        style.configure("Inset.TFrame", background=COLORS["surface_alt"])
        style.configure("TLabel", background=COLORS["canvas"], foreground=COLORS["ink"])
        style.configure("Muted.TLabel", foreground=COLORS["muted"])
        style.configure("Card.TLabel", background=COLORS["surface"], foreground=COLORS["muted"])
        style.configure("Metric.TLabel", background=COLORS["surface"], foreground=COLORS["ink"])
        style.configure("Title.TLabel", font=self._font(23, True), foreground=COLORS["ink"])
        style.configure("Eyebrow.TLabel", font=self._font(9, True), foreground=COLORS["gold"])
        style.configure("Primary.TButton", background=COLORS["gold"], foreground="#17140e",
                        font=self._font(10, True), padding=(13, 9), borderwidth=0)
        style.map("Primary.TButton", background=[("active", COLORS["gold_dark"]), ("pressed", COLORS["gold_dark"])])
        style.configure("Danger.TButton", background=COLORS["red"], foreground=COLORS["red_ink"],
                        font=self._font(9, True), padding=(10, 8), borderwidth=0)
        style.map("Danger.TButton", background=[("active", "#4a2929"), ("pressed", "#4a2929")])
        style.configure("TButton", padding=(10, 8), font=self._font(9, True),
                        background=COLORS["surface_alt"], foreground=COLORS["ink"], bordercolor=COLORS["line"])
        style.map("TButton", background=[("active", "#303137")], foreground=[("disabled", "#65646a")])
        style.configure("TEntry", padding=8, fieldbackground=COLORS["surface_alt"], foreground=COLORS["ink"],
                        insertcolor=COLORS["gold"], bordercolor=COLORS["line"])
        style.configure("TCombobox", padding=7, fieldbackground=COLORS["surface_alt"], foreground=COLORS["ink"],
                        arrowcolor=COLORS["gold"])
        style.map("TCombobox", fieldbackground=[("readonly", COLORS["surface_alt"])],
                  foreground=[("readonly", COLORS["ink"])], selectbackground=[("readonly", COLORS["gold_soft"])],
                  selectforeground=[("readonly", COLORS["ink"])])
        style.configure("Treeview", rowheight=40, background=COLORS["surface"], fieldbackground=COLORS["surface"],
                        foreground=COLORS["ink"], borderwidth=0, font=self._font(10))
        style.configure("Treeview.Heading", font=self._font(9, True), background=COLORS["surface_alt"],
                        foreground=COLORS["gold"], padding=(12, 12), relief="flat")
        style.map("Treeview", background=[("selected", COLORS["gold_soft"])], foreground=[("selected", COLORS["ink"])])
        style.configure("Vertical.TScrollbar", background=COLORS["surface_alt"], troughcolor=COLORS["surface"],
                        arrowcolor=COLORS["gold"], bordercolor=COLORS["surface"])
        style.configure("TNotebook", background=COLORS["canvas"], borderwidth=0, tabmargins=(22, 8, 0, 0))
        style.configure("TNotebook.Tab", background=COLORS["surface_alt"], foreground=COLORS["muted"],
                        padding=(18, 9), font=self._font(9, True))
        style.map("TNotebook.Tab", background=[("selected", COLORS["gold_soft"])],
                  foreground=[("selected", COLORS["gold"])])

    def _font(self, size=None, bold=False):
        f = tkfont.nametofont("TkDefaultFont").copy()
        if size:
            f.configure(size=size)
        if bold:
            f.configure(weight="bold")
        return f

    def _build_menu(self):
        menu_colors = {
            "bg": COLORS["surface"], "fg": COLORS["ink"],
            "activebackground": COLORS["gold_soft"], "activeforeground": COLORS["ink"],
        }
        menubar = tk.Menu(self, **menu_colors)
        file_menu = tk.Menu(menubar, tearoff=False, **menu_colors)
        file_menu.add_command(label="Export stock list to CSV...", command=self.export_csv)
        file_menu.add_command(label="Load sample data", command=self.load_sample)
        file_menu.add_separator()
        file_menu.add_command(label="Quit", command=self.destroy)
        menubar.add_cascade(label="File", menu=file_menu)
        self.config(menu=menubar)

    def _build_summary(self):
        header = ttk.Frame(self.inventory_page, padding=(28, 24, 28, 16))
        header.pack(fill="x")
        brand = ttk.Frame(header)
        brand.pack(side="left", fill="x", expand=True)
        ttk.Label(brand, text="PHARMACY · STOCK & SALES", style="Eyebrow.TLabel").pack(anchor="w")
        ttk.Label(brand, text="Your stock at a glance", style="Title.TLabel").pack(anchor="w", pady=(3, 2))
        ttk.Label(brand, text="Search for an item, then choose it to sell or add stock.", style="Muted.TLabel").pack(anchor="w")
        ttk.Label(header, text="●  INVENTORY READY", foreground=COLORS["gold"], background=COLORS["gold_soft"],
                  padding=(12, 8), font=self._font(9, True)).pack(side="right", anchor="n")

        bar = ttk.Frame(self.inventory_page, padding=(28, 4, 28, 16))
        bar.pack(fill="x")
        self.summary_vars = {}
        big = self._font(size=19, bold=True)
        for index, (key, caption) in enumerate([
            ("products", "PRODUCTS"), ("stock_value", "STOCK VALUE · ETB"), ("needs_reorder", "RESTOCK SOON"),
            ("expiry_alerts", "EXPIRY ALERTS"), ("today", "SALES TOTAL · ETB"),
        ]):
            box = ttk.Frame(bar, style="Surface.TFrame", padding=(16, 15))
            box.pack(side="left", fill="both", expand=True, padx=(0 if index == 0 else 10, 0))
            var = tk.StringVar(value="0")
            self.summary_vars[key] = var
            ttk.Label(box, textvariable=var, font=big, style="Metric.TLabel").pack(anchor="w")
            ttk.Label(box, text=caption, font=self._font(8, True), style="Card.TLabel").pack(anchor="w", pady=(5, 0))

    def _build_toolbar(self):
        bar = ttk.Frame(self.inventory_page, padding=(28, 2, 28, 14))
        bar.pack(fill="x")
        # Buttons are packed first so they always keep their space; the search box gives way instead.
        self.row_action_buttons = []
        for text, command in [
            ("Sales history", self.show_sales),
            ("Remove", self.remove),
            ("Add stock", self.add_stock),
            ("Sell", self.sell),
            ("＋  Add product", self.add_product),
        ]:
            button = ttk.Button(bar, text=text, command=command,
                                style="Primary.TButton" if "Add product" in text else "TButton")
            button.pack(side="right", padx=(7, 0))
            if text in ("Remove", "Add stock", "Sell"):
                button.state(["disabled"])
                self.row_action_buttons.append(button)
        ttk.Label(bar, text="Find a product", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        entry = ttk.Entry(bar, textvariable=self.search_var, width=24)
        entry.pack(side="left", padx=(6, 10))
        self.search_var.trace_add("write", lambda *_: self.refresh())
        combo = ttk.Combobox(bar, textvariable=self.filter_var,
                             values=("All products", "Needs restock", "Expiry alerts"),
                             state="readonly", width=22)
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

    def _build_table(self):
        section = ttk.Frame(self.inventory_page, padding=(28, 0, 28, 7))
        section.pack(fill="x")
        ttk.Label(section, text="PRODUCTS", style="Eyebrow.TLabel").pack(side="left")
        ttk.Label(section, text="Choose an item to sell or add stock · Double-click to sell", style="Muted.TLabel").pack(side="right")
        frame = ttk.Frame(self.inventory_page, style="Surface.TFrame", padding=8)
        frame.pack(fill="both", expand=True, padx=28, pady=(0, 12))
        columns = [("name", "Product", 330, "w"), ("sku", "SKU", 110, "w"), ("quantity", "In stock", 80, "e"),
                   ("price", "Price (ETB)", 100, "e"), ("expiry", "Expiry", 110, "w"), ("status", "Status", 130, "w")]
        self.tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode="browse")
        for key, title, width, anchor in columns:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor=anchor, stretch=(key == "name"))
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.empty_hint = ttk.Label(
            frame, text="Your inventory is empty.\nAdd your first product to get started.",
            style="Muted.TLabel", justify="center", font=self._font(12),
        )
        self.empty_hint.place(relx=0.5, rely=0.5, anchor="center")
        self.tree.bind("<<TreeviewSelect>>", self._selection_changed)
        self.tree.tag_configure("low", background=COLORS["amber"], foreground=COLORS["amber_ink"])
        self.tree.tag_configure("expiring", background=COLORS["amber"], foreground=COLORS["amber_ink"])
        self.tree.tag_configure("out", background=COLORS["red"], foreground=COLORS["red_ink"])
        self.tree.tag_configure("expired", background=COLORS["red"], foreground=COLORS["red_ink"])
        self.tree.bind("<Double-1>", lambda _e: self.sell())

    def _build_analytics(self):
        page = self.analytics_page
        header = ttk.Frame(page, padding=(28, 22, 28, 14))
        header.pack(fill="x")
        heading = ttk.Frame(header)
        heading.pack(side="left", fill="x", expand=True)
        ttk.Label(heading, text="BUSINESS OVERVIEW", style="Eyebrow.TLabel").pack(anchor="w")
        ttk.Label(heading, text="Sales & performance", style="Title.TLabel").pack(anchor="w", pady=(3, 2))
        ttk.Label(heading, text="These reports use recorded sales and stay intact when you reset today's total.",
                  style="Muted.TLabel").pack(anchor="w")
        self.analytics_range_var = tk.StringVar()
        ttk.Label(header, textvariable=self.analytics_range_var, style="Muted.TLabel").pack(side="right", anchor="n")

        metrics = ttk.Frame(page, padding=(28, 0, 28, 14))
        metrics.pack(fill="x")
        self.analytics_vars = {}
        for index, (key, caption) in enumerate([
            ("revenue", "RECORDED SALES · ETB"), ("profit", "GROSS PROFIT · ETB"),
            ("units", "UNITS SOLD"), ("transactions", "TRANSACTIONS"),
        ]):
            card = ttk.Frame(metrics, style="Surface.TFrame", padding=(16, 13))
            card.pack(side="left", fill="both", expand=True, padx=(0 if index == 0 else 10, 0))
            value = tk.StringVar(value="0")
            self.analytics_vars[key] = value
            ttk.Label(card, textvariable=value, font=self._font(18, True), style="Metric.TLabel").pack(anchor="w")
            ttk.Label(card, text=caption, font=self._font(8, True), style="Card.TLabel").pack(anchor="w", pady=(5, 0))

        charts = ttk.Frame(page, padding=(28, 0, 28, 14))
        charts.pack(fill="both", expand=True)
        self.analytics_canvases = {}
        for column, (key, title) in enumerate([
            ("revenue", "Daily sales (ETB)"), ("profit", "Daily gross profit (ETB)"),
        ]):
            card = ttk.Frame(charts, style="Surface.TFrame", padding=(14, 12))
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 10, 0))
            ttk.Label(card, text=title, style="Metric.TLabel", font=self._font(11, True)).pack(anchor="w", pady=(0, 8))
            canvas = tk.Canvas(card, background=COLORS["surface"], highlightthickness=0, height=250)
            canvas.pack(fill="both", expand=True)
            self.analytics_canvases[key] = canvas
            canvas.bind("<Configure>", lambda _event, chart_key=key: self._draw_analytics_chart(chart_key))
        charts.columnconfigure(0, weight=1, uniform="chart")
        charts.columnconfigure(1, weight=1, uniform="chart")
        charts.rowconfigure(0, weight=1)

        products_card = ttk.Frame(page, style="Surface.TFrame", padding=(14, 12))
        products_card.pack(fill="x", padx=28, pady=(0, 22))
        ttk.Label(products_card, text="Top products · last 14 days", style="Metric.TLabel",
                  font=self._font(11, True)).pack(anchor="w", pady=(0, 8))
        self.top_products_tree = ttk.Treeview(
            products_card, columns=("name", "units", "revenue"), show="headings", height=4,
        )
        for key, label, width, anchor in [
            ("name", "Product", 420, "w"), ("units", "Units sold", 120, "e"), ("revenue", "Sales (ETB)", 160, "e"),
        ]:
            self.top_products_tree.heading(key, text=label)
            self.top_products_tree.column(key, width=width, anchor=anchor, stretch=(key == "name"))
        self.top_products_tree.pack(fill="x")

    def _analytics_tab_selected(self, _event=None):
        if self.notebook.select() == str(self.analytics_page):
            self._refresh_analytics()

    def _refresh_analytics(self):
        report = inventory.business_analytics(self.db, days=14)
        self._analytics_report = report
        totals = report["totals"]
        self.analytics_vars["revenue"].set(f"{totals['revenue']:,.2f}")
        self.analytics_vars["profit"].set(f"{totals['profit']:,.2f}")
        self.analytics_vars["units"].set(f"{totals['units']:,}")
        self.analytics_vars["transactions"].set(f"{totals['transactions']:,}")
        start = date.fromisoformat(report["start"]).strftime("%d %b")
        end = date.fromisoformat(report["end"]).strftime("%d %b %Y")
        self.analytics_range_var.set(f"Last 14 days · {start} – {end}")
        self.top_products_tree.delete(*self.top_products_tree.get_children())
        for product in report["top_products"]:
            self.top_products_tree.insert("", "end", values=(
                product["name"], product["units"], f"{product['revenue']:,.2f}"
            ))
        for key in self.analytics_canvases:
            self._draw_analytics_chart(key)

    def _draw_analytics_chart(self, key):
        canvas = self.analytics_canvases[key]
        canvas.delete("all")
        if not hasattr(self, "_analytics_report"):
            return
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width < 80 or height < 80:
            return
        values = [item[key] for item in self._analytics_report["daily"]]
        low, high = min([0] + values), max([0] + values)
        span = high - low
        if span == 0:
            high, span = 1, 1
        low -= span * .08
        high += span * .08
        left, right, top, bottom = 48, width - 12, 14, height - 38
        plot_height = bottom - top
        plot_width = right - left
        zero_y = bottom - (0 - low) / (high - low) * plot_height
        for tick in range(5):
            y = top + plot_height * tick / 4
            amount = high - (high - low) * tick / 4
            label = f"{amount / 1000:.0f}k" if abs(amount) >= 1000 else f"{amount:.0f}"
            canvas.create_line(left, y, right, y, fill=COLORS["line"])
            canvas.create_text(left - 7, y, text=label, anchor="e", fill=COLORS["muted"],
                               font=("TkDefaultFont", 8))
        if low < 0 < high:
            canvas.create_line(left, zero_y, right, zero_y, fill=COLORS["muted"], dash=(3, 3))
        count = len(values)
        slot = plot_width / max(count, 1)
        bar_width = max(4, slot * .56)
        for index, item in enumerate(self._analytics_report["daily"]):
            value = item[key]
            x_center = left + slot * (index + .5)
            y_value = bottom - (value - low) / (high - low) * plot_height
            canvas.create_rectangle(x_center - bar_width / 2, min(zero_y, y_value),
                                    x_center + bar_width / 2, max(zero_y, y_value),
                                    fill=COLORS["gold"], outline="")
            if index % 2 == 0 or index == count - 1:
                day_label = date.fromisoformat(item["day"]).strftime("%d %b")
                canvas.create_text(x_center, height - 8, text=day_label, anchor="s",
                                   fill=COLORS["muted"], font=("TkDefaultFont", 8))

    def _selection_changed(self, _event=None):
        enabled = bool(self.tree.selection())
        for button in self.row_action_buttons:
            button.state(["!disabled"] if enabled else ["disabled"])

    # ----- showing data --------------------------------------------------------
    def refresh(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        products = inventory.list_products(
            self.db, self.search_var.get(), FILTERS[self.filter_var.get()], warning_days=WARNING_DAYS
        )
        for p in products:
            self.tree.insert(
                "", "end", iid=str(p["id"]), tags=(p["status_key"],),
                values=(p["name"], p["sku"] or "", p["quantity"], f"{p['unit_price']:,.2f}",
                        p["expiry_date"] or "", p["status"]),
            )
        if products:
            self.empty_hint.place_forget()
        else:
            total = self.db.execute("SELECT COUNT(*) FROM products").fetchone()[0]
            query = self.search_var.get().strip()
            filter_name = self.filter_var.get()
            if not total:
                hint = "Your inventory is empty.\nAdd your first product to get started."
            elif query:
                hint = f'No products match “{query}”.\nTry a different name, SKU, or category.'
            elif FILTERS[filter_name] != "all":
                hint = "Nothing needs attention in this view.\nChoose “All products” to see your full stock."
            else:
                hint = "No products to show.\nAdd a product to get started."
            self.empty_hint.configure(text=hint)
            self.empty_hint.place(relx=0.5, rely=0.5, anchor="center")
        keep = [i for i in selected if self.tree.exists(i)]
        if keep:
            self.tree.selection_set(keep)
        self._selection_changed()
        s = inventory.summary(self.db, warning_days=WARNING_DAYS)
        today = inventory.sales_today(self.db)
        self.summary_vars["products"].set(str(s["products"]))
        self.summary_vars["stock_value"].set(f"{s['stock_value']:,.2f}")
        self.summary_vars["needs_reorder"].set(str(s["needs_reorder"]))
        self.summary_vars["expiry_alerts"].set(str(s["expiry_alerts"]))
        self.summary_vars["today"].set(f"{today['revenue_since_reset']:,.2f}")

    # ----- actions -------------------------------------------------------------
    def selected_id(self):
        chosen = self.tree.selection()
        if not chosen:
            messagebox.showinfo(APP_NAME, "Select a product in the list first.", parent=self)
            return None
        return int(chosen[0])

    def _run(self, action, success_message):
        try:
            action()
        except inventory.InventoryError as error:
            messagebox.showerror(APP_NAME, str(error), parent=self)
            return
        self.status_var.set(success_message)
        self.refresh()

    def add_product(self):
        dialog = AddProductDialog(self, self.db)
        self.wait_window(dialog)
        if dialog.saved:
            self.status_var.set("Product added.")
            self.refresh()

    def sell(self):
        pid = self.selected_id()
        if pid is None:
            return
        try:
            product = inventory.get_product(self.db, pid)
        except inventory.InventoryError as error:
            messagebox.showerror(APP_NAME, str(error), parent=self)
            return self.refresh()
        qty = simpledialog.askinteger(
            "Sell", f"How many of {product['name']}?\nIn stock: {product['quantity']}",
            parent=self, minvalue=1, initialvalue=1,
        )
        if qty is None:
            return
        self._run(lambda: inventory.record_sale(self.db, pid, qty), f"Sold {qty} of {product['name']}.")

    def add_stock(self):
        pid = self.selected_id()
        if pid is None:
            return
        name = self.tree.set(str(pid), "name")
        qty = simpledialog.askinteger("Add stock", f"How many units of {name} arrived?",
                                      parent=self, minvalue=1, initialvalue=10)
        if qty is None:
            return
        self._run(lambda: inventory.restock(self.db, pid, qty), f"Added {qty} to {name}.")

    def remove(self):
        pid = self.selected_id()
        if pid is None:
            return
        name = self.tree.set(str(pid), "name")
        if messagebox.askyesno(APP_NAME, f"Remove {name} from the list?\nSales history is kept.", parent=self):
            self._run(lambda: inventory.delete_product(self.db, pid), f"Removed {name}.")

    def show_sales(self):
        win = tk.Toplevel(self)
        win.title("Sales history")
        win.geometry("900x520")
        summary_bar = ttk.Frame(win, padding=(16, 14))
        summary_bar.pack(fill="x")
        summary_label = ttk.Label(summary_bar, font=self._font(bold=True))
        summary_label.pack(side="left", fill="x", expand=True)

        frame = ttk.Frame(win, style="Surface.TFrame", padding=(8, 8))
        frame.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        cols = [("time", "Time", 190, "w"), ("name", "Product", 330, "w"), ("qty", "Qty", 65, "e"),
                ("price", "Unit price", 115, "e"), ("total", "Total (ETB)", 130, "e")]
        tree = ttk.Treeview(frame, columns=[c[0] for c in cols], show="headings")
        for key, title, width, anchor in cols:
            tree.heading(key, text=title)
            tree.column(key, width=width, anchor=anchor)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        empty_sales = ttk.Label(
            frame, text="No sales yet.\nWhen you record a sale, it will show up here.",
            style="Muted.TLabel", justify="center", font=self._font(12),
        )
        empty_sales.place(relx=0.5, rely=0.5, anchor="center")

        def refresh_history():
            tree.delete(*tree.get_children())
            sales = inventory.recent_sales(self.db)
            for sale in sales:
                tree.insert(
                    "", "end",
                    values=(sale["sold_at"].replace("T", " "), sale["product_name"], sale["quantity"],
                            f"{sale['unit_price']:,.2f}", f"{sale['quantity'] * sale['unit_price']:,.2f}"),
                )
            if sales:
                empty_sales.place_forget()
            else:
                empty_sales.place(relx=0.5, rely=0.5, anchor="center")

        def refresh_summary():
            today = inventory.sales_today(self.db)
            summary_label.configure(
                text=f"Today  ·  {today['count']} sales recorded  ·  {today['revenue_since_reset']:,.2f} ETB sales total  ·  {today['profit']:,.2f} ETB profit"
            )

        def clear_profit():
            if not messagebox.askyesno(
                APP_NAME,
                "Start today's profit total at zero from now on? Your sales and sales history will be kept.",
                parent=win,
            ):
                return
            inventory.clear_daily_profit(self.db)
            refresh_summary()

        def reset_sales_total():
            if not messagebox.askyesno(
                APP_NAME,
                "Reset today's sales ETB total to zero? All sale records, sales history, and stock quantities will be kept.",
                parent=win,
            ):
                return
            inventory.reset_daily_sales_total(self.db)
            refresh_summary()
            self.status_var.set("Today's sales total was reset. Sale records and stock quantities were kept.")
            self.refresh()

        ttk.Button(summary_bar, text="Reset profit", command=clear_profit).pack(side="right", padx=(8, 0))
        ttk.Button(summary_bar, text="Reset sales total", command=reset_sales_total,
                   style="Primary.TButton").pack(side="right", padx=(8, 0))
        refresh_summary()
        refresh_history()

    def export_csv(self):
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv", initialfile="stock-list.csv",
                                            filetypes=[("CSV file", "*.csv")])
        if not path:
            return
        products = inventory.list_products(self.db, warning_days=WARNING_DAYS)
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["name", "sku", "category", "quantity", "reorder_level",
                             "cost_price", "unit_price", "expiry_date", "status"])
            for p in products:
                writer.writerow([p["name"], p["sku"], p["category"], p["quantity"], p["reorder_level"],
                                 p["cost_price"], p["unit_price"], p["expiry_date"], p["status"]])
        self.status_var.set(f"Saved {len(products)} products to {path}")

    def load_sample(self):
        if self.db.execute("SELECT COUNT(*) FROM products").fetchone()[0]:
            messagebox.showinfo(APP_NAME, "Sample data can only be loaded when the product list is empty.", parent=self)
            return
        for row in sample_products():
            inventory.add_product(self.db, *row)
        self.status_var.set("Sample data loaded. These are made-up products.")
        self.refresh()

    def report_callback_exception(self, exc, val, tb):
        """Windowed apps have no console, so show unexpected errors and save them to a file."""
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            with open(os.path.join(data_dir(), "error.log"), "a", encoding="utf-8") as log:
                log.write(text + "\n")
        except OSError:
            pass
        messagebox.showerror(APP_NAME, f"Something went wrong:\n\n{val}\n\nDetails were saved to error.log.")


def main():
    if sys.platform == "win32":
        try:  # sharper text on high-resolution Windows screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    db = sqlite3.connect(os.path.join(data_dir(), "inventory.db"))
    db.row_factory = sqlite3.Row
    inventory.init_db(db)
    App(db).mainloop()


if __name__ == "__main__":
    main()
