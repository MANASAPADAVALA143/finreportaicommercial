import { describe, expect, it } from 'vitest';
import { fpaScopeKey } from './useFpaScopedDataEpoch';

describe('fpaScopeKey', () => {
  it('builds a stable workspace|company|user key', () => {
    expect(
      fpaScopeKey({ workspaceId: 'ws-a', companyId: 'co-a', userId: 'user-a' }),
    ).toBe('ws-a|co-a|user-a');
  });

  it('returns null when any identity part is missing', () => {
    expect(fpaScopeKey(null)).toBeNull();
    expect(fpaScopeKey({ workspaceId: 'ws', companyId: '', userId: 'u' })).toBeNull();
  });
});
