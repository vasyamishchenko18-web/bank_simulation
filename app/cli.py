from dataclasses import dataclass
from typing import Optional

from app.services import fmt_money, cents
from domain.errors import DomainError
from app.exchange import IExchange
from config import AppConfig


@dataclass
class CliState:
    current_customer_id: Optional[str] = None


class BankCli:
    def __init__(
        self,
        customer_svc,
        ledger_svc,
        deposit_svc,
        credit_svc,
        invest_svc,
        sim_svc,
        exchange: IExchange,
        fx_svc,
        cfg: AppConfig,
    ):
        self.customer = customer_svc
        self.ledger = ledger_svc
        self.deposit = deposit_svc
        self.credit = credit_svc
        self.invest = invest_svc
        self.sim = sim_svc
        self.exchange = exchange
        self.fx = fx_svc
        self.cfg = cfg

        self.state = CliState()

    def run(self):
        print(f"=== {self.cfg.bank_name} SIM (DI + SOLID) ===")
        print("help - команди")
        while True:
            raw = input("\n> ").strip()
            cmd = raw.lower()

            try:
                if cmd in ("exit", "quit"):
                    print("bye")
                    return

                if cmd in ("help", "?"):
                    self._help()

                elif cmd == "customers":
                    self._customers()

                elif cmd == "select":
                    self._select()

                elif cmd == "me":
                    self._me()

                elif cmd == "accounts":
                    self._accounts()

                elif cmd == "cashin":
                    self._cash_in()

                elif cmd == "cashout":
                    self._cash_out()

                elif cmd == "deposit_open":
                    self._deposit_open()

                elif cmd == "deposit_close":
                    self._deposit_close()

                elif cmd == "credit_open":
                    self._credit_open()

                elif cmd == "credit_pay":
                    self._credit_pay()

                elif cmd == "quotes":
                    self._quotes()

                elif cmd == "positions":
                    self._positions()

                elif cmd == "margin":
                    self._margin()

                elif cmd == "buy":
                    self._buy()

                elif cmd == "sell":
                    self._sell()

                elif cmd.startswith("next_day"):
                    self._next_day(raw)

                elif cmd == "fx":
                    self._fx()

                else:
                    print("unknown, type help")

            except DomainError as e:
                print(f"[ERROR] {e}")

    def _require_customer(self) -> str:
        if not self.state.current_customer_id:
            raise DomainError("Спочатку select клієнта")
        return self.state.current_customer_id

    def _current_customer_obj(self):
        cid = self._require_customer()
        for c in self.customer.list_customers():
            if c.id == cid:
                return c
        return None

    def _help(self):
        print("""
customers        - список/створення клієнтів
select           - обрати клієнта
me               - коротко: cash + portfolio
accounts         - всі рахунки (UAH/USD/EUR)

cashin           - внести готівку на UAH
cashout          - зняти готівку з UAH

deposit_open     - відкрити депозит (UAH)
deposit_close    - закрити депозит (повний id!)

credit_open      - взяти кредит (UAH) під заставу
credit_pay       - погасити кредит (full id!)

quotes           - котирування (всі)
positions        - позиції + ціни
margin           - equity / debt / portfolio value

buy / sell       - купівля/продаж активів

fx               - обмін валют між своїми рахунками

next_day [N]     - наступний день (або N днів підряд)
exit
""")

    # -------------------------
    # Customers
    # -------------------------
    def _customers(self):
        lst = self.customer.list_customers()
        if not lst:
            print("Нема клієнтів. Створимо.")
        else:
            print("\n=== Customers ===")
            for c in lst:
                print(f"- {c.id[:8]} {c.name} risk={c.risk_profile}")

        if input("Створити нового? (y/n) ").strip().lower() == "y":
            name = input("Ім'я: ").strip()
            risk = int(input("risk 0..100: ").strip())
            c = self.customer.create_customer(name, risk)
            print(f"created: {c.id[:8]}")

    def _select(self):
        lst = self.customer.list_customers()
        if not lst:
            print("Нема клієнтів. Зроби customers.")
            return

        print("\nВаріанти:")
        for c in lst:
            print(f"- {c.id[:8]} {c.name} risk={c.risk_profile}")

        cid = input("Введи customer id (перші 8 теж можна): ").strip()
        for c in lst:
            if c.id.startswith(cid):
                self.state.current_customer_id = c.id
                cash = self.customer.cash_account(c.id, self.cfg.base_currency)
                self.invest.ensure_portfolio(c.id, cash.id)
                print(f"selected: {c.name} ({c.id[:8]})")
                return
        print("not found")

    # -------------------------
    # Status
    # -------------------------
    def _me(self):
        cid = self._require_customer()
        c = self._current_customer_obj()
        cash = self.customer.cash_account(cid, self.cfg.base_currency)
        p = self.invest.ensure_portfolio(cid, cash.id)

        print(f"Customer: {c.name} risk={c.risk_profile}")
        print(f"Cash UAH: {fmt_money(cash.balance)}")
        print(f"Portfolio: {p.positions if p.positions else '{}'}")

    def _accounts(self):
        cid = self._require_customer()
        print("\n=== Accounts ===")
        for cur in [self.cfg.base_currency, "USD", "EUR"]:
            try:
                a = self.customer.cash_account(cid, cur)
                print(f"{cur}: {fmt_money(a.balance)} (id={a.id[:8]})")
            except Exception:
                pass

    # -------------------------
    # Cash
    # -------------------------
    def _cash_in(self):
        cid = self._require_customer()
        cash = self.customer.cash_account(cid, self.cfg.base_currency)
        amt = cents(float(input("UAH amount: ").strip()))
        self.ledger.deposit_cash(cash.id, amt)
        print("OK")

    def _cash_out(self):
        cid = self._require_customer()
        cash = self.customer.cash_account(cid, self.cfg.base_currency)
        amt = cents(float(input("UAH amount: ").strip()))
        self.ledger.withdraw_cash(cash.id, amt)
        print("OK")

    # -------------------------
    # Deposits
    # -------------------------
    def _deposit_open(self):
        cid = self._require_customer()
        cash = self.customer.cash_account(cid, self.cfg.base_currency)
        amt = cents(float(input("UAH amount: ").strip()))
        d = self.deposit.open_deposit(cid, cash.id, amt)
        print(f"deposit opened id={d.id} principal={fmt_money(d.principal)}")

    def _deposit_close(self):
        did = input("deposit id (FULL): ").strip()
        payout = self.deposit.close_deposit(did)
        print(f"payout={fmt_money(payout)}")

    # -------------------------
    # Credits
    # -------------------------
    def _credit_open(self):
        cid = self._require_customer()
        c = self._current_customer_obj()
        cash = self.customer.cash_account(cid, self.cfg.base_currency)

        requested = cents(float(input("Requested UAH: ").strip()))
        collateral = cents(float(input("Collateral value UAH: ").strip()))

        cr = self.credit.open_credit(
            customer_id=cid,
            to_account_id=cash.id,
            requested=requested,
            collateral_value=collateral,
            risk_profile=c.risk_profile,
        )
        print(f"credit opened id={cr.id} outstanding={fmt_money(cr.outstanding)}")

    def _credit_pay(self):
        cid = self._require_customer()
        cash = self.customer.cash_account(cid, self.cfg.base_currency)
        crid = input("credit id (FULL): ").strip()
        amt = cents(float(input("Pay UAH: ").strip()))
        paid = self.credit.pay_credit(crid, cash.id, amt)
        print(f"paid={fmt_money(paid)}")

    # -------------------------
    # Exchange
    # -------------------------
    def _quotes(self):
        print("\n=== Quotes ===")
        for sym in self.exchange.symbols():
            price = self.exchange.get_price(sym) / 100.0
            if hasattr(self.exchange, "get_bid_ask"):
                bid, ask = self.exchange.get_bid_ask(sym)
                print(f"{sym}: bid={bid/100:.2f} mid={price:.2f} ask={ask/100:.2f}")
            else:
                print(f"{sym}: {price:.2f}")

    def _positions(self):
        cid = self._require_customer()
        pval = self.invest.portfolio_value(cid)
        print(f"\nPortfolio value (mid): {fmt_money(pval)}")

        cash = self.customer.cash_account(cid, self.cfg.base_currency)
        p = self.invest.ensure_portfolio(cid, cash.id)

        if not p.positions:
            print("No positions.")
            return

        for sym, qty in p.positions.items():
            mid = self.exchange.get_price(sym)
            print(f"- {sym}: qty={qty}, mid={mid/100:.2f}")

    def _margin(self):
        cid = self._require_customer()
        pval = self.invest.portfolio_value(cid)
        cash = self.invest.cash_balance(cid)
        debt = self.invest.margin_debt(cid)
        equity = pval + cash - debt
        print("\n=== Margin ===")
        print(f"Portfolio value: {fmt_money(pval)}")
        print(f"Cash balance:    {fmt_money(cash)}")
        print(f"Margin debt:     {fmt_money(debt)}")
        print(f"Equity:          {fmt_money(equity)}")

    def _buy(self):
        cid = self._require_customer()
        sym = input("symbol: ").strip().upper()
        qty = int(input("qty: ").strip())
        total = self.invest.buy(cid, sym, qty)
        print(f"spent={fmt_money(total)}")

    def _sell(self):
        cid = self._require_customer()
        sym = input("symbol: ").strip().upper()
        qty = int(input("qty: ").strip())
        got = self.invest.sell(cid, sym, qty)
        print(f"got={fmt_money(got)}")

    # -------------------------
    # FX
    # -------------------------
    def _fx(self):
        cid = self._require_customer()

        print("\nТвої рахунки:")
        accounts = {}
        for cur in [self.cfg.base_currency, "USD", "EUR"]:
            try:
                a = self.customer.cash_account(cid, cur)
                accounts[cur] = a
                print(f"- {cur}: {fmt_money(a.balance)} (id={a.id[:8]})")
            except Exception:
                pass

        from_cur = input("FROM currency (UAH/USD/EUR): ").strip().upper()
        to_cur = input("TO currency (UAH/USD/EUR): ").strip().upper()

        if from_cur not in accounts or to_cur not in accounts:
            print("Нема рахунку для вибраної валюти.")
            return

        amt = float(input(f"Amount in {from_cur}: ").strip())
        amount_cents = int(round(amt * 100))

        res = self.fx.exchange(accounts[from_cur].id, accounts[to_cur].id, amount_cents)
        print(f"Converted={fmt_money(res['converted'])} {to_cur}, fee={fmt_money(res['fee'])} {to_cur}")

    # -------------------------
    # Next day (UPDATED)
    # -------------------------
    def _next_day(self, raw: str):
        parts = raw.split()
        n = 1
        if len(parts) >= 2:
            try:
                n = int(parts[1])
            except ValueError:
                n = 1

        for _ in range(max(1, n)):
            res = self.sim.next_day()
            print(f"day={res['day']} dep_interest={res['deposit_interest']} cr_interest={res['credit_interest']}")
            print(f"market: {res['market']}")
            print(f"risk:   {res.get('risk', 'none')}")
