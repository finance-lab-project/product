import hashlib
import io
import json
import os
import sys
import subprocess
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release
import scope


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
            release.evidence(release.statuses("a"*40), "candidate", "publish")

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


class PackagingTests(unittest.TestCase):
    def test_hosted_package_verifier_imports_from_repository_root(self):
        subprocess.run([sys.executable, "-c", "from scripts.release import extract; from scripts.scope import build_tag"],
                       cwd=Path(__file__).resolve().parents[1], check=True)


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.ms = dict(number=9, state="open", title="v0.6.0 — Budget baseline", open_issues=0, closed_issues=1)
        self.item = dict(number=81, state="closed", state_reason="completed", milestone=dict(number=9))
        plan = patch.object(scope.Path, "read_text", return_value=json.dumps(
            dict(tag="v0.6.0", milestone=9, issues=[81])))
        plan.start()
        self.addCleanup(plan.stop)
        selected = patch.object(scope, "build_tag", return_value="v0.6.0")
        selected.start()
        self.addCleanup(selected.stop)

    def check(self, items=None, sha="a"*40, open_items=()):
        def read(path):
            if path == "milestones/9":
                return self.ms
            if path == "issues?milestone=9&state=open&per_page=1":
                return list(open_items)
            self.assertEqual(path, "git/ref/heads/main")
            return {"object": {"sha": sha}}

        with patch.object(scope, "read", side_effect=read), patch.object(
                scope.subprocess, "check_output", return_value=json.dumps([[self.item] if items is None else items])):
            return scope.gate("v0.6.0","a"*40)

    def test_exact_completed_scope_and_main(self):
        self.assertEqual(self.check()["issues"], [81])
        with self.assertRaises(ValueError):
            self.check(sha="b"*40)

    def test_stale_milestone_counts_require_no_open_work_and_exact_completed_membership(self):
        self.ms.update(open_issues=1, closed_issues=0)
        self.assertEqual(self.check()["issues"], [81])
        with self.assertRaisesRegex(ValueError, "open work"):
            self.check(open_items=[dict(self.item, state="open")])
        for change in (dict(state="open"), dict(state_reason="not_planned"), dict(pull_request={}),
                       dict(number=224)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check([dict(self.item, **change)])
        self.ms["closed_issues"] = 1
        with self.assertRaisesRegex(ValueError, "scope changed"):
            self.check()

    def test_deferrals_are_distinct_public_issue_numbers_outside_the_milestone(self):
        for deferred in ([81], [91, 91], [True], [0], ["https://private.invalid"], "91"):
            plan = dict(tag="v0.6.0", milestone=9, issues=[81], deferred=deferred)
            with self.subTest(deferred=deferred), patch.object(scope.Path, "read_text", return_value=json.dumps(plan)), \
                    self.assertRaisesRegex(ValueError, "deferred"):
                self.check()

    def test_no_empty_or_drifted_or_cancelled_scope(self):
        for change in [{"open_issues":1}, {"state":"closed"}, {"title":"v0.6.1"}]:
            with self.subTest(change=change), patch.dict(self.ms,change), self.assertRaises(ValueError):
                self.check()
        for change in [{"number":82}, {"state":"open"}, {"state_reason":"not_planned"},
                       {"pull_request":{}}, {"milestone":{"number":10}}]:
            with self.subTest(change=change), patch.dict(self.item,change), self.assertRaises(ValueError):
                self.check()
        for items in [[], [self.item, self.item]]:
            with self.assertRaises(ValueError):
                self.check(items)
        with self.assertRaises(ValueError):
            scope.review("../v0.6.0")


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
    tag = "v0.5.1"
    sha = "a" * 40
    url = f"{release.PUBLIC}/releases/tag/{tag}"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = dict(tag=self.tag, milestone=9, issues=[81], deferred=[91])
        self.ms = dict(number=9, state="open", title=self.tag, description="Original plan", open_issues=0, closed_issues=1)
        self.pins = {name: digit * 40 for name, digit in zip(("backend", "docs", "frontend", "observability"), "bcde")}
        (self.root / "current").write_text(self.tag + "\n")
        binary = io.BytesIO()
        with zipfile.ZipFile(binary, "w") as jar_file:
            jar_file.writestr("META-INF/MANIFEST.MF", "Implementation-Version: 0.5.1\r\n\r\n")
        jar = binary.getvalue()
        self.digest = hashlib.sha256(jar).hexdigest()
        bundle = io.BytesIO()
        with zipfile.ZipFile(bundle, "w") as archive:
            archive.writestr("finance-lab.jar", jar)
            archive.writestr("SHA256SUMS", self.digest + "  finance-lab.jar\n")
            archive.writestr("components.txt", "".join(f" {pin} {name} (heads/main)\n" for name, pin in self.pins.items()))
        self.bundle = bundle.getvalue()
        self.archive_digest = hashlib.sha256(self.bundle).hexdigest()
        self.stamp = f"{self.tag} 15 39 {self.digest} 0123456789abcdef"
        self.now = datetime.now(timezone.utc).isoformat()
        self.bot = dict(type="Bot", login=release.ATTESTOR, id=release.ATTESTOR_ID)
        actions = dict(type="Bot", login="github-actions[bot]", id=release.ACTIONS_ID)
        self.rows = [dict(id=i, context=release.CONTEXT + name, description=self.stamp, created_at=self.now,
                          creator=actions if name == "deploy" else self.bot, state="success",
                          target_url="https://private.invalid")
                     for i, name in enumerate(("live", "deploy", "recovery"), 43)]
        self.owner = dict(type="User", id=release.OWNER_ID)
        self.live = self.tag
        self.target = None
        self.meta = None
        self.uploads = {}
        self.events = []
        self.failure = None

    def execute(self, phase="publish", *, decision="close", version=tag, receipt="43", attempt="1"):
        (self.root / (self.tag + ".json")).write_text(json.dumps(self.plan))
        context = "recovery" if phase == "authorize" else "live"
        event = dict(sender=self.bot, sha=self.sha, description=self.stamp, state="success", context=release.CONTEXT + context)
        if phase == "close":
            event = dict(sender=self.owner, inputs=dict(version=version, receipt=receipt, decision=decision))
        path = self.root / "event.json"
        path.write_text(json.dumps(event))
        with patch.dict(os.environ, GITHUB_EVENT_PATH=str(path), GITHUB_SHA=self.sha, GITHUB_REF="refs/heads/main",
                        GITHUB_EVENT_NAME="workflow_dispatch" if phase == "close" else "status",
                        GITHUB_RUN_ATTEMPT=attempt), patch.object(sys, "argv", ["release.py", phase]), \
                patch.object(scope, "ROOT", self.root), patch.object(subprocess, "run", self.download), \
                patch.object(subprocess, "check_output", self.command):
            release.main()

    def download(self, args, *, stdout, check):
        self.assertEqual(args, ["gh", "api", f"repos/{release.REPO}/actions/artifacts/39/zip"])
        stdout.write(self.bundle)

    def command(self, args):
        if args[0] == "curl":
            self.assertEqual(args[-1], release.STATUS)
            self.events.append("live")
            return (f'<dd><time>{self.now}</time></dd><dd>Available</dd><dd>5 ms</dd><dd>{self.live}</dd>'
                    f'<a href="{self.url}">{self.tag}</a>').encode()
        if args[:2] == ["gh", "release"]:
            operation, tag = args[2:4]
            self.assertEqual(tag, self.tag)
            self.events.append(operation)
            if operation == "create":
                self.assertIsNone(self.meta)
                self.meta = dict(id=17, tag_name=tag, name=args[args.index("--title") + 1], draft=True,
                                 prerelease=False, html_url=self.url, assets=[],
                                 body=args[args.index("--notes") + 1], target_commitish=args[args.index("--target") + 1])
            elif operation == "upload":
                for filename in args[args.index(release.REPO) + 1:]:
                    path = Path(filename)
                    key = len(self.uploads) + 1
                    self.uploads[key] = path.read_bytes()
                    digest = "sha256:" + hashlib.sha256(self.uploads[key]).hexdigest()
                    self.meta["assets"].append(dict(id=key, name=path.name, digest=digest, state="uploaded"))
                    if self.failure == "upload":
                        raise OSError("partial upload")
                if self.failure == "scope":
                    self.ms["open_issues"] = 1
            elif operation == "edit":
                self.assertTrue(self.meta["draft"])
                self.assertIn("--draft=false", args)
                self.meta["draft"] = False
                self.target = self.sha
                if self.failure == "edit":
                    raise OSError("lost publication response")
            else:
                self.fail(args)
            return b""
        self.assertEqual(args[:2], ["gh", "api"])
        path, *fields = args[4:] if args[2] == "--paginate" else args[2:]
        path = path.removeprefix(f"repos/{release.REPO}/")
        if path.startswith("releases/assets/"):
            self.assertEqual(fields, ["-H", "Accept: application/octet-stream"])
            self.events.append("download")
            return self.uploads[int(path.split("/")[-1])]
        return json.dumps(self.api(path, fields)).encode()

    def api(self, path, fields):
        if path == "milestones/9":
            if fields:
                self.assertEqual(fields[:3], ["-X", "PATCH", "-f"])
                key, value = fields[3].split("=", 1)
                self.events.append(key)
                if key == "state":
                    self.assertIn(self.url, self.ms["description"])
                    if self.failure == "close":
                        raise OSError("closure interrupted")
                elif self.failure == "record":
                    return self.ms
                elif self.failure == "rollback":
                    self.live = "v0.5.0"
                self.ms[key] = value
            return self.ms
        if path == "issues?milestone=9&state=open&per_page=1":
            return [{"number": 82}] if self.ms["open_issues"] else []
        if path.startswith("issues?milestone=9&"):
            return [[dict(number=81, state="closed", state_reason="completed", milestone=dict(number=9))]]
        if path == "git/ref/heads/main":
            return {"object": {"sha": self.sha}}
        if path == "git/trees/" + self.sha:
            return dict(tree=[dict(mode="160000", path=name, sha=pin) for name, pin in self.pins.items()])
        if path == f"commits/{self.sha}/statuses?per_page=100":
            return [self.rows]
        if path == "statuses/" + self.sha:
            self.assertEqual(fields, ["-f", "state=success", "-f", "context=finance-lab/deploy",
                                      "-f", "description=" + self.stamp])
            self.events.append("deploy")
            return {}
        if path == "actions/runs/15":
            return dict(head_sha=self.sha, head_repository=dict(full_name=release.REPO), head_branch="main",
                        path=".github/workflows/product.yml", event="push", status="completed", conclusion="success")
        if path == "actions/artifacts/39":
            return dict(expired=False, name="product-" + self.sha, workflow_run=dict(id=15, head_sha=self.sha),
                        digest="sha256:" + self.archive_digest)
        if path == "git/matching-refs/tags/" + self.tag:
            return [dict(ref="refs/tags/" + self.tag, object=dict(type="commit", sha=self.target))] if self.target else []
        if path == "releases?per_page=100":
            return [[self.meta] if self.meta else []]
        if path in ("releases/17", "releases/tags/" + self.tag):
            return self.meta
        self.fail(path)

    def test_another_selected_version_blocks_authorization_publication_and_closure(self):
        (self.root / "current").write_text("v0.6.0\n")
        for phase in ("authorize", "publish", "close"):
            with self.subTest(phase=phase), self.assertRaisesRegex(ValueError, "selected product build"):
                self.execute(phase)
        self.assertEqual(self.events, [])

    def test_archive_requires_the_selected_jar_version(self):
        with self.assertRaisesRegex(ValueError, "JAR version"):
            release.extract(io.BytesIO(self.bundle), self.root, "v0.6.1")

    def test_recovery_authorizes_only_deploy_and_unready_scope_blocks_it_and_publication(self):
        self.ms["open_issues"] = 1
        for phase in ("authorize", "publish"):
            with self.subTest(phase=phase), self.assertRaisesRegex(ValueError, "open work"):
                self.execute(phase)
        self.assertEqual(self.events, [])
        self.ms["open_issues"] = 0
        self.execute("authorize")
        self.assertEqual(self.events, ["deploy"])
        self.assertEqual(self.ms["state"], "open")

    def test_public_notes_and_separate_owner_closure(self):
        self.execute()
        self.assertEqual(self.events, ["create", "upload", "live", "edit", "download", "download", "download", "live"])
        self.assertEqual(self.ms["state"], "open")
        notes = self.meta["body"]
        for item in ("/issues/81", "## Deferred\n- [#91]", "/issues/91", "/actions/runs/15/artifacts/39",
                     f"/commits/{self.sha}/statuses", *self.pins.values(), self.archive_digest, self.digest,
                     "receipt `43`", release.STATUS):
            self.assertIn(item, notes)
        for asset in self.meta["assets"]:
            self.assertIn(asset["digest"].removeprefix("sha256:"), notes)
        for private in ("private.invalid", "0123456789abcdef", "heads/main"):
            self.assertNotIn(private, notes)
        self.execute("close")
        self.assertEqual(self.events[-4:], ["live", "description", "live", "state"])
        self.assertEqual(self.ms["state"], "closed")
        self.assertTrue(self.ms["description"].startswith("Original plan\n\n"))
        self.assertEqual(self.ms["description"].count(self.url), 1)

    def test_hold_wrong_owner_version_receipt_or_replay_never_closes(self):
        self.execute()
        for change in (dict(decision="hold"), dict(decision="rollback"), dict(version="v0.5.0"),
                       dict(receipt="42"), dict(attempt="2")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.execute("close", **change)
        with patch.dict(self.owner, id=1), self.assertRaisesRegex(ValueError, "owner"):
            self.execute("close")
        with patch.dict(self.rows[0], state="failure"), self.assertRaisesRegex(ValueError, "live"):
            self.execute("close")
        self.assertNotIn("description", self.events)
        self.assertEqual(self.ms["state"], "open")

    def test_live_is_rechecked_before_publication(self):
        self.live = "v0.5.0"
        with self.assertRaisesRegex(ValueError, "Live deployment"):
            self.execute()
        self.assertTrue(self.meta["draft"])
        self.assertNotIn("edit", self.events)
        self.assertEqual(self.ms["state"], "open")

    def test_conflicting_draft_is_never_published_or_duplicated(self):
        self.plan.pop("deferred")
        self.failure = "upload"
        with self.assertRaises(OSError):
            self.execute()
        self.assertIn("## Deferred\nNone recorded.", self.meta["body"])
        self.failure = None
        self.meta["body"] += "\nhttps://private.invalid"
        with self.assertRaisesRegex(ValueError, "notes"):
            self.execute()
        self.assertEqual(self.events, ["create", "upload"])
        self.assertTrue(self.meta["draft"])
        self.assertEqual(self.ms["state"], "open")

    def test_scope_is_rechecked_after_upload(self):
        self.failure = "scope"
        with self.assertRaisesRegex(ValueError, "open work"):
            self.execute()
        self.assertTrue(self.meta["draft"])
        self.assertNotIn("edit", self.events)
        self.assertEqual(self.ms["state"], "open")

    def test_rejects_archive_or_component_mismatch_before_creating_notes(self):
        self.bundle += b"altered"
        with self.assertRaisesRegex(ValueError, "archive digest"):
            self.execute()
        self.bundle = self.bundle[:-7]
        self.pins["frontend"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "revisions"):
            self.execute()
        self.assertIsNone(self.meta)

    def test_partial_upload_lost_publication_response_and_close_retry_are_idempotent(self):
        for failure in ("upload", "edit"):
            self.failure = failure
            with self.assertRaises(OSError):
                self.execute()
            self.assertEqual(self.ms["state"], "open")
        self.failure = None
        self.execute()
        self.assertEqual(self.events.count("download"), 3)
        self.assertEqual(self.events[-1], "live")
        self.failure = "close"
        with self.assertRaises(OSError):
            self.execute("close")
        self.assertEqual(self.ms["state"], "open")
        self.failure = None
        self.execute("close")
        self.assertEqual(self.ms["state"], "closed")
        self.assertEqual(self.events.count("create"), 1)
        self.assertEqual(self.events.count("edit"), 1)
        self.assertEqual(len(self.uploads), 3)
        self.assertEqual(self.events.count("description"), 1)
        self.assertEqual(self.ms["description"].count(self.url), 1)

    def test_tampered_tag_notes_url_or_bytes_block_closure(self):
        self.execute()
        for change in (dict(body="unverified"), dict(html_url="https://private.invalid"), dict(draft=True),
                       dict(prerelease=True), dict(assets=self.meta["assets"][:-1])):
            with self.subTest(change=change), patch.dict(self.meta, change), self.assertRaises(ValueError):
                self.execute("close")
        with patch.object(self, "target", "f" * 40), self.assertRaisesRegex(ValueError, "tag"):
            self.execute("close")
        for key in self.uploads.copy():
            with patch.dict(self.uploads, {key: b"altered"}), self.assertRaisesRegex(ValueError, "bytes"):
                self.execute("close")
        self.assertNotIn("description", self.events)
        self.assertEqual(self.ms["state"], "open")

    def test_missing_url_readback_and_rollback_after_recording_block_closure(self):
        self.execute()
        self.failure = "record"
        with self.assertRaisesRegex(ValueError, "URL"):
            self.execute("close")
        self.failure = "rollback"
        with self.assertRaisesRegex(ValueError, "Live deployment"):
            self.execute("close")
        self.assertNotIn("state", self.events)
        self.assertEqual(self.ms["state"], "open")
