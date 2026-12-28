import { useState } from 'react';
import { Octagon } from 'lucide-react';
import { agentCenterApi, type Overview } from '../../services/agentCenter.service';
import { ErrorBanner } from '../internal-audit/shared';

/** Stops every agent in every workspace. Everyone sees the state; only platform admins can change it. */
export function KillSwitchBar({ companyId, state, changed }: { companyId: string; state: Overview['kill_switch']; changed: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!state.halted && !state.can_change) return null;

  const set = async (halted: boolean) => {
    const ask = halted
      ? 'Stop all agents in every workspace? Runs in progress stop, and approved actions wait.'
      : 'Restart agents in every workspace? Schedules and events will start runs again.';
    if (!window.confirm(ask)) return;
    setBusy(true);
    setError('');
    try {
      await agentCenterApi.setKillSwitch(companyId, halted);
      changed();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The change could not be saved');
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <ErrorBanner message={error} />
      <div role="status" className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3 text-sm ${state.halted ? 'border-red-300 bg-red-50 text-red-900' : 'border-slate-200 bg-white text-slate-600'}`}>
        <span className="flex items-center gap-2">
          <Octagon className="h-4 w-4 shrink-0" />
          {state.halted
            ? `All agents are stopped${state.by_server_setting ? ' by a server setting (AGENTS_HALTED)' : state.changed_by ? ` by ${state.changed_by}` : ''}. No agent can run and approved actions wait.`
            : 'Emergency stop for every agent in every workspace.'}
        </span>
        {state.can_change && !(state.halted && state.by_server_setting) && (
          <button disabled={busy} onClick={() => void set(!state.halted)}
            className={`rounded-md px-3 py-1.5 font-medium text-white disabled:opacity-50 ${state.halted ? 'bg-slate-700 hover:bg-slate-800' : 'bg-red-700 hover:bg-red-800'}`}>
            {state.halted ? 'Restart agents' : 'Stop all agents'}
          </button>
        )}
      </div>
    </>
  );
}
