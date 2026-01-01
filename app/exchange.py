from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from ports.rng import IRng
from domain.events import MarketEvent
from config import AppConfig


@dataclass(frozen=True)
class Quote:
    symbol: str
    mid: int        # cents
    bid: int        # cents
    ask: int        # cents


class IExchange:
    def get_price(self, symbol: str) -> int:
        raise NotImplementedError

    def get_bid_ask(self, symbol: str) -> Tuple[int, int]:
        raise NotImplementedError

    def tick_day(self, day: int) -> Optional[MarketEvent]:
        raise NotImplementedError

    def symbols(self):
        raise NotImplementedError


class SimpleExchange(IExchange):
    """
    Біржа/ринок:
    - різна волатильність для кожного активу
    - тренд дня
    - шоки (новини) з cfg.market_shock_prob
    - bid/ask через спред
    """

    def __init__(self, rng: IRng, cfg: AppConfig):
        self._rng = rng
        self._cfg = cfg

        # mid prices в cents (умовні)
        self._mid: Dict[str, int] = {
            "AAPL": 185_00,
            "TSLA": 240_00,
            "MSFT": 410_00,
            "NVDA": 480_00,
            "BTC": 42000_00,
            "ETH": 2400_00,
            "GOLD": 2050_00,
            "OIL": 78_00,
        }

        # денна волатильність (max ~ %)
        self._vol: Dict[str, float] = {
            "AAPL": 0.020,
            "TSLA": 0.035,
            "MSFT": 0.018,
            "NVDA": 0.030,
            "BTC": 0.060,
            "ETH": 0.070,
            "GOLD": 0.015,
            "OIL": 0.025,
        }

        # базовий спред (bid/ask)
        self._spread: Dict[str, float] = {
            "AAPL": 0.0015,
            "TSLA": 0.0020,
            "MSFT": 0.0015,
            "NVDA": 0.0020,
            "BTC": 0.0040,
            "ETH": 0.0045,
            "GOLD": 0.0020,
            "OIL": 0.0025,
        }

        self._last_headline: str = "no news"

    def symbols(self):
        return list(self._mid.keys())

    def get_price(self, symbol: str) -> int:
        return int(self._mid[symbol])

    def get_bid_ask(self, symbol: str) -> Tuple[int, int]:
        mid = int(self._mid[symbol])
        spr = self._spread.get(symbol, 0.002)
        half = int(mid * spr / 2)
        bid = max(1, mid - half)
        ask = max(bid + 1, mid + half)
        return bid, ask

    def quote(self, symbol: str) -> Quote:
        bid, ask = self.get_bid_ask(symbol)
        return Quote(symbol=symbol, mid=self.get_price(symbol), bid=bid, ask=ask)

    # -------------------------
    # Day simulation
    # -------------------------
    def _trend_of_day(self) -> float:
        """
        Повертає "нахил" ринку.
        bullish: +0.3..+1.2%
        bearish: -0.3..-1.2%
        sideways: -0.2..+0.2%
        """
        mode = self._rng.choice(["bull", "bear", "flat"])
        if mode == "bull":
            return 0.003 + self._rng.random() * 0.009
        if mode == "bear":
            return -(0.003 + self._rng.random() * 0.009)
        return (self._rng.random() - 0.5) * 0.004

    def _apply_daily_move(self, sym: str, trend: float) -> None:
        mid = self._mid[sym]
        vol = self._vol.get(sym, 0.02)

        # шум навколо тренду: [-vol/2 .. +vol/2]
        noise = (self._rng.random() - 0.5) * vol
        move = trend + noise

        # clamp move щоб не було трешу
        if move > vol:
            move = vol
        if move < -vol:
            move = -vol

        self._mid[sym] = max(1, int(mid * (1.0 + move)))

    def _shock_event(self) -> Optional[MarketEvent]:
        if self._rng.random() >= self._cfg.market_shock_prob:
            return None

        sym = self._rng.choice(self.symbols())

        # сила шоку залежить від волатильності активу
        base = self._vol.get(sym, 0.02)
        shock = (self._rng.random() - 0.5) * (base * 4.0)  # ~ +/-2*vol

        self._mid[sym] = max(1, int(self._mid[sym] * (1.0 + shock)))

        direction = "up" if shock >= 0 else "down"
        headline = f"Breaking: {sym} shock {direction} {abs(shock)*100:.1f}%"
        impact = {sym: shock}
        return MarketEvent(day=0, headline=headline, impact=impact)  # day проставимо вище

    def tick_day(self, day: int) -> Optional[MarketEvent]:
        # 1) тренд дня
        trend = self._trend_of_day()

        # 2) рух цін
        for sym in self.symbols():
            self._apply_daily_move(sym, trend)

        # 3) рідкі новини/шоки
        ev = self._shock_event()
        if ev:
            ev = MarketEvent(day=day, headline=ev.headline, impact=ev.impact)
            self._last_headline = ev.headline
            return ev

        self._last_headline = "no major news"
        return None
