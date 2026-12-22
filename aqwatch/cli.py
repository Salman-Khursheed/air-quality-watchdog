"""Command line: python -m aqwatch <command>."""

import argparse


def evaluate(test: bool) -> None:
    from aqwatch import evaluate as e

    e.run_test() if test else e.run_validation()


def explore() -> None:
    from aqwatch.explore import explore as run

    run()


def review() -> None:
    from aqwatch.realworld import review as run

    run()


def report() -> None:
    from aqwatch.report import write_reports

    write_reports()


def example() -> None:
    from aqwatch.example import write_example

    write_example()


def main(argv: list[str] | None = None) -> None:
    from aqwatch import pipeline

    parser = argparse.ArgumentParser(prog="python -m aqwatch", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in {
        "download": "fetch the source files",
        "clean": "make the cleaned hourly table",
        "check": "compare the source files with the facts we rely on",
        "explore": "describe the data in reports/data_overview.md",
        "features": "write the features of every station since 2026",
        "detect": "find every alert since 2025",
        "report": "write reports/evaluation.md and its charts from the saved numbers",
        "example": "write the worked example used in docs/METHOD.md",
        "review": "check alerts and estimates against the real world",
    }.items():
        sub.add_parser(name, help=text)
    e = sub.add_parser("evaluate", help="choose the method and limits on validation data")
    e.add_argument("--test", action="store_true", help="score the test period, once")
    r = sub.add_parser("refresh", help="update the files the app reads with the newest readings")
    r.add_argument("--force", action="store_true", help="run even if the source has not changed")
    r.add_argument("--from-history", action="store_true", help="start again from the full history")
    sub.add_parser("sample", help="cut the bundled sample out of the current app files")
    args = parser.parse_args(argv)
    if args.command == "evaluate":
        evaluate(args.test)
    elif args.command in ("refresh", "sample"):
        from aqwatch import refresh

        if args.command == "sample":
            refresh.make_sample()
        else:
            refresh.refresh(args.force, args.from_history)
    else:
        steps = {
            "download": pipeline.download_all,
            "clean": pipeline.clean_history,
            "check": pipeline.check_facts,
            "explore": explore,
            "features": pipeline.write_features,
            "detect": pipeline.detect_history,
            "report": report,
            "example": example,
            "review": review,
        }
        steps[args.command]()


if __name__ == "__main__":
    main()
