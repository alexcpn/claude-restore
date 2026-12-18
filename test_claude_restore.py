import json
import os
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import claude_restore as cr


class RestoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.claude = self.root / "claude"
        (self.claude / "sessions").mkdir(parents=True)
        (self.claude / "projects/p").mkdir(parents=True)
        self.work = self.root / "my work"
        self.work.mkdir()
        patches = [
            mock.patch.object(cr, "CLAUDE_DIR", self.claude),
            mock.patch.object(cr, "STATE_DIR", self.root / "state"),
            mock.patch.object(cr, "SNAPSHOTS", self.root / "state/snapshots"),
            mock.patch.object(cr, "boot_id", side_effect=lambda: self.boot),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.boot = "boot1"

    def add_live(self, sid, pid=None, kind="interactive", transcript=True):
        pid = pid or os.getpid()
        start = cr.proc_start(pid)
        data = dict(pid=pid, procStart=start, sessionId=sid, cwd=str(self.work),
                    name=sid, kind=kind, entrypoint="cli",
                    startedAt=len(list((self.claude / "sessions").iterdir())))
        path = self.claude / "sessions" / f"{sid}.json"
        path.write_text(json.dumps(data))
        if transcript:
            (self.claude / "projects/p" / f"{sid}.jsonl").write_text("{}")
        return path

    def test_stale_and_background_sessions_are_ignored(self):
        path = self.add_live("stale")
        data = json.loads(path.read_text())
        data["procStart"] = "1"
        path.write_text(json.dumps(data))
        self.add_live("bg", kind="background")
        self.add_live("good")
        self.assertEqual([s["sessionId"] for s in cr.live_sessions()], ["good"])

    def test_new_boot_snapshot_does_not_hide_previous_boot(self):
        path = self.add_live("a")
        cr.snapshot()
        path.unlink()
        self.boot = "boot2"
        cr.snapshot()  # the timer fires at login with nothing running
        _, data = cr.previous_snapshot()
        self.assertEqual([s["sessionId"] for s in data["sessions"]], ["a"])

    def test_grace_period_keeps_then_drops_vanished_session(self):
        path = self.add_live("a", pid=1)
        with mock.patch.object(cr, "proc_start", return_value=json.loads(path.read_text())["procStart"]):
            cr.snapshot()
        path.unlink()
        self.assertEqual(len(cr.snapshot()), 1)
        future = time.time() + cr.GRACE_SECONDS + 1
        with mock.patch.object(cr.time, "time", return_value=future):
            self.assertEqual(cr.snapshot(), [])

    def test_same_pid_with_new_id_replaces_old_session(self):
        path = self.add_live("old")
        cr.snapshot()
        path.unlink()
        self.add_live("new")
        self.assertEqual([s["sessionId"] for s in cr.snapshot()], ["new"])

    def restore_from_boot1(self, *sessions, **kwargs):
        paths = [self.add_live(s) for s in sessions]
        cr.snapshot()
        for path in paths:
            path.unlink()
        self.boot = "boot2"
        with mock.patch.object(cr.subprocess, "run") as run:
            result = cr.restore(**kwargs)
        return result, run

    def test_restore_opens_all_tabs_in_one_new_window(self):
        result, run = self.restore_from_boot1("a", "b")
        self.assertEqual(result, 0)
        run.assert_called_once()
        argv = run.call_args.args[0]
        self.assertEqual((argv[1], argv[5]), ("--window", "--tab"))
        self.assertEqual(argv[2], f"--working-directory={self.work}")
        self.assertIn("--resume a;", argv[4])
        self.assertIn("--resume b;", argv[8])

    def test_restore_runs_only_once(self):
        self.restore_from_boot1("a")
        with mock.patch.object(cr.subprocess, "run") as run:
            cr.restore()
        run.assert_not_called()
        with mock.patch.object(cr.subprocess, "run") as run:
            cr.restore(force=True)
        run.assert_called_once()

    def test_dry_run_opens_nothing_and_does_not_mark(self):
        _, run = self.restore_from_boot1("a", dry_run=True)
        run.assert_not_called()
        self.assertNotIn("restoredAt", cr.previous_snapshot()[1])

    def test_skips_running_missing_dir_and_empty_sessions(self):
        self.add_live("running")
        self.add_live("empty", transcript=False)
        gone = self.add_live("gone")
        data = json.loads(gone.read_text())
        data["cwd"] = str(self.root / "deleted")
        gone.write_text(json.dumps(data))
        cr.snapshot()
        (self.claude / "sessions/empty.json").unlink()
        gone.unlink()
        self.boot = "boot2"
        with mock.patch.object(cr.subprocess, "run") as run:
            cr.restore()
        run.assert_not_called()

    def test_terminal_failure_is_reported(self):
        path = self.add_live("a")
        cr.snapshot()
        path.unlink()
        self.boot = "boot2"
        error = subprocess.CalledProcessError(1, "gnome-terminal")
        with mock.patch.object(cr.subprocess, "run", side_effect=error):
            self.assertEqual(cr.restore(), 1)

    def add_transcript(self, sid, age=0, entrypoint="cli", cwd=None, title="T"):
        path = self.claude / "projects/p" / f"{sid}.jsonl"
        user = dict(type="user", cwd=cwd or str(self.work), entrypoint=entrypoint)
        path.write_text(json.dumps(user) + "\n"
                        + json.dumps(dict(type="ai-title", aiTitle=title)) + "\n")
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))

    def test_recent_lists_newest_stopped_sessions_up_to_limit(self):
        for index in range(cr.PICKER_LIMIT + 2):
            self.add_transcript(f"s{index}", age=index * 10)
        self.add_live("running")
        self.add_transcript("running", age=-5)
        self.add_transcript("headless", age=-5, entrypoint="sdk-cli")
        self.add_transcript("gone", age=-5, cwd=str(self.root / "deleted"))
        ids = [s["sessionId"] for s in cr.recent_sessions()]
        self.assertEqual(ids, [f"s{i}" for i in range(cr.PICKER_LIMIT)])

    def test_picker_gets_one_line_titles_and_ids(self):
        self.add_transcript("a", title="two\n  lines")
        with mock.patch.object(cr, "run_picker", return_value=[]) as picker:
            cr.pick()
        (row,) = picker.call_args.args[0]
        self.assertEqual(row[1:], ("two lines", str(self.work), "a"))

    def test_pick_reopens_only_chosen_sessions(self):
        self.add_transcript("a")
        self.add_transcript("b")
        with mock.patch.object(cr, "run_picker", return_value=["b"]), \
                mock.patch.object(cr.subprocess, "run") as run:
            self.assertEqual(cr.pick(), 0)
        script = run.call_args.args[0][4]
        self.assertIn("--resume b;", script)
        self.assertNotIn("--resume a;", script)

    def test_pick_cancel_opens_nothing(self):
        self.add_transcript("a")
        with mock.patch.object(cr, "run_picker", return_value=[]), \
                mock.patch.object(cr.subprocess, "run") as run:
            self.assertEqual(cr.pick(), 0)
        run.assert_not_called()

    def test_pick_without_display_is_reported(self):
        self.add_transcript("a")
        error = RuntimeError("cannot open the display")
        with mock.patch.object(cr, "run_picker", side_effect=error), \
                mock.patch.object(cr.subprocess, "run") as run:
            self.assertEqual(cr.pick(), 1)
        run.assert_not_called()

    def install_with(self, script, gtk_python):
        paths = {"SYSTEMD_DIR": self.root / "systemd",
                 "AUTOSTART": self.root / "autostart/a.desktop",
                 "LAUNCHER": self.root / "apps/l.desktop"}
        with mock.patch.multiple(cr, __file__=script, **paths), \
                mock.patch.object(cr, "gtk_python", return_value=gtk_python), \
                mock.patch.object(cr.subprocess, "run"):
            return cr.install(), paths

    def test_install_uses_the_python_that_has_gtk(self):
        result, paths = self.install_with("/tools/claude_restore.py", "/sys/python3")
        self.assertEqual(result, 0)
        for path in (paths["SYSTEMD_DIR"] / cr.SERVICE, paths["AUTOSTART"], paths["LAUNCHER"]):
            self.assertIn('=/sys/python3 "/tools/claude_restore.py" ', path.read_text())

    def test_install_refuses_to_point_at_the_uv_cache(self):
        result, paths = self.install_with("/c/uv/archive-v0/x/claude_restore.py", "/sys/python3")
        self.assertEqual(result, 1)
        self.assertFalse(paths["LAUNCHER"].exists())

    def test_gtk_python_falls_back_to_system_python(self):
        results = [mock.Mock(returncode=1), mock.Mock(returncode=0)]
        with mock.patch.object(cr.sys, "executable", "/venv/python"), \
                mock.patch.object(cr.subprocess, "run", side_effect=results):
            self.assertEqual(cr.gtk_python(), "/usr/bin/python3")

    def test_export_zips_transcripts_privately_and_never_overwrites(self):
        self.add_transcript("a")
        target = self.root / "out.zip"
        self.assertEqual(cr.export(target), 0)
        self.assertEqual(zipfile.ZipFile(target).namelist(), ["projects/p/a.jsonl"])
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        before = target.read_bytes()
        self.assertEqual(cr.export(target), 1)
        self.assertEqual(target.read_bytes(), before)

    def test_export_uploads_with_rclone_and_reports_failure(self):
        self.add_transcript("a")
        for code in (0, 1):
            target = self.root / f"out{code}.zip"
            with mock.patch.object(cr.shutil, "which", return_value="/usr/bin/rclone"), \
                    mock.patch.object(cr.subprocess, "run",
                                      return_value=mock.Mock(returncode=code)) as run:
                self.assertEqual(cr.export(target, "gdrive:claude"), code)
            self.assertEqual(run.call_args.args[0],
                             ["rclone", "copy", str(target), "gdrive:claude"])
            self.assertTrue(target.exists())

    def test_open_for_upload_opens_drive_then_folder(self):
        with mock.patch.object(cr.subprocess, "run") as run:
            self.assertTrue(cr.open_for_upload(self.root / "x.zip"))
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [["xdg-open", cr.DRIVE_URL], ["xdg-open", str(self.root)]])

    def test_open_for_upload_reports_failure(self):
        with mock.patch.object(cr.subprocess, "run", side_effect=FileNotFoundError("xdg-open")):
            self.assertFalse(cr.open_for_upload(self.root / "x.zip"))

    def test_failed_export_leaves_no_partial_zip(self):
        self.add_transcript("a")
        target = self.root / "out.zip"
        with mock.patch.object(cr.zipfile.ZipFile, "write", side_effect=OSError("disk full")):
            self.assertEqual(cr.export(target), 1)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
