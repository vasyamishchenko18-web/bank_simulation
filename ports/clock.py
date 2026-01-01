class IClock:
    def day(self) -> int:
        raise NotImplementedError

    def advance_day(self, days: int = 1) -> None:
        raise NotImplementedError
