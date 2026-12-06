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
        stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        self.rows = []
        for phase in ("live", "deploy", "recovery"):
            deploy = phase == "deploy"
            self.rows.append({"context": "finance-lab/" + phase, "description": "candidate",
                              "created_at": stamp, "state": "success",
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


class CalendarTests(unittest.TestCase):
    def test_only_saturday_from_three_am_moscow_to_midnight(self):
        opening = datetime(2026, 12, 12, 0, 0, tzinfo=timezone.utc)
        for seconds, allowed in [(-5 * 86400, False), (-86400, False), (-1, False),
                                 (0, True), (21 * 3600 - 1, True), (21 * 3600, False)]:
            with self.subTest(seconds=seconds):
                if allowed:
                    release.require_release_window(opening + timedelta(seconds=seconds))
                else:
                    with self.assertRaisesRegex(ValueError, "Saturday"):
                        release.require_release_window(opening + timedelta(seconds=seconds))

    def test_closed_window_does_not_start_a_draft(self):
        with patch.object(release, "require_release_window", side_effect=ValueError("closed")), \
             patch.object(release, "gh") as gh, self.assertRaisesRegex(ValueError, "closed"):
            release.publish("a" * 40, "v0.6.0", "15", "39", "c" * 64, "stamp")
        gh.assert_not_called()


class LiveStatusTests(unittest.TestCase):
    def test_publication_requires_the_current_live_version(self):
        def page(tag, when):
            return (f'<dd><time>{when.isoformat()}</time></dd><dd>Available</dd><dd>5 ms</dd><dd>{tag}</dd>'
                    f'<a href="https://github.com/{release.REPO}/releases/tag/v0.5.1">v0.5.1</a>').encode()

        now = datetime.now(timezone.utc)
        for tag, observed, valid in [("v0.5.1", now, True), ("v0.5.0", now, False),
                                      ("v0.5.1", now-timedelta(minutes=4), False)]:
            with self.subTest(tag=tag, observed=observed), patch.object(release.subprocess, "check_output", return_value=page(tag, observed)):
                if valid:
                    release.verify_live("v0.5.1")
                else:
                    with self.assertRaises(ValueError):
                        release.verify_live("v0.5.1")


class PublicationTests(unittest.TestCase):
    def test_publish_uses_the_exact_artifact_and_rechecks_live_before_releasing_the_draft(self):
        import hashlib
        import io
        import zipfile

        jar = b"synthetic tested application"
        digest = hashlib.sha256(jar).hexdigest()
        tag = "v0.5.1"
        sha = "a" * 40
        archive = io.BytesIO()
        with zipfile.ZipFile(archive,"w") as zipped:
            zipped.writestr("finance-lab.jar",jar)
            zipped.writestr("SHA256SUMS", digest+"  finance-lab.jar\n")
            zipped.writestr("components.txt","synthetic revisions\n")

        for scenario in ("healthy", "unhealthy", "rollover"):
            healthy = scenario != "unhealthy"
            candidate = {"id":17,"draft":True,"tag_name":tag,"target_commitish":sha,"assets":[],"prerelease":False}
            events = []
            def gh(*args):
                if args[:2] == ("api","--paginate"):
                    return json.dumps([[candidate]] if "create" in events else [[]]).encode()
                operation=args[1]
                events.append(operation)
                if operation == "upload":
                    for name in args[args.index(release.REPO)+1:]:
                        path=Path(name)
                        candidate["assets"].append({"name":path.name,"digest":"sha256:"+hashlib.sha256(path.read_bytes()).hexdigest()})
                elif operation == "edit":
                    candidate["draft"]=False
                return b""
            def download(args, *, stdout, check):
                self.assertEqual(args[-1],f"repos/{release.REPO}/actions/artifacts/39/zip")
                stdout.write(archive.getvalue())
            def live(version):
                self.assertEqual(version,tag)
                events.append("live")
                if not healthy:
                    raise ValueError("stale live site")
            def api(path):
                self.assertEqual(path,"releases/17")
                return candidate
            gates = [None, ValueError("Saturday window closed") if scenario == "rollover" else None]
            with self.subTest(scenario=scenario), patch.object(release, "require_release_window", side_effect=gates), \
                 patch.object(release, "gh", side_effect=gh), \
                 patch.object(release, "api", side_effect=api), patch.object(release.subprocess,"run",side_effect=download), \
                 patch.object(release,"tag_target",side_effect=lambda v:None if candidate["draft"] else sha), \
                 patch.object(release,"evidence",side_effect=lambda *args:events.append("attestations")), \
                 patch.object(release,"verify_live",side_effect=live):
                if scenario == "rollover":
                    with self.assertRaisesRegex(ValueError, "Saturday window closed"):
                        release.publish(sha,tag,"15","39",digest,"stamp")
                    self.assertTrue(candidate["draft"])
                    self.assertNotIn("edit", events)
                elif healthy:
                    release.publish(sha,tag,"15","39",digest,"stamp")
                    self.assertEqual(events,["create","upload","live","attestations","edit"])
                else:
                    with self.assertRaisesRegex(ValueError,"stale live site"):
                        release.publish(sha,tag,"15","39",digest,"stamp")
                    self.assertTrue(candidate["draft"])
                    self.assertNotIn("edit",events)
