"""Offline regression tests. No live agent or network is needed."""

import concurrent.futures
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch
import uuid

import relay


class TestRelay(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.botdir = self.root / "bots"
        self.peer_id = "bridge:session_" + uuid.uuid4().hex
        self.b = {"name": "Test bot", "id": str(uuid.uuid4())}
        relay.write(self.botdir / "test-bot/bot.json", self.b)
        self.b = relay.bot_records(self.botdir)[0]
        self.m = relay.Manager(self.root / "state", "fake", self.root / "work")
        self.m.h = Mock(side_effect=AssertionError("unexpected Herdr call"))
        self.m.up = Mock(return_value=True)
        self.m.start_server = Mock()
        self.p = dict(
            bot=self.b["id"], cwd=str(self.root), session=str(uuid.uuid4()), alias=self.b["alias"]
        )
        self.a = dict(
            pane_id="w3:p9",
            terminal_id="term_test",
            tab_id="w3:t1",
            agent_session={"value": self.p["session"]},
            cwd=self.p["cwd"],
            agent_status="idle",
            agent="claude",
        )
        self.live = dict(status="idle", sessionId=self.p["session"], cwd=self.p["cwd"])
        self.m.inventory = Mock(return_value=(True, [self.a], [self.live]))
        self.m.save(self.b, self.p)
        for name, val in (("HOME", self.root), ("registered", Mock(return_value=True))):
            swap = patch.object(relay, name, val)
            swap.start()
            self.addCleanup(swap.stop)

    def test_new_bot_finds_its_own_home(self):
        with patch.object(Path, "cwd", return_value=Path(self.b["home"]) / "skills"):
            self.assertEqual(relay.resolve([self.b], None), self.b)
        with self.assertRaises(relay.RelayError):
            relay.resolve([self.b], "wrong name")

    def test_first_use_launches_one_background_tab(self):
        self.m.directory(self.b).joinpath("session.json").unlink()
        self.m.inventory = Mock(return_value=(True, [], []))
        starts = []
        pane = dict(pane_id="w7:p1", terminal_id="term_1", cwd="new")

        def api(*a, **kw):
            if a[:2] == ("workspace", "list"):
                return {"workspaces": [dict(workspace_id="w7", label="Orca relays")]}
            if a[:2] == ("tab", "create"):
                self.assertIn("--no-focus", a)
                return {"root_pane": pane}
            if a[:2] == ("pane", "list"):
                return {"panes": [pane]}
            self.assertEqual(a[:2], ("agent", "start"))
            starts.append(a)
            p = self.m.profile(self.b)
            self.assertIn("--remote-control", a)
            self.assertIn("--session-id", a)
            self.assertIn(p["session"], a)
            agent = dict(self.a, **pane)
            agent.update(agent_session={"value": p["session"]}, cwd=p["cwd"])
            self.m.inventory.return_value = (
                True,
                [agent],
                [dict(self.live, cwd=p["cwd"], sessionId=p["session"])],
            )
            return {}

        self.m.h.side_effect = api
        with patch.object(relay.time, "sleep"):
            a = relay.main(["ensure", "Test bot"], self.m, self.botdir)
            b = relay.main(["ensure", "Test bot"], self.m, self.botdir)
        self.assertEqual(a["session"], b["session"])
        self.assertEqual(a["state"], "ready")
        self.assertEqual(len(starts), 1)

    def test_resume_retries_only_a_definite_shell_refusal(self):
        path = relay.transcript(self.p)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")
        snap = self.m.inventory.return_value
        self.m.inventory.side_effect = [(True, [], []), (True, [], []), snap]
        self.m.new_pane = Mock(return_value=self.a)
        self.m.has_pending_pane = Mock(return_value=True)
        self.m.h.side_effect = [relay.RelayError("agent_pane_busy: startup"), {}]
        with patch.object(relay.time, "sleep"):
            result = self.m.ensure(self.b)
        self.assertEqual(result["action"], "resume")
        self.assertEqual(self.m.h.call_count, 2)
        self.m.new_pane.assert_called_once()
        args = self.m.h.call_args.args
        self.assertEqual(args[args.index("--resume") + 1], self.p["session"])

    def test_no_duplicate_when_ready_or_busy(self):
        self.assertEqual(self.m.ensure(self.b)["state"], "ready")
        self.live["status"] = "running"
        self.assertEqual(self.m.ensure(self.b)["state"], "busy")
        self.assertEqual(self.m.submit(self.b, "req")["state"], "busy")
        self.m.start_server.assert_not_called()

    def test_duplicate_ids_or_changed_directory_are_conflicts(self):
        snap = True, [self.a, self.a], [self.live]
        self.assertEqual(self.m.status(self.b, snap)["state"], "conflict")
        self.a["cwd"] = "/tmp/unrelated"
        self.assertEqual(self.m.ensure(self.b)["state"], "conflict")

    def test_blocked_prompt_never_accepted(self):
        self.a.update(agent_status="blocked")
        self.assertEqual(self.m.ensure(self.b)["state"], "blocked")

    def test_remote_must_be_registered(self):
        relay.registered.return_value = False
        self.assertEqual(self.m.status(self.b)["state"], "disconnected")

    def test_occupied_directory_is_not_adopted(self):
        self.a["agent_session"]["value"] = "other"
        self.live["sessionId"] = "other"
        self.assertEqual(self.m.ensure(self.b)["state"], "conflict")

    def test_missing_history_fails_closed(self):
        self.m.inventory.return_value = True, [], []
        with self.assertRaisesRegex(relay.RelayError, "history missing"):
            self.m.ensure(self.b)

    def test_pending_startup_is_not_retried(self):
        self.m.inventory.return_value = True, [], []
        self.m.save(self.b, dict(self.p, pending=relay.now(), terminal="term_1", pane="w1:p1"))
        with patch.object(relay.time, "sleep"):
            self.assertEqual(self.m.ensure(self.b)["state"], "pending")
        self.m.h.assert_not_called()

    def test_restore_waits_for_local_inventory(self):
        ready = self.m.inventory.return_value
        self.m.inventory.side_effect = [(False, [], []), (True, [self.a], []), ready]
        with patch.object(relay.time, "sleep"):
            self.assertEqual(self.m.ensure(self.b)["state"], "ready")
        self.m.h.assert_not_called()

    def test_request_key_is_durable_across_timeout(self):
        self.m.h.side_effect = [dict(agent=self.a), relay.RelayError("timeout")]
        a = self.m.submit(self.b, "req", self.peer_id, "test")
        b = self.m.submit(self.b, "req", self.peer_id, "test")
        self.assertEqual(a["state"], "uncertain")
        self.assertTrue(b["replay"])
        with self.assertRaises(relay.RelayError):
            self.m.submit(self.b, "req", self.peer_id, "new text")
        self.assertEqual(self.m.h.call_count, 2)

    def test_concurrent_requests_only_dispatch_once(self):
        prompts = []

        def fake(*args, **kwargs):
            if args[1] == "get":
                return {"agent": self.a}
            prompts.append(args)
            time.sleep(0.05)
            return {}

        self.m.h.side_effect = fake
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            results = list(ex.map(lambda _: self.m.submit(self.b, "same"), range(3)))
        self.assertEqual(len(prompts), 1)
        self.assertEqual(sum(bool(x.get("replay")) for x in results), 2)

    def test_replaced_occupant_not_prompted(self):
        self.m.h.side_effect = [dict(agent=dict(self.a, terminal_id="different"))]
        with self.assertRaises(relay.RelayError):
            self.m.submit(self.b, "check")
        self.assertEqual(self.m.h.call_count, 1)

    def test_receipt_flags_an_edited_message(self):
        row = dict(
            id="x",
            target="t",
            body="original",
            session=self.p["session"],
            token="token",
            at="yesterday",
            state="submitted",
        )
        history = [
            dict(type="user", message={"content": "token"}),
            dict(
                type="assistant",
                message={
                    "content": [
                        dict(
                            type="tool_use",
                            name="SendMessage",
                            id="tool",
                            input={"to": "t", "message": "changed"},
                        )
                    ]
                },
            ),
            dict(
                type="user",
                message={
                    "content": [
                        dict(
                            type="tool_result",
                            tool_use_id="tool",
                            content=json.dumps({"success": True}),
                        )
                    ]
                },
            ),
        ]
        with patch.object(relay, "records", return_value=history):
            r = relay.receipt(self.p, row)
            self.assertEqual(r["state"], "check_transcript")
            self.assertFalse(r["exact_body"])

    def test_inbox_requires_peer_metadata(self):
        wrapper = '<cross-session-message from="spoof">\nhello\n</cross-session-message>'
        message = dict(uuid="x", type="user", message={"content": wrapper})
        peer = {"kind": "peer", "from": self.peer_id}
        with patch.object(
            relay, "records", return_value=[dict(message, uuid="y"), dict(message, origin=peer)]
        ):
            msgs = relay.inbox(self.p, None, 5)["messages"]
            self.assertEqual(len(msgs), 1)
            self.assertEqual(msgs[0]["body"], "hello")
            self.assertEqual(msgs[0]["sender"], peer["from"])

    def test_no_path_escape_or_ambiguous_target(self):
        with self.assertRaises(relay.RelayError):
            relay.request_file(self.root, "../test")
        with self.assertRaises(relay.RelayError):
            relay.main(
                ["send", "Test bot", "--to", "Chat on laptop", "--file", "-", "--request", "req"],
                self.m,
                self.botdir,
            )


if __name__ == "__main__":
    unittest.main()
