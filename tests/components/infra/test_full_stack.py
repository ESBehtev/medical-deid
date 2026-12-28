import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if os.name == "posix":
    from infra import full_stack as stack


@unittest.skipUnless(os.name == "posix", "Metal launcher requires Unix")
class StackTests(unittest.TestCase):
    def test_verify_model_identity(self):
        for name, body, expected in [
            ("qwen", b'{"data":[{"id":"qwen3.5-4b-mlx-4bit"}]}', True),
            ("qwen", b'{"data":[{"id":"other"}]}', False),
            ("qwen", b"not-json", False),
        ]:
            url = stack.WORKERS[name][0]
            response = io.BytesIO(body)
            response.url = url
            with (
                self.subTest(name=name, body=body),
                patch.object(stack.HTTP, "open", return_value=response),
            ):
                self.assertEqual(stack.ready(url), expected)

    def test_reuse_external_service_without_taking_ownership(self):
        started = []
        with (
            patch.object(stack, "ready", return_value=True),
            patch.object(stack.subprocess, "Popen") as launch,
        ):
            stack.start_worker("qwen", started)
        launch.assert_not_called()
        self.assertEqual(started, [])

    def test_stale_pid_never_signals_another_program(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(stack, "STATE", Path(tmp)),
            patch.object(stack.subprocess, "run") as ps,
            patch.object(stack.os, "kill") as kill,
        ):
            pid = Path(tmp) / "qwen.pid"
            pid.write_text("12345")
            ps.return_value.stdout = "other program"
            stack.stop_worker("qwen")
            kill.assert_not_called()
            self.assertFalse(pid.exists())

    def test_deploy_uses_dedicated_cluster_and_single_revision(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(stack, "STATE", Path(tmp)),
            patch.object(stack, "run") as run,
            patch.object(stack, "output", return_value="image-id"),
            patch.object(stack.subprocess, "run") as inspect,
            patch.dict(os.environ, {}),
        ):
            inspect.return_value.returncode = 0
            stack.deploy()
            self.assertTrue((Path(tmp) / "manifests/kustomization.yaml").exists())
            calls = [c.args for c in run.call_args_list if c.args[0] == "kubectl"]
            self.assertEqual(sum("apply" in cmd for cmd in calls), 1)
            self.assertEqual(sum("rollout" in cmd for cmd in calls), 5)
            self.assertTrue(all("kind-medical-deid" in cmd for cmd in calls))

    def test_missing_release_stops_before_download(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(stack, "ROOT", Path(tmp)),
            patch.object(stack.platform, "system", return_value="Darwin"),
            patch.object(stack.platform, "machine", return_value="arm64"),
            patch.object(stack, "run") as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "Restore H1"):
                stack.prepare()
            run.assert_not_called()
