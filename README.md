# Finance Lab product

Clone the complete product with `git clone --recurse-submodules https://github.com/finance-lab-project/product.git`. For an existing checkout, run `git submodule update --init --recursive` after pulling. Each Git link pins a component revision.

| Repository | Owns |
| --- | --- |
| [backend](https://github.com/finance-lab-project/backend) | Spring application, identity, database, Budget, Investments, FIRE and API contracts |
| [frontend](https://github.com/finance-lab-project/frontend) | React screens, typed client, interface components and translations |
| [docs](https://github.com/finance-lab-project/docs) | Product guides and architecture decisions |
| [observability](https://github.com/finance-lab-project/observability) | Metrics, dashboards, monitoring configuration and public status tooling |

## Run the synthetic Budget flow

Use JDK 25, Maven 3.9+, Node 24 and npm. Run `scripts/build` followed by `scripts/demo`. Open the printed address and sign in as `owner-a`. Open the monthly income view, edit March 2027, and return to the view to see the saved amount. The demo uses a temporary SQLite database.

The [product integration workflow](.github/workflows/product.yml) runs the same packaged JAR in Chromium, checks the edit after a page reload and checks isolation with a second owner. Its temporary database also contains a March grocery example with ₽18,000 planned and ₽16,500 spent. Both owners see ₽1,500 monthly remainder. The browser verifies unknown availability for the owner without earlier records and ₽1,500 available for the owner with a recorded zero opening balance. Four screenshots cover both owners in English and Russian on desktop or phone, in a separate evidence artifact. It retains the JAR, its SHA-256 checksum and the component revisions. To repeat the browser check locally, set `CHROME_BIN` to your Chromium executable and run `scripts/verify-budget`.

## Product backlog

Use [product issues](https://github.com/finance-lab-project/product/issues) for public work and [milestones](https://github.com/finance-lab-project/product/milestones) for planned releases. Each component owns its implementation. The private project tracks Backlog, Ready, In Progress, In Review, Blocked and Done. Use labels for component and work type. Reserve a version when the owner accepts the scope. Keep cross-release trackers outside individual milestones.

Anton selects work. Link the component PR with `Refs finance-lab-project/product#N`. A final PR may use `Closes finance-lab-project/product#N` when it delivers the entire outcome. Require passing checks and independent Codex or Copilot review on the current head. Only Anton merges and decides when to release. Keep credentials and deployment receipts private.

## Product releases

1. Review a scope file such as [v0.6.0](releases/v0.6.0.json) in the PR for the pinned product revision. Use the exact version in the milestone title, followed by an optional em dash and name. Include the milestone number and the complete list of issue numbers. Move deferrals out explicitly. Keep the milestone open.
2. Run [Check release scope](.github/workflows/readiness.yml) on main. Every issue must be completed. A cancelled issue, a changed list, a PR in the milestone or unfinished work places the candidate on hold. Check the successful main integration run, immutable archive, component revisions, review evidence and the rollback baseline.
3. Obtain a fresh production backup and independent restore. The owner dispatches the exact approved candidate in private release operations. A backup alone never grants release authority. The [product workflow](.github/workflows/release.yml) checks the attestation, artifact and current main against the reviewed scope before authorizing deployment.
4. After live verification the workflow checks scope and evidence again and publishes the tag, tested JAR, checksum and component revisions. Record the release URL and production decision, then close the milestone. If the scope or main changes, stop and revalidate. Preserve the last verified release on failure.

The [v0.5.0 release and checksum](https://github.com/finance-lab-project/backend/releases/tag/v0.5.0) belong to backend.
