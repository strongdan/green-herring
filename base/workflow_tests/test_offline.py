"""Check the offline edition's public and internal provider entry points."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import green_herring
import subq_client
import workflow


class OfflineTests(unittest.TestCase):
    def test_workflow_has_no_credential_lookup_or_attempt(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as out:
            def read(env, key):
                if key == "SUBQ_API_KEY":
                    raise AssertionError("Unexpected credential read")
                return original(env, key)
            original = type(os.environ).__getitem__
            with patch.object(type(os.environ), "__getitem__", read), patch.object(workflow, "collect") as send:
                rc = workflow.main(["--live", "--save", str(Path(tmp) / "new.json"), "--json"])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(out.getvalue()), dict(status="HOLD", reason="Offline edition"))
            send.assert_not_called()
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_transports_cannot_make_requests(self):
        with patch("http.client.HTTPSConnection") as web, patch("subprocess.run") as run:
            with self.assertRaisesRegex(subq_client.ClientError, "Offline edition"):
                subq_client.request("snap", {}, "fixture")
            with self.assertRaisesRegex(ValueError, "Offline edition"):
                green_herring.request(43, 512, green_herring.MODELS[0])
            web.assert_not_called()
            run.assert_not_called()
