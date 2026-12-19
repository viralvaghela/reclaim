import sys


def main() -> int:
    # Any arguments other than --home DIR mean the command line; otherwise open the app.
    args = sys.argv[1:]
    cli_wanted = any(a in ("scan", "clean", "notify", "-h", "--help") for a in args)
    if not cli_wanted:
        try:
            from .app import main as gui_main
        except (ImportError, ValueError) as e:
            print(f"GUI unavailable ({e}); use 'reclaim scan'.", file=sys.stderr)
            return 1
        return gui_main(args)
    from .cli import main as cli_main
    return cli_main(args)


if __name__ == "__main__":
    sys.exit(main())
