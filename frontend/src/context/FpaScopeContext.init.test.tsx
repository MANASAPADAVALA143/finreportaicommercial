/**
 * @vitest-environment jsdom
 * Verifies FpaScopeProvider syncs the active storage scope in useLayoutEffect
 * (commit phase) before a consumer's passive useEffect performs its initial scoped read.
 * Registry must not be mutated during render.
 */
import React, { useEffect, useLayoutEffect, useState } from 'react';
import { cleanup, render, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FpaScopeProvider } from './FpaScopeContext';
import { useFpaScopedDataEpoch } from '../hooks/useFpaScopedDataEpoch';
import {
  __setActiveFpaScopeForTests,
  fpaScopeKey,
  getActiveFpaScope,
  readFpaScopedRecord,
  writeFpaScopedRecord,
  type FpaScopeIdentity,
} from '../utils/fpaScopedStorage';

const SCOPE_A: FpaScopeIdentity = {
  workspaceId: 'ws-a',
  companyId: 'co-a',
  userId: 'user-a',
};

let authState = {
  user: { id: 'user-a' } as { id: string } | null,
  isAuthenticated: true,
};
let workspaceState = {
  activeWorkspace: { id: 'ws-a' },
  workspaces: [{ id: 'ws-a' }],
  loading: false,
};
let companyState = {
  activeCompanyId: 'co-a',
  companiesList: [{ id: 'co-a' }],
  loading: false,
};

vi.mock('./AuthContext', () => ({
  useAuth: () => authState,
}));
vi.mock('./WorkspaceContext', () => ({
  useWorkspace: () => workspaceState,
}));
vi.mock('./CompanyContext', () => ({
  useCompany: () => companyState,
}));

function memoryStorage(): Storage {
  const map = new Map<string, string>();
  return {
    get length() {
      return map.size;
    },
    clear: () => map.clear(),
    getItem: (k: string) => (map.has(k) ? map.get(k)! : null),
    setItem: (k: string, v: string) => {
      map.set(k, String(v));
    },
    removeItem: (k: string) => {
      map.delete(k);
    },
    key: (i: number) => Array.from(map.keys())[i] ?? null,
  };
}

beforeEach(() => {
  Object.defineProperty(window, 'localStorage', {
    configurable: true,
    value: memoryStorage(),
  });
  __setActiveFpaScopeForTests(null);
  authState = { user: { id: 'user-a' }, isAuthenticated: true };
  workspaceState = {
    activeWorkspace: { id: 'ws-a' },
    workspaces: [{ id: 'ws-a' }],
    loading: false,
  };
  companyState = {
    activeCompanyId: 'co-a',
    companiesList: [{ id: 'co-a' }],
    loading: false,
  };
});

afterEach(() => {
  cleanup();
  __setActiveFpaScopeForTests(null);
});

describe('FpaScopeProvider + consumer initial scope load', () => {
  it('does not mutate the registry during render', () => {
    const duringRender: Array<FpaScopeIdentity | null> = [];

    function Probe() {
      duringRender.push(getActiveFpaScope());
      return null;
    }

    render(
      <FpaScopeProvider>
        <Probe />
      </FpaScopeProvider>,
    );

    expect(duringRender[0]).toBeNull();
    expect(getActiveFpaScope()).toEqual(SCOPE_A);
  });

  it('establishes active scope in layout phase before the consumer passive scoped read', async () => {
    __setActiveFpaScopeForTests(SCOPE_A);
    writeFpaScopedRecord(
      'fpa_actual',
      { company: 'co-a', revenue: 100 },
      {
        sourceKind: 'test',
        sourceLabel: 'init-test',
        writer: 'init-test',
        mode: 'explicit',
      },
    );
    __setActiveFpaScopeForTests(null);
    expect(getActiveFpaScope()).toBeNull();

    const timeline: string[] = [];
    const observed: Array<{ registryKey: string | null; payload: unknown }> = [];

    function Consumer() {
      const [label, setLabel] = useState('pending');

      // Child layout may run before parent layout in React's layout flush, so the
      // registry can still be null here. That is expected and must not be treated
      // as a render-time sync. All layout effects finish before any passive effect.
      useLayoutEffect(() => {
        timeline.push(`child-layout:${fpaScopeKey(getActiveFpaScope()) ?? 'null'}`);
      }, []);

      useFpaScopedDataEpoch({
        clear: () => {
          timeline.push('passive-clear');
          setLabel('cleared');
        },
        reload: (key) => {
          const registry = getActiveFpaScope();
          const payload = readFpaScopedRecord('fpa_actual');
          timeline.push(`passive-reload:${fpaScopeKey(registry)}`);
          observed.push({
            registryKey: fpaScopeKey(registry),
            payload,
          });
          setLabel(payload?.company === 'co-a' ? 'loaded-a' : 'empty');
          void key;
        },
      });
      return <div data-testid="status">{label}</div>;
    }

    render(
      <FpaScopeProvider>
        <Consumer />
      </FpaScopeProvider>,
    );

    await waitFor(() => {
      expect(observed.length).toBeGreaterThanOrEqual(1);
    });

    // Layout observations happen before passive epoch work.
    expect(timeline[0].startsWith('child-layout:')).toBe(true);
    expect(timeline.indexOf('passive-clear')).toBeGreaterThan(0);
    expect(timeline.indexOf(`passive-reload:${fpaScopeKey(SCOPE_A)}`)).toBeGreaterThan(
      timeline.indexOf('passive-clear'),
    );

    // Provider useLayoutEffect has committed before the consumer passive reload.
    expect(observed[0].registryKey).toBe(fpaScopeKey(SCOPE_A));
    expect(observed[0].payload).toMatchObject({ company: 'co-a', revenue: 100 });
    expect(getActiveFpaScope()).toEqual(SCOPE_A);
  });

  it('passive child useEffect sees registry synced by provider useLayoutEffect', () => {
    const reads: Array<FpaScopeIdentity | null> = [];

    function EarlyReader() {
      useEffect(() => {
        reads.push(getActiveFpaScope());
      }, []);
      return null;
    }

    render(
      <FpaScopeProvider>
        <EarlyReader />
      </FpaScopeProvider>,
    );

    expect(reads).toEqual([SCOPE_A]);
  });

  it('clears the registry when scope becomes unready', async () => {
    const { rerender } = render(
      <FpaScopeProvider>
        <div />
      </FpaScopeProvider>,
    );
    expect(getActiveFpaScope()).toEqual(SCOPE_A);

    companyState = { ...companyState, loading: true };
    rerender(
      <FpaScopeProvider>
        <div />
      </FpaScopeProvider>,
    );

    await waitFor(() => {
      expect(getActiveFpaScope()).toBeNull();
    });
  });

  it('clears the registry on logout / null authenticated scope', async () => {
    const { rerender } = render(
      <FpaScopeProvider>
        <div />
      </FpaScopeProvider>,
    );
    expect(getActiveFpaScope()).toEqual(SCOPE_A);

    authState = { user: null, isAuthenticated: false };
    rerender(
      <FpaScopeProvider>
        <div />
      </FpaScopeProvider>,
    );

    await waitFor(() => {
      expect(getActiveFpaScope()).toBeNull();
    });
  });
});
