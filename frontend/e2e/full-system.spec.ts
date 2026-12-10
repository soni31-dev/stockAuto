import { test, expect, Page } from '@playwright/test'

// Credentials come from the environment so they never live in the repo:
//   E2E_USERNAME=admin E2E_PASSWORD=... npx playwright test
const CREDENTIALS = {
  username: process.env.E2E_USERNAME ?? 'admin',
  password: process.env.E2E_PASSWORD ?? '',
}
if (!CREDENTIALS.password) {
  throw new Error('Set E2E_PASSWORD (and optionally E2E_USERNAME) to run the e2e tests')
}

// Helper: login and return authenticated page
async function login(page: Page) {
  await page.goto('/login')
  await page.fill('input[type="text"], input[name="username"]', CREDENTIALS.username)
  await page.fill('input[type="password"]', CREDENTIALS.password)
  await page.click('button[type="submit"]')
  // Wait for redirect to dashboard
  await page.waitForURL('/', { timeout: 10000 })
}

// ─── Section 1: Authentication ───────────────────────────────────────

test.describe('Authentication', () => {
  test('login page loads', async ({ page }) => {
    await page.goto('/login')
    await expect(page.locator('button[type="submit"]')).toBeVisible()
  })

  test('login with valid credentials redirects to dashboard', async ({ page }) => {
    await login(page)
    await expect(page).toHaveURL('/')
  })

  test('login with invalid credentials shows error', async ({ page }) => {
    await page.goto('/login')
    await page.fill('input[type="text"], input[name="username"]', 'admin')
    await page.fill('input[type="password"]', 'wrongpassword')
    await page.click('button[type="submit"]')
    await expect(page.locator('text=Invalid')).toBeVisible({ timeout: 5000 })
  })

  test('unauthenticated access redirects to login', async ({ page }) => {
    await page.goto('/config')
    await expect(page).toHaveURL(/login/)
  })
})

// ─── Section 2: Dashboard ────────────────────────────────────────────

test.describe('Dashboard', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('dashboard loads with heading', async ({ page }) => {
    await expect(page.locator('h1:has-text("Dashboard")')).toBeVisible()
  })

  test('kill switch button is visible', async ({ page }) => {
    await expect(page.locator('text=KILL SWITCH').or(page.locator('text=RESUME'))).toBeVisible()
  })

  test('upcoming events panel exists', async ({ page }) => {
    await expect(page.locator('text=Upcoming').or(page.locator('text=Events'))).toBeVisible()
  })
})

// ─── Section 3: Accounts ─────────────────────────────────────────────

test.describe('Accounts', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('accounts page loads with account cards', async ({ page }) => {
    await page.goto('/accounts')
    await expect(page.locator('text=primary').or(page.locator('text=Primary'))).toBeVisible({ timeout: 10000 })
  })

  test('primary account shows connected status', async ({ page }) => {
    await page.goto('/accounts')
    await expect(page.locator('text=connected').first()).toBeVisible({ timeout: 10000 })
  })
})

// ─── Section 4: Configuration ────────────────────────────────────────

test.describe('Configuration', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('config page loads with parameters', async ({ page }) => {
    await page.goto('/config')
    await expect(page.locator('text=Risk').first()).toBeVisible({ timeout: 10000 })
  })

  test('config has multiple tabs/categories', async ({ page }) => {
    await page.goto('/config')
    // Should have tab buttons for different categories
    await page.waitForTimeout(2000)
    const tabs = page.locator('[role="tab"], button').filter({ hasText: /Risk|Confidence|Timeframe|Indicator|Watchlist|Advanced/i })
    expect(await tabs.count()).toBeGreaterThanOrEqual(3)
  })
})

// ─── Section 5: Trade History ────────────────────────────────────────

test.describe('Trade History', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('trade history page loads', async ({ page }) => {
    await page.goto('/trades')
    await expect(page.locator('text=Trade History').first()).toBeVisible({ timeout: 10000 })
  })

  test('trade filters are present', async ({ page }) => {
    await page.goto('/trades')
    await page.waitForTimeout(2000)
    // Should have date pickers or filter inputs
    const filters = page.locator('input[type="date"], select, input[placeholder*="ymbol"]')
    expect(await filters.count()).toBeGreaterThanOrEqual(1)
  })
})

// ─── Section 6: System Status ────────────────────────────────────────

test.describe('System Status', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('system status page loads with health cards', async ({ page }) => {
    await page.goto('/status')
    await expect(page.locator('text=System Status').first()).toBeVisible({ timeout: 10000 })
  })

  test('database health card shows status', async ({ page }) => {
    await page.goto('/status')
    await expect(page.locator('text=Database').or(page.locator('text=database'))).toBeVisible({ timeout: 10000 })
  })
})

// ─── Section 7: Backtesting ──────────────────────────────────────────

test.describe('Backtesting', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('backtesting page loads with form', async ({ page }) => {
    await page.goto('/backtest')
    await expect(page.locator('input').first()).toBeVisible({ timeout: 10000 })
  })

  test('backtest form has required fields', async ({ page }) => {
    await page.goto('/backtest')
    await page.waitForTimeout(2000)
    const inputs = page.locator('input')
    expect(await inputs.count()).toBeGreaterThanOrEqual(3)
  })
})

// ─── Section 8: Paper Trading (NEW) ─────────────────────────────────

test.describe('Paper Trading', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('paper trading page loads', async ({ page }) => {
    await page.goto('/paper-trading')
    await expect(page.locator('h1:has-text("Paper Trading")')).toBeVisible({ timeout: 15000 })
  })

  test('success criteria section visible', async ({ page }) => {
    await page.goto('/paper-trading')
    await expect(page.locator('text=Success Criteria').first()).toBeVisible({ timeout: 15000 })
  })

  test('paper trading shows validation status', async ({ page }) => {
    await page.goto('/paper-trading')
    await expect(
      page.locator('text=Ready for Live').or(page.locator('text=Validation'))
    ).toBeVisible({ timeout: 15000 })
  })
})

// ─── Section 9: Capital Deployment (NEW) ─────────────────────────────

test.describe('Capital Deployment', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('capital deployment page loads', async ({ page }) => {
    await page.goto('/capital-deployment')
    await expect(page.locator('h1:has-text("Capital Deployment")')).toBeVisible({ timeout: 15000 })
  })

  test('deployment phases are displayed', async ({ page }) => {
    await page.goto('/capital-deployment')
    await expect(page.locator('text=Deployment Phases').or(page.locator('text=Paper Trading').first())).toBeVisible({ timeout: 15000 })
  })
})

// ─── Section 10: Audit Trail (NEW) ───────────────────────────────────

test.describe('Audit Trail', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('audit trail page loads', async ({ page }) => {
    await page.goto('/audit')
    await expect(page.locator('h1').first()).toBeVisible({ timeout: 15000 })
  })
})

// ─── Section 11: Watchlist (NEW) ─────────────────────────────────────

test.describe('Watchlist', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('watchlist page loads', async ({ page }) => {
    await page.goto('/watchlist')
    await expect(page.locator('h1').first()).toBeVisible({ timeout: 15000 })
  })
})

// ─── Section 12: Market Regime (NEW) ─────────────────────────────────

test.describe('Market Regime', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('market regime page loads', async ({ page }) => {
    await page.goto('/market-regime')
    await expect(page.locator('h1:has-text("Market Regime")')).toBeVisible({ timeout: 15000 })
  })

  test('shows a regime classification', async ({ page }) => {
    await page.goto('/market-regime')
    await expect(
      page.locator('text=TRENDING').or(page.locator('text=RANGING')).or(page.locator('text=VOLATILE')).or(page.locator('text=NEUTRAL')).first()
    ).toBeVisible({ timeout: 15000 })
  })
})

// ─── Section 13: FII/DII (NEW) ──────────────────────────────────────

test.describe('FII/DII', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('fii/dii page loads', async ({ page }) => {
    await page.goto('/fii-dii')
    await expect(page.locator('h1').first()).toBeVisible({ timeout: 15000 })
  })

  test('shows bias classification', async ({ page }) => {
    await page.goto('/fii-dii')
    await expect(
      page.locator('text=BULLISH').or(page.locator('text=BEARISH')).or(page.locator('text=NEUTRAL')).or(page.locator('text=CHOPPY')).first()
    ).toBeVisible({ timeout: 15000 })
  })
})

// ─── Section 14: Notifications (NEW) ─────────────────────────────────

test.describe('Notifications', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('notifications settings page loads', async ({ page }) => {
    await page.goto('/notifications')
    await expect(page.locator('h1').first()).toBeVisible({ timeout: 15000 })
  })

  test('shows telegram and discord sections', async ({ page }) => {
    await page.goto('/notifications')
    await expect(page.locator('text=Telegram').first()).toBeVisible({ timeout: 15000 })
    await expect(page.locator('text=Discord').first()).toBeVisible({ timeout: 15000 })
  })
})

// ─── Section 15: ORB Ranges (NEW) ────────────────────────────────────

test.describe('ORB Ranges', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('orb ranges page loads', async ({ page }) => {
    await page.goto('/orb-ranges')
    await expect(page.locator('h1:has-text("ORB")')).toBeVisible({ timeout: 15000 })
  })
})

// ─── Section 16: Navigation ──────────────────────────────────────────

test.describe('Navigation', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('main nav links work', async ({ page }) => {
    // Test each main nav link
    const links = [
      { text: 'Dashboard', url: '/' },
      { text: 'Accounts', url: '/accounts' },
      { text: 'Configuration', url: '/config' },
      { text: 'Trade History', url: '/trades' },
      { text: 'System Status', url: '/status' },
      { text: 'Backtesting', url: '/backtest' },
    ]

    for (const link of links) {
      await page.goto('/')
      const navLink = page.locator(`nav a, header a`).filter({ hasText: link.text }).first()
      if (await navLink.isVisible()) {
        await navLink.click()
        await page.waitForTimeout(1000)
        await expect(page).toHaveURL(new RegExp(link.url.replace('/', '\\/')))
      }
    }
  })
})

// ─── Section 17: Kill Switch E2E ─────────────────────────────────────

test.describe('Kill Switch', () => {
  test.beforeEach(async ({ page }) => { await login(page) })

  test('kill switch button exists and is clickable', async ({ page }) => {
    // Just verify the kill switch or resume button is present and interactive
    const killOrResume = page.locator('button').filter({ hasText: /KILL SWITCH|RESUME/i }).first()
    await expect(killOrResume).toBeVisible({ timeout: 10000 })
    await expect(killOrResume).toBeEnabled()
  })
})

// ─── Section 18: API Health Behind Auth ──────────────────────────────

test.describe('API Responses', () => {
  test('health endpoint returns 200 without auth', async ({ request }) => {
    const res = await request.get('/health')
    expect(res.status()).toBe(200)
    const body = await res.json()
    expect(body.status).toBe('ok')
  })

  test('authenticated API call works', async ({ request }) => {
    // Login to get token
    const loginRes = await request.post('/api/v1/auth/token', {
      data: { username: CREDENTIALS.username, password: CREDENTIALS.password },
    })
    expect(loginRes.status()).toBe(200)
    const { access_token } = await loginRes.json()
    expect(access_token).toBeTruthy()

    // Use token to fetch config
    const configRes = await request.get('/api/v1/config', {
      headers: { Authorization: `Bearer ${access_token}` },
    })
    expect(configRes.status()).toBe(200)
  })

  test('new endpoints return 401 not 404', async ({ request }) => {
    const endpoints = [
      '/api/v1/watchlist',
      '/api/v1/fii-dii',
      '/api/v1/market-regime',
      '/api/v1/trading-schedule',
      '/api/v1/notifications/config',
    ]
    for (const ep of endpoints) {
      const res = await request.get(ep)
      expect(res.status(), `${ep} should be 401 not ${res.status()}`).toBe(401)
    }
  })
})
