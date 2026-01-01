from dataclasses import dataclass, field
from typing import Dict, List, Optional
from uuid import uuid4

def new_id() -> str:
    return uuid4().hex

@dataclass
class Customer:
    id: str
    name: str
    risk_profile: int  # 0..100

@dataclass
class Account:
    id: str
    customer_id: str
    currency: str
    balance: int = 0  # в “копійках” (або cents) для точності

@dataclass
class Transaction:
    id: str
    ts_day: int
    account_id: str
    kind: str
    amount: int
    meta: Dict[str, str] = field(default_factory=dict)

@dataclass
class Deposit:
    id: str
    customer_id: str
    account_id: str
    principal: int
    opened_day: int
    is_closed: bool = False
    accrued: int = 0  # накопичені відсотки

@dataclass
class Credit:
    id: str
    customer_id: str
    account_id: str
    principal: int
    opened_day: int
    collateral_value: int  # оцінка застави
    is_closed: bool = False
    outstanding: int = 0  # борг (principal + interest - paid)

@dataclass
class Portfolio:
    customer_id: str
    positions: Dict[str, int] = field(default_factory=dict)  # symbol -> qty
    cash_account_id: Optional[str] = None
