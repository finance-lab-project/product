# Finance Lab product

Use the product issue and its acceptance criteria as the source of scope. Implement in the owning component. Pin reviewed, merged revisions in product. Keep the issue open until all required components are accepted. Never claim the next issue, merge a PR, approve a release or publish private evidence. Anton chooses work, merges and authorizes production. Ask for independent review from Codex or Copilot on the current head after the PR leaves draft.

Verify release policy with `python3 -m unittest discover -s tests -p test_release.py`. Preserve the separate hosted integration workflow, artifact verification, backup, live and rollback checks.
