# Orca Relay

Orca Relay starts or reuses a Claude Code Remote Control session for a local Orca bot. It runs on macOS and opens new relays in background tabs in Herdr. Opening a bot alone does not launch Claude.

## Install

Use a Mac with Python 3.9 or later at `/usr/bin/python3`, a local Orca bot, Herdr and Claude Code. Sign in to Claude Code with Remote Control available. The manager uses the Python standard library. It expects Herdr to support `agent start` and Claude Code to support `agents --json` and `--remote-control`.

Clone this repository or download [the latest Git bundle](https://github.com/DickyChant/orca-relay/releases/latest/download/orca-relay.bundle) and [its checksum](https://github.com/DickyChant/orca-relay/releases/latest/download/SHA256SUMS) into the same folder. To install from the downloaded files, verify the checksum and clone the bundle first.

```sh
shasum -a 256 -c SHA256SUMS
git clone orca-relay.bundle orca-relay
cd orca-relay
```

Run these commands from the repository root.

```sh
/usr/bin/python3 -B install.py
~/.local/bin/orca-relay list
```

The installer links the CLI into `~/.local/bin` and the [relay skill](orca-relay/SKILL.md) into the shared skill directories and existing Orca bot folders. Keep this checkout in place. Rerun the installer to add bot-local links for new bots. If a chat has cached its skill list, open a fresh chat or run the CLI directly.

## Start a relay

Replace `Example Bot` with a name from `list`. You can omit the name when running inside the bot's home directory.

```sh
~/.local/bin/orca-relay status "Example Bot"
~/.local/bin/orca-relay ensure "Example Bot"
```

If you already have a relay running, register it **before** the first `ensure`. Use the full local Claude conversation UUID. The installer checks the session against both Herdr and Claude and refuses to reassign an existing profile.

```sh
/usr/bin/python3 -B install.py --adopt "Example Bot" "<claude-session-uuid>"
```

`ensure` can start the default Herdr server, which may restore saved tabs. For a new profile, it opens a Sonnet session in the **Orca relays** workspace. For an existing profile, it checks the saved Claude UUID and working directory and reuses or resumes that conversation. Login, trust and permission prompts stay with the user.

## Check results

The CLI prints JSON. Exit code `0` indicates a normal result, `2` means attention is needed or the outcome is uncertain, and `1` indicates an operational error.

| Command | Behaviour |
| --- | --- |
| `list`, `status` | Inspect local sessions without starting Herdr or a Claude turn. A ready relay has a matching idle process and registered bridge. A remote peer may still be offline. |
| `ensure`, `recover` | Start or reuse the relay. After an interrupted startup, inspect the original pane and use `recover` once it has exited. |
| `peers` | Ask Claude to list available peers. This uses one local Claude turn. |
| `send` | Forward an authorized UTF-8 message with a verified recipient and stable request ID. Use `--file -` to read from stdin. |
| `receipt` | Check the recorded request without resending. Compare `exact_target` and `exact_body` after a send. A receipt alone cannot confirm delivery. |
| `inbox` | Read peer replies from the local Claude transcript. Verify the sender and contents before using a reply. |

Use `orca-relay <command> --help` for options. If the relay is busy, wait for the current work to finish. If it is blocked or disconnected, inspect the Herdr pane. For an identity conflict or unverified state, check both inventories before acting.

## Private data

Keep command output, messages, session IDs and logs out of commits and issue reports. Outgoing messages are passed to Herdr as command arguments and can appear in local process listings. Do not send credentials.

- `~/.local/state/orca-relay/` holds per-bot session mappings, locks, events and outgoing request text. Keeping request records prevents duplicate sends after a timeout. Reuse the same request ID and body when checking a prior attempt.
- `~/.local/share/orca-relay/workspaces/` holds new working directories. Existing profiles retain their recorded locations.
- Claude Code manages session metadata and transcripts in its own configuration directory. The manager reads those files to verify registration and identify replies.

## Tests and removal

Run the offline tests without contacting any agent.

```sh
/usr/bin/python3 -B -m unittest discover -s tests
```

Run `/usr/bin/python3 -B install.py --unlink` to remove only the links pointing to this checkout. It preserves existing sessions, local state and bot settings.

## Release a bundle

Run `scripts/build-bundle.sh` for a local snapshot of the current commit. It creates a standalone Git bundle, clones it, checks the history and runs the tests from that clone. The files land in `dist/`. Only the committed history reachable from the selected commit is included.

The [bundle workflow](.github/workflows/bundle.yml) runs on pull requests, pushes to `main` and manual runs. To publish a GitHub Release, commit the new `VERSION` in `relay.py` and push the matching tag. For example, for version `1.2.3` run `git tag v1.2.3` and `git push origin v1.2.3`. Only a successful version-tag push publishes the tested bundle and checksum.
