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

## Product releases

The [product release workflow](.github/workflows/release.yml) authorizes deployment after the private recovery service attests a fresh backup and independent restore for the tested root commit and artifact. Once the pilot confirms the JAR and its live checks, the workflow verifies the public status page and publishes the JAR, its SHA-256 and the four component revisions here.

The [v0.5.0 release and checksum](https://github.com/finance-lab-project/backend/releases/tag/v0.5.0) belong to backend. Production backup, independent restore and deployment receipts live in private release operations.
