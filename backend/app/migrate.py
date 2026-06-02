from .db import run_migrations


def main() -> None:
    run_migrations()
    print("Migrations applied.")


if __name__ == "__main__":
    main()
