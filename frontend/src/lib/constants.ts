export const API_BASE_URL = '/api/v1'
export const TOKEN_KEY = 'access_token'
export const APP_NAME = 'stock_Automation'
export const MAX_ACCOUNTS = 5

export const EVENT_TYPE_LABELS: Record<string, string> = {
  RBI_POLICY: 'RBI Policy',
  FO_EXPIRY: 'F&O Expiry',
  UNION_BUDGET: 'Union Budget',
  ELECTION_RESULTS: 'Election Results',
  US_FED_DECISION: 'US Fed Decision',
  EARNINGS_SEASON: 'Earnings Season',
  QUARTERLY_RESULTS: 'Quarterly Results',
  CORPORATE_ACTION: 'Corporate Action',
  CUSTOM: 'Custom',
}

export const EVENT_TYPES = [
  'RBI_POLICY',
  'FO_EXPIRY',
  'UNION_BUDGET',
  'ELECTION_RESULTS',
  'US_FED_DECISION',
  'EARNINGS_SEASON',
  'QUARTERLY_RESULTS',
  'CORPORATE_ACTION',
  'CUSTOM',
] as const

export const RISK_LEVELS = ['HIGH', 'MEDIUM', 'LOW'] as const
