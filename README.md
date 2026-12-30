# Finance Lab product

Clone the complete product with `git clone --recurse-submodules https://github.com/finance-lab-project/product.git`. For an existing checkout, run `git submodule update --init --recursive` after pulling. Each Git link pins a component revision.

| Repository | Owns |
| --- | --- |
| [backend](https://github.com/finance-lab-project/backend) | Spring application, identity, database, Budget, Investments, FIRE and API contracts |
| [frontend](https://github.com/finance-lab-project/frontend) | React screens, typed client, interface components and translations |
| [docs](https://github.com/finance-lab-project/docs) | Product guides and architecture decisions |
| [observability](https://github.com/finance-lab-project/observability) | Metrics, dashboards, monitoring configuration and public status tooling |

## Run the synthetic Budget flow

Use JDK 25, Maven 3.9+, Node 24, npm, OpenSSL and Chrome. Set `CHROME_BIN` to the browser executable if needed. Run `scripts/build` followed by `scripts/demo`. Open the printed address and sign in as `owner-a`. Open the monthly income view, edit March 2027, and return to the view to see the saved amount. The demo uses a temporary SQLite database.

The [product integration workflow](.github/workflows/product.yml) runs the same packaged JAR in Chromium, checks the edit after a page reload and checks isolation with a second owner. Its temporary database also contains a March grocery example with ₽18,000 planned and ₽16,500 spent. Both owners see ₽1,500 monthly remainder. The browser verifies unknown availability for the owner without earlier records and ₽1,500 available for the owner with a recorded zero opening balance. The screenshot artifact includes four grocery captures and the [accepted navigation flow](https://github.com/finance-lab-project/frontend/blob/7c324df8ceab45449f008200730c85ac51d4985e/design/acceptance.md#shared-navigation-proposal) in English and Russian at 1440×900 and 390×844. A separate archive contains the JAR, its SHA-256 checksum and the component revisions. To repeat the browser checks locally after a build and capture the screens, run `BUDGET_EVIDENCE_DIR=build/screens scripts/verify-budget`.

## Product backlog

Follow the [contributor guide](https://finance-lab-project.github.io/docs/contribute/) for a cross-repository PR example and the [engineering handbook](https://finance-lab-project.github.io/docs/engineering/) for repository ownership and private evidence handling.

Use [product issues](https://github.com/finance-lab-project/product/issues) for public work and [milestones](https://github.com/finance-lab-project/product/milestones) for planned releases. Each component owns its implementation. The private project tracks Backlog, Ready, In Progress, In Review, Blocked and Done. Use labels for component and work type. Reserve a version when the owner accepts the scope. Keep cross-release trackers outside individual milestones.

Anton selects work. Link the component PR with `Refs finance-lab-project/product#N`. After the component merges, update the affected pins in product. A final PR may use `Closes finance-lab-project/product#N` when it delivers the entire outcome. Require passing checks and independent Codex or Copilot review on the current head. Only Anton merges and decides when to release. Keep credentials and deployment receipts private.

## Product releases

From a clean checkout, run `python3 -m unittest discover -s tests -p test_release.py` with Python 3.11+ to exercise the gates on synthetic data. With GitHub CLI read access, run `python3 scripts/scope.py v0.6.0` and `python3 scripts/scope.py v0.6.1` to check each scope against public metadata. If GitHub still counts work as open, the check requires an empty open-item list and verifies the total and every item against the reviewed scope. A passing check leaves the [owner’s hold](https://github.com/finance-lab-project/backend/issues/3) in place.

Each product commit builds one version. [releases/current](releases/current) selects the reviewed tag. `scripts/build` applies its numeric version to the temporary Maven project before testing and packaging. Archive verification checks the JAR’s `Implementation-Version`. Authorization, publication and closure require the selected tag.

Keep the current version selected through verified milestone closure. Then change `releases/current` in a separate PR for the next tag. Use that merge’s successful main build and its own verified JAR and SHA-256, even if the component pins stay the same.

1. Review a scope file such as [v0.6.0](releases/v0.6.0.json) in the PR for the pinned product revision. Use the exact version in the milestone title, followed by an optional em dash and name. Include the milestone number and the complete list of issue numbers. Move deferrals out of the milestone and list their public product issue numbers separately in the optional `deferred` array. Keep the milestone open.
2. Run [Check release scope](.github/workflows/readiness.yml) on main. Every issue must be completed. A cancelled issue, a changed list, a PR in the milestone or unfinished work places the candidate on hold. Check the successful main integration run, immutable archive, component revisions, review evidence and the rollback baseline.
3. Obtain a fresh production backup and independent restore. The owner dispatches the exact approved candidate in private release operations. A backup alone never grants release authority. The [product workflow](.github/workflows/release.yml) checks the attestation, artifact and current main against the reviewed scope before authorizing deployment.
4. After live verification the workflow checks scope and evidence again and publishes the tag, tested JAR, checksum and component revisions. The notes link the included and deferred issues, pinned commits, integration run, archive and package. They include SHA-256 checksums and the public live status ID and time. Keep private receipts and URLs out of public evidence.
5. Check the release URL, tag target, asset downloads and [signed-out status](https://finance-lab-project.com/status/). Only Anton can run [Close verified product milestone](.github/workflows/close-milestone.yml) on main. Enter the version and public live receipt number from the notes and select `close` while the evidence is fresh (one hour). The default is `hold`. Closure verifies the downloaded bytes against the integration artifact, records the approved URL in the milestone description, rechecks the release and live status, and reads back the record before closing.

On hold, rollback or failed publication, keep the milestone open. Retry publication with the same live event while valid. It resumes a matching draft or verifies the published release without duplicating notes or tags. For interrupted closure, use a fresh owner dispatch. It reuses the saved URL. If main, scope, evidence or the live version changes, stop and revalidate.

The [v0.5.0 release and checksum](https://github.com/finance-lab-project/backend/releases/tag/v0.5.0) belong to backend.
