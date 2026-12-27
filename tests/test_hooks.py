"""Tests for the PreToolUse enforcement hooks and the run-hook.py dispatcher.

Covers the official hook contracts:
  - allow  = exit 0, empty stdout
  - deny   = exit 0, stdout JSON {"hookSpecificOutput": {"permissionDecision": "deny", ...}}
  - fail-open: malformed stdin / missing script never exits non-zero
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

PLUGIN_ROOT = os.environ.get(
    "PLUGIN_ROOT_OVERRIDE",
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
)
DISPATCHER = os.path.join(PLUGIN_ROOT, "hook-scripts", "run-hook.py")


def run_hook(script, payload, cwd=None):
    """Invoke a hook via the dispatcher exactly as hooks.json does."""
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    result = subprocess.run(
        ["python3", DISPATCHER, script],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=cwd or PLUGIN_ROOT,
        env={**os.environ, "CLAUDE_PLUGIN_ROOT": PLUGIN_ROOT},
        timeout=15,
    )
    return result.stdout, result.returncode


def parse_deny(stdout):
    data = json.loads(stdout)
    return data["hookSpecificOutput"]


class TestDispatcher(unittest.TestCase):
    def test_missing_script_fails_open(self):
        out, rc = run_hook("does-not-exist", {})
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")

    def test_no_args_fails_open(self):
        result = subprocess.run(
            ["python3", DISPATCHER], input="{}", capture_output=True, text=True, timeout=15
        )
        self.assertEqual(result.returncode, 0)


class TestEnforceSkillUsage(unittest.TestCase):
    def test_gh_pr_create_denied(self):
        out, rc = run_hook("enforce-skill-usage", {
            "tool_name": "Bash", "tool_input": {"command": "gh pr create --title x"},
        })
        self.assertEqual(rc, 0)
        decision = parse_deny(out)
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn("jintech-omg-dev:pr", decision["permissionDecisionReason"])

    def test_other_bash_allowed(self):
        out, rc = run_hook("enforce-skill-usage", {
            "tool_name": "Bash", "tool_input": {"command": "ls -la"},
        })
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")

    def test_malformed_stdin_fails_open(self):
        out, rc = run_hook("enforce-skill-usage", "not json at all")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")


class TestPostEditLint(unittest.TestCase):
    """post-edit-lint.py — pure-function coverage plus podman-free hook paths."""

    def setUp(self):
        import importlib.util
        path = os.path.join(PLUGIN_ROOT, "hook-scripts", "post-edit-lint.py")
        spec = importlib.util.spec_from_file_location("post_edit_lint", path)
        self.mod = importlib.util.module_from_spec(spec)
        sys.modules["post_edit_lint"] = self.mod
        spec.loader.exec_module(self.mod)

        self.repo = tempfile.mkdtemp(prefix="omg-lint-test-repo-")
        # Make the temp repo look like an "omg" repo without touching the real one.
        self.omg_repo = os.path.join(tempfile.mkdtemp(prefix="lint-parent-"), "omg")
        os.makedirs(os.path.join(self.omg_repo, "lib"), exist_ok=True)
        subprocess.run(["git", "init", "-q", self.omg_repo], check=True, capture_output=True)

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(os.path.dirname(self.omg_repo), ignore_errors=True)

    def _run(self, file_path, session_id="test-session", extra_env=None):
        env = {**os.environ, "CLAUDE_PLUGIN_ROOT": PLUGIN_ROOT}
        if extra_env:
            env.update(extra_env)
        payload = json.dumps({
            "tool_input": {"file_path": file_path},
            "session_id": session_id,
        })
        result = subprocess.run(
            ["python3", DISPATCHER, "post-edit-lint"],
            input=payload, capture_output=True, text=True,
            cwd=PLUGIN_ROOT, env=env, timeout=15,
        )
        return result.stdout, result.returncode

    def test_non_omg_repo_no_output(self):
        # A repo whose basename isn't "omg" must never trigger the linter.
        f = os.path.join(self.repo, "lib", "foo.pm")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w") as fh:
            fh.write("package foo;\n1;\n")
        subprocess.run(["git", "init", "-q", self.repo], check=True, capture_output=True)
        out, rc = self._run(f)
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")

    def test_unknown_extension_no_output(self):
        f = os.path.join(self.omg_repo, "lib", "notes.md")
        with open(f, "w") as fh:
            fh.write("# notes\n")
        out, rc = self._run(f)
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")

    def test_container_not_running_no_output(self):
        f = os.path.join(self.omg_repo, "lib", "foo.pm")
        with open(f, "w") as fh:
            fh.write("package foo;\n1;\n")
        out, rc = self._run(
            f, session_id="down-session",
            extra_env={"OMG_LINT_FAKE_CONTAINER_DOWN": "1"},
        )
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")

    def test_no_file_path_no_output(self):
        env = {**os.environ, "CLAUDE_PLUGIN_ROOT": PLUGIN_ROOT}
        result = subprocess.run(
            ["python3", DISPATCHER, "post-edit-lint"],
            input=json.dumps({"tool_input": {}}), capture_output=True, text=True,
            cwd=PLUGIN_ROOT, env=env, timeout=15,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_malformed_stdin_fails_open(self):
        out, rc = run_hook("post-edit-lint", "not json at all")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")

    # -- pure-function coverage (no podman needed) -----------------------
    def test_env_failure_ignored_but_syntax_error_reported(self):
        self.assertTrue(self.mod.is_env_failure(
            "List::Util version 1.56 required--this is only version 1.55 at x line 3."))
        self.assertFalse(self.mod.is_env_failure('syntax error at lib/a.pm line 4, near "}"'))

    def test_trim_errors_short_passthrough(self):
        self.assertEqual(self.mod.trim_errors("line1\nline2"), "line1\nline2")

    def test_trim_errors_truncates_long_output(self):
        text = "\n".join(f"line{i}" for i in range(40))
        out = self.mod.trim_errors(text, max_lines=30)
        lines = out.splitlines()
        self.assertEqual(len(lines), 31)  # 30 kept + truncation notice
        self.assertIn("10 more line(s) truncated", lines[-1])

    def test_block_json_from_perl_dash_c_error(self):
        perl_error = (
            "syntax error at /var/www/OMG/lib/foo.pm line 12, near \"}\"\n"
            "/var/www/OMG/lib/foo.pm had compilation errors.\n"
        )
        result = self.mod.block_json("lib/foo.pm", perl_error)
        self.assertEqual(result["decision"], "block")
        self.assertTrue(result["reason"].startswith("lib/foo.pm: "))
        self.assertIn("syntax error", result["reason"])

    def test_block_json_from_perlcritic_error(self):
        critic_error = (
            "Bareword file handle opened at line 5.  "
            "(Severity: 5)\n"
        )
        result = self.mod.block_json("lib/foo.pm", critic_error)
        self.assertEqual(result["decision"], "block")
        self.assertIn("Severity: 5", result["reason"])

    def test_to_container_path_maps_repo_root(self):
        path = self.mod.to_container_path("/Users/Shared/Code/omg", "/Users/Shared/Code/omg/lib/foo.pm")
        self.assertEqual(path, "/var/www/OMG/lib/foo.pm")

    def test_is_covered_repo_respects_env_override(self):
        with_env = os.environ.copy()
        os.environ["OMG_LINT_REPOS"] = "omg,otherapp"
        try:
            import importlib.util
            path = os.path.join(PLUGIN_ROOT, "hook-scripts", "post-edit-lint.py")
            spec = importlib.util.spec_from_file_location("post_edit_lint_reloaded", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self.assertTrue(mod.is_covered_repo("/x/y/otherapp"))
            self.assertFalse(mod.is_covered_repo("/x/y/unrelated"))
        finally:
            os.environ.clear()
            os.environ.update(with_env)


class TestGitGuardrails(unittest.TestCase):
    """git-guardrails.py — pure decision-function coverage, no real git push/reset."""

    def setUp(self):
        import importlib.util
        path = os.path.join(PLUGIN_ROOT, "hook-scripts", "git-guardrails.py")
        spec = importlib.util.spec_from_file_location("git_guardrails", path)
        self.mod = importlib.util.module_from_spec(spec)
        sys.modules["git_guardrails"] = self.mod
        spec.loader.exec_module(self.mod)

        self.repo = tempfile.mkdtemp(prefix="guardrail-test-repo-")
        subprocess.run(["git", "init", "-q", self.repo], check=True, capture_output=True)
        subprocess.run(["git", "-C", self.repo, "config", "user.email", "t@t.com"], check=True, capture_output=True)
        subprocess.run(["git", "-C", self.repo, "config", "user.name", "t"], check=True, capture_output=True)
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("x\n")
        subprocess.run(["git", "-C", self.repo, "add", "a.txt"], check=True, capture_output=True)
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "-m", "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "feature/x"], check=True, capture_output=True)

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def _checkout(self, branch, create=False):
        args = ["git", "-C", self.repo, "checkout", "-q"]
        if create:
            args.append("-b")
        args.append(branch)
        subprocess.run(args, check=True, capture_output=True)

    def _opted_out_repo(self):
        parent = tempfile.mkdtemp(prefix="guardrail-parent-")
        self.addCleanup(shutil.rmtree, parent, True)
        repo = os.path.join(parent, "jintech-omg-dev")
        subprocess.run(["git", "init", "-q", repo], check=True, capture_output=True)
        return repo

    def test_cd_into_opted_out_repo_then_push_main_allowed(self):
        repo = self._opted_out_repo()
        cmd = f"cd {repo} && git commit -qam x\ngit push -q origin main"
        self.assertEqual(self.mod.evaluate_command(cmd, self.repo), "")

    def test_git_dash_c_opted_out_repo_push_main_allowed(self):
        repo = self._opted_out_repo()
        self.assertEqual(self.mod.evaluate_command(f"git -C {repo} push origin main", self.repo), "")

    def test_newline_chained_push_to_master_denied(self):
        reason = self.mod.evaluate_command("echo hi\ngit push origin master", self.repo)
        self.assertIn("protected branch", reason)

    def test_force_push_dash_f_denied(self):
        reason = self.mod.evaluate_command("git push -f origin feature/x", self.repo)
        self.assertIn("Force push", reason)

    def test_force_with_lease_denied(self):
        reason = self.mod.evaluate_command("git push --force-with-lease origin feature/x", self.repo)
        self.assertIn("Force push", reason)

    def test_push_explicit_master_denied(self):
        reason = self.mod.evaluate_command("git push origin feature/x:master", self.repo)
        self.assertIn("protected branch", reason)

    def test_push_release_branch_denied(self):
        reason = self.mod.evaluate_command("git push origin HEAD:omg-s202", self.repo)
        self.assertIn("protected branch", reason)

    def test_bare_push_on_protected_current_branch_denied(self):
        self._checkout("master")
        reason = self.mod.evaluate_command("git push", self.repo)
        self.assertIn("Bare git push", reason)

    def test_push_feature_branch_allowed(self):
        reason = self.mod.evaluate_command("git push origin feature/x", self.repo)
        self.assertEqual(reason, "")

    def test_commit_on_protected_branch_denied(self):
        self._checkout("omg-s202-p2", create=True)
        reason = self.mod.evaluate_command("git commit -m x", self.repo)
        self.assertIn("protected branch", reason)

    def test_commit_on_feature_branch_allowed(self):
        reason = self.mod.evaluate_command("git commit -m x", self.repo)
        self.assertEqual(reason, "")

    def test_chained_add_and_commit_on_protected_branch_denied(self):
        self._checkout("main", create=True)
        reason = self.mod.evaluate_command("git add . && git commit -m x", self.repo)
        self.assertIn("protected branch", reason)

    def test_allowed_repo_opt_out_skips_branch_check(self):
        opt_out_repo = os.path.join(tempfile.mkdtemp(prefix="opt-out-"), "jintech-omg-dev")
        os.makedirs(opt_out_repo)
        subprocess.run(["git", "init", "-q", opt_out_repo], check=True, capture_output=True)
        subprocess.run(["git", "-C", opt_out_repo, "config", "user.email", "t@t.com"], check=True, capture_output=True)
        subprocess.run(["git", "-C", opt_out_repo, "config", "user.name", "t"], check=True, capture_output=True)
        with open(os.path.join(opt_out_repo, "a.txt"), "w") as f:
            f.write("x\n")
        subprocess.run(["git", "-C", opt_out_repo, "add", "a.txt"], check=True, capture_output=True)
        try:
            reason = self.mod.evaluate_command("git commit -m x", opt_out_repo)
            self.assertEqual(reason, "")
            reason = self.mod.evaluate_command("git push origin main", opt_out_repo)
            self.assertEqual(reason, "")
        finally:
            shutil.rmtree(os.path.dirname(opt_out_repo), ignore_errors=True)

    def test_reset_hard_denied(self):
        reason = self.mod.evaluate_command("git reset --hard HEAD~1", self.repo)
        self.assertIn("reset --hard", reason)

    def test_clean_f_denied(self):
        reason = self.mod.evaluate_command("git clean -fd", self.repo)
        self.assertIn("clean -f", reason)

    def test_branch_delete_force_denied(self):
        reason = self.mod.evaluate_command("git branch -D feature/x", self.repo)
        self.assertIn("branch -D", reason)

    def test_non_git_command_allowed(self):
        reason = self.mod.evaluate_command("ls -la", self.repo)
        self.assertEqual(reason, "")

    def test_gitleaks_absent_allows_commit(self):
        # gitleaks is very unlikely to be on PATH in CI; either way this must
        # not raise, and must not deny unless it's genuinely installed and
        # genuinely finds something in this throwaway repo's tiny diff.
        reason = self.mod.evaluate_command("git commit -m x", self.repo)
        self.assertIsInstance(reason, str)

    def test_split_segments_handles_chain(self):
        segments = self.mod.split_segments("git add . && git commit -m x; git status")
        self.assertEqual(segments, ["git add .", "git commit -m x", "git status"])

    def test_hook_dispatcher_denies_force_push(self):
        out, rc = run_hook("git-guardrails", {
            "tool_name": "Bash",
            "tool_input": {"command": "git push -f origin feature/x"},
            "cwd": self.repo,
        }, cwd=self.repo)
        self.assertEqual(rc, 0)
        self.assertEqual(parse_deny(out)["permissionDecision"], "deny")

    def test_hook_dispatcher_allows_plain_command(self):
        out, rc = run_hook("git-guardrails", {
            "tool_name": "Bash",
            "tool_input": {"command": "ls -la"},
            "cwd": self.repo,
        }, cwd=self.repo)
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")

    def test_malformed_stdin_fails_open(self):
        out, rc = run_hook("git-guardrails", "not json at all")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")


class TestSessionEndCapture(unittest.TestCase):
    """session-end-capture.py — pure-function extraction/redaction/skip-rule
    coverage on a small synthetic transcript, plus the hook's file-writing
    behavior via CAPTURE_OUT (no real ~/.claude/projects writes)."""

    def setUp(self):
        import importlib.util
        path = os.path.join(PLUGIN_ROOT, "hook-scripts", "session-end-capture.py")
        spec = importlib.util.spec_from_file_location("session_end_capture", path)
        self.mod = importlib.util.module_from_spec(spec)
        sys.modules["session_end_capture"] = self.mod
        spec.loader.exec_module(self.mod)

        self.tmpdir = tempfile.mkdtemp(prefix="sec-test-")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _write_transcript(self, entries):
        path = os.path.join(self.tmpdir, "transcript.jsonl")
        with open(path, "w") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")
        return path

    def test_extracts_correction_with_preceding_assistant_context(self):
        transcript = self._write_transcript([
            {"type": "assistant", "message": {"role": "assistant",
             "content": [{"type": "text", "text": "I moved the file to lib/foo.pm as requested."}]}},
            {"type": "user", "message": {"role": "user",
             "content": "No, that's wrong — I said lib/bar.pm instead."}},
        ])
        results = self.mod.extract_corrections(transcript)
        self.assertEqual(len(results), 1)
        self.assertIn("wrong", results[0]["message"])
        self.assertIn("lib/foo.pm", results[0]["context"])

    def test_skips_tool_result_content_list(self):
        transcript = self._write_transcript([
            {"type": "user", "message": {"role": "user",
             "content": [{"tool_use_id": "x", "type": "tool_result", "content": "no wrong actually"}]}},
        ])
        self.assertEqual(self.mod.extract_corrections(transcript), [])

    def test_skips_task_notification_and_system_blocks(self):
        transcript = self._write_transcript([
            {"type": "user", "message": {"role": "user",
             "content": "<task-notification>no wrong actually stop</task-notification>"}},
            {"type": "user", "message": {"role": "user",
             "content": "[SYSTEM NOTIFICATION] no wrong actually stop this"}},
        ])
        self.assertEqual(self.mod.extract_corrections(transcript), [])

    def test_non_correction_message_skipped(self):
        transcript = self._write_transcript([
            {"type": "user", "message": {"role": "user",
             "content": "please add a new helper function for this"}},
        ])
        self.assertEqual(self.mod.extract_corrections(transcript), [])

    def test_too_short_message_skipped(self):
        transcript = self._write_transcript([
            {"type": "user", "message": {"role": "user", "content": "no"}},
        ])
        self.assertEqual(self.mod.extract_corrections(transcript), [])

    def test_max_items_cap(self):
        entries = []
        for i in range(20):
            entries.append({"type": "user", "message": {"role": "user",
                "content": f"no that's wrong, try again number {i}"}})
        transcript = self._write_transcript(entries)
        results = self.mod.extract_corrections(transcript, max_items=15)
        self.assertEqual(len(results), 15)

    def test_redact_github_pat_and_password(self):
        text = "here is github_pat_abc123XYZ and password=hunter2secretvalue"
        redacted = self.mod.redact(text)
        self.assertNotIn("abc123XYZ", redacted)
        self.assertNotIn("hunter2secretvalue", redacted)
        self.assertIn("<REDACTED>", redacted)

    def test_redact_bearer_token(self):
        redacted = self.mod.redact("Authorization: Bearer sk-abc123.def456")
        self.assertIn("<REDACTED>", redacted)
        self.assertNotIn("sk-abc123.def456", redacted)

    def test_is_correction_length_bounds(self):
        self.assertFalse(self.mod.is_correction("no"))  # too short
        self.assertTrue(self.mod.is_correction("no that isn't what I wanted at all"))
        too_long = "actually " + ("x" * 700)
        self.assertFalse(self.mod.is_correction(too_long))

    def test_append_corrections_writes_header_once(self):
        out_path = os.path.join(self.tmpdir, "memory", "_pending-corrections.md")
        self.mod.append_corrections(out_path, [{"message": "no wrong", "context": "did a thing"}])
        with open(out_path) as f:
            content = f.read()
        self.assertIn("Pending Corrections", content)
        self.assertIn("no wrong", content)

        self.mod.append_corrections(out_path, [{"message": "actually try again", "context": ""}])
        with open(out_path) as f:
            content2 = f.read()
        self.assertEqual(content2.count("Pending Corrections"), 1)
        self.assertIn("actually try again", content2)

    def test_append_corrections_noop_on_empty(self):
        out_path = os.path.join(self.tmpdir, "memory", "_pending-corrections.md")
        self.mod.append_corrections(out_path, [])
        self.assertFalse(os.path.exists(out_path))

    def test_append_corrections_over_cap_rotates_and_keeps_everything(self):
        folder = os.path.join(self.tmpdir, "memory")
        out_path = os.path.join(folder, "_pending-corrections.md")
        os.makedirs(folder)
        with open(out_path, "w") as f:
            f.write("old line\n" * (self.mod.MAX_FILE_LINES + 5))
        self.mod.append_corrections(out_path, [{"message": "no wrong", "context": ""}])
        with open(out_path) as f:
            content = f.read()
        self.assertIn("no wrong", content)
        self.assertNotIn("old line", content)
        rotated = [n for n in os.listdir(folder) if n.startswith("_pending-corrections.2")]
        self.assertEqual(len(rotated), 1)
        with open(os.path.join(folder, rotated[0])) as f:
            self.assertEqual(f.read().count("old line"), self.mod.MAX_FILE_LINES + 5)

    def test_same_session_ending_twice_is_captured_once(self):
        out_path = os.path.join(self.tmpdir, "memory", "_pending-corrections.md")
        first = [{"message": "no wrong", "context": ""}]
        self.mod.append_corrections(out_path, first)
        os.remove(out_path)  # consolidation emptied the queue
        self.mod.append_corrections(out_path, first + [{"message": "stop that", "context": ""}])
        with open(out_path) as f:
            content = f.read()
        self.assertIn("stop that", content)
        self.assertNotIn("no wrong", content)

    def test_slug_for_cwd(self):
        self.assertEqual(self.mod.slug_for_cwd("/Users/Shared/Code/omg"), "-Users-Shared-Code-omg")

    def test_hook_end_to_end_via_dispatcher(self):
        transcript = self._write_transcript([
            {"type": "assistant", "message": {"role": "assistant",
             "content": [{"type": "text", "text": "Renamed the variable to foo."}]}},
            {"type": "user", "message": {"role": "user",
             "content": "no that's wrong, revert that rename please"}},
        ])
        out_path = os.path.join(self.tmpdir, "memory", "_pending-corrections.md")
        env = {**os.environ, "CLAUDE_PLUGIN_ROOT": PLUGIN_ROOT, "CAPTURE_OUT": out_path}
        result = subprocess.run(
            ["python3", DISPATCHER, "session-end-capture"],
            input=json.dumps({
                "session_id": "s1", "transcript_path": transcript,
                "cwd": "/Users/Shared/Code/omg", "reason": "other",
            }),
            capture_output=True, text=True, cwd=PLUGIN_ROOT, env=env, timeout=15,
        )
        self.assertEqual(result.returncode, 0)
        with open(out_path) as f:
            content = f.read()
        self.assertIn("revert", content)

    def test_missing_transcript_fails_open(self):
        env = {**os.environ, "CLAUDE_PLUGIN_ROOT": PLUGIN_ROOT}
        result = subprocess.run(
            ["python3", DISPATCHER, "session-end-capture"],
            input=json.dumps({"session_id": "s1", "transcript_path": "/no/such/file.jsonl",
                               "cwd": "/x", "reason": "other"}),
            capture_output=True, text=True, cwd=PLUGIN_ROOT, env=env, timeout=15,
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_malformed_stdin_fails_open(self):
        out, rc = run_hook("session-end-capture", "not json at all")
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")




class TestOmgGraph(unittest.TestCase):
    """The graph on a small repo that has one of everything it links."""

    FILES = {
        "app/lib/OMG.pm": 'package OMG;\nget "/a/show/:id" => \\&a_controller::show;\n1;\n',
        "app/lib/OMG_ajax.pm": "package OMG_ajax;\najax ['post'] => '/a/_save' => \\&a_controller::save;\n1;\n",
        "app/lib/a/a_controller.pm": "package a_controller;\nuse util;\nsub show { a_helper::get(1); shared(); template 'a/show', {} }\n"
                                     "sub save { my $x = 1 ? 2 :a_helper::get(2); }\n# a_helper::get( in a comment\n=pod\n\na_helper::get(9)\n\n=cut\n1;\n",
        "app/lib/a/a_helper.pm": "package a_helper;\n# Finds the bookings a person may still edit\nsub get { local_one(); a_db::load() }\nsub local_one { 1 }\nsub lonely { 1 }\n1;\n",
        "app/lib/a/a_db.pm": 'package a_db;\nsub load { my $s = "select * from public.booking_main_get(?)"; }\n1;\n',
        "app/lib/b/b_helper.pm": "package b_helper;\nsub get { 1 }\n1;\n",
        "app/lib/util.pm": "package util;\nsub shared { 1 }\n1;\n",
        "app/t/a.t": "use a_helper;\na_helper::get(1);\n",
        "app/views/a/show.tt": '<% INCLUDE "a/part.tt" %>\n<script>\nfunction openPanel() { omg.modal.show("/a/_save"); $("#x").val(); }\nopenPanel();\n</script>\n',
        "app/views/a/part.tt": "<p>x</p>\n",
        "app/public/javascripts/app.js": "omg.modal = {\n  show: function (u) { helper(u); },\n};\nfunction helper(u) {\n  return `/a/show/${u}`;\n}\nfunction val() {}\n",
        "app_db/Functions/booking_main_get.sql": "DROP FUNCTION IF EXISTS public.booking_main_get(int);\nCREATE OR REPLACE FUNCTION public.booking_main_get(a int) returns int as $$ select booking_item_count(1) $$;\n",
        "app_db/Functions/booking_item_count.sql": "CREATE FUNCTION booking_item_count(a int) returns int as $$ select 1 $$;\n",
    }

    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp(prefix="omg-graph-"))
        self.addCleanup(shutil.rmtree, self.d, True)
        for f, body in self.FILES.items():
            self.write(f, body)
        for r in ("app", "app_db"):
            self.git(r, "init", "-q", "-b", "main")
            self.git(r, "add", ".")
            self.git(r, "commit", "-qm", "x")
        self.app = self.d + "/app"
        self.env = {**os.environ, "AGENT_OS_HOME": self.d + "/home", "OMG_GRAPH_MODEL": self.d + "/none"}
        self.env.pop("OMG_GRAPH_DATA", None)

    def write(self, f, body):
        os.makedirs(os.path.dirname(os.path.join(self.d, f)), exist_ok=True)
        with open(os.path.join(self.d, f), "w") as h:
            h.write(body)

    def git(self, r, *a):
        subprocess.run(["git", "-C", os.path.join(self.d, r), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)

    def ask(self, tool, arg="", root=None):
        r = subprocess.run([sys.executable, PLUGIN_ROOT + "/servers/omg_graph_server.py", root or self.app, tool, arg],
                           capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_function_lists_exactly_the_real_callers(self):
        out = self.ask("function", "a_helper::get")
        self.assertIn("Called by (3)", out)            # show, save (after ":"), the test; not the comment or the POD
        self.assertIn("a_controller::show  lib/a/a_controller.pm:3", out)
        self.assertIn("a_controller::save  lib/a/a_controller.pm:4", out)
        self.assertIn("Tests: t/a.t", out)
        self.assertIn("a_helper::local_one", out)
        self.assertIn("GET /a/show/:id", out)
        self.assertIn("nothing found", self.ask("function", "a_helper::lonely"))
        self.assertIn("nothing found", self.ask("function", "b_helper::get"))     # same name, other module

    def test_ambiguous_and_unknown_names_are_not_guessed(self):
        out = self.ask("function", "get")
        self.assertIn("2 definitions", out)
        self.assertIn("b_helper::get", out)
        self.assertIn("No function", self.ask("function", "doesNotExist"))

    def test_trace_down_from_a_url_and_up_from_the_database(self):
        out = self.ask("trace", "http://x.test/a/show/42?tab=1")
        for part in ("a_controller::show", "a_db::load", "booking_main_get  app_db/Functions/booking_main_get.sql:2", "views/a/show.tt"):
            self.assertIn(part, out)
        self.assertIn("openPanel  views/a/show.tt:3", self.ask("trace", "POST /a/_save"))
        up = self.ask("trace", "booking_main_get")
        self.assertIn("a_db::load", up)
        self.assertIn("GET /a/show/:id", up)
        self.assertIn("booking_item_count", up)
        self.assertNotIn("file level", up)             # its own DROP statement is not a caller

    def test_javascript_owner_decides(self):
        self.assertIn("show.openPanel  views/a/show.tt:3", self.ask("function", "omg.modal.show"))
        self.assertIn("nothing found", self.ask("function", "app.js::val"))       # $("#x").val() is jQuery's

    def test_imported_function_and_template_use(self):
        self.assertIn("a_controller::show", self.ask("function", "util::shared"))
        self.assertIn("show.tt", self.ask("function", "part.tt"))
        self.assertIn("a_controller::show", self.ask("function", "show.tt"))

    def test_always_current_after_edit_delete_and_in_a_worktree(self):
        self.ask("file", "lib/a/a_helper.pm")
        self.write("app/lib/c/c_helper.pm", "package c_helper;\nsub fresh { a_helper::lonely() }\n1;\n")
        self.assertIn("c_helper::fresh", self.ask("function", "a_helper::lonely"))
        self.git("app", "worktree", "add", "-q", self.d + "/wt")
        self.assertIn("nothing found", self.ask("function", "a_helper::lonely", self.d + "/wt"))
        os.unlink(self.d + "/app/lib/c/c_helper.pm")
        self.assertIn("nothing found", self.ask("function", "a_helper::lonely"))

    def test_search_matches_words_inside_names_and_comments(self):
        self.assertTrue(self.ask("search", "which bookings can a person edit").startswith("a_helper::get"))
        self.assertTrue(self.ask("search", "panel open").startswith("show.openPanel"))

    def test_impact_of_uncommitted_and_branch_changes(self):
        f = "app/lib/a/a_db.pm"
        self.write(f, self.FILES[f].replace("my $s", "my $t"))
        out = self.ask("impact")
        self.assertIn("uncommitted: 1 functions", out)
        self.assertIn("a_db::load", out)
        self.assertIn("2 routes", out)
        self.assertIn("no test calls it", out)
        self.assertIn("a_db::load", self.ask("impact", "main"))
        self.assertIn("not a known git ref", self.ask("impact", "nope"))

    def test_speaks_mcp_and_survives_bad_calls(self):
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "function", "arguments": {"repo_root": "/nowhere", "name": "x"}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "function", "arguments": {"repo_root": self.app, "name": "local_one"}}}]
        r = subprocess.run([sys.executable, PLUGIN_ROOT + "/servers/omg_graph_server.py"], input="not json\n" + "".join(json.dumps(m) + "\n" for m in msgs),
                           capture_output=True, text=True, env=self.env)
        got = {m["id"]: m["result"] for m in map(json.loads, r.stdout.splitlines())}
        self.assertEqual([t["name"] for t in got[2]["tools"]], ["search", "function", "trace", "file", "impact"])
        self.assertTrue(got[3]["isError"])
        self.assertIn("a_helper::get", got[4]["content"][0]["text"])


class TestGraphHint(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        self.repo = self.d + "/omg"
        os.makedirs(self.repo + "/lib/a")
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        os.environ["AGENT_OS_HOME"] = self.d + "/home"
        self.addCleanup(os.environ.pop, "AGENT_OS_HOME", None)

    def bash(self, cmd, session="s", cwd=None):
        out, rc = run_hook("graph-hint", {"tool_name": "Bash", "session_id": session, "tool_input": {"command": cmd}, "cwd": cwd or self.repo})
        self.assertEqual(rc, 0)
        self.assertNotIn("permissionDecision", out)    # neither blocks nor auto-approves, ever
        return out

    def test_said_once_and_only_for_a_folder_grep(self):
        for quiet in ("grep -n foo lib/a/x.pm", "grep -rn 'two words' lib/", "git log -- lib | grep fix", "ls lib && grep -n foo README.md", "grep foo /usr/lib"):
            self.assertEqual(self.bash(quiet), "", quiet)
        self.assertIn("omg-graph", self.bash("grep -rn foo lib/"))
        self.assertEqual(self.bash("grep -rn bar lib/"), "")
        self.assertIn("omg-graph", self.bash("cd %s && grep -rn foo lib/" % self.repo, session="t", cwd=self.d))

    def test_other_repos_are_left_alone(self):
        os.rename(self.repo, self.d + "/other")
        self.assertEqual(self.bash("grep -rn foo lib/", cwd=self.d + "/other"), "")


class TestServersStart(unittest.TestCase):
    @unittest.skipUnless(os.path.exists(os.path.join(PLUGIN_ROOT, "servers", "venv", ".ready")), "needs the plugin venv")
    def test_both_servers_answer(self):
        hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
        for name in ("start-omg-graph.py", "start-product-graph.py"):
            p = subprocess.Popen([sys.executable, os.path.join(PLUGIN_ROOT, "servers", name)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, env={**os.environ, "CLAUDE_PLUGIN_ROOT": PLUGIN_ROOT})
            try:
                p.stdin.write(json.dumps(hello) + "\n")
                p.stdin.flush()
                self.assertIn("serverInfo", p.stdout.readline(), name)
            finally:
                p.kill()
                p.communicate()


class TestSharedVenv(unittest.TestCase):
    """servers/venv must become a symlink to the persistent shared venv, not be rebuilt."""

    def test_links_ready_shared_venv_and_replaces_partial(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "sv", os.path.join(PLUGIN_ROOT, "servers", "_shared_venv.py"))
        sv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sv)
        tmp = tempfile.mkdtemp(prefix="sv-test-")
        try:
            root = os.path.join(tmp, "plugin")
            os.makedirs(os.path.join(root, "servers", "venv", "bin"))   # partial venv
            with open(os.path.join(root, "servers", "requirements.txt"), "w") as f:
                f.write("x==1\n")
            os.environ["CLAUDE_PLUGIN_DATA"] = os.path.join(tmp, "data")
            self.assertFalse(sv.link_if_ready(root))                     # not ready yet
            _, shared, venv = sv._paths(root)
            os.makedirs(shared)
            open(os.path.join(shared, ".ready"), "w").close()
            self.assertTrue(sv.link_if_ready(root))
            self.assertTrue(os.path.islink(venv))
        finally:
            os.environ.pop("CLAUDE_PLUGIN_DATA", None)
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
