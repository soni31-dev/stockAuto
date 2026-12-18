import { test as base, expect, type Page } from '@playwright/test'

const API = 'http://127.0.0.1:8123'
const ACCOUNT = '11111111-1111-4111-8111-111111111111'
const SHOTS = '../tests/screenshots'

// Every test fails on any console error, uncaught exception or failed API
// call, except responses it declares with allowStatus().
const test = base.extend<{ problems: { allowStatus: (...codes: number[]) => void } }>({
  problems: [
    async ({ page }, use) => {
      const found: string[] = []
      const allowed = new Set<number>()
      page.on('pageerror', (e) => found.push(`exception: ${e}`))
      page.on('console', (m) => {
        if (m.type() !== 'error') return
        const status = /status of (\d+)/.exec(m.text())
        if (status && allowed.has(Number(status[1]))) return
        found.push(`console: ${m.text()} (${m.location().url})`)
      })
      page.on('response', (r) => {
        if (r.status() >= 400 && !allowed.has(r.status())) {
          found.push(`${r.status()} ${r.request().method()} ${r.url()}`)
        }
      })
      await use({ allowStatus: (...codes) => codes.forEach((c) => allowed.add(c)) })
      expect(found, 'console errors / failed requests').toEqual([])
    },
    { auto: true },
  ],
})

async function scenario(
  name:
    | 'normal' | 'no-settings' | 'loss-limit' | 'quotes-down' | 'unknown-order' | 'no-stop'
    | 'telegram-down' | 'stops',
) {
  const res = await fetch(`${API}/__e2e/scenario/${name}`, { method: 'POST' })
  expect(res.ok, `scenario ${name}`).toBe(true)
}

async function signIn(page: Page, user = 'admin') {
  const res = await fetch(`${API}/__e2e/token/${user}`)
  const { token } = (await res.json()) as { token: string }
  await page.addInitScript((t) => localStorage.setItem('access_token', t), token)
}

test.describe('Login', () => {
  test('signs in with the right password', async ({ page }) => {
    await scenario('normal')
    await page.goto('/login')
    await page.fill('#username', 'admin')
    await page.fill('#password', 'e2e-password')
    await page.getByRole('button', { name: 'Sign In' }).click()
    await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  })

  test('refuses the wrong one', async ({ page, problems }) => {
    problems.allowStatus(401)
    await page.goto('/login')
    await page.fill('#username', 'admin')
    await page.fill('#password', 'nope')
    await page.getByRole('button', { name: 'Sign In' }).click()
    await expect(page.getByText('Invalid credentials')).toBeVisible()
  })

  test('pages need a login', async ({ page }) => {
    await page.goto('/trading-settings')
    await expect(page).toHaveURL(/login/)
  })
})

test.describe('Every page loads', () => {
  const PAGES: [path: string, title: string | RegExp][] = [
    ['/', 'Dashboard'],
    ['/accounts', /account/i],
    ['/trading-settings', 'Trading Settings'],
    ['/config', /config/i],
    ['/trades', /trade/i],
    ['/status', /system/i],
    ['/backtest', /backtest/i],
    ['/audit', /audit/i],
    ['/watchlist', /watchlist/i],
    ['/market-regime', /regime/i],
    ['/fii-dii', /fii/i],
    ['/paper-trading', 'Paper Trading'],
    ['/capital-deployment', /capital/i],
    ['/notifications', /notification/i],
    ['/orb-ranges', /orb/i],
    [`/accounts/${ACCOUNT}/config`, /config/i],
  ]

  test.beforeAll(() => scenario('normal'))

  for (const [path, title] of PAGES) {
    test(path, async ({ page }) => {
      await signIn(page)
      await page.goto(path)
      await expect(page.locator('main').getByText(title).first()).toBeVisible()
      await page.waitForTimeout(1500) // let background requests finish (or fail)
      await expect(page.getByText(/^Loading/)).toHaveCount(0)
    })
  }
})

test.describe('Trading Settings', () => {
  test.beforeEach(async ({ page }) => {
    await scenario('normal')
    await signIn(page)
    await page.goto('/trading-settings')
    await expect(page.locator('#PAPER-total_capital')).toHaveValue('30000')
  })

  const NEW_VALUES: Record<string, string> = {
    total_capital: '45000',
    max_capital_per_trade: '12000',
    min_trade_value: '2500',
    daily_loss_limit: '1500',
    max_risk_per_trade: '350',
    max_open_positions: '4',
    max_trades_per_day: '8',
    min_net_profit: '60.5',
    min_net_rr: '1.75',
    confidence_threshold: '75',
  }

  for (const [field, value] of Object.entries(NEW_VALUES)) {
    test(`${field} saves and survives a reload`, async ({ page }) => {
      await page.fill(`#PAPER-${field}`, value)
      await page.getByRole('button', { name: 'Save PAPER settings' }).click()
      await expect(page.getByText(/PAPER settings saved/)).toBeVisible()
      await page.reload()
      await expect(page.locator(`#PAPER-${field}`)).toHaveValue(value)
    })
  }

  test('partial exit at 1R is off by default, saves and survives a reload', async ({ page }) => {
    const box = page.locator('#PAPER-partial_exit_1r')
    await expect(box).not.toBeChecked()
    await expect(page.locator('#LIVE-partial_exit_1r')).not.toBeChecked()
    await box.check()
    await expect(page.getByText(/No trade can pass/)).toBeVisible() // min reward:risk is 1.5
    await page.fill('#PAPER-min_net_rr', '1.2')
    await expect(page.getByText(/No trade can pass/)).toHaveCount(0)
    await page.getByRole('button', { name: 'Save PAPER settings' }).click()
    await expect(page.getByText(/PAPER settings saved/)).toBeVisible()
    await page.reload()
    await expect(box).toBeChecked()
    await expect(page.locator('#LIVE-partial_exit_1r')).not.toBeChecked()
    await page.screenshot({ path: `${SHOTS}/partial-exit-setting.png`, fullPage: true })

    await box.uncheck()
    const saved = page.waitForResponse((r) => r.request().method() === 'PUT')
    await page.getByRole('button', { name: 'Save PAPER settings' }).click()
    await saved
    await expect(page.locator('table tbody tr').first()).toContainText('Partial exit at 1R')
    await page.reload()
    await expect(box).not.toBeChecked()
  })

  const INVALID: [field: string, value: string, message: RegExp][] = [
    ['total_capital', '', /Total capital is required/],
    ['total_capital', 'abc', /must be a number/],
    ['total_capital', '0', /must be greater than 0/],
    ['max_capital_per_trade', '30001', /no more than total capital/],
    ['min_trade_value', '10001', /no more than max capital per trade/],
    ['daily_loss_limit', '30000', /less than total capital/],
    ['max_risk_per_trade', '1001', /no more than daily loss limit/],
    ['max_open_positions', '1.5', /must be a whole number/],
    ['max_trades_per_day', '-1', /must be greater than 0/],
    ['min_net_profit', '0', /must be greater than 0/],
    ['min_net_rr', 'x', /must be a number/],
    ['confidence_threshold', '101', /between 0 and 100/],
  ]

  for (const [field, value, message] of INVALID) {
    test(`${field} = "${value}" is refused with a message`, async ({ page, problems }) => {
      problems.allowStatus(422)
      const before = await page.locator(`#PAPER-${field}`).inputValue()
      await page.fill(`#PAPER-${field}`, value)
      await page.getByRole('button', { name: 'Save PAPER settings' }).click()
      await expect(page.getByRole('alert').filter({ hasText: message })).toBeVisible()
      await expect(page.locator(`#PAPER-${field}`)).toHaveAttribute('aria-invalid', 'true')
      await page.reload()
      await expect(page.locator(`#PAPER-${field}`)).toHaveValue(before) // nothing saved
    })
  }

  const LIVE: Record<string, string> = {
    total_capital: '40000', max_capital_per_trade: '8000', min_trade_value: '1000',
    daily_loss_limit: '800', max_risk_per_trade: '200', max_open_positions: '2',
    max_trades_per_day: '5', min_net_profit: '50', min_net_rr: '1.5',
  }
  const fillLive = async (page: Page, changes = {}) => {
    for (const [f, v] of Object.entries({ ...LIVE, ...changes })) {
      await page.fill(`#LIVE-${f}`, String(v))
    }
    await page.getByRole('button', { name: 'Save LIVE settings' }).click()
  }

  test('LIVE asks for confirmation, then saves separately from PAPER', async ({ page }) => {
    await expect(page.getByText('Available in FYERS: ₹50,000.00')).toBeVisible()
    await fillLive(page)
    const confirm = page.getByRole('button', { name: 'Yes, change live settings' })
    await expect(confirm).toBeVisible()

    await page.getByRole('button', { name: 'Cancel' }).click() // backing out saves nothing
    await page.reload()
    await expect(page.locator('#LIVE-total_capital')).toHaveValue('')

    await fillLive(page)
    await confirm.click()
    await expect(page.getByText(/LIVE settings saved/)).toBeVisible()
    await page.reload()
    await expect(page.locator('#LIVE-total_capital')).toHaveValue('40000')
    await expect(page.locator('#PAPER-total_capital')).toHaveValue('30000')
  })

  test('LIVE capital cannot exceed the funds in FYERS', async ({ page, problems }) => {
    problems.allowStatus(422)
    await fillLive(page, { total_capital: 50001 })
    await page.getByRole('button', { name: 'Yes, change live settings' }).click()
    await expect(page.getByText(/more than the funds available in FYERS/)).toBeVisible()
  })

  test('a non-admin can edit PAPER but not LIVE', async ({ page }) => {
    await signIn(page, 'viewer')
    await page.reload()
    await expect(page.getByText('Only the admin user can change these.')).toBeVisible()
    await expect(page.locator('#LIVE-total_capital')).toBeDisabled()
    await expect(page.getByRole('button', { name: 'Save LIVE settings' })).toBeDisabled()
    await expect(page.locator('#PAPER-total_capital')).toBeEnabled()
  })

  test('changes appear in the history', async ({ page }) => {
    await page.fill('#PAPER-daily_loss_limit', '1200')
    await page.getByRole('button', { name: 'Save PAPER settings' }).click()
    const row = page.locator('table tbody tr').first()
    for (const cell of ['admin', 'PAPER', 'Daily loss limit', '1000.00', '1200.00']) {
      await expect(row).toContainText(cell)
    }
    await expect(page.getByText(/settings saved/)).toBeHidden({ timeout: 10_000 }) // toast gone
    await page.screenshot({ path: `${SHOTS}/trading-settings.png`, fullPage: true })
  })
})

test('Account config overrides save', async ({ page, problems }) => {
  await scenario('normal')
  await signIn(page)
  await page.goto(`/accounts/${ACCOUNT}/config`)
  const input = page.getByLabel('trailing_sl_lock_pct')
  await input.fill('55')
  await page.getByRole('button', { name: 'Save Overrides' }).click()
  await expect(page.getByText('Overrides saved')).toBeVisible()
  await page.reload()
  await expect(input).toHaveValue('55')

  problems.allowStatus(400)
  await input.fill('abc')
  await page.getByRole('button', { name: 'Save Overrides' }).click()
  await expect(page.getByText(/Not saved: Invalid value/)).toBeVisible()
})

test.describe('Missing settings', () => {
  test.beforeEach(async ({ page }) => {
    await scenario('no-settings')
    await signIn(page)
  })

  test('dashboard says why nothing will trade, and links to the fix', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByText(/No PAPER trading settings, so no new trades will open/)).toBeVisible()
    await page.screenshot({ path: `${SHOTS}/settings-missing.png` })
    await page.getByRole('link', { name: 'Set them up' }).click()
    await expect(page.getByText(/Not set up yet. No new paper trades/)).toBeVisible()
  })

  test('paper page still shows its trades', async ({ page }) => {
    await page.goto('/paper-trading')
    await expect(page.getByRole('cell', { name: 'SBIN' })).toBeVisible()
    await page.getByRole('button', { name: /Daily P&L/ }).click()
    await expect(page.getByText('Ending Balance')).toBeVisible()
  })
})

test.describe("Today's panel", () => {
  test('shows net P&L, loss limit and trades used', async ({ page }) => {
    await scenario('normal')
    await signIn(page)
    await page.goto('/')
    const panel = page.getByText('Today · sim').locator('..')
    // Gross: SBIN +50, TCS +200, INFY -100 = 150, less charges.
    await expect(panel).toContainText(/P&L after charges: ₹1[34]\d\.\d\d/)
    await expect(panel).toContainText(/Charges: ₹\d/)
    await expect(panel).toContainText('Loss limit used: ₹0.00 / ₹1,000.00')
    await expect(panel).toContainText('Trades: 3 / 10')
    await expect(panel).toContainText('Open: 1 / 3')
    await expect(page.getByText('Trading stopped for today')).toHaveCount(0)
    await page.waitForTimeout(1500)
    await page.screenshot({ path: `${SHOTS}/dashboard.png`, fullPage: true })
  })

  test('shows the loss-limit banner once it is hit', async ({ page }) => {
    await scenario('loss-limit')
    await signIn(page)
    await page.goto('/')
    await expect(page.getByText('Trading stopped for today: loss limit hit')).toBeVisible()
    await expect(page.getByText('Open:').locator('..')).toContainText('0 / 3') // squared off
    await page.waitForTimeout(1500)
    await page.screenshot({ path: `${SHOTS}/dashboard-loss-limit.png` })
  })
})

test.describe('Gross, charges and net P&L', () => {
  test.beforeEach(async ({ page }) => {
    await scenario('normal')
    await signIn(page)
  })

  test('paper: per trade and per day', async ({ page }) => {
    await page.goto('/paper-trading')
    await expect(page.getByText('Realized P&L (net)')).toBeVisible()

    await page.getByRole('button', { name: /Closed Trades/ }).click()
    for (const h of ['Gross', 'Charges', 'Net P&L']) {
      await expect(page.getByRole('columnheader', { name: h, exact: true })).toBeVisible()
    }
    // Columns: ... 8 Gross, 9 Charges, 10 Net
    const cells = await page.getByRole('row').filter({ hasText: 'TCS' }).getByRole('cell').allInnerTexts()
    expect(cells[6]).toBe('104.00') // exit price
    const [gross, charges, net] = cells.slice(8, 11).map(Number)
    expect(gross).toBe(200)
    expect(charges).toBeGreaterThan(0)
    expect(net).toBeCloseTo(gross - charges, 2)
    await page.screenshot({ path: `${SHOTS}/paper-closed-trades.png`, fullPage: true })

    await page.getByRole('button', { name: /Daily P&L/ }).click()
    for (const h of ['Gross', 'Charges', 'Net P&L']) {
      await expect(page.getByRole('columnheader', { name: h, exact: true })).toBeVisible()
    }
  })

  test('live: trade history', async ({ page }) => {
    await page.goto('/trades')
    // Each value must sit under its own header.
    const row = page.getByRole('row').filter({ hasText: 'IDEA' })
    await expect(row).toBeVisible()
    const headers = await page.getByRole('columnheader').allInnerTexts()
    const cells = await row.getByRole('cell').allInnerTexts()
    expect(cells.length).toBe(headers.length)
    const value = (header: string) => Number(cells[headers.indexOf(header)])
    expect(value('Entry')).toBe(100)
    expect(value('Exit')).toBe(104)
    expect(value('Gross')).toBe(40)
    expect(value('Charges')).toBeGreaterThan(0)
    expect(value('Net P&L')).toBeCloseTo(40 - value('Charges'), 2)

    await row.click() // details open below the row
    await expect(page.getByText('ENTRY REASONING')).toBeVisible()
    await row.click()
    await page.screenshot({ path: `${SHOTS}/trade-history.png` })
  })
})

test.describe('Live-trading toggle', () => {
  const goLive = async (page: Page) => {
    await page.goto('/')
    await page.getByRole('button', { name: 'Switch to LIVE' }).click()
    await expect(page.getByText('Enable LIVE Trading?')).toBeVisible()
  }

  test.beforeEach(() => scenario('normal'))
  test.afterEach(() => scenario('normal')) // back to paper

  test('asks first; cancelling changes nothing', async ({ page }) => {
    await signIn(page)
    await goLive(page)
    await expect(page.getByText('no live settings, so it will not trade')).toBeVisible()
    await page.screenshot({ path: `${SHOTS}/live-confirmation.png` })
    await page.getByRole('button', { name: 'Cancel' }).click()
    await expect(page.getByText('REAL MONEY')).toHaveCount(0)
  })

  test('admin can turn it on and off again', async ({ page }) => {
    await signIn(page)
    await goLive(page)
    await page.getByRole('button', { name: 'Yes, Go LIVE' }).click()
    await expect(page.getByText('REAL MONEY')).toBeVisible()
    await page.getByRole('button', { name: 'Switch to PAPER' }).click()
    await expect(page.getByText('Simulated fills only')).toBeVisible()
  })

  test('a non-admin is refused and told why', async ({ page, problems }) => {
    problems.allowStatus(403)
    await signIn(page, 'viewer')
    await goLive(page)
    await page.getByRole('button', { name: 'Yes, Go LIVE' }).click()
    await expect(page.getByText('Trading mode not changed: Admin permission required')).toBeVisible()
    await expect(page.getByText('Simulated fills only')).toBeVisible()
  })
})

test.describe('Quotes down', () => {
  test.beforeEach(async ({ page }) => {
    await scenario('quotes-down')
    await signIn(page)
  })
  test.afterAll(() => scenario('normal'))

  test('dashboard shows P&L as unknown', async ({ page }) => {
    await page.goto('/')
    const panel = page.getByText('Today · sim').locator('..')
    await expect(panel).toContainText('P&L after charges: unknown')
    await expect(panel).toContainText('Loss limit used: unknown')
    await expect(page.getByText('No live price for SBIN: P&L is unknown.')).toBeVisible()
    const row = page.getByRole('row').filter({ hasText: 'SBIN' })
    await expect(row.getByRole('cell', { name: 'unknown' })).toBeVisible()
    await page.screenshot({ path: `${SHOTS}/quotes-down.png`, fullPage: true })
  })

  test('paper page shows it as unknown too', async ({ page }) => {
    await page.goto('/paper-trading')
    const row = page.getByRole('row').filter({ hasText: 'SBIN' })
    await expect(row.getByRole('cell', { name: 'unknown' })).toBeVisible()
  })
})

test.describe('API rate limit', () => {
  test('Paper Trading refreshes every 15 seconds; two tabs stay under 100 a minute', async ({ page }) => {
    test.setTimeout(90_000)
    await scenario('normal')
    await signIn(page)
    await page.goto('/paper-trading')
    await expect(page.getByText('Realized P&L (net)')).toBeVisible()
    await page.waitForTimeout(2000)
    const seen: string[] = []
    page.on('request', (r) => {
      if (r.url().includes('/api/')) seen.push(r.url())
    })
    await page.waitForTimeout(60_000)
    const summaries = seen.filter((u) => u.includes('/paper-trading/summary')).length
    expect(summaries).toBeGreaterThanOrEqual(3)
    expect(summaries).toBeLessThanOrEqual(5)
    console.log(`Paper Trading: ${seen.length} API requests a minute`)
    expect(seen.length * 2).toBeLessThan(100)
  })

  test('HTTP 429 pauses refreshing, keeps the data, then recovers', async ({ page, problems }) => {
    test.setTimeout(60_000)
    problems.allowStatus(429)
    await scenario('normal')
    await signIn(page)
    await page.goto('/paper-trading')
    await expect(page.getByRole('cell', { name: 'SBIN' })).toBeVisible()
    await expect(page.getByText('Refresh paused')).toHaveCount(0)

    await page.route('**/api/v1/**', (route) =>
      route.fulfill({
        status: 429,
        headers: { 'Retry-After': '12' },
        json: { detail: 'Rate limit exceeded. Try again later.' },
      })
    )
    await expect(page.getByText('Refresh paused')).toBeVisible({ timeout: 10_000 })
    await expect(page.getByRole('cell', { name: 'SBIN' })).toBeVisible() // still there
    await page.waitForTimeout(500) // requests already on their way
    await page.screenshot({ path: `${SHOTS}/refresh-paused.png` })

    let during = 0
    page.on('request', (r) => {
      if (r.url().includes('/api/')) during++
    })
    await page.waitForTimeout(7_000)
    expect(during, 'requests while paused').toBe(0)

    await page.unroute('**/api/v1/**')
    await expect(page.getByText('Refresh paused')).toHaveCount(0, { timeout: 12_000 })
    await page.waitForTimeout(1500)
    expect(during).toBeGreaterThan(0) // caught up
    await expect(page.getByRole('alert')).toHaveCount(0)
  })
})

test.describe('Unconfirmed orders', () => {
  test.beforeEach(async ({ page }) => {
    await scenario('unknown-order')
    await signIn(page)
    await page.goto('/')
  })
  test.afterAll(() => scenario('normal'))

  test('an unconfirmed close clearly warns that the position has no stop-loss', async ({ page }) => {
    await page.route('**/api/v1/orders/unresolved', (route) => route.fulfill({
      status: 200,
      json: { orders: [{
        tag: 'CLOSE123',
        account_id: '11111111-1111-4111-8111-111111111111',
        symbol: 'NSE:SBIN-EQ',
        purpose: 'CLOSE',
        sent_at: new Date().toISOString(),
        quantity: 10,
        side: 'SELL',
        needs_you: true,
      }] },
    }))
    await page.reload()
    const panel = page.getByRole('region', { name: 'Unconfirmed orders' })
    await expect(panel).toContainText('SBIN · Close: SELL 10')
    await expect(panel).toContainText(/NO STOP-LOSS/i)
  })

  test('are shown, and can be resolved once FYERS has been checked', async ({ page }) => {
    const panel = page.getByRole('region', { name: 'Unconfirmed orders' })
    await expect(panel).toContainText('SBIN · Entry: BUY 10')
    // The newer one is still being looked for.
    await expect(panel).toContainText('Checking with FYERS…')
    await expect(panel.getByRole('button', { name: 'Resolve' })).toHaveCount(1)

    await panel.getByRole('button', { name: 'Resolve' }).click()
    const dialog = page.getByRole('dialog')
    const confirm = dialog.getByRole('button', { name: /I checked FYERS/ })
    await expect(confirm).toBeDisabled() // until a choice is made
    await page.screenshot({ path: `${SHOTS}/resolve-order.png` })
    await dialog.getByRole('button', { name: 'Cancel' }).click()
    await expect(panel).toContainText('SBIN')

    await panel.getByRole('button', { name: 'Resolve' }).click()
    await expect(dialog.getByLabel('What FYERS shows')).toContainText('can lag')
    await dialog.getByLabel('It did not fill').check()
    await confirm.click()
    await expect(page.getByText('SBIN order resolved')).toBeVisible()
    await expect(panel).not.toContainText('SBIN')
    await page.reload()
    await expect(panel).toContainText('TCS')
    await expect(panel).not.toContainText('SBIN')
  })

  test('a non-admin cannot resolve one', async ({ page, problems }) => {
    problems.allowStatus(403)
    await signIn(page, 'viewer')
    await page.reload()
    await page.getByRole('button', { name: 'Resolve' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('It did not fill').check()
    await dialog.getByRole('button', { name: /I checked FYERS/ }).click()
    await expect(dialog.getByRole('alert')).toContainText('Admin permission required')
  })
})

test('no unconfirmed orders, no panel', async ({ page }) => {
  await scenario('normal')
  await signIn(page)
  await page.goto('/')
  await expect(page.getByText('Today · sim')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Unconfirmed orders' })).toHaveCount(0)
})

test.describe('No stop-loss', () => {
  test.beforeEach(async ({ page }) => {
    await scenario('no-stop')
    await signIn(page)
  })
  test.afterAll(() => scenario('normal'))

  test('a red banner names it on every page', async ({ page }) => {
    const text = '⚠ SBIN has NO STOP-LOSS — unresolved order. Check FYERS and press Resolve.'
    for (const path of ['/', '/trades', '/trading-settings', '/status', '/accounts', '/paper-trading']) {
      await page.goto(path)
      await expect(page.getByRole('alert', { name: 'Positions without a stop-loss' }))
        .toContainText(text)
    }
    await page.goto('/')
    await expect(page.getByRole('alert', { name: 'Positions without a stop-loss' })).toContainText(text)
    await expect(page.getByRole('region', { name: 'Unconfirmed orders' })).toContainText('NO STOP-LOSS')
    await page.screenshot({ path: `${SHOTS}/no-stop-loss-banner.png` })
  })

  test('after Resolve it stays, until a stop-loss is placed or the position closed', async ({ page }) => {
    await page.goto('/')
    const panel = page.getByRole('region', { name: 'Unconfirmed orders' })
    await expect(panel).toContainText(/NO STOP-LOSS/)
    await panel.getByRole('button', { name: 'Resolve' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('It did not fill').check()
    await dialog.getByRole('button', { name: /I checked FYERS/ }).click()
    await expect(page.getByText('SBIN order resolved')).toBeVisible()
    const banner = page.getByRole('alert', { name: 'Positions without a stop-loss' })
    await expect(banner).toContainText('⚠ SBIN has NO STOP-LOSS. Check FYERS, then place one or close it.')

    // The separate admin action: FYERS read again, and the phrase typed.
    await banner.getByRole('button', { name: 'Close position…' }).click()
    const manual = page.getByRole('dialog')
    await expect(manual).toContainText('This sends ONE market close for 10 shares')
    const send = manual.getByRole('button', { name: 'Send the close' })
    await expect(send).toBeDisabled()
    await manual.getByLabel('Confirmation').fill('CLOSE SBIN')
    await expect(send).toBeEnabled()
    await page.screenshot({ path: `${SHOTS}/manual-close.png` })
    await manual.getByRole('button', { name: 'Cancel' }).click()   // (the mock can't trade)
  })
})

test.describe('Kill switch', () => {
  test.beforeEach(() => scenario('no-stop'))
  test.afterAll(() => scenario('normal'))

  test('stops new orders, closes nothing, and shows what is open', async ({ page }) => {
    await signIn(page)
    await page.goto('/')
    await page.getByRole('button', { name: 'KILL SWITCH' }).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toContainText('Open positions are NOT closed')
    await expect(dialog.getByLabel('Open positions')).toContainText('SBIN · LONG 10')
    await page.screenshot({ path: `${SHOTS}/kill-switch.png` })
    await dialog.getByRole('button', { name: 'Stop all new orders' }).click()
    await expect(page.getByRole('button', { name: 'RESUME', exact: true })).toBeVisible()
    // Still open: the banner still shows it.
    await expect(page.getByRole('alert', { name: 'Positions without a stop-loss' }))
      .toContainText('SBIN')
  })
})

test.describe('Going live needs Telegram', () => {
  test.afterEach(() => scenario('normal'))

  test('the test alert button says whether it arrived', async ({ page }) => {
    await scenario('normal')
    await signIn(page)
    await page.goto('/')
    await page.getByRole('button', { name: 'Switch to LIVE' }).click()
    await expect(page.getByText('Server master switch ALLOW_LIVE_TRADING: ON')).toBeVisible()
    await page.getByRole('button', { name: 'Send test alert' }).click()
    await expect(page.getByText('Test alert sent: check Telegram')).toBeVisible()
  })

  test('without it, live stays off and the user is told why', async ({ page, problems }) => {
    problems.allowStatus(409)
    await scenario('telegram-down')
    await signIn(page)
    await page.goto('/')
    await page.getByRole('button', { name: 'Switch to LIVE' }).click()
    await page.getByRole('button', { name: 'Send test alert' }).click()
    await expect(page.getByText('Test alert NOT delivered')).toBeVisible()
    await page.getByRole('button', { name: 'Yes, Go LIVE' }).click()
    await expect(page.getByText(/Trading mode not changed: The Telegram test alert could not be sent/)).toBeVisible()
    await expect(page.getByText('Simulated fills only')).toBeVisible()
  })
})

test('the live test order needs its phrase typed', async ({ page }) => {
  await scenario('normal')
  await signIn(page)
  await page.goto('/status')
  const card = page.getByLabel('Live test order')
  const run = card.getByRole('button', { name: 'Run live test order' })
  await expect(run).toBeDisabled()
  await card.getByLabel('Test order confirmation').fill('BUY 1 SBIN')
  await expect(run).toBeEnabled()
  await page.screenshot({ path: `${SHOTS}/live-test-order.png` })
})

test.describe('Stop-loss: planned price vs live at FYERS', () => {
  test.afterAll(() => scenario('normal'))

  test('one protected and one unprotected position', async ({ page }) => {
    await scenario('stops')
    await signIn(page)
    await page.goto('/')
    const row = (symbol: string) => page.getByRole('row').filter({ hasText: symbol }).first()
    const sbin = row('NSE:SBIN-EQ').getByTestId('stop-loss')
    const tcs = row('NSE:TCS-EQ').getByTestId('stop-loss')
    await expect(sbin).toContainText('Planned SL: 790.00')
    await expect(sbin).toContainText('✅ SL live at FYERS (order id O-SBIN-SL)')
    await expect(tcs).toContainText('Planned SL: 790.00')
    await expect(tcs).toContainText('❌ NO LIVE STOP-LOSS')
    await expect(tcs.getByText('❌ NO LIVE STOP-LOSS')).toHaveClass(/text-loss/)
    // The banner agrees: TCS only.
    const banner = page.getByRole('alert', { name: 'Positions without a stop-loss' })
    await expect(banner).toContainText('TCS has NO STOP-LOSS')
    await expect(banner).not.toContainText('SBIN')
    await page.screenshot({ path: `${SHOTS}/stop-loss-live-status.png` })
  })

  test('paper stops are labelled simulated, never live', async ({ page }) => {
    await scenario('normal')
    await signIn(page)
    await page.goto('/')
    const panel = page.locator('[data-slot="card"]').filter({ hasText: 'Paper Positions' })
    const paper = panel.getByTestId('stop-loss').first()
    await expect(paper).toContainText('Planned SL:')
    await expect(paper).toContainText('paper: simulated, no order at FYERS')
    await page.goto('/paper-trading')
    await expect(page.getByTestId('stop-loss').first()).toContainText('paper: simulated')
  })
})
