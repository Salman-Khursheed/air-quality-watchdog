"""Command line: python -m aqwatch <command>."""

import argparse


def main(argv: list[str] | None = None) -> None:
    from aqwatch import pipeline

    commands = {
        "download": (pipeline.download_all, "fetch the source files"),
        "clean": (pipeline.clean_history, "make the cleaned hourly table"),
        "check": (pipeline.check_facts, "compare the source files with the facts we rely on"),
    }
    parser = argparse.ArgumentParser(prog="python -m aqwatch", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (_, text) in commands.items():
        sub.add_parser(name, help=text)
    args = parser.parse_args(argv)
    commands[args.command][0]()
