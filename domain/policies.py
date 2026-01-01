from dataclasses import dataclass


@dataclass(frozen=True)
class CreditDecision:
    approved: bool
    reason: str
    max_amount: int


class ICreditPolicy:
    """
    DIP: CreditService залежить від абстракції (policy), а не конкретного класу.
    """
    def decide(
        self,
        *,
        risk_profile: int,
        collateral_value: int,
        requested: int,
        credit_score_min: int,
        max_ltv: float
    ) -> CreditDecision:
        raise NotImplementedError


class SimpleCreditPolicy(ICreditPolicy):
    """
    Базова політика:
    - якщо ризик нижче мінімуму -> відмова
    - ліміт по заставі: collateral_value * max_ltv
    """
    def decide(self, *, risk_profile: int, collateral_value: int, requested: int, credit_score_min: int, max_ltv: float) -> CreditDecision:
        if requested <= 0:
            return CreditDecision(False, "Requested amount must be > 0", 0)

        if risk_profile < credit_score_min:
            return CreditDecision(False, "Credit score too low", 0)

        max_by_collateral = int(collateral_value * max_ltv)
        if max_by_collateral <= 0:
            return CreditDecision(False, "Collateral too small", 0)

        if requested > max_by_collateral:
            return CreditDecision(False, "Requested > max allowed by collateral", max_by_collateral)

        return CreditDecision(True, "Approved", max_by_collateral)


class ConservativeCreditPolicy(ICreditPolicy):
    """
    Строгіша політика:
    - вимагає вищий ризик-профіль
    - нижчий LTV
    """
    def decide(self, *, risk_profile: int, collateral_value: int, requested: int, credit_score_min: int, max_ltv: float) -> CreditDecision:
        strict_min = min(100, credit_score_min + 10)
        strict_ltv = max(0.10, max_ltv - 0.10)

        if risk_profile < strict_min:
            return CreditDecision(False, "Conservative policy: score too low", 0)

        max_by_collateral = int(collateral_value * strict_ltv)
        if requested > max_by_collateral:
            return CreditDecision(False, "Conservative policy: requested too high", max_by_collateral)

        if requested <= 0:
            return CreditDecision(False, "Requested amount must be > 0", 0)

        return CreditDecision(True, "Approved (conservative)", max_by_collateral)


class AggressiveCreditPolicy(ICreditPolicy):
    """
    Агресивніша політика:
    - дозволяє нижчий risk_profile
    - але сильніше обмежує суму великим штрафом (max = collateral * (max_ltv + 0.05) але capped)
    """
    def decide(self, *, risk_profile: int, collateral_value: int, requested: int, credit_score_min: int, max_ltv: float) -> CreditDecision:
        if requested <= 0:
            return CreditDecision(False, "Requested amount must be > 0", 0)

        # дозволяємо трохи нижчий поріг
        soft_min = max(0, credit_score_min - 8)
        if risk_profile < soft_min:
            return CreditDecision(False, "Aggressive policy: score too low", 0)

        # даємо трохи більший LTV, але caps на 80%
        boosted = min(0.80, max_ltv + 0.05)
        max_by_collateral = int(collateral_value * boosted)

        if requested > max_by_collateral:
            return CreditDecision(False, "Aggressive policy: requested too high", max_by_collateral)

        return CreditDecision(True, "Approved (aggressive)", max_by_collateral)


class RiskBasedCreditPolicy(ICreditPolicy):
    """
    Політика, де LTV залежить від risk_profile:
    - ризик 0..100 -> LTV від 0.35..0.80
    """
    def decide(self, *, risk_profile: int, collateral_value: int, requested: int, credit_score_min: int, max_ltv: float) -> CreditDecision:
        if requested <= 0:
            return CreditDecision(False, "Requested amount must be > 0", 0)

        if risk_profile < credit_score_min:
            return CreditDecision(False, "Risk-based policy: score too low", 0)

        # перерахунок LTV залежно від ризику
        # 45 -> ~0.45, 100 -> ~0.80
        ltv = 0.35 + (risk_profile / 100.0) * 0.45
        ltv = min(0.80, max(0.35, ltv))

        # але не вище глобального max_ltv, якщо хочеш жорстко
        ltv = min(ltv, max_ltv + 0.10)

        max_by_collateral = int(collateral_value * ltv)
        if requested > max_by_collateral:
            return CreditDecision(False, f"Risk-based: requested too high for ltv={ltv:.2f}", max_by_collateral)

        return CreditDecision(True, f"Approved (risk-based ltv={ltv:.2f})", max_by_collateral)


class CreditPolicyFactory:
    """
    Зручно, щоб у DI контейнері просто вибирати policy за рядком.
    """
    @staticmethod
    def create(name: str) -> ICreditPolicy:
        name = (name or "").strip().lower()
        if name in ("simple", "default", ""):
            return SimpleCreditPolicy()
        if name in ("cons", "conservative"):
            return ConservativeCreditPolicy()
        if name in ("aggr", "aggressive"):
            return AggressiveCreditPolicy()
        if name in ("risk", "riskbased", "risk-based"):
            return RiskBasedCreditPolicy()
        return SimpleCreditPolicy()
