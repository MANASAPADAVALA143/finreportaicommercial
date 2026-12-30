import { createClient } from '@supabase/supabase-js';

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL || 'https://placeholder.supabase.co';
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY || 'placeholder-key';

// Check if Supabase is properly configured
export const isSupabaseConfigured = !!(
  import.meta.env.VITE_SUPABASE_URL && 
  import.meta.env.VITE_SUPABASE_ANON_KEY
);

if (!isSupabaseConfigured) {
  console.warn('⚠️ Supabase not configured. Please create frontend/.env with VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY');
}

export const supabase = createClient(supabaseUrl, supabaseAnonKey, {
  auth: {
    autoRefreshToken: true,
    persistSession: true,
    detectSessionInUrl: true,
  },
});

let _activeCompanyJwtSyncInFlight: Promise<void> | null = null;
let _activeCompanyJwtSyncedId: string | null = null;

/**
 * Stamp active_company_id into the Supabase JWT (so get_effective_company_id()
 * matches RLS-protected inserts), then rotate the session so the new claim is
 * live. CompanyContext and workspaceCompanySync both need this; calling
 * supabase.auth.refreshSession() from two places at once races against
 * Supabase's refresh-token rotation -- the loser's refresh token is already
 * consumed, which gets reported as reuse and can invalidate the whole
 * session. Route every caller through here so only one refresh is in flight,
 * and skip it entirely once the JWT already carries this company id.
 */
export async function syncActiveCompanyIdToJwt(companyId: string): Promise<void> {
  if (_activeCompanyJwtSyncedId === companyId) return;
  if (_activeCompanyJwtSyncInFlight) {
    await _activeCompanyJwtSyncInFlight;
    if (_activeCompanyJwtSyncedId === companyId) return;
  }
  _activeCompanyJwtSyncInFlight = (async () => {
    try {
      await supabase.auth.updateUser({ data: { active_company_id: companyId } });
      await supabase.auth.refreshSession();
      _activeCompanyJwtSyncedId = companyId;
    } finally {
      _activeCompanyJwtSyncInFlight = null;
    }
  })();
  await _activeCompanyJwtSyncInFlight;
}
