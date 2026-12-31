#!/usr/bin/python3
"""Install CLI and skill links, optionally pinning already running Claude sessions."""

import argparse
import os
from pathlib import Path
import uuid

from relay import HOME, Manager, RelayError, bot_records, events, lock, now, resolve

ROOT = Path(__file__).resolve().parent


def adopt(m, bot, sid, rows):
    sid = str(uuid.UUID(sid))
    with lock(m.state / "provision.lock"):
        existing = m.profile(bot)
        if existing:
            if existing["session"] == sid:
                return
            raise RelayError(f"{bot['name']} already has a different session.")
        if any((m.profile(b) or {}).get("session") == sid for b in rows):
            raise RelayError("Session already belongs to another bot.")
        _, agents, current = m.inventory()
        matches = [
            a
            for a in agents
            if a["agent"] == "claude" and (a.get("agent_session") or {}).get("value") == sid
        ]
        live = [a for a in current if a["sessionId"] == sid]
        if len(matches) != 1 or len(live) != 1 or matches[0]["cwd"] != live[0]["cwd"]:
            raise RelayError("Expected one matching Herdr and local Claude session.")
        profile = dict(
            bot=bot["id"],
            cwd=matches[0]["cwd"],
            session=sid,
            alias=bot["alias"],
            adopted=True,
            created=now(),
        )
        m.save(bot, profile)
        events(m.directory(bot), "adopted", session=sid)
        print("Registered", bot["name"], matches[0]["pane_id"])


def install(rows, remove=False):
    links = {HOME / ".local/bin/orca-relay": ROOT / "relay.py"}
    locations = [
        HOME / name for name in (".agents/skills", ".claude/skills", ".gemini/config/skills")
    ]
    locations.extend(Path(b["home"]) / "skills" for b in rows)
    for directory in locations:
        links[directory / "orca-relay"] = ROOT / "orca-relay"
    for file, target in links.items():
        if file.is_symlink() and file.resolve() == target:
            if remove:
                file.unlink()
                print("Removed", file)
        elif remove:
            continue
        elif file.exists() or file.is_symlink():
            raise RelayError("Refusing to overwrite " + str(file))
        else:
            file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            file.symlink_to(target)
            print("Linked", file)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--adopt", action="append", nargs=2, metavar=("BOT", "CLAUDE_UUID"))
    group.add_argument(
        "--unlink", action="store_true", help="Remove only links to this installation."
    )
    args = p.parse_args()
    try:
        bots = bot_records()
        for name, session in args.adopt or []:
            adopt(Manager(), resolve(bots, name), session, bots)
        install(bots, args.unlink)
    except (RelayError, OSError, KeyError, ValueError) as exc:
        p.exit(1, f"Installation stopped. {exc}\n")
