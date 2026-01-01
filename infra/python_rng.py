import random
from ports.rng import IRng

class PythonRng(IRng):
    def __init__(self, seed: int | None = None):
        if seed is not None:
            random.seed(seed)

    def randint(self, a: int, b: int) -> int:
        return random.randint(a, b)

    def random(self) -> float:
        return random.random()

    def choice(self, seq):
        return random.choice(seq)
