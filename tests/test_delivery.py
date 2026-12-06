import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from infra import delivery


class DeliveryTests(unittest.TestCase):
    def test_failed_rollback_restores_current_and_keeps_history(self):
        current = {"images": {"api_image": "api:current"}}
        previous = {"images": {"api_image": "api:previous"}}
        with tempfile.TemporaryDirectory() as temp:
            store = Path(temp)
            delivery.save(store / "current.json", current)
            delivery.save(store / "previous.json", previous)
            with (
                patch.object(delivery, "STORE", store),
                patch("sys.argv", ["delivery", "rollback"]),
                patch.object(
                    delivery, "apply", side_effect=[RuntimeError("failed"), None]
                ) as apply,
            ):
                with self.assertRaises(RuntimeError):
                    delivery.main()
            self.assertEqual(apply.call_args_list[0].args, (previous["images"],))
            self.assertEqual(apply.call_args_list[1].args, (current["images"],))
            self.assertEqual(json.loads((store / "current.json").read_text()), current)
            self.assertEqual(
                json.loads((store / "previous.json").read_text()), previous
            )
