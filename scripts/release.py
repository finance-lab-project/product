"""Authorize deployment and publish the exact product artifact attested by private release operations."""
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

def evidence(sha, stamp, phase):
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{REPO}/commits/{sha}/statuses?per_page=100"))
    rows = {}
    for page in pages:
        for row in page:
            rows.setdefault(row["context"], row)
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

def extract(archive, folder):
    limits = {"finance-lab.jar": 256 * 1024 * 1024, "SHA256SUMS": 1024, "components.txt": 8192}
    with zipfile.ZipFile(archive) as bundle:
        require(sorted(bundle.namelist()) == sorted(limits), "Unexpected product archive members")
        for info in bundle.infolist():
            require(0 < info.file_size <= limits[info.filename], "Unexpected product member size")
            with bundle.open(info) as source, (folder / info.filename).open("xb") as target:
                shutil.copyfileobj(source, target)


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
    page = subprocess.check_output(["curl", "--fail", "--silent", "--show-error", "--max-time", "20",
                                    "--max-filesize", "2000000", "https://finance-lab-project.com/status/"])
    status = LiveStatus()
    status.feed(page.decode("utf-8"))
    require(len(status.times) == 1 and "Available" in status.values and status.values[-1] == tag
            and f"https://github.com/{REPO}/releases/tag/{tag}" in status.links, "Live deployment differs")
    observed = datetime.fromisoformat(status.times[0].replace("Z", "+00:00"))
    require(timedelta() <= datetime.now(timezone.utc) - observed < timedelta(minutes=3), "Live observation is stale")


def publish(sha, tag, run, aid, digest, stamp):
    plan = scope.gate(tag, sha)
    existing = [r for page in json.loads(gh("api","--paginate","--slurp",f"repos/{REPO}/releases?per_page=100"))
                for r in page if r["tag_name"] == tag]
    require(len(existing) <= 1 and tag_target(tag) in (None, sha), "Existing release tag differs")
    name = "finance-lab-" + tag[1:] + ".jar"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        archive = folder / "product.zip"
        with archive.open("xb") as output:
            subprocess.run(["gh", "api", f"repos/{REPO}/actions/artifacts/{aid}/zip"], stdout=output, check=True)
        extract(archive, folder)
        jar = folder / "finance-lab.jar"
        with jar.open("rb") as stream:
            require(hashlib.file_digest(stream,"sha256").hexdigest() == digest, "Tested binary digest differs")
        require((folder/"SHA256SUMS").read_text().split() == [digest, "finance-lab.jar"], "Invalid build checksum")
        jar.rename(folder/name)
        checksum = folder/(name+".sha256")
        checksum.write_text(f"{digest}  {name}\n")
        files = [folder/name, checksum, folder/"components.txt"]
        expected = {p.name: "sha256:"+hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        uploaded = {}
        if existing:
            release = existing[0]
            require(not release["prerelease"] and (release["target_commitish"] == sha or tag_target(tag) == sha),
                    "Conflicting release target")
            uploaded = {a["name"]: a["digest"] for a in release["assets"]}
            require(all(name in expected and digest == expected[name] for name, digest in uploaded.items()),
                    "Existing assets differ from the tested files")
            if not release["draft"]:
                require(tag_target(tag) == sha and all(expected.get(a["name"]) == a["digest"] for a in release["assets"])
                        and len(release["assets"]) == len(expected), "Published release bytes differ")
                return
        else:
            notes = (f"Milestone https://github.com/{REPO}/milestone/{plan['milestone']}\n"
                     + "\n".join(f"- https://github.com/{REPO}/issues/{n}" for n in plan["issues"])
                     + f"\n\nVerified integration https://github.com/{REPO}/actions/runs/{run}")
            gh("release","create",tag,"--draft","--repo",REPO,"--target",sha,"--title",tag,
               "--notes",notes)
        missing = [str(p) for p in files if p.name not in uploaded]
        if missing:
            gh("release", "upload", tag, "--repo", REPO, *missing)
        drafts = [r for page in json.loads(gh("api", "--paginate", "--slurp", f"repos/{REPO}/releases?per_page=100"))
                  for r in page if r["tag_name"] == tag]
        require(len(drafts) == 1, "Expected a single candidate release")
        meta = api("releases/" + str(drafts[0]["id"]))
        require(meta["draft"] and {a["name"]:a["digest"] for a in meta["assets"]} == expected,
                "Draft assets differ from the tested artifact")
        verify_live(tag)
        evidence(sha,stamp,"publish")
        require(tag_target(tag) in (None,sha), "Tag moved before publication")
        require(scope.gate(tag, sha) == plan, "Scope changed during publication")
        gh("release","edit",tag,"--repo",REPO,"--draft=false","--target",sha)
        require(tag_target(tag) == sha, "Published tag differs")

def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    sha, stamp = event["sha"], event["description"]
    match = STAMP.fullmatch(stamp)
    require(event["sender"]["login"] == ATTESTOR and event["sender"]["id"] == ATTESTOR_ID and event["sender"]["type"] == "Bot" and
            re.fullmatch(r"[a-f0-9]{40}", sha) and match and event["state"] == "success", "Invalid evidence event")
    tag, run, aid, digest, _ = match.groups()
    require(tuple(map(int,tag[1:].split("."))) > (0,5,0), "Legacy release tag")
    phase = sys.argv[1]
    require(event["context"] == CONTEXT + {"authorize":"recovery","publish":"live"}[phase], "Unexpected status")
    artifact(sha,run,aid)
    evidence(sha,stamp,phase)
    if phase == "authorize":
        require(tag_target(tag) in (None, sha), "Existing product tag points elsewhere")
        scope.gate(tag, sha)
        api("statuses/"+sha,"-f","state=success","-f","context="+CONTEXT+"deploy","-f","description="+stamp)
    else:
        publish(sha,tag,run,aid,digest,stamp)

if __name__ == "__main__":
    main()
