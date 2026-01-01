from dataclasses import dataclass
from typing import Dict

@dataclass(frozen=True)
class MarketEvent:
    day: int
    headline: str
    impact: Dict[str, float]  # symbol -> multiplier delta, e.g. {"BTC": 0.03}
