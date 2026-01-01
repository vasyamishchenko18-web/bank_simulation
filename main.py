from config import AppConfig
from container import Container


def main():
    cfg = AppConfig()
    cli = Container(cfg=cfg).build()

    print("\nПідказка для швидкої демонстрації:")
    print("1) customers  -> створити клієнта")
    print("2) select     -> обрати клієнта")
    print("3) cashin     -> внести гроші")
    print("4) deposit_open / credit_open / quotes / buy")
    print("5) next_day 5 -> прогорнути 5 днів і показати процеси\n")

    cli.run()


if __name__ == "__main__":
    main()
