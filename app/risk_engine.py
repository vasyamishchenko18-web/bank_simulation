from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from config import AppConfig
from ports.rng import IRng


@dataclass(frozen=True)
class RiskEvent:
    """
    Простий доменний event для симуляції.
    kind:
      - BANK_RUN
      - CREDIT_DEFAULT
      - REGULATORY_NEWS
    """
    day: int
    kind: str
    message: str
    meta: Dict[str, str]


class RiskEngine:
    """
    SRP: генерує та оцінює ризикові події банку.
    DI: cfg + rng інʼєктуються з контейнера.

    Ідея:
    - BANK_RUN: клієнти масово знімають кошти (ти побачиш мінус ліквідності)
    - CREDIT_DEFAULT: частина кредитів "псується" (підвищує outstanding штрафом)
    - REGULATORY_NEWS: змінює настрій/ринок (поки тільки повідомлення)
    """

    def __init__(self, cfg: AppConfig, rng: IRng):
        self._cfg = cfg
        self._rng = rng

    def maybe_bank_run(self, day: int) -> Optional[RiskEvent]:
        if not self._cfg.risk_events_enabled:
            return None

        if self._rng.random() >= self._cfg.bank_run_prob:
            return None

        intensity = self._rng.choice(["low", "medium", "high"])
        # коефіцієнти: яку частку балансу люди намагаються зняти
        frac = {"low": 0.10, "medium": 0.25, "high": 0.45}[intensity]

        return RiskEvent(
            day=day,
            kind="BANK_RUN",
            message=f"Bank run! Customers attempt to withdraw ~{int(frac*100)}% cash.",
            meta={"intensity": intensity, "fraction": str(frac)},
        )

    def maybe_regulatory_news(self, day: int) -> Optional[RiskEvent]:
        if not self._cfg.risk_events_enabled:
            return None

        # невелика ймовірність
        if self._rng.random() >= 0.10:
            return None

        news = self._rng.choice([
            ("REGULATORY_NEWS", "Regulator increases reserve requirements (credit gets tighter)."),
            ("REGULATORY_NEWS", "Regulator relaxes lending rules slightly (more loans possible)."),
            ("REGULATORY_NEWS", "New consumer protection rules (higher penalties for late fees)."),
        ])
        return RiskEvent(day=day, kind=news[0], message=news[1], meta={})

    def default_probability(self, risk_profile: int) -> float:
        """
        Базова ймовірність дефолту за день:
        - чим нижчий risk_profile, тим вища ймовірність
        """
        base = self._cfg.default_event_prob
        # risk_profile 0..100: при 0 -> +100% до base, при 100 -> -50% до base
        factor = 1.0 + (50 - risk_profile) / 100.0
        p = base * factor
        # clamp
        if p < 0.0:
            p = 0.0
        if p > 0.30:
            p = 0.30
        return p

    def maybe_credit_defaults(
        self,
        day: int,
        credits: List[Tuple[str, int, int]],
    ) -> Optional[RiskEvent]:
        """
        credits: список (credit_id, risk_profile, outstanding)

        Якщо спрацювало — повертаємо event з переліком кредитів, що отримали "default shock".
        Реальне підкручування outstanding зробимо в CreditService/SimulationService.
        """
        if not self._cfg.risk_events_enabled:
            return None

        affected: List[str] = []
        total_shock = 0

        for credit_id, risk_profile, outstanding in credits:
            p = self.default_probability(risk_profile)
            if self._rng.random() < p:
                # "дефолтний шок": + (5..18)% до outstanding
                shock_rate = 0.05 + self._rng.random() * 0.13
                shock = int(outstanding * shock_rate)
                total_shock += shock
                affected.append(f"{credit_id}:{shock}")

        if not affected:
            return None

        return RiskEvent(
            day=day,
            kind="CREDIT_DEFAULT",
            message=f"Credit stress event: {len(affected)} credits got default-shock.",
            meta={
                "affected": ",".join(affected),
                "total_shock": str(total_shock),
            },
        )
