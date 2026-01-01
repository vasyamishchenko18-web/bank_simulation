from typing import Dict, List
from domain.errors import NotFound
from domain.models import Customer, Account, Transaction, Deposit, Credit, Portfolio
from ports.repositories import (
    ICustomerRepo, IAccountRepo, ITransactionRepo, IDepositRepo, ICreditRepo, IPortfolioRepo
)

class InMemCustomerRepo(ICustomerRepo):
    def __init__(self):
        self._d: Dict[str, Customer] = {}

    def add(self, c: Customer) -> None:
        self._d[c.id] = c

    def get(self, customer_id: str) -> Customer:
        if customer_id not in self._d:
            raise NotFound(f"Customer not found: {customer_id}")
        return self._d[customer_id]

    def list_all(self) -> List[Customer]:
        return list(self._d.values())

class InMemAccountRepo(IAccountRepo):
    def __init__(self):
        self._d: Dict[str, Account] = {}

    def add(self, a: Account) -> None:
        self._d[a.id] = a

    def get(self, account_id: str) -> Account:
        if account_id not in self._d:
            raise NotFound(f"Account not found: {account_id}")
        return self._d[account_id]

    def find_by_customer(self, customer_id: str) -> List[Account]:
        return [a for a in self._d.values() if a.customer_id == customer_id]

    def update(self, a: Account) -> None:
        self._d[a.id] = a

class InMemTransactionRepo(ITransactionRepo):
    def __init__(self):
        self._by_acc: Dict[str, List[Transaction]] = {}

    def add(self, t: Transaction) -> None:
        self._by_acc.setdefault(t.account_id, []).append(t)

    def list_by_account(self, account_id: str) -> List[Transaction]:
        return list(self._by_acc.get(account_id, []))

class InMemDepositRepo(IDepositRepo):
    def __init__(self):
        self._d: Dict[str, Deposit] = {}

    def add(self, d: Deposit) -> None:
        self._d[d.id] = d

    def get(self, deposit_id: str) -> Deposit:
        if deposit_id not in self._d:
            raise NotFound(f"Deposit not found: {deposit_id}")
        return self._d[deposit_id]

    def list_open(self) -> List[Deposit]:
        return [x for x in self._d.values() if not x.is_closed]

    def update(self, d: Deposit) -> None:
        self._d[d.id] = d

class InMemCreditRepo(ICreditRepo):
    def __init__(self):
        self._d: Dict[str, Credit] = {}

    def add(self, c: Credit) -> None:
        self._d[c.id] = c

    def get(self, credit_id: str) -> Credit:
        if credit_id not in self._d:
            raise NotFound(f"Credit not found: {credit_id}")
        return self._d[credit_id]

    def list_open(self) -> List[Credit]:
        return [x for x in self._d.values() if not x.is_closed]

    def update(self, c: Credit) -> None:
        self._d[c.id] = c

class InMemPortfolioRepo(IPortfolioRepo):
    def __init__(self):
        self._d: Dict[str, Portfolio] = {}

    def upsert(self, p: Portfolio) -> None:
        self._d[p.customer_id] = p

    def get(self, customer_id: str) -> Portfolio:
        if customer_id not in self._d:
            p = Portfolio(customer_id=customer_id)
            self._d[customer_id] = p
        return self._d[customer_id]
