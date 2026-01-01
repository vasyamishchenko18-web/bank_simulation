from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from config import AppConfig
from domain.errors import InsufficientFunds, ValidationError, CreditDenied, DomainError
from domain.models import (
    Account, Customer, Transaction, Deposit, Credit, Portfolio, new_id
)
from domain.policies import ICreditPolicy
from ports.clock import IClock
from ports.repositories import (
    ICustomerRepo, IAccountRepo, ITransactionRepo, IDepositRepo, ICreditRepo, IPortfolioRepo
)
from app.exchange import IExchange
from app.risk_engine import RiskEngine, RiskEvent


# ---------- Money helpers ----------
def cents(uah: float) -> int:
    return int(round(uah * 100))


def fmt_money(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    return f"{sign}{amount//100}.{amount%100:02d}"


# ---------- FX helpers ----------
def _fx_rate(cfg: AppConfig, cur: str) -> float:
    if cur not in cfg.fx_rates_to_uah:
        raise ValidationError(f"Unknown currency: {cur}")
    return float(cfg.fx_rates_to_uah[cur])


def convert(cfg: AppConfig, amount: int, from_cur: str, to_cur: str) -> Tuple[int, int]:
    if from_cur == to_cur:
        return amount, 0

    if not cfg.fx_enabled:
        raise ValidationError("FX is disabled")

    rate_from = _fx_rate(cfg, from_cur)
    rate_to = _fx_rate(cfg, to_cur)
    spread = cfg.fx_spread_rate

    uah_value = (amount / 100.0) * rate_from
    uah_value *= (1.0 - spread)

    to_value = uah_value / rate_to
    to_value *= (1.0 - spread)

    converted = int(round(to_value * 100))

    fee = int(round(converted * cfg.fx_fee_rate))
    converted_after_fee = max(0, converted - fee)
    return converted_after_fee, fee


# ---------- Services (SOLID) ----------

class LedgerService:
    def __init__(self, clock: IClock, acc_repo: IAccountRepo, tx_repo: ITransactionRepo):
        self._clock = clock
        self._acc = acc_repo
        self._tx = tx_repo

    def deposit_cash(self, account_id: str, amount: int, meta: Dict[str, str] | None = None) -> None:
        if amount <= 0:
            raise ValidationError("Amount must be > 0")
        a = self._acc.get(account_id)
        a.balance += amount
        self._acc.update(a)
        self._tx.add(Transaction(id=new_id(), ts_day=self._clock.day(), account_id=account_id, kind="CASH_IN", amount=amount, meta=meta or {}))

    def withdraw_cash(self, account_id: str, amount: int, meta: Dict[str, str] | None = None, allow_negative: bool = False) -> None:
        if amount <= 0:
            raise ValidationError("Amount must be > 0")
        a = self._acc.get(account_id)
        if not allow_negative and a.balance < amount:
            raise InsufficientFunds("Not enough balance")
        a.balance -= amount
        self._acc.update(a)
        self._tx.add(Transaction(id=new_id(), ts_day=self._clock.day(), account_id=account_id, kind="CASH_OUT", amount=amount, meta=meta or {}))

    def transfer(self, from_acc: str, to_acc: str, amount: int, meta: Dict[str, str] | None = None) -> None:
        if amount <= 0:
            raise ValidationError("Amount must be > 0")
        fa = self._acc.get(from_acc)
        ta = self._acc.get(to_acc)
        if fa.currency != ta.currency:
            raise ValidationError("Currency mismatch")
        if fa.balance < amount:
            raise InsufficientFunds("Not enough funds for transfer")
        fa.balance -= amount
        ta.balance += amount
        self._acc.update(fa)
        self._acc.update(ta)
        m = meta or {}
        self._tx.add(Transaction(id=new_id(), ts_day=self._clock.day(), account_id=from_acc, kind="TRANSFER_OUT", amount=amount, meta=m))
        self._tx.add(Transaction(id=new_id(), ts_day=self._clock.day(), account_id=to_acc, kind="TRANSFER_IN", amount=amount, meta=m))


class CustomerService:
    def __init__(self, cust_repo: ICustomerRepo, acc_repo: IAccountRepo, config: AppConfig):
        self._cust = cust_repo
        self._acc = acc_repo
        self._cfg = config

    def create_customer(self, name: str, risk_profile: int) -> Customer:
        if not name.strip():
            raise ValidationError("Name empty")
        if not (0 <= risk_profile <= 100):
            raise ValidationError("risk_profile must be 0..100")

        c = Customer(id=new_id(), name=name.strip(), risk_profile=risk_profile)
        self._cust.add(c)

        a = Account(id=new_id(), customer_id=c.id, currency=self._cfg.base_currency, balance=0)
        self._acc.add(a)

        if self._cfg.fx_enabled:
            for cur in ("USD", "EUR"):
                a2 = Account(id=new_id(), customer_id=c.id, currency=cur, balance=0)
                self._acc.add(a2)

        return c

    def list_customers(self) -> List[Customer]:
        return self._cust.list_all()

    def cash_account(self, customer_id: str, currency: Optional[str] = None) -> Account:
        cur = currency or self._cfg.base_currency
        for a in self._acc.find_by_customer(customer_id):
            if a.currency == cur:
                return a
        raise ValidationError(f"No cash account {cur}")


class FxService:
    def __init__(self, cfg: AppConfig, ledger: LedgerService, acc_repo: IAccountRepo):
        self._cfg = cfg
        self._ledger = ledger
        self._acc = acc_repo

    def exchange(self, from_account_id: str, to_account_id: str, amount: int) -> Dict[str, int]:
        if amount <= 0:
            raise ValidationError("amount must be > 0")
        fa = self._acc.get(from_account_id)
        ta = self._acc.get(to_account_id)

        if fa.currency == ta.currency:
            raise ValidationError("Choose different currencies")

        self._ledger.withdraw_cash(from_account_id, amount, meta={"why": "fx_exchange"}, allow_negative=False)

        converted, fee = convert(self._cfg, amount, fa.currency, ta.currency)

        self._ledger.deposit_cash(to_account_id, converted, meta={"why": "fx_exchange", "fee": str(fee)})

        return {"converted": converted, "fee": fee}


class DepositService:
    def __init__(self, clock: IClock, cfg: AppConfig, ledger: LedgerService, dep_repo: IDepositRepo):
        self._clock = clock
        self._cfg = cfg
        self._ledger = ledger
        self._dep = dep_repo

    def open_deposit(self, customer_id: str, from_account_id: str, amount: int) -> Deposit:
        if amount <= 0:
            raise ValidationError("amount must be > 0")

        if self._cfg.deposit_open_fee > 0:
            self._ledger.withdraw_cash(from_account_id, self._cfg.deposit_open_fee, meta={"why": "deposit_open_fee"})

        self._ledger.withdraw_cash(from_account_id, amount, meta={"why": "open_deposit"})
        d = Deposit(id=new_id(), customer_id=customer_id, account_id=from_account_id, principal=amount, opened_day=self._clock.day())
        self._dep.add(d)
        return d

    def accrue_daily_interest(self) -> int:
        total = 0
        for d in self._dep.list_open():
            inc = int(d.principal * self._cfg.daily_deposit_rate)
            d.accrued += inc
            total += inc
            self._dep.update(d)
        return total

    def close_deposit(self, deposit_id: str) -> int:
        d = self._dep.get(deposit_id)
        if d.is_closed:
            raise ValidationError("deposit already closed")

        if self._cfg.deposit_close_fee > 0:
            self._ledger.withdraw_cash(d.account_id, self._cfg.deposit_close_fee, meta={"why": "deposit_close_fee"})

        days_open = self._clock.day() - d.opened_day
        payout_interest = d.accrued
        if days_open < self._cfg.deposit_min_term_days:
            penalty = int(payout_interest * self._cfg.deposit_early_close_penalty_rate)
            payout_interest = max(0, payout_interest - penalty)

        payout = d.principal + payout_interest
        self._ledger.deposit_cash(d.account_id, payout, meta={"why": "close_deposit"})
        d.is_closed = True
        d.accrued = payout_interest
        self._dep.update(d)
        return payout


class CreditService:
    def __init__(self, clock: IClock, cfg: AppConfig, ledger: LedgerService, credit_repo: ICreditRepo, policy: ICreditPolicy):
        self._clock = clock
        self._cfg = cfg
        self._ledger = ledger
        self._cr = credit_repo
        self._policy = policy
        self._no_pay_days: Dict[str, int] = {}

    def open_credit(self, *, customer_id: str, to_account_id: str, requested: int, collateral_value: int, risk_profile: int) -> Credit:
        if collateral_value < self._cfg.min_collateral:
            raise CreditDenied("Collateral too small")

        decision = self._policy.decide(
            risk_profile=risk_profile,
            collateral_value=collateral_value,
            requested=requested,
            credit_score_min=self._cfg.credit_score_min,
            max_ltv=self._cfg.max_ltv,
        )
        if not decision.approved:
            raise CreditDenied(f"{decision.reason} (max={decision.max_amount})")

        fee = int(requested * self._cfg.origination_fee_rate)
        disburse = max(0, requested - fee)

        self._ledger.deposit_cash(to_account_id, disburse, meta={"why": "credit_disbursement"})
        if fee > 0:
            self._ledger.withdraw_cash(to_account_id, fee, meta={"why": "credit_origination_fee"}, allow_negative=False)

        c = Credit(
            id=new_id(),
            customer_id=customer_id,
            account_id=to_account_id,
            principal=requested,
            opened_day=self._clock.day(),
            collateral_value=collateral_value,
            outstanding=requested
        )
        self._cr.add(c)
        self._no_pay_days[c.id] = 0
        return c

    def accrue_daily_interest(self) -> int:
        total = 0
        for c in self._cr.list_open():
            inc = int(c.outstanding * self._cfg.daily_credit_rate)
            c.outstanding += inc
            total += inc

            if self._cfg.insurance_enabled:
                ins = int(c.outstanding * self._cfg.insurance_daily_fee_rate)
                c.outstanding += ins
                total += ins

            self._no_pay_days[c.id] = self._no_pay_days.get(c.id, 0) + 1

            if self._no_pay_days[c.id] > self._cfg.grace_days:
                c.outstanding += self._cfg.late_fee_fixed
                total += self._cfg.late_fee_fixed

            self._cr.update(c)
        return total

    def pay_credit(self, credit_id: str, from_account_id: str, amount: int) -> int:
        c = self._cr.get(credit_id)
        if c.is_closed:
            raise ValidationError("credit already closed")
        if amount <= 0:
            raise ValidationError("amount must be > 0")

        pay = min(amount, c.outstanding)
        self._ledger.withdraw_cash(from_account_id, pay, meta={"why": "credit_payment"}, allow_negative=False)
        c.outstanding -= pay
        self._no_pay_days[c.id] = 0

        if c.outstanding == 0:
            c.is_closed = True
        self._cr.update(c)
        return pay

    # NEW: застосувати “default shock” до конкретного кредиту
    def apply_default_shock(self, credit_id: str, shock_amount: int) -> None:
        if shock_amount <= 0:
            return
        c = self._cr.get(credit_id)
        if c.is_closed:
            return
        c.outstanding += shock_amount
        self._cr.update(c)


class InvestmentService:
    def __init__(self, cfg: AppConfig, ledger: LedgerService, exchange: IExchange, port_repo: IPortfolioRepo, acc_repo: IAccountRepo):
        self._cfg = cfg
        self._ledger = ledger
        self._ex = exchange
        self._port = port_repo
        self._acc = acc_repo
        self._margin_debt: Dict[str, int] = {}

    def ensure_portfolio(self, customer_id: str, cash_account_id: str) -> Portfolio:
        p = self._port.get(customer_id)
        if p.cash_account_id is None:
            p.cash_account_id = cash_account_id
            self._port.upsert(p)
        return p

    def _price_for_buy_sell(self, symbol: str) -> Tuple[int, int]:
        if hasattr(self._ex, "get_bid_ask"):
            return self._ex.get_bid_ask(symbol)
        mid = self._ex.get_price(symbol)
        return mid, mid

    def portfolio_value(self, customer_id: str) -> int:
        p = self._port.get(customer_id)
        total = 0
        for sym, qty in p.positions.items():
            mid = self._ex.get_price(sym)
            total += mid * qty
        return total

    def cash_balance(self, customer_id: str) -> int:
        p = self._port.get(customer_id)
        if not p.cash_account_id:
            return 0
        a = self._acc.get(p.cash_account_id)
        return a.balance

    def margin_debt(self, customer_id: str) -> int:
        return self._margin_debt.get(customer_id, 0)

    def buy(self, customer_id: str, symbol: str, qty: int) -> int:
        if qty <= 0:
            raise ValidationError("qty must be > 0")
        if qty > self._cfg.max_position_qty:
            raise ValidationError("qty too large")

        p = self._port.get(customer_id)
        if not p.cash_account_id:
            raise ValidationError("portfolio has no cash account")

        bid, ask = self._price_for_buy_sell(symbol)
        cost = ask * qty
        fee = int(cost * self._cfg.exchange_fee_rate)
        total = cost + fee

        allow_negative = bool(self._cfg.margin_enabled)
        self._ledger.withdraw_cash(p.cash_account_id, total, meta={"why": "buy", "symbol": symbol}, allow_negative=allow_negative)

        cash2 = self._acc.get(p.cash_account_id)
        if cash2.balance < 0:
            self._margin_debt[customer_id] = self._margin_debt.get(customer_id, 0) + abs(cash2.balance)
            cash2.balance = 0
            self._acc.update(cash2)

        p.positions[symbol] = p.positions.get(symbol, 0) + qty
        self._port.upsert(p)

        self._check_margin(customer_id)
        return total

    def sell(self, customer_id: str, symbol: str, qty: int) -> int:
        if qty <= 0:
            raise ValidationError("qty must be > 0")

        p = self._port.get(customer_id)
        if not p.cash_account_id:
            raise ValidationError("portfolio has no cash account")

        have = p.positions.get(symbol, 0)
        if have < qty:
            raise ValidationError("not enough position to sell")

        bid, ask = self._price_for_buy_sell(symbol)
        proceeds = bid * qty
        fee = int(proceeds * self._cfg.exchange_fee_rate)
        payout = proceeds - fee

        self._ledger.deposit_cash(p.cash_account_id, payout, meta={"why": "sell", "symbol": symbol})

        debt = self._margin_debt.get(customer_id, 0)
        if debt > 0:
            pay = min(debt, payout)
            self._margin_debt[customer_id] = debt - pay
            a = self._acc.get(p.cash_account_id)
            a.balance = max(0, a.balance - pay)
            self._acc.update(a)

        p.positions[symbol] = have - qty
        if p.positions[symbol] == 0:
            del p.positions[symbol]
        self._port.upsert(p)

        self._check_margin(customer_id)
        return payout

    def _check_margin(self, customer_id: str) -> None:
        if not self._cfg.margin_enabled:
            return

        pval = self.portfolio_value(customer_id)
        if pval == 0:
            return

        cash = self.cash_balance(customer_id)
        debt = self.margin_debt(customer_id)
        equity = pval + cash - debt
        maintenance = int(pval * self._cfg.margin_maintenance_rate)

        if equity < maintenance:
            self._margin_debt[customer_id] = debt + self._cfg.margin_call_fee

            p = self._port.get(customer_id)
            if p.positions:
                best_sym = None
                best_price = -1
                for sym in p.positions.keys():
                    mid = self._ex.get_price(sym)
                    if mid > best_price and p.positions[sym] > 0:
                        best_price = mid
                        best_sym = sym
                if best_sym:
                    self.sell(customer_id, best_sym, 1)

            raise DomainError("MARGIN CALL: equity below maintenance. Forced sell executed.")


class SimulationService:
    """
    Тепер тут:
    - депозити/кредити %
    - ринок
    - risk engine: дефолти/банк-ран/новини
    """
    def __init__(
        self,
        clock: IClock,
        cfg: AppConfig,
        deposit: DepositService,
        credit: CreditService,
        exchange: IExchange,
        risk_engine: RiskEngine,
        customer_repo: ICustomerRepo,
        account_repo: IAccountRepo,
        ledger: LedgerService,
    ):
        self._clock = clock
        self._cfg = cfg
        self._dep = deposit
        self._cr = credit
        self._ex = exchange
        self._risk = risk_engine
        self._cust = customer_repo
        self._acc = account_repo
        self._ledger = ledger

    def _apply_bank_run(self, day: int, fraction: float) -> Optional[str]:
        """
        Пробуємо зняти fraction балансу з UAH рахунків всіх клієнтів.
        Це не “реальний банкомат”, але класно показує процес.
        """
        total_requested = 0
        total_paid = 0

        for c in self._cust.list_all():
            # беремо UAH account (base currency)
            accs = self._acc.find_by_customer(c.id)
            uah_acc = None
            for a in accs:
                if a.currency == self._cfg.base_currency:
                    uah_acc = a
                    break
            if not uah_acc:
                continue

            req = int(uah_acc.balance * fraction)
            if req <= 0:
                continue

            total_requested += req
            # банк може виплатити тільки те, що є на рахунку (без овердрафту)
            pay = min(req, uah_acc.balance)
            if pay > 0:
                # просто зменшуємо баланс як “зняли кеш”
                self._ledger.withdraw_cash(uah_acc.id, pay, meta={"why": "bank_run_withdraw"}, allow_negative=False)
                total_paid += pay

        return f"bank_run requested={total_requested} paid={total_paid}"

    def _apply_credit_defaults(self, day: int) -> Optional[str]:
        """
        Збираємо відкриті кредити + ризик клієнта і передаємо в RiskEngine.
        Потім застосовуємо shock до outstanding.
        """
        open_credits = self._cr._cr.list_open()  # доступ до repo (в рамках проєкту ок)
        if not open_credits:
            return None

        # сформуємо список (credit_id, risk_profile, outstanding)
        credits_for_engine: List[Tuple[str, int, int]] = []
        for cr in open_credits:
            cust = self._cust.get(cr.customer_id)
            credits_for_engine.append((cr.id, cust.risk_profile, cr.outstanding))

        ev = self._risk.maybe_credit_defaults(day, credits_for_engine)
        if not ev:
            return None

        # meta affected: "creditId:shock,creditId:shock..."
        affected = ev.meta.get("affected", "")
        if affected:
            for pair in affected.split(","):
                if not pair.strip():
                    continue
                cid, shock = pair.split(":")
                self._cr.apply_default_shock(cid, int(shock))

        return f"default_event total_shock={ev.meta.get('total_shock','0')} affected={len(affected.split(','))}"

    def next_day(self) -> Dict[str, str]:
        day = self._clock.day()

        dep_inc = self._dep.accrue_daily_interest()
        cr_inc = self._cr.accrue_daily_interest()
        market_ev = self._ex.tick_day(day)

        # risk events
        risk_msgs: List[str] = []

        # 1) credit default stress
        dmsg = self._apply_credit_defaults(day)
        if dmsg:
            risk_msgs.append(dmsg)

        # 2) bank run
        bank_run_ev = self._risk.maybe_bank_run(day)
        if bank_run_ev:
            frac = float(bank_run_ev.meta.get("fraction", "0.2"))
            br = self._apply_bank_run(day, frac)
            risk_msgs.append(bank_run_ev.message + " | " + (br or ""))

        # 3) regulatory news (message only)
        reg = self._risk.maybe_regulatory_news(day)
        if reg:
            risk_msgs.append(reg.message)

        self._clock.advance_day(1)

        return {
            "day": str(day),
            "deposit_interest": str(dep_inc),
            "credit_interest": str(cr_inc),
            "market": market_ev.headline if market_ev else "no major news",
            "risk": " || ".join(risk_msgs) if risk_msgs else "none"
        }
