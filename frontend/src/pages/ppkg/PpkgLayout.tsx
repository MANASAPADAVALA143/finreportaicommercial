import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { useMemo } from 'react';
import { useAuth } from '../../context/AuthContext';
import { useWorkspace } from '../../context/WorkspaceContext';
import { Me, Member, ppkgApi } from './api';
import { ErrorNote, useLoad } from './shared';

const TABS = [
  { to: 'funds', label: 'Funds & periods' },
  { to: 'processing', label: 'NAV processing' },
  { to: 'review', label: 'Review & approval' },
  { to: 'mappings', label: 'TB mappings' },
  { to: 'overview', label: 'Fund overview' },
  { to: 'reconciliation', label: 'Exceptions' },
  { to: 'documents', label: 'Documents' },
  { to: 'history', label: 'History' },
];

export default function PpkgLayout() {
  const { accessToken } = useAuth();
  const { activeWorkspace } = useWorkspace();
  const { search } = useLocation();
  const workspaceId = activeWorkspace?.id ?? '';
  const api = useMemo(() => ppkgApi(workspaceId, accessToken), [workspaceId, accessToken]);
  const me = useLoad(workspaceId ? () => api.get<Me>('/me') : null, workspaceId);
  const allowed = !!(me.data && (me.data.role || me.data.is_owner));
  const members = useLoad(allowed ? () => api.get<Member[]>('/members') : null, `${workspaceId}:${allowed}`);

  return (
    <div className="min-h-screen bg-gray-50 text-gray-900">
      <div className="border-b border-gray-200 bg-white px-6 py-4">
        <h1 className="text-lg font-semibold">PPKG — NAV Management</h1>
        <p className="text-xs text-gray-500 mb-3">
          {activeWorkspace?.name ?? 'No workspace selected'}
          {me.data ? ` · ${me.data.role ?? (me.data.is_owner ? 'Workspace owner (no PPKG role)' : 'No PPKG role')}` : ''}
        </p>
        <nav className="flex flex-wrap gap-1">
          {TABS.map((t) => (
            <NavLink key={t.to} to={{ pathname: `/ppkg/${t.to}`, search }}
              className={({ isActive }) =>
                `rounded-md px-3 py-1.5 text-sm font-medium ${isActive ? 'bg-indigo-600 text-white' : 'text-gray-600 hover:bg-gray-100'}`}>
              {t.label}
            </NavLink>
          ))}
        </nav>
      </div>
      <div className="p-6 space-y-4">
        {!workspaceId && <p className="text-sm text-gray-500">Open a workspace first.</p>}
        <ErrorNote message={me.error || members.error} />
        {me.data && !allowed && (
          <p className="text-sm text-gray-600">You do not have a PPKG role in this workspace. Ask the workspace owner to give you one.</p>
        )}
        {me.data && allowed && (
          <Outlet key={workspaceId} context={{
            api,
            me: me.data,
            members: members.data ?? [],
            reloadMembers: members.reload,
            nameOf: (id: string | null) => members.data?.find((m) => m.user_id === id)?.name || (id === me.data?.user_id ? 'You' : 'Workspace owner'),
          }} />
        )}
      </div>
    </div>
  );
}
