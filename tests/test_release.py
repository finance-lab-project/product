import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release


class ReleaseEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        for phase in ("live", "deploy", "recovery"):
            deploy = phase == "deploy"
            self.rows.append({"context": "finance-lab/" + phase, "description": "candidate",
                              "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), "state": "success",
                              "creator": {"type": "Bot", "id": release.ACTIONS_ID if deploy else release.ATTESTOR_ID,
                                          "login": "github-actions[bot]" if deploy else release.ATTESTOR}})

    def check(self):
        with patch.object(release, "gh", return_value=json.dumps([self.rows])):
            release.evidence("a"*40, "candidate", "publish")

    def test_requires_all_current_matching_attestations(self):
        self.check()
        for change in [{"state": "pending"}, {"description": "other"}, {"creator": self.rows[1]["creator"]},
                       {"created_at": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()}]:
            with self.subTest(change=change), patch.dict(self.rows[0], change), self.assertRaises(ValueError):
                self.check()

    def test_superseded_live_receipt_is_ignored(self):
        self.rows.insert(0, dict(self.rows[0], state="failure"))
        with self.assertRaises(ValueError):
            self.check()
