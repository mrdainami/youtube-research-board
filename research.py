"""Research Board command-line interface. All data commands emit JSON."""
import argparse
import json
import sys
from workflows import action, state, status, find_outliers


def parser():
    app = argparse.ArgumentParser(description=__doc__)
    cmds = app.add_subparsers(dest="command", required=True)
    for name in [
        "channel-report",
        "add-topic",
        "remove-topic",
        "idea-context",
        "create-idea",
        "explore-topic",
        "check-uploads",
        "brand-proposal",
        "research-stats",
        "status",
        "setup",
        "board",
        "watchlist",
        "saved",
        "outliers",
        "refresh",
        "brand",
        "find-outliers",
        "suggest",
        "follow",
        "unfollow",
        "map-channel",
        "brand-sync",
        "site",
        "save",
        "unsave",
        "detail",
        "hook",
        "analyze",
        "latest",
        "pick",
        "select",
        "open-idea",
        "selection",
        "draft",
        "ideas",
        "edit-idea",
        "discard-idea",
        "schedule",
    ]:
        cmd = cmds.add_parser(name)
        if name == "channel-report":
            cmd.add_argument("--days", type=int, choices=(7, 28, 90))
            cmd.add_argument(
                "--format", choices=("all", "video", "short"), default="all"
            )
        if name in ("outliers", "find-outliers"):
            cmd.add_argument("--age-matched", action="store_true")
            cmd.add_argument(
                "--format", choices=("all", "video", "short"), default="all"
            )
        if name in ("add-topic", "remove-topic", "explore-topic"):
            cmd.add_argument("topic")
        if name == "follow":
            cmd.add_argument("--id")
            cmd.add_argument("--run")
        if name in ("idea-context", "create-idea", "research-stats"):
            cmd.add_argument("id")
        if name in ("idea-context", "create-idea"):
            cmd.add_argument("--context-id")
            cmd.add_argument("--run")
        if name == "idea-context":
            cmd.add_argument("--explore", action="store_true")
        if name == "create-idea":
            cmd.add_argument("--request-id", required=True)
        if name == "status":
            cmd.add_argument("--json", action="store_true")
        if name in ("setup", "board"):
            cmd.add_argument("--port", type=int, default=0)
            launch_mode = cmd.add_mutually_exclusive_group()
            launch_mode.add_argument("--no-open", action="store_true")
            launch_mode.add_argument("--browser-file", action="store_true",
                                     help="Print a private local file address for a side browser.")
        if name in ("follow", "unfollow", "map-channel", "check-uploads", "brand-sync"):
            cmd.add_argument("handle")
        if name in ("find-outliers", "suggest"):
            cmd.add_argument("topic", nargs="?")
        if name in ("find-outliers", "outliers"):
            cmd.add_argument("--days", type=int, default=30)
            cmd.add_argument("--min-score", type=float, default=0)
            cmd.add_argument("--min-seconds", type=int, default=0)
            cmd.add_argument("--max-seconds", type=int, default=0)
            cmd.add_argument("--watchlist", action="store_true")
        if name in ("find-outliers", "outliers"):
            cmd.add_argument("--limit", type=int, default=0)
        if name in (
            "pick",
            "select",
            "open-idea",
            "draft",
            "edit-idea",
            "discard-idea",
        ):
            cmd.add_argument("id")
        if name in ("pick", "select"):
            cmd.add_argument("--run", required=name == "pick")
        if name in ("draft", "edit-idea", "create-idea"):
            for key in ("title", "hook", "demo"):
                cmd.add_argument("--" + key, required=True)
        if name in ("edit-idea", "discard-idea"):
            cmd.add_argument("--revision", type=int, required=True)
        if name == "refresh":
            cmd.add_argument(
                "--details",
                action="store_true",
                help="Fetch missing durations for watched uploads",
            )
        if name in ("brand", "brand-proposal"):
            if name == "brand":
                cmd.add_argument("--goal")
            cmd.add_argument("--style")
            cmd.add_argument("--formats")
            cmd.add_argument("--evidence")
            cmd.add_argument("--pages")
            cmd.add_argument("--audience")
            cmd.add_argument("--topics")
        if name == "site":
            cmd.add_argument("site", nargs="?")
            cmd.add_argument("--collect", action="store_true")
        if name in ("save", "unsave", "detail", "hook", "analyze"):
            cmd.add_argument("id")
        if name == "save":
            cmd.add_argument("--note")
        if name == "analyze":
            cmd.add_argument("text")
        if name == "schedule":
            group = cmd.add_mutually_exclusive_group(required=True)
            group.add_argument("--time")
            group.add_argument("--off", action="store_true")
    return app


def execute(p):
    name = p.pop("command")
    if name == "status":
        return status()
    if name in ("board", "setup"):
        from server import serve

        serve(p["port"], not p["no_open"], setup=name == "setup", browser_file=p["browser_file"])
        return
    if name in ("saved", "watchlist"):
        board = state()
        return (
            board["watch"]
            if name == "watchlist"
            else [v for v in board["videos"] if v["saved"]]
        )
    if name == "brand" and not p:
        return state()["brand"]
    if name in ("outliers", "find-outliers"):
        return find_outliers(p, live=name == "find-outliers")
    return action(name, p)


if __name__ == "__main__":
    args = {k: v for k, v in vars(parser().parse_args()).items() if v is not None}
    try:
        result = execute(args)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
