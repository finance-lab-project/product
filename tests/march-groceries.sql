-- Loaded only by scripts/verify-budget, after demo initialization in its disposable SQLite database.
INSERT INTO category (code, name, display_order) VALUES ('groceries', 'Groceries', 100);
INSERT INTO category_month (owner, period, category, plan, actual, revision) VALUES
    ('owner-a', '2027-03', 'groceries', 18000, 16500, 1),
    ('owner-b', '2027-03', 'groceries', 18000, 16500, 1),
    ('owner-b', '2027-02', 'groceries',   800,   800, 1);
