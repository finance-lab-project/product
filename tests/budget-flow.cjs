const assert = require('node:assert/strict');
const {test} = require('node:test');
const {join} = require('node:path');
const {chromium} = require('playwright-core');

test('the packaged Budget preserves income edits and separates missing from zero category carryover', async t => {
    const browser = await chromium.launch({executablePath: process.env.CHROME_BIN});
    t.after(() => browser.close());
    const route = '/budget-app/index.html?month=2027-03&lang=en';
    async function signIn(user, password) {
        const ctx = await browser.newContext({baseURL: 'http://127.0.0.1:8080'});
        const page = await ctx.newPage();
        await page.goto(route);
        await page.locator('#username').fill(user);
        await page.locator('#password').fill(password);
        await Promise.all([page.waitForURL(/\/months\/2027-03/), page.locator('form[action="/login"] button').click()]);
        await page.goto(route);
        return page;
    }
    async function assertIncome(page, amount, language = 'en') {
        const output = page.getByTestId('actual-income');
        await output.waitFor();
        assert.equal(await output.innerText(), new Intl.NumberFormat(language, {style:'currency', currency:'RUB'}).format(amount));
    }
    async function assertGroceries(page, owner, language) {
        const card = page.getByRole('region', {name: 'Groceries', exact: true});
        await card.waitFor();
        const labels = language === 'ru'
            ? ['План', 'Потрачено', 'Остаток за месяц', 'Входящий остаток', 'Доступно с учётом переноса']
            : ['Planned', 'Spent', 'Monthly remainder', 'Incoming carryover', 'Available including carryover'];
        assert.deepEqual(await card.locator('dt').allTextContents(), labels);
        const unknown = language === 'ru' ? 'Неизвестно' : 'Unknown';
        const money = new Intl.NumberFormat(language, {style: 'currency', currency: 'RUB'});
        const amounts = [18000, 16500, 1500, owner === 'owner-a' ? null : 0, owner === 'owner-a' ? null : 1500];
        assert.deepEqual(await card.locator('dd').allTextContents(),
            amounts.map(amount => amount === null ? unknown : money.format(amount)));
        const explanation = language === 'ru'
            ? 'Входящий остаток неизвестен, поэтому доступную сумму рассчитать нельзя.'
            : 'The incoming balance is unknown, so availability cannot be calculated.';
        assert.equal(await card.getByText(explanation, {exact: true}).count(), owner === 'owner-a' ? 1 : 0);
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
        if (process.env.BUDGET_EVIDENCE_DIR) {
            await card.screenshot({path: join(process.env.BUDGET_EVIDENCE_DIR, owner + '-' + language + '.png')});
        }
    }
    const first = await signIn('owner-a', process.env.BUDGET_OWNER_A_PASSWORD);
    await first.setViewportSize({width: 1440, height: 900});
    await assertIncome(first, 50000);
    await assertGroceries(first, 'owner-a', 'en');
    await first.getByRole('button', {name: /Русский/}).click();
    await assertGroceries(first, 'owner-a', 'ru');
    await first.getByRole('button', {name: /English/}).click();
    await first.getByRole('button', {name: 'Edit month'}).click();
    await first.locator('#income').waitFor();
    assert.equal(await first.locator('html').getAttribute('lang'), 'en');
    await first.locator('#income').fill('50123');
    await first.locator('button[form="month-form"]').click();
    await first.locator('#save-success').waitFor();
    await first.goto(route);
    await assertIncome(first, 50123);
    await first.reload();
    await assertIncome(first, 50123);
    const other = await signIn('owner-b', process.env.BUDGET_OWNER_B_PASSWORD);
    await assertIncome(other, 50000);
    await other.setViewportSize({width: 390, height: 844});
    await assertGroceries(other, 'owner-b', 'en');
    await other.getByRole('button', {name: /Русский/}).click();
    await other.getByRole('heading', {name: 'Фактический доход'}).waitFor();
    await assertIncome(other, 50000, 'ru');
    await assertGroceries(other, 'owner-b', 'ru');
    await other.reload();
    await other.getByRole('button', {name: 'Редактировать месяц'}).click();
    await other.locator('#income').waitFor();
    assert.equal(await other.locator('html').getAttribute('lang'), 'ru');
});
