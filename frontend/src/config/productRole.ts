export type ProductRole =
  | 'uae_client'
  | 'uae_suite'
  | 'uae_full'
  | 'india_client'
  | 'india_full'
  | 'fpa_client'
  | 'full_access';

const ALL_PRODUCT_ROLES: ProductRole[] = [
  'uae_client',
  'uae_suite',
  'uae_full',
  'india_client',
  'india_full',
  'fpa_client',
  'full_access',
];

const BLOCKED_FOR_UAE_SUITE = [
  '/fpa',
  '/india-full',
  '/o2c',
  '/consolidation',
  '/ifrs-statement',
  '/ifrs/9',
  '/ifrs/15',
  '/ca-firm',
];

/** Path prefixes each product role may access. null = unrestricted. */
const ROLE_PATH_PREFIXES: Record<ProductRole, string[] | null> = {
  uae_client: ['/ap-invoices', '/uae-full/ar', '/gulftax', '/ifrs/16', '/uae-select', '/dashboard', '/settings'],
  uae_suite: ['/uae-select', '/uae-suite', '/ap-invoices', '/gulftax', '/ifrs/16', '/uae-full', '/uae-full/ar', '/dashboard', '/settings'],
  uae_full: ['/uae-select', '/uae-suite', '/ap-invoices', '/gulftax', '/uae-full', '/uae-accounting', '/o2c', '/company-setup', '/ifrs/16', '/dashboard', '/fpa', '/consolidation', '/settings'],
  india_client: ['/india-full', '/ap-invoices', '/fpa', '/ca-firm', '/dashboard', '/settings'],
  india_full: ['/india-full', '/ap-invoices', '/fpa', '/ca-firm', '/dashboard', '/ifrs-statement', '/settings'],
  fpa_client: ['/fpa', '/dashboard'],
  full_access: null,
};

const SETUP_PATHS = ['/company-setup', '/workspaces'];

export function isUaeProductRole(productRole: ProductRole): boolean {
  return productRole === 'uae_client' || productRole === 'uae_suite' || productRole === 'uae_full';
}

export function isIndiaProductRole(productRole: ProductRole): boolean {
  return productRole === 'india_client' || productRole === 'india_full';
}

/** Main FinReport card dashboard — separate UAE Suite, UAE Accounting, FP&A sections. */
export function uaeHubPath(): string {
  return '/dashboard';
}

export function noWorkspaceFallback(productRole: ProductRole): string {
  if (isUaeProductRole(productRole)) return uaeHubPath();
  if (productRole === 'india_client' || productRole === 'india_full') return '/dashboard';
  return '/workspaces/create';
}

/** Routes reachable before a workspace exists (module hub / setup). */
export const WORKSPACE_OPTIONAL_PREFIXES = [
  '/uae-select',
  '/uae-suite',
  '/company-setup',
  '/workspaces',
  '/unauthorized',
  '/dashboard',
  '/gulftax',
  '/ap-invoices',
  '/ifrs/16',
  '/settings',
];

export function isWorkspaceOptionalPath(pathname: string): boolean {
  return WORKSPACE_OPTIONAL_PREFIXES.some(
    (p) => pathname === p || pathname.startsWith(`${p}/`),
  ) || pathname.startsWith('/workspaces/');
}

const USER_SET_MARKET_KEY = 'finreportai_market_user_set';

/**
 * Once the user has explicitly picked a market this session (login screen
 * selector, header toggle, AP InvoiceFlow sidebar toggle — all funnel
 * through MarketContext.setMarket), role-based auto-pinning below must not
 * silently override it. Without this, a UAE-flagged account's own login
 * plumbing (or a stale company.market row synced later) could revert an
 * explicit India selection back to UAE moments after landing on the
 * dashboard, with no visible error — exactly what made toggling India feel
 * broken.
 */
export function markMarketAsUserChosen(): void {
  try {
    localStorage.setItem(USER_SET_MARKET_KEY, '1');
  } catch {
    /* ignore */
  }
}

export function isMarketUserChosen(): boolean {
  try {
    return localStorage.getItem(USER_SET_MARKET_KEY) === '1';
  } catch {
    return false;
  }
}

/** @param force — user toggle / setMarket must pass true so a prior choice can switch India↔UAE */
export function pinUaeSuiteMarket(force = false): void {
  if (!force && isMarketUserChosen()) return;
  try {
    localStorage.setItem('gnanova_suite', 'uae');
    localStorage.setItem('finreportai_ap_market', 'uae');
    window.dispatchEvent(new CustomEvent('finreportai-market-change', { detail: 'uae' }));
  } catch {
    /* ignore */
  }
}

/** Pin India suite + AP InvoiceFlow India market (GST / INR). */
export function pinIndiaSuiteMarket(force = false): void {
  if (!force && isMarketUserChosen()) return;
  try {
    localStorage.setItem('gnanova_suite', 'india');
    localStorage.setItem('finreportai_ap_market', 'india');
    window.dispatchEvent(new CustomEvent('finreportai-market-change', { detail: 'india' }));
  } catch {
    /* ignore */
  }
}

export function normalizeProductRole(value: string | null | undefined): ProductRole {
  if (value && ALL_PRODUCT_ROLES.includes(value as ProductRole)) {
    return value as ProductRole;
  }
  return 'full_access';
}

export function loginRedirectFor(productRole: ProductRole): string {
  switch (productRole) {
    case 'uae_client':
      return '/gulftax';
    case 'uae_suite':
      return '/dashboard';
    case 'uae_full':
      return '/dashboard';
    case 'india_client':
      return '/dashboard';
    case 'india_full':
      return '/dashboard';
    case 'fpa_client':
      return '/fpa';
    default:
      return '/dashboard';
  }
}

export function visibleSuiteIds(productRole: ProductRole): Array<'india' | 'uae' | 'fpa'> {
  switch (productRole) {
    case 'uae_client':
    case 'uae_suite':
    case 'uae_full':
      return ['uae'];
    case 'india_client':
      return ['india', 'fpa'];
    case 'india_full':
      return ['india', 'fpa'];
    case 'fpa_client':
      return ['fpa'];
    default:
      return ['india', 'uae', 'fpa'];
  }
}

export function isUaeFinanceSuiteOnly(productRole: ProductRole): boolean {
  return productRole === 'uae_client';
}

export function isUaeSuite(productRole: ProductRole): boolean {
  return productRole === 'uae_suite';
}

export function canAccessPath(
  productRole: ProductRole,
  pathname: string,
  internalRole?: string | null,
): boolean {
  if (pathname === '/unauthorized') return true;
  if (internalRole === 'super_admin') return true;
  if (productRole === 'full_access') return true;
  // PPKG NAV has its own per-workspace roles, enforced by the API.
  if (pathname === '/ppkg' || pathname.startsWith('/ppkg/')) return true;

  if (pathname.startsWith('/users') || pathname.startsWith('/workspaces')) {
    return internalRole === 'super_admin';
  }

  if (SETUP_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`))) {
    return true;
  }

  if (productRole === 'uae_suite') {
    if (BLOCKED_FOR_UAE_SUITE.some((p) => pathname === p || pathname.startsWith(`${p}/`))) {
      return false;
    }
    if (pathname.startsWith('/uae-full/') && !pathname.startsWith('/uae-full/ar')) {
      return false;
    }
  }

  const prefixes = ROLE_PATH_PREFIXES[productRole];
  if (!prefixes) return true;

  return prefixes.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

export function homePathForRole(productRole: ProductRole, internalRole?: string | null): string {
  if (internalRole === 'super_admin') return '/dashboard';
  return loginRedirectFor(productRole);
}

/** Filter sidebar nav entries by role — keeps sections with at least one visible item. */
export function filterNavByRole<T extends { path?: string; items?: Array<{ path: string }> }>(
  entries: T[],
  productRole: ProductRole,
  internalRole?: string | null,
): T[] {
  return entries
    .map((entry) => {
      if ('items' in entry && entry.items) {
        const items = entry.items.filter((item) => canAccessPath(productRole, item.path, internalRole));
        return items.length ? { ...entry, items } : null;
      }
      if ('path' in entry && entry.path) {
        return canAccessPath(productRole, entry.path, internalRole) ? entry : null;
      }
      return entry;
    })
    .filter((e): e is T => e !== null);
}
