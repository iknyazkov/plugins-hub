"""Entry point: ``forever-auras`` / ``python -m forever_auras``."""

from . import cli


def main() -> None:
    raise SystemExit(cli.main())


if __name__ == "__main__":
    main()
