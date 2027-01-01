from __future__ import annotations

from pianocore.orchestrate import build_wrapper_parser, sheet2ly_main


def build_parser():
    return build_wrapper_parser("sheet2ly")


def main(argv: list[str] | None = None) -> int:
    return sheet2ly_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
