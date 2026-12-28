"""Authorize deployment, publish the attested artifact and verify the owner's milestone decision."""
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone

if __package__:
    from . import scope
else:
    import scope

REPO = "finance-lab-project/product"
PUBLIC = "https://github.com/" + REPO
STATUS = "https://finance-lab-project.com/status/"
OWNER_ID = 18419512
ATTESTOR = "finance-lab-product-evidence[bot]"
ATTESTOR_ID = 365426203
ACTIONS_ID = 41898282
CONTEXT = "finance-lab/"
STAMP = re.compile(r"(v[0-9]+\.[0-9]+\.[0-9]+) ([1-9]\d*) ([1-9]\d*) ([a-f0-9]{64}) ([a-f0-9]{16})")

def gh(*args, **kwargs):
    return subprocess.check_output(["gh", *args], **kwargs)

def api(path, *args):
    return json.loads(gh("api", f"repos/{REPO}/{path}", *args))

def fresh(row):
    age = datetime.now(timezone.utc) - datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
    return timedelta() <= age <= timedelta(hours=1)

def require(condition, message):
    if not condition:
        raise ValueError(message)

def statuses(sha):
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{REPO}/commits/{sha}/statuses?per_page=100"))
    rows = {}
    for page in pages:
        for row in page:
            rows.setdefault(row["context"], row)
    return rows

def evidence(rows, stamp, phase):
    phases = ["recovery"] if phase == "authorize" else ["recovery", "deploy", "live"]
    previous = None
    for name in phases:
        row = rows[CONTEXT + name]
        actor = "github-actions[bot]" if name == "deploy" else ATTESTOR
        require(row["creator"]["login"] == actor and row["creator"]["id"] == (ACTIONS_ID if name == "deploy" else ATTESTOR_ID)
                and row["creator"]["type"] == "Bot"
                and row["state"] == "success" and row["description"] == stamp and fresh(row),
                "Missing fresh, matching " + name + " evidence")
        require(previous is None or previous <= row["created_at"], "Out-of-order release evidence")
        previous = row["created_at"]
    return rows[CONTEXT + phases[-1]]

def artifact(sha, run_id, artifact_id):
    run = api("actions/runs/" + run_id)
    require(run["head_sha"] == sha and run["head_repository"]["full_name"] == REPO and
            run["head_branch"] == "main" and run["path"] == ".github/workflows/product.yml" and
            run["event"] == "push" and (run["status"], run["conclusion"]) == ("completed", "success"),
            "Expected the successful main-branch Budget workflow for this commit")
    asset = api("actions/artifacts/" + artifact_id)
    require(not asset["expired"] and asset["name"] == "product-" + sha and
            str(asset["workflow_run"]["id"]) == run_id and asset["workflow_run"]["head_sha"] == sha,
            "Artifact and tested run differ")
    return asset["digest"]

def extract(archive, folder, tag):
    limits = {"finance-lab.jar": 256 * 1024 * 1024, "SHA256SUMS": 1024, "components.txt": 8192}
    with zipfile.ZipFile(archive) as bundle:
        require(sorted(bundle.namelist()) == sorted(limits), "Unexpected product archive members")
        for info in bundle.infolist():
            require(0 < info.file_size <= limits[info.filename], "Unexpected product member size")
            with bundle.open(info) as source, (folder / info.filename).open("xb") as target:
                shutil.copyfileobj(source, target)
    with zipfile.ZipFile(folder / "finance-lab.jar") as jar:
        manifest = jar.read("META-INF/MANIFEST.MF").decode().splitlines()
    versions = [line for line in manifest if line.startswith("Implementation-Version:")]
    require(versions == ["Implementation-Version: " + tag.removeprefix("v")], "JAR version differs from release tag")


def tag_target(tag):
    matches = api("git/matching-refs/tags/" + tag)
    for ref in matches:
        if ref["ref"] == "refs/tags/" + tag:
            obj = ref["object"]
            while obj["type"] == "tag":
                obj = api("git/tags/" + obj["sha"])["object"]
            require(obj["type"] == "commit", "Unexpected tag object")
            return obj["sha"]
    return None

class LiveStatus(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()
        self.values = []
        self.times = []
        self.field = None
        self.text = ""

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.add(dict(attrs).get("href"))
        if tag in {"dd", "time"}:
            self.field, self.text = tag, ""

    def handle_data(self, data):
        if self.field:
            self.text += data

    def handle_endtag(self, tag):
        if tag == self.field:
            (self.times if tag == "time" else self.values).append(self.text.strip())
            self.field = None


def verify_live(tag):
    page = subprocess.check_output(["curl", "-q", "--fail", "--silent", "--show-error", "--max-time", "20",
                                    "--max-filesize", "2000000", STATUS])
    status = LiveStatus()
    status.feed(page.decode("utf-8"))
    require(len(status.times) == 1 and status.values and status.values[0] == "Available"
            and status.values[-1] == tag and f"{PUBLIC}/releases/tag/{tag}" in status.links, "Live deployment differs")
    observed = datetime.fromisoformat(status.times[0].replace("Z", "+00:00"))
    require(timedelta() <= datetime.now(timezone.utc) - observed < timedelta(minutes=3), "Live observation is stale")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def components(sha, manifest):
    tree = api("git/trees/" + sha)
    pins = {item["path"]: item["sha"] for item in tree["tree"] if item["mode"] == "160000"}
    require(set(pins) == {"backend", "docs", "frontend", "observability"}, "Unexpected product components")
    revisions = {}
    for line in manifest.read_text().splitlines():
        match = re.fullmatch(r" ([0-9a-f]{40}) ([a-z]+)(?: \([\w./-]+\))?", line)
        require(match and match[2] not in revisions, "Invalid component manifest")
        revisions[match[2]] = match[1]
    require(revisions == pins, "Tested revisions differ from the product commit")
    return revisions


def release_notes(plan, sha, run, aid, archive, revisions, checksums, live):
    def links(numbers):
        return "\n".join(f"- [#{n}]({PUBLIC}/issues/{n})" for n in numbers) or "None recorded."

    tag = plan["tag"]
    require(type(live["id"]) is int and live["id"] > 0, "Invalid live receipt")
    observed = datetime.fromisoformat(live["created_at"].replace("Z", "+00:00")).isoformat()
    return "\n".join([
        f"[{tag}]({PUBLIC}/tree/{tag}) at [`{sha}`]({PUBLIC}/commit/{sha})",
        f"· [Milestone {plan['milestone']}]({PUBLIC}/milestone/{plan['milestone']})",
        "", "## Included", links(plan["issues"]),
        "", "## Deferred", links(plan.get("deferred", [])),
        "", "## Components",
        *(f"- [{name}](https://github.com/finance-lab-project/{name}/commit/{pin}) `{pin}`"
          for name, pin in sorted(revisions.items())),
        "", "## Verification",
        f"- [Product integration {run}]({PUBLIC}/actions/runs/{run})",
        f"- [Tested archive {aid}]({PUBLIC}/actions/runs/{run}/artifacts/{aid}) · SHA-256 `{archive}`",
        f"- [Signed-out status]({STATUS}) · [`finance-lab/live` receipt `{live['id']}`]"
        f"(https://api.github.com/repos/{REPO}/commits/{sha}/statuses?per_page=100) at {observed}",
        "", "## Release assets · SHA-256",
        *(f"- [{name}]({PUBLIC}/releases/download/{tag}/{name}) `{digest}`" for name, digest in checksums.items()),
    ])


def check_release(meta, sha, tag, notes, checksums, *, partial=False):
    require(meta["tag_name"] == meta["name"] == tag and not meta["prerelease"]
            and (meta["body"] or "").splitlines() == notes.splitlines()
            and (meta["target_commitish"] == sha or tag_target(tag) == sha), "Conflicting release or notes")
    uploaded = {a["name"]: a["digest"] for a in meta["assets"] if a["state"] == "uploaded"}
    require(len(uploaded) == len(meta["assets"]) and (partial or len(uploaded) == len(checksums))
            and all(name in checksums and value == "sha256:" + checksums[name] for name, value in uploaded.items()),
            "Release assets differ from the tested files")
    return uploaded


def publish(sha, tag, notes, files, checksums, recheck):
    def candidates():
        pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{REPO}/releases?per_page=100"))
        return [r for page in pages for r in page if r["tag_name"] == tag]

    existing = candidates()
    require(len(existing) <= 1 and tag_target(tag) in (None, sha), "Existing release tag differs")
    if existing:
        meta = existing[0]
        uploaded = check_release(meta, sha, tag, notes, checksums, partial=meta["draft"])
        if not meta["draft"]:
            return  # The caller verifies the published bytes and live receipt on retries too.
    else:
        gh("release", "create", tag, "--draft", "--repo", REPO, "--target", sha, "--title", tag, "--notes", notes)
        uploaded = {}
    missing = [str(p) for p in files if p.name not in uploaded]
    if missing:
        gh("release", "upload", tag, "--repo", REPO, *missing)
    drafts = candidates()
    require(len(drafts) == 1, "Expected a single candidate release")
    meta = api("releases/" + str(drafts[0]["id"]))
    require(meta["draft"], "Expected a draft")
    check_release(meta, sha, tag, notes, checksums)
    recheck()
    require(tag_target(tag) in (None, sha), "Tag moved before publication")
    gh("release", "edit", tag, "--repo", REPO, "--draft=false", "--target", sha)


def published(sha, tag, notes, checksums):
    meta = api("releases/tags/" + tag)
    require(not meta["draft"] and meta["html_url"] == f"{PUBLIC}/releases/tag/{tag}"
            and tag_target(tag) == sha, "Published release or tag differs")
    check_release(meta, sha, tag, notes, checksums)
    return meta


def close_milestone(plan, url, receipt, recheck):
    path = f"milestones/{plan['milestone']}"
    record = f"Owner approved [{plan['tag']}]({url}) · live receipt `{receipt}`"
    milestone = api(path)
    require(milestone["state"] == "open", "Milestone is no longer open")
    description = milestone["description"] or ""
    if record not in description.splitlines():
        description = description + ("\n\n" if description else "") + record
        api(path, "-X", "PATCH", "-f", "description=" + description)
    recheck()
    saved = api(path)
    require(saved["state"] == "open" and saved["description"] == description, "Release URL was not recorded")
    api(path, "-X", "PATCH", "-f", "state=closed")
    closed = api(path)
    require(closed["state"] == "closed" and closed["description"] == description, "Closure was not confirmed")


def deliver(sha, stamp, rows, phase, inputs):
    match = STAMP.fullmatch(stamp)
    require(match, "Invalid release evidence")
    tag, run, aid, digest, _ = match.groups()
    require(tuple(map(int, tag[1:].split("."))) > (0, 5, 0), "Legacy release tag")
    live = evidence(rows, stamp, phase)
    if phase == "close":
        require(inputs["version"] == tag and inputs["receipt"] == str(live["id"]), "Owner selected another release")
    archive_digest = artifact(sha, run, aid)
    plan = scope.gate(tag, sha)
    if phase == "authorize":
        require(tag_target(tag) in (None, sha), "Existing product tag points elsewhere")
        api("statuses/" + sha, "-f", "state=success", "-f", "context=" + CONTEXT + "deploy", "-f", "description=" + stamp)
        return

    def recheck():
        require(scope.gate(tag, sha) == plan, "Scope changed during publication")
        require(evidence(statuses(sha), stamp, "publish")["id"] == live["id"], "Live receipt changed")
        verify_live(tag)

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        archive = folder / "product.zip"
        with archive.open("xb") as output:
            subprocess.run(["gh", "api", f"repos/{REPO}/actions/artifacts/{aid}/zip"], stdout=output, check=True)
        archive_hash = sha256(archive)
        require(archive_digest == "sha256:" + archive_hash, "Tested archive digest differs")
        extract(archive, folder, tag)
        jar = folder / "finance-lab.jar"
        require(sha256(jar) == digest, "Tested binary digest differs")
        require((folder / "SHA256SUMS").read_text().split() == [digest, "finance-lab.jar"], "Invalid build checksum")
        manifest = folder / "components.txt"
        revisions = components(sha, manifest)
        name = "finance-lab-" + tag[1:] + ".jar"
        jar = jar.rename(folder / name)
        checksum = folder / (name + ".sha256")
        checksum.write_text(f"{digest}  {name}\n")
        files = [jar, checksum, manifest]
        checksums = {name: digest, checksum.name: sha256(checksum), manifest.name: sha256(manifest)}
        notes = release_notes(plan, sha, run, aid, archive_hash, revisions, checksums, live)
        if phase == "publish":
            publish(sha, tag, notes, files, checksums, recheck)
        meta = published(sha, tag, notes, checksums)
        for asset in meta["assets"]:
            data = gh("api", f"repos/{REPO}/releases/assets/{asset['id']}", "-H", "Accept: application/octet-stream")
            require(hashlib.sha256(data).hexdigest() == checksums[asset["name"]], "Published bytes differ")
        recheck()
        if phase == "close":
            def before_close():
                require(published(sha, tag, notes, checksums)["id"] == meta["id"], "Release changed")
                recheck()

            close_milestone(plan, meta["html_url"], live["id"], before_close)


def main():
    phase = sys.argv[1]
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    sender = event["sender"]
    if phase == "close":
        require(os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch" and os.environ["GITHUB_REF"] == "refs/heads/main"
                and os.environ["GITHUB_RUN_ATTEMPT"] == "1" and sender["type"] == "User"
                and sender["id"] == OWNER_ID, "Expected a fresh owner dispatch on main")
        require(event["inputs"]["decision"] == "close", "Milestone remains open")
        sha = os.environ["GITHUB_SHA"]
    else:
        sha = event["sha"]
        require(sender["login"] == ATTESTOR and sender["id"] == ATTESTOR_ID and sender["type"] == "Bot"
                and event["state"] == "success", "Invalid evidence event")
        require(event["context"] == CONTEXT + {"authorize":"recovery","publish":"live"}[phase], "Unexpected status")
    require(re.fullmatch(r"[a-f0-9]{40}", sha), "Invalid release revision")
    rows = statuses(sha)
    stamp = rows[CONTEXT + "live"]["description"] if phase == "close" else event["description"]
    deliver(sha, stamp, rows, phase, event.get("inputs"))


if __name__ == "__main__":
    main()
