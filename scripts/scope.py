"""Compare the reviewed scope with live GitHub issues. This command never deploys."""
import json
from pathlib import Path
import re
import subprocess
import sys

REPO = "finance-lab-project/product"
ROOT = Path(__file__).resolve().parents[1] / "releases"


def read(path):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}"]))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def issue_numbers(numbers):
    return (isinstance(numbers, list) and all(type(n) is int and n > 0 for n in numbers)
            and len(set(numbers)) == len(numbers))


def load_plan(tag):
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag), "Invalid version")
    plan = json.loads((ROOT / (tag + ".json")).read_text())
    number, issues = plan["milestone"], plan["issues"]
    require(plan["tag"] == tag and type(number) is int and number > 0, "Invalid milestone binding")
    require(issues and issue_numbers(issues), "Invalid or empty scope")
    deferred = plan.get("deferred", [])
    require(issue_numbers(deferred) and set(issues).isdisjoint(deferred), "Invalid deferred issues")
    return plan


def build_tag():
    return (ROOT / "current").read_text().strip()


def review(tag):
    plan = load_plan(tag)
    number, issues = plan["milestone"], plan["issues"]
    ms = read(f"milestones/{number}")
    require(ms["number"] == number and ms["state"] == "open" and ms["title"].split(" — ")[0] == tag,
            "Expected the open milestone for this version")
    if ms["open_issues"]:
        # GitHub can still count completed issues as open in the milestone summary.
        require(read(f"issues?milestone={number}&state=open&per_page=1") == [],
                "Milestone still has open work")
    pages = json.loads(subprocess.check_output([
        "gh", "api", "--paginate", "--slurp",
        f"repos/{REPO}/issues?milestone={number}&state=all&per_page=100"]))
    records = [row for page in pages for row in page]
    require(len(records) == ms["open_issues"] + ms["closed_issues"] == len(issues)
            and {row["number"] for row in records} == set(issues), "Milestone scope changed")
    for row in records:
        require("pull_request" not in row and row["milestone"]["number"] == number
                and row["state"] == "closed" and row["state_reason"] == "completed",
                "Scope must contain completed issues only")
    require(read(f"milestones/{number}") == ms, "Milestone changed while reading")
    return plan


def gate(tag, sha):
    require(tag == build_tag(), "Release tag differs from the selected product build")
    plan = review(tag)
    require(read("git/ref/heads/main")["object"]["sha"] == sha, "Candidate is no longer product main")
    return plan


if __name__ == "__main__":
    print(json.dumps(review(sys.argv[1]), indent=2))
