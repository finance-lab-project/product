const assert = require('node:assert/strict');
const {test} = require('node:test');
const {chromium} = require('playwright-core');

test('a saved Budget edit survives a reload and stays scoped to its owner', async t => {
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
    const first = await signIn('owner-a', process.env.BUDGET_OWNER_A_PASSWORD);
    await assertIncome(first, 50000);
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
    await other.getByRole('button', {name: 'Русский'}).click();
    await other.getByRole('heading', {name: 'Фактический доход'}).waitFor();
    await assertIncome(other, 50000, 'ru');
    await other.reload();
    await other.getByRole('button', {name: 'Редактировать месяц'}).click();
    await other.locator('#income').waitFor();
    assert.equal(await other.locator('html').getAttribute('lang'), 'ru');
});
