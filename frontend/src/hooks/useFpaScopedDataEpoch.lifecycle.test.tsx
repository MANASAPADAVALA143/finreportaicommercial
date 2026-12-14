/**
 * @vitest-environment jsdom
 * Mounts the real useFpaScopedDataEpoch hook and verifies lifecycle behaviour.
 */
import React, { useEffect, useState } from 'react';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useFpaScopedDataEpoch } from './useFpaScopedDataEpoch';
import {
  __setActiveFpaScopeForTests,
  fpaScopeKey,
  getActiveFpaScope,
  type FpaScopeIdentity,
} from '../utils/fpaScopedStorage';

const SCOPE_A: FpaScopeIdentity = {
  workspaceId: 'ws-a',
  companyId: 'co-a',
  userId: 'user-a',
};
const SCOPE_B: FpaScopeIdentity = {
  workspaceId: 'ws-a',
  companyId: 'co-b',
  userId: 'user-a',
};

const KEY_A = fpaScopeKey(SCOPE_A)!;
const KEY_B = fpaScopeKey(SCOPE_B)!;

type MockScopeState = {
  scope: FpaScopeIdentity | null;
  ready: boolean;
  deniedReason: string | null;
};

let mockScopeState: MockScopeState = {
  scope: SCOPE_A,
  ready: true,
  deniedReason: null,
};

vi.mock('../context/FpaScopeContext', async () => {
  const ReactActual = await import('react');
  return {
    useFpaScope: () => mockScopeState,
    FpaScopeProvider: ({ children }: { children: React.ReactNode }) =>
      ReactActual.createElement(ReactActual.Fragment, null, children),
  };
});

function setMockScope(next: Partial<MockScopeState> & { scope?: FpaScopeIdentity | null }) {
  mockScopeState = {
    scope: next.scope !== undefined ? next.scope : mockScopeState.scope,
    ready: next.ready ?? mockScopeState.ready,
    deniedReason: next.deniedReason ?? mockScopeState.deniedReason,
  };
  if (mockScopeState.ready) {
    __setActiveFpaScopeForTests(mockScopeState.scope);
  }
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

beforeEach(() => {
  setMockScope({ scope: SCOPE_A, ready: true, deniedReason: null });
});

describe('useFpaScopedDataEpoch React lifecycle', () => {
  it('loads initial company data once the scope is ready', async () => {
    const reload = vi.fn();
    const clear = vi.fn();

    function Probe() {
      useFpaScopedDataEpoch({ clear, reload });
      return <div data-testid="mounted">ok</div>;
    }

    render(<Probe />);
    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    expect(reload.mock.calls[0][0]).toBe(KEY_A);
    expect(clear).toHaveBeenCalled();
    expect(screen.getByTestId('mounted')).toBeTruthy();
  });

  it('clears then reloads when company A switches to company B', async () => {
    const events: string[] = [];
    const clear = vi.fn(() => events.push('clear'));
    const reload = vi.fn((key: string) => {
      events.push(`reload:${key}`);
    });

    function Probe() {
      useFpaScopedDataEpoch({ clear, reload });
      return null;
    }

    const { rerender } = render(<Probe />);
    await waitFor(() => expect(reload).toHaveBeenCalledWith(KEY_A, expect.any(Function)));

    events.length = 0;
    setMockScope({ scope: SCOPE_B, ready: true });
    rerender(<Probe />);

    await waitFor(() => expect(events).toEqual(['clear', `reload:${KEY_B}`]));
    expect(clear).toHaveBeenCalled();
  });

  it('clears and does not reload when scope becomes null (logout)', async () => {
    const reload = vi.fn();
    const clear = vi.fn();

    function Probe() {
      useFpaScopedDataEpoch({ clear, reload });
      return null;
    }

    const { rerender } = render(<Probe />);
    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));

    reload.mockClear();
    clear.mockClear();
    setMockScope({ scope: null, ready: true, deniedReason: 'Not authenticated' });
    __setActiveFpaScopeForTests(null);
    rerender(<Probe />);

    await waitFor(() => expect(clear).toHaveBeenCalledTimes(1));
    expect(reload).not.toHaveBeenCalled();
    expect(getActiveFpaScope()).toBeNull();
  });

  it('ignores a delayed company A response after company B becomes active', async () => {
    let resolveA: (() => void) | undefined;
    const delayA = new Promise<void>((resolve) => {
      resolveA = resolve;
    });

    const applied: string[] = [];

    function Probe() {
      const { isCurrent, scopeKey } = useFpaScopedDataEpoch({
        clear: () => {
          applied.push('clear');
        },
        reload: async (key, stillCurrent) => {
          if (key === KEY_A) {
            await delayA;
            if (!stillCurrent(key)) return;
            applied.push(`apply:${key}`);
            return;
          }
          if (!stillCurrent(key)) return;
          applied.push(`apply:${key}`);
        },
      });

      useEffect(() => {
        // Mirror page-level GL-style effect that depends on stable isCurrent.
        if (!scopeKey) return;
        const requestKey = scopeKey;
        void (async () => {
          if (requestKey === KEY_A) await delayA;
          if (!isCurrent(requestKey)) return;
          applied.push(`page:${requestKey}`);
        })();
      }, [scopeKey, isCurrent]);

      return null;
    }

    const { rerender } = render(<Probe />);
    // Switch to B before A completes.
    setMockScope({ scope: SCOPE_B, ready: true });
    rerender(<Probe />);

    await act(async () => {
      resolveA?.();
      await delayA;
    });

    await waitFor(() => {
      expect(applied.filter((e) => e.startsWith('apply:'))).toEqual([`apply:${KEY_B}`]);
    });
    expect(applied).not.toContain(`apply:${KEY_A}`);
    expect(applied).not.toContain(`page:${KEY_A}`);
    expect(applied).toContain(`page:${KEY_B}`);
  });

  it('does not re-fetch when unrelated state changes because isCurrent is stable', async () => {
    const glFetch = vi.fn().mockResolvedValue({ has_data: true });

    function Probe() {
      const [tick, setTick] = useState(0);
      const { scopeKey, isCurrent } = useFpaScopedDataEpoch({
        clear: () => undefined,
        reload: () => undefined,
      });

      useEffect(() => {
        if (!scopeKey) return;
        const requestKey = scopeKey;
        void glFetch(requestKey).then(() => {
          if (!isCurrent(requestKey)) return;
        });
      }, [scopeKey, isCurrent]);

      return (
        <button type="button" data-testid="bump" onClick={() => setTick((t) => t + 1)}>
          {tick}
        </button>
      );
    }

    render(<Probe />);
    await waitFor(() => expect(glFetch).toHaveBeenCalledTimes(1));

    act(() => {
      screen.getByTestId('bump').click();
      screen.getByTestId('bump').click();
      screen.getByTestId('bump').click();
    });

    expect(glFetch).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('bump').textContent).toBe('3');
  });
});
