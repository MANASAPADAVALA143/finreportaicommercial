import { clearFpaSessionIdentity } from './fpaScopedStorage';

/** In-memory token mirror — AuthContext updates this on every session change. */
let memoryAccessToken: string | null = null;

export function setMemoryAccessToken(token: string | null): void {
  memoryAccessToken = token;
}

function supabaseAccessToken(): string | null {
  if (typeof localStorage === 'undefined') return null;
  try {
    const key = Object.keys(localStorage).find(
      (k) => k.startsWith('sb-') && k.endsWith('-auth-token'),
    );
    if (!key) return null;
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as {
      access_token?: string;
      session?: { access_token?: string };
      currentSession?: { access_token?: string };
    };
    return (
      parsed.access_token
      ?? parsed.session?.access_token
      ?? parsed.currentSession?.access_token
      ?? null
    );
  } catch {
    return null;
  }
}

/** JWT for ProductRoleMiddleware — memory first, then persisted stores. */
export function getStoredAccessToken(): string | null {
  if (memoryAccessToken) return memoryAccessToken;
  return (
    localStorage.getItem('token')
    ?? localStorage.getItem('accessToken')
    ?? localStorage.getItem('access_token')
    ?? supabaseAccessToken()
  );
}

const REFRESH_KEY = 'finreport_refresh_token';

/**
 * Wipe only the RBAC backend's own session state. Does NOT touch the
 * separate Supabase Auth session (sb-*-auth-token): that session is needed
 * for direct-to-database RLS checks and must survive an RBAC token refresh
 * failure or a 401 from an unrelated RBAC API call — it is only cleared on
 * an explicit user logout, via clearAllAuthStorage below.
 */
export function clearRbacAuthStorage(): void {
  memoryAccessToken = null;
  if (typeof sessionStorage !== 'undefined') {
    sessionStorage.removeItem(REFRESH_KEY);
  }
  // M02.1 D02: clear FP&A session identity without deleting financial records.
  clearFpaSessionIdentity();
  if (typeof localStorage === 'undefined') return;
  localStorage.removeItem('token');
  localStorage.removeItem('user');
  localStorage.removeItem('accessToken');
  localStorage.removeItem('access_token');
  localStorage.removeItem('finreportai_market_user_set');
}

/** Wipe all client-side auth state (RBAC + Supabase). Use only on explicit logout. */
export function clearAllAuthStorage(): void {
  clearRbacAuthStorage();
  if (typeof localStorage === 'undefined') return;
  for (const key of Object.keys(localStorage)) {
    if (key.startsWith('sb-') && key.endsWith('-auth-token')) {
      localStorage.removeItem(key);
    }
  }
}
