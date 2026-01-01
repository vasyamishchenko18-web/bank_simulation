from dataclasses import dataclass

@dataclass(frozen=True)
class AppConfig:
    # Загальне
    bank_name: str = "VNTU Bank"
    base_currency: str = "UAH"

    # Ставки (денні, щоб у симуляції "next_day" було видно процес)
    daily_deposit_rate: float = 0.0006      # ~0.06%/day
    daily_credit_rate: float = 0.0012       # ~0.12%/day
    daily_overdraft_rate: float = 0.0020    # якщо дозволиш овердрафт (опціонально)

    # Кредитна політика
    credit_score_min: int = 45
    max_ltv: float = 0.70                   # max loan-to-value під заставу
    min_collateral: int = 50_00             # мін. застава в "копійках" (UAH*100)
    origination_fee_rate: float = 0.01      # 1% комісія за видачу кредиту
    late_fee_fixed: int = 25_00             # штраф за прострочку (фікс)
    grace_days: int = 2                     # скільки днів можна пропустити без штрафу

    # Депозити
    deposit_open_fee: int = 5_00            # комісія за відкриття
    deposit_close_fee: int = 5_00           # комісія за закриття
    deposit_early_close_penalty_rate: float = 0.10  # 10% від нарахованих %, якщо закрити рано
    deposit_min_term_days: int = 3          # мін термін (демо)

    # Біржа / інвестиції
    exchange_fee_rate: float = 0.002        # 0.2% комісія
    margin_enabled: bool = True
    margin_initial_rate: float = 0.50       # потрібно 50% власних коштів
    margin_maintenance_rate: float = 0.30   # підтримуюча маржа 30%
    margin_call_fee: int = 30_00            # штраф при margin call
    max_position_qty: int = 10_000          # захист від абсурдних чисел

    # FX (мультивалютність)
    fx_enabled: bool = True
    fx_fee_rate: float = 0.003              # 0.3% за обмін
    fx_spread_rate: float = 0.002           # 0.2% спред (гірший курс для клієнта)
    # Базові курси до UAH (демо)
    fx_rates_to_uah: dict = None

    # Ризики / події
    risk_events_enabled: bool = True
    market_shock_prob: float = 0.25         # ймовірність новини на ринку
    default_event_prob: float = 0.08        # ймовірність “поганої події” по кредиту на день (модифікується ризиком)
    bank_run_prob: float = 0.03             # паніка/масовий знім коштів (демо)
    insurance_enabled: bool = True
    insurance_daily_fee_rate: float = 0.0002  # страховий збір від outstanding на день

    def __post_init__(self):
        # бо dataclass frozen: так не можна напряму міняти поля, тому fx_rates_to_uah робимо через object.__setattr__
        if self.fx_rates_to_uah is None:
            object.__setattr__(self, "fx_rates_to_uah", {
                "UAH": 1.0,
                "USD": 39.0,
                "EUR": 42.0,
            })
