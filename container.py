from dataclasses import dataclass

from config import AppConfig
from domain.policies import CreditPolicyFactory

from infra.system_clock import SystemClock
from infra.python_rng import PythonRng
from infra.inmem_repositories import (
    InMemCustomerRepo,
    InMemAccountRepo,
    InMemTransactionRepo,
    InMemDepositRepo,
    InMemCreditRepo,
    InMemPortfolioRepo,
)

from app.exchange import SimpleExchange
from app.risk_engine import RiskEngine
from app.services import (
    LedgerService,
    CustomerService,
    FxService,
    DepositService,
    CreditService,
    InvestmentService,
    SimulationService,
)
from app.cli import BankCli


@dataclass
class Container:
    cfg: AppConfig

    def build(self) -> BankCli:
        # -------- Infra --------
        clock = SystemClock(start_day=1)
        rng = PythonRng(seed=42)

        # -------- Repositories --------
        cust_repo = InMemCustomerRepo()
        acc_repo = InMemAccountRepo()
        tx_repo = InMemTransactionRepo()
        dep_repo = InMemDepositRepo()
        cr_repo = InMemCreditRepo()
        port_repo = InMemPortfolioRepo()

        # -------- Policies (OCP) --------
        credit_policy = CreditPolicyFactory.create("risk")

        # -------- Exchange --------
        exchange = SimpleExchange(rng=rng, cfg=self.cfg)

        # -------- Risk Engine --------
        risk_engine = RiskEngine(cfg=self.cfg, rng=rng)

        # -------- Services --------
        ledger = LedgerService(clock=clock, acc_repo=acc_repo, tx_repo=tx_repo)
        customer = CustomerService(cust_repo=cust_repo, acc_repo=acc_repo, config=self.cfg)
        fx = FxService(cfg=self.cfg, ledger=ledger, acc_repo=acc_repo)

        deposit = DepositService(clock=clock, cfg=self.cfg, ledger=ledger, dep_repo=dep_repo)
        credit = CreditService(clock=clock, cfg=self.cfg, ledger=ledger, credit_repo=cr_repo, policy=credit_policy)

        invest = InvestmentService(cfg=self.cfg, ledger=ledger, exchange=exchange, port_repo=port_repo, acc_repo=acc_repo)

        sim = SimulationService(
            clock=clock,
            cfg=self.cfg,
            deposit=deposit,
            credit=credit,
            exchange=exchange,
            risk_engine=risk_engine,
            customer_repo=cust_repo,
            account_repo=acc_repo,
            ledger=ledger,
        )

        # -------- CLI --------
        cli = BankCli(
            customer_svc=customer,
            ledger_svc=ledger,
            deposit_svc=deposit,
            credit_svc=credit,
            invest_svc=invest,
            sim_svc=sim,
            exchange=exchange,
            fx_svc=fx,
            cfg=self.cfg,
        )
        return cli
