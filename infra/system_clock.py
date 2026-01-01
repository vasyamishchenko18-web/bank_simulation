from ports.clock import IClock

class SystemClock(IClock):
    def __init__(self, start_day: int = 1):
        self._day = start_day

    def day(self) -> int:
        return self._day

    def advance_day(self, days: int = 1) -> None:
        self._day += max(1, int(days))
