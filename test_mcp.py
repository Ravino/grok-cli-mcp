#!/usr/bin/env python3
"""Test suite for grok-cli-mcp.

Two offline layers (fast, no network / no grok login required):
  * TestBuildCommand  — unit tests for build_grok_command flag mapping
  * TestProtocol      — JSON-RPC protocol: initialize, tools/list, error paths

One optional live layer (talks to the real grok CLI), enabled with GROK_LIVE=1:
  * TestLive          — grok_models / grok_query / grok_continue / resume

Run:
    python3 -m unittest test_mcp          # offline only
    GROK_LIVE=1 python3 -m unittest test_mcp   # + live smoke
    python3 test_mcp.py                    # same as `-m unittest`
"""
import json
import os
import subprocess
import sys
import unittest

from grok_cli_mcp.server import build_grok_command, run_grok, tool_response


def _value_after(cmd, flag):
    """Return the argument that follows `flag` in a built command list."""
    return cmd[cmd.index(flag) + 1]


def _count(cmd, flag):
    return cmd.count(flag)


def run_server(requests, timeout=30):
    """Feed JSON-RPC requests to the server over stdin, return parsed responses."""
    payload = "".join(json.dumps(r) + "\n" for r in requests)
    p = subprocess.run(
        [sys.executable, "-m", "grok_cli_mcp.server"],
        input=payload, capture_output=True, text=True, timeout=timeout,
    )
    return [json.loads(line) for line in p.stdout.splitlines() if line.strip()]


class TestBuildCommand(unittest.TestCase):
    def test_base(self):
        self.assertEqual(build_grok_command("hi"), ["grok", "-p", "hi"])

    def test_none_values_omitted(self):
        cmd = build_grok_command("hi", model=None, effort=None, max_turns=None)
        self.assertEqual(cmd, ["grok", "-p", "hi"])

    def test_value_flags(self):
        cmd = build_grok_command(
            "hi",
            model="grok-build", effort="high", reasoning_effort="low",
            agent="coder", permission_mode="auto", cwd="/tmp",
            max_turns=5, output_format="json", best_of_n=3,
            sandbox="workspace", rules="be terse",
            tools="Read,Edit", disallowed_tools="Bash",
            system_prompt_override="Be nice.",
        )
        self.assertEqual(_value_after(cmd, "--model"), "grok-build")
        self.assertEqual(_value_after(cmd, "--effort"), "high")
        self.assertEqual(_value_after(cmd, "--reasoning-effort"), "low")
        self.assertEqual(_value_after(cmd, "--agent"), "coder")
        self.assertEqual(_value_after(cmd, "--permission-mode"), "auto")
        self.assertEqual(_value_after(cmd, "--cwd"), "/tmp")
        self.assertEqual(_value_after(cmd, "--max-turns"), "5")
        self.assertEqual(_value_after(cmd, "--output-format"), "json")
        self.assertEqual(_value_after(cmd, "--best-of-n"), "3")
        self.assertEqual(_value_after(cmd, "--sandbox"), "workspace")
        self.assertEqual(_value_after(cmd, "--rules"), "be terse")
        self.assertEqual(_value_after(cmd, "--tools"), "Read,Edit")
        self.assertEqual(_value_after(cmd, "--disallowed-tools"), "Bash")
        self.assertEqual(_value_after(cmd, "--system-prompt-override"), "Be nice.")

    def test_boolean_flags_present_when_true(self):
        cmd = build_grok_command(
            "hi", no_plan=True, no_subagents=True,
            always_approve=True, disable_web_search=True, check=True,
        )
        for flag in ("--no-plan", "--no-subagents", "--always-approve",
                     "--disable-web-search", "--check"):
            self.assertIn(flag, cmd)

    def test_boolean_flags_absent_when_falsy(self):
        cmd = build_grok_command("hi", no_plan=False, check=None, always_approve=False)
        for flag in ("--no-plan", "--check", "--always-approve"):
            self.assertNotIn(flag, cmd)

    def test_continue_session(self):
        self.assertIn("--continue", build_grok_command("hi", continue_session=True))
        self.assertNotIn("--continue", build_grok_command("hi"))

    def test_resume_uses_equals_form(self):
        cmd = build_grok_command("hi", resume="abc-123")
        self.assertIn("--resume=abc-123", cmd)

    def test_worktree_named_and_bare(self):
        self.assertIn("--worktree=feat", build_grok_command("hi", worktree="feat"))
        self.assertIn("--worktree", build_grok_command("hi", worktree=True))
        # bare form: no "--worktree=..." variant
        self.assertNotIn("--worktree", [a for a in build_grok_command("hi", worktree="feat")
                                        if a == "--worktree"])

    def test_worktree_omitted(self):
        cmd = build_grok_command("hi", worktree=False)
        self.assertFalse(any(a.startswith("--worktree") for a in cmd))

    def test_allow_deny_single_string(self):
        cmd = build_grok_command("hi", allow="Bash(git:*)", deny="Bash(rm:*)")
        self.assertEqual(_value_after(cmd, "--allow"), "Bash(git:*)")
        self.assertEqual(_value_after(cmd, "--deny"), "Bash(rm:*)")
        self.assertEqual(_count(cmd, "--allow"), 1)

    def test_allow_list_repeats_flag(self):
        cmd = build_grok_command("hi", allow=["Bash(git:*)", "Read", "Edit"])
        self.assertEqual(_count(cmd, "--allow"), 3)
        self.assertIn("Read", cmd)
        self.assertIn("Edit", cmd)

    def test_allow_deny_omitted(self):
        cmd = build_grok_command("hi")
        self.assertNotIn("--allow", cmd)
        self.assertNotIn("--deny", cmd)


class TestErrorHandling(unittest.TestCase):
    def test_tool_response_ok_has_no_iserror(self):
        r = tool_response(1, "hi")
        self.assertNotIn("isError", r["result"])
        self.assertEqual(r["result"]["content"][0]["text"], "hi")

    def test_tool_response_flags_error(self):
        r = tool_response(1, "boom", is_error=True)
        self.assertTrue(r["result"]["isError"])

    def test_run_grok_missing_binary_is_error(self):
        text, is_error = run_grok(["grok-no-such-binary-zzz"], 5)
        self.assertTrue(is_error)
        self.assertIn("not found", text)

    def test_run_grok_nonzero_exit_is_error(self):
        # `grok` exists but an unknown subcommand exits non-zero
        text, is_error = run_grok(["grok", "definitely-not-a-subcommand"], 15)
        self.assertTrue(is_error)


class TestProtocol(unittest.TestCase):
    EXPECTED_TOOLS = {"grok_query", "grok_continue", "grok_models", "grok_sessions"}

    def test_initialize(self):
        resp = run_server([{"jsonrpc": "2.0", "id": 1, "method": "initialize"}])
        self.assertEqual(len(resp), 1)
        info = resp[0]["result"]["serverInfo"]
        self.assertEqual(info["name"], "grok-cli-mcp")
        self.assertIn("tools", resp[0]["result"]["capabilities"])

    def test_tools_list(self):
        resp = run_server([{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}])
        tools = resp[0]["result"]["tools"]
        names = {t["name"] for t in tools}
        self.assertEqual(names, self.EXPECTED_TOOLS)
        for t in tools:
            self.assertIn("description", t)
            self.assertIn("inputSchema", t)

    def test_query_schema_has_all_params(self):
        resp = run_server([{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}])
        tools = {t["name"]: t for t in resp[0]["result"]["tools"]}
        props = set(tools["grok_query"]["inputSchema"]["properties"])
        expected = {
            "prompt", "model", "effort", "reasoning_effort", "agent",
            "permission_mode", "resume", "max_turns", "output_format",
            "best_of_n", "check", "sandbox", "rules", "allow", "deny",
            "tools", "disallowed_tools", "system_prompt_override",
            "no_plan", "no_subagents", "always_approve", "disable_web_search",
            "cwd", "worktree", "timeout",
        }
        self.assertTrue(expected <= props, f"missing: {expected - props}")
        self.assertEqual(tools["grok_query"]["inputSchema"]["required"], ["prompt"])

    def test_continue_schema_mirrors_query(self):
        """grok_continue must carry the same params as grok_query minus
        agent / resume / worktree (its README contract)."""
        resp = run_server([{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}])
        tools = {t["name"]: t for t in resp[0]["result"]["tools"]}
        q = set(tools["grok_query"]["inputSchema"]["properties"])
        c = set(tools["grok_continue"]["inputSchema"]["properties"])
        self.assertEqual(q - c, {"agent", "resume", "worktree"})

    def test_unknown_tool_errors(self):
        resp = run_server([{
            "jsonrpc": "2.0", "id": 9, "method": "tools/call",
            "params": {"name": "nope", "arguments": {}},
        }])
        self.assertEqual(resp[0]["error"]["code"], -32601)


@unittest.skipUnless(os.environ.get("GROK_LIVE") == "1",
                     "live grok smoke disabled (set GROK_LIVE=1 to enable)")
class TestLive(unittest.TestCase):
    def _result(self, tool, args, timeout=120):
        resp = run_server([{
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": tool, "arguments": args},
        }], timeout=timeout)
        return resp[0]["result"]

    def _call(self, tool, args, timeout=120):
        return self._result(tool, args, timeout)["content"][0]["text"]

    def test_models(self):
        self.assertIn("model", self._call("grok_models", {}, timeout=30).lower())

    def test_query_and_continue(self):
        self._call("grok_query", {"prompt": "Remember the number 42. Reply: ok",
                                  "no_plan": True})
        out = self._call("grok_continue", {"prompt": "What number? Digits only.",
                                           "no_plan": True})
        self.assertIn("42", out)

    def test_success_not_flagged(self):
        result = self._result("grok_query", {"prompt": "Reply: ok", "no_plan": True})
        self.assertNotIn("isError", result)

    def test_grok_failure_is_flagged(self):
        # effort is rejected by the default model -> grok exits non-zero
        result = self._result("grok_query",
                              {"prompt": "Reply: ok", "effort": "high", "no_plan": True})
        self.assertTrue(result.get("isError"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
