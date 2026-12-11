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

async function scenario(name: 'normal' | 'no-settings' | 'loss-limit') {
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
