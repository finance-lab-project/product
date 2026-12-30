const assert = require('node:assert/strict');
const {test} = require('node:test');
const {join} = require('node:path');
const {chromium} = require('playwright-core');

const routes = ['/months/2027-03', '/years/2027', '/settings', '/history/2027-02'];
const labels = {
    ru: ['Бюджет', 'Инвестиции', 'FIRE', 'Месяц', 'Итоги года', 'Настройки бюджета', 'Ввод истории за прошлые месяцы'],
    en: ['Budget', 'Investments', 'FIRE', 'Month', 'Year summary', 'Budget settings', 'Enter past months'],
};

for (const [width, height] of [[1440, 900], [390, 844]]) {
    for (const language of ['ru', 'en']) {
        test(`packaged navigation in ${language} at ${width}×${height}`, async t => {
            const browser = await chromium.launch({executablePath: process.env.CHROME_BIN});
            t.after(() => browser.close());
            const phone = width === 390;
            const page = await browser.newPage({
                baseURL: 'http://127.0.0.1:8080', viewport: {width, height}, isMobile: phone, hasTouch: true,
                locale: language, colorScheme: 'light', reducedMotion: 'reduce',
            });
            const other = language === 'ru' ? 'en' : 'ru';
            const shell = page.locator('.navigation');
            const links = shell.locator('nav a');
            let header, bounds;
            async function rememberHeader() {
                header = await shell.locator('header').elementHandle();
                bounds = await header.boundingBox();
                await page.addScriptTag({path: require.resolve('axe-core/axe.min.js')});
            }
            const activate = target => phone ? target.tap() : target.press('Enter');
            const capture = async (state, lang = language) => {
                if (process.env.BUDGET_EVIDENCE_DIR) {
                    await page.screenshot({path: join(process.env.BUDGET_EVIDENCE_DIR, `navigation-${lang}-${width}-${state}.png`)});
                }
            };
            async function check(path, index, lang = language) {
                await page.waitForURL(url => url.pathname === path);
                await page.locator('html[lang=' + lang + '] .navigation[lang=' + lang + '] [aria-current=page]').waitFor();
                assert.ok(await header.evaluate(el => el === document.querySelector('.navigation header')), path);
                assert.deepEqual(await header.boundingBox(), bounds, path);
                assert.equal(await page.locator('.navigation').count(), 1);
                assert.equal(await page.locator('aside,.product-nav,.budget-nav,.app-bar,#interface-language').count(), 0);
                assert.equal(await page.locator('main').count(), 1);
                const budget = index >= 3;
                await links.nth(index).and(shell.locator('[aria-current=page]')).waitFor();
                assert.equal(await page.locator('html').getAttribute('lang'), lang);
                assert.equal(await shell.locator('[aria-pressed=true]').textContent(), lang.toUpperCase());
                assert.deepEqual(await links.allTextContents(), budget ? labels[lang] : labels[lang].slice(0, 3));
                assert.deepEqual(await shell.locator('[aria-current=location]').allTextContents(), budget ? [labels[lang][0]] : []);
                assert.deepEqual(await shell.locator('[aria-current=page]').allTextContents(), [labels[lang][index]]);
                assert.ok(await shell.evaluate(root => document.documentElement.scrollWidth <= innerWidth &&
                    [...root.querySelectorAll('button,a')].every(el => el.offsetHeight >= 44 && el.offsetWidth >= 44 &&
                        el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight)), path);
                assert.deepEqual(await shell.evaluate(async root => (await window.axe.run(root, {
                    runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']},
                })).violations.map(v => v.id)), [], path);
            }

            await page.goto('/login');
            await page.locator('#username').fill('owner-a');
            await page.locator('#password').fill(process.env.BUDGET_OWNER_A_PASSWORD);
            await page.locator('form[action="/login"] button').click();
            await page.waitForURL('**/months/2027-03');
            await page.goto('/budget-app/index.html?month=2027-03&lang=' + language);
            await rememberHeader();
            await check('/budget-app/index.html', 3);
            await page.getByTestId('actual-income').waitFor();
            for (const label of ['RU', 'EN', ...labels[language]]) {
                await page.keyboard.press('Tab');
                const focus = page.locator(':focus-visible');
                assert.equal(await focus.textContent(), label);
                assert.ok(await focus.evaluate(el => parseFloat(getComputedStyle(el).outlineWidth) >= 2));
                if (label === labels[language][1]) {
                    assert.equal(await links.nth(0).getAttribute('aria-current'), 'location');
                    assert.equal(await links.nth(3).getAttribute('aria-current'), 'page');
                    await capture('focus');
                }
            }
            const dialog = page.locator('#unsaved-dialog[open]');
            for (const [index, path] of routes.entries()) {
                const link = links.nth(index + 3);
                if (index === 0) await link.press('Enter');
                else await activate(link);
                if (path === '/history/2027-02') await activate(dialog.locator('[value=discard]'));
                await check(path, index + 3);
                if (path === '/settings') {
                    const income = page.locator('#income');
                    await income.fill('42001');
                    await page.goBack();
                    await activate(dialog.locator('[value=stay][autofocus]'));
                    await page.waitForURL('**/settings');
                    assert.equal((await income.inputValue()).replace(/\D/g, ''), '42001');
                }
            }
            await page.reload();
            await rememberHeader();
            await check(routes[3], 6);
            await activate(links.nth(1));
            await check('/investments/2027-03', 1);
            await activate(links.nth(2));
            await check('/fire', 2);
            await page.goBack();
            await check('/investments/2027-03', 1);
            await page.goForward();
            await check('/fire', 2);
            await activate(shell.locator('button[lang=' + other + ']'));
            await check('/fire', 2, other);
            await page.reload();
            await rememberHeader();
            await activate(links.first());
            await check(routes[3], 6, other);
            assert.equal(await page.locator('#period-picker [name=month]').inputValue(), '2');
            assert.equal(await page.locator('#period-picker [name=year]').inputValue(), '2027');
            await capture('return', other);
            await activate(shell.locator('button[lang=' + language + ']'));
            await check(routes[3], 6);
            await page.reload();
            await rememberHeader();
            await check(routes[3], 6);

            await page.goto('/months/2027-01');
            await page.reload();
            await rememberHeader();
            await check('/months/2027-01', 3);
            assert.equal(await page.locator('#period-picker [name=month]').inputValue(), '1');
            await page.goto('/budget-app/index.html?month=2027-01&lang=' + other);
            await rememberHeader();
            await check('/budget-app/index.html', 3, other);
            assert.equal(await links.last().getAttribute('href'), '/history/2027-01');
            await links.nth(2).tap();
            await check('/fire', 2, other);
            await activate(links.first());
            await check('/budget-app/index.html', 3, other);
            assert.equal(await page.locator('input[type=month]').inputValue(), '2027-01');
        });
    }
}
