from __future__ import annotations

from pianocore.orchestrate import audio2ly_main, build_wrapper_parser


def build_parser():
    return build_wrapper_parser("audio2ly")


def main(argv: list[str] | None = None) -> int:
    return audio2ly_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
