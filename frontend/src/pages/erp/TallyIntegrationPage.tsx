import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import toast from "react-hot-toast";
import { erpService, ErpConnectionRow, RevisionDiff } from "../../services/erp.service";

function RevisionDiffCard({ diff }: { diff: RevisionDiff }) {
  if (!diff) {
    return (
      <div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
        First pull for this period — no prior trial balance to compare against, so no revision was created.
      </div>
    );
  }
  const hasChanges = diff.new_accounts.length || diff.removed_accounts.length || diff.changed_accounts.length;
  return (
    <div className="mt-3 rounded-lg bg-indigo-50 p-3 text-xs text-indigo-950 ring-1 ring-indigo-200">
      <p className="font-semibold">
        Linked as a revision of trial balance #{diff.revises_trial_balance_id}
        {!hasChanges && " — identical to the prior pull, no changes"}
      </p>
      {diff.new_accounts.length > 0 && (
        <p className="mt-1">
          <span className="font-medium text-amber-700">New accounts needing mapping review:</span> {diff.new_accounts.join(", ")}
        </p>
      )}
      {diff.removed_accounts.length > 0 && (
        <p className="mt-1">
          <span className="font-medium">Removed accounts:</span> {diff.removed_accounts.join(", ")}
        </p>
      )}
      {diff.changed_accounts.length > 0 && (
        <p className="mt-1">
          <span className="font-medium">Balances changed:</span> {diff.changed_accounts.join(", ")}
        </p>
      )}
      <p className="mt-1 text-indigo-800">Mappings carried forward: {diff.mappings_carried_forward.length}</p>
    </div>
  );
}

export default function TallyIntegrationPage() {
  const [host, setHost] = useState("localhost");
  const [port, setPort] = useState(9000);
  const [testResult, setTestResult] = useState<{
    connected?: boolean;
    companies?: string[];
    tally_version?: string;
    error?: string;
  } | null>(null);
  const [connectionName, setConnectionName] = useState("My Tally");
  const [companyName, setCompanyName] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [connections, setConnections] = useState<ErpConnectionRow[]>([]);
  const [logs, setLogs] = useState<Record<string, unknown>[]>([]);
  const [periodFrom, setPeriodFrom] = useState("2025-04-01");
  const [periodTo, setPeriodTo] = useState("2026-03-31");
  const [selectedConnId, setSelectedConnId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [lastDiff, setLastDiff] = useState<RevisionDiff>(null);

  const [zohoConnName, setZohoConnName] = useState("My Zoho Books org");
  const [zohoOrgId, setZohoOrgId] = useState("");
  const [zohoRefreshToken, setZohoRefreshToken] = useState("");
  const [zohoCurrency, setZohoCurrency] = useState("USD");
  const [selectedZohoConnId, setSelectedZohoConnId] = useState<number | null>(null);

  const refreshConnections = async () => {
    try {
      const { connections: c } = await erpService.getConnections();
      setConnections(c);
      const tallyConns = c.filter((x) => x.erp_type === "tally");
      const zohoConns = c.filter((x) => x.erp_type === "zoho");
      if (tallyConns.length && selectedConnId == null) setSelectedConnId(tallyConns[0].id);
      if (zohoConns.length && selectedZohoConnId == null) setSelectedZohoConnId(zohoConns[0].id);
    } catch {
      setConnections([]);
    }
  };

  const refreshLogs = async () => {
    try {
      const { logs: l } = await erpService.getSyncLogs(30);
      setLogs(l);
    } catch {
      setLogs([]);
    }
  };

  useEffect(() => {
    void refreshConnections();
    void refreshLogs();
  }, []);

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-indigo-50 to-slate-50 p-6">
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-slate-900">ERP integration — Tally</h1>
            <p className="text-sm text-slate-600">Connect Tally Prime / ERP 9 and import trial balance into IFRS.</p>
          </div>
          <div className="flex gap-2">
            <Link
              to="/ifrs-statement"
              className="rounded-lg bg-white px-3 py-2 text-sm font-medium text-slate-700 ring-1 ring-slate-200"
            >
              IFRS statements
            </Link>
            <Link to="/dashboard" className="rounded-lg bg-white px-3 py-2 text-sm font-medium text-slate-700 ring-1 ring-slate-200">
              Dashboard
            </Link>
          </div>
        </div>

        <div className="rounded-xl border bg-amber-50 p-4 text-sm text-amber-950 ring-1 ring-amber-200">
          <p className="font-semibold">Before connecting</p>
          <ol className="mt-2 list-decimal pl-5 space-y-1">
            <li>Open Tally Prime or Tally ERP 9 and load your company.</li>
            <li>Enable the XML / ODBC gateway (often port 9000 — check Tally network configuration).</li>
          </ol>
        </div>

        <section className="rounded-xl border bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">1. Test connection</h2>
          <div className="mt-3 flex flex-wrap gap-3">
            <label className="text-sm">
              Host
              <input
                className="ml-2 rounded border px-2 py-1"
                value={host}
                onChange={(e) => setHost(e.target.value)}
              />
            </label>
            <label className="text-sm">
              Port
              <input
                type="number"
                className="ml-2 w-24 rounded border px-2 py-1"
                value={port}
                onChange={(e) => setPort(Number(e.target.value))}
              />
            </label>
            <button
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  const r = await erpService.testTallyConnection(host, port);
                  setTestResult(r);
                  if (r.connected && r.companies?.length) setCompanyName(r.companies[0]);
                  toast.success(r.connected ? "Tally reachable" : "Could not connect");
                } catch (e: unknown) {
                  toast.error("Test failed");
                  setTestResult({ connected: false, error: String(e) });
                } finally {
                  setBusy(false);
                }
              }}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              Test connection
            </button>
          </div>
          {testResult && (
            <div className="mt-3 rounded-lg bg-slate-50 p-3 text-sm">
              {testResult.connected ? (
                <>
                  <p className="font-medium text-emerald-700">Connected — {testResult.tally_version}</p>
                  <ul className="mt-1 list-disc pl-5">
                    {(testResult.companies || []).map((c) => (
                      <li key={c}>{c}</li>
                    ))}
                  </ul>
                </>
              ) : (
                <p className="text-red-700">{testResult.error || "Not connected"}</p>
              )}
            </div>
          )}
        </section>

        <section className="rounded-xl border bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">2. Save connection</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className="text-sm">
              Connection name
              <input
                className="mt-1 w-full rounded border px-2 py-1"
                value={connectionName}
                onChange={(e) => setConnectionName(e.target.value)}
              />
            </label>
            <label className="text-sm">
              Tally company name (exact)
              <input
                className="mt-1 w-full rounded border px-2 py-1"
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
              />
            </label>
            <label className="text-sm">
              Default currency
              <input
                className="mt-1 w-full rounded border px-2 py-1"
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
              />
            </label>
          </div>
          <button
            disabled={busy || !companyName.trim()}
            onClick={async () => {
              setBusy(true);
              try {
                await erpService.saveTallyConnection({
                  connection_name: connectionName,
                  tally_host: host,
                  tally_port: port,
                  tally_company_name: companyName,
                  default_currency: currency,
                });
                toast.success("Connection saved");
                await refreshConnections();
              } catch (e: unknown) {
                toast.error((e as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Save failed");
              } finally {
                setBusy(false);
              }
            }}
            className="mt-4 rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
          >
            Save connection
          </button>
        </section>

        <section className="rounded-xl border bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">3. Import trial balance</h2>
          <div className="mt-3 flex flex-wrap gap-3">
            <select
              className="rounded border px-2 py-1 text-sm"
              value={selectedConnId ?? ""}
              onChange={(e) => setSelectedConnId(Number(e.target.value) || null)}
            >
              <option value="">Select saved connection</option>
              {connections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.connection_name} — {c.tally_company_name}
                </option>
              ))}
            </select>
            <input
              type="date"
              className="rounded border px-2 py-1 text-sm"
              value={periodFrom}
              onChange={(e) => setPeriodFrom(e.target.value)}
            />
            <input
              type="date"
              className="rounded border px-2 py-1 text-sm"
              value={periodTo}
              onChange={(e) => setPeriodTo(e.target.value)}
            />
            <button
              disabled={busy || !selectedConnId}
              onClick={async () => {
                if (!selectedConnId) return;
                setBusy(true);
                try {
                  const r = await erpService.importFromTally(selectedConnId, periodFrom, periodTo);
                  toast.success(`Imported ${r.lines_count} lines — TB #${r.trial_balance_id}`);
                  setLastDiff(r.revision_diff ?? null);
                  await refreshLogs();
                } catch (e: unknown) {
                  toast.error((e as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Import failed");
                } finally {
                  setBusy(false);
                }
              }}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              Import from Tally
            </button>
          </div>
          <RevisionDiffCard diff={lastDiff} />
        </section>

        <section className="rounded-xl border bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Quick import (no saved connection)</h2>
          <p className="mt-1 text-xs text-slate-500">Uses host/port and company below; creates a trial balance immediately.</p>
          <button
            disabled={busy || !companyName.trim()}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await erpService.quickImport({
                  host,
                  port,
                  company_name: companyName,
                  period_from: periodFrom,
                  period_to: periodTo,
                  currency,
                });
                toast.success(`Quick import OK — TB #${r.trial_balance_id} (${r.lines_count} lines)`);
              } catch (e: unknown) {
                toast.error((e as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Quick import failed");
              } finally {
                setBusy(false);
              }
            }}
            className="mt-3 rounded-lg bg-violet-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
          >
            Quick import
          </button>
        </section>

        <section className="rounded-xl border bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Sync history</h2>
          <div className="mt-3 overflow-x-auto text-sm">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b text-slate-500">
                  <th className="py-2 pr-2">Started</th>
                  <th className="py-2 pr-2">Company</th>
                  <th className="py-2 pr-2">Rows</th>
                  <th className="py-2 pr-2">Status</th>
                  <th className="py-2 pr-2">TB ID</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((lg) => (
                  <tr key={String(lg.id)} className="border-b border-slate-100">
                    <td className="py-2 pr-2">{String(lg.started_at ?? "")}</td>
                    <td className="py-2 pr-2">{String(lg.company_name ?? "")}</td>
                    <td className="py-2 pr-2">{String(lg.rows_imported ?? "")}</td>
                    <td className="py-2 pr-2">{String(lg.status ?? "")}</td>
                    <td className="py-2 pr-2">
                      {lg.trial_balance_id ? (
                        <Link className="text-indigo-600 underline" to="/ifrs-statement">
                          #{String(lg.trial_balance_id)}
                        </Link>
                      ) : (
                        "-"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-xl border bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Zoho Books</h2>
          <p className="mt-1 text-xs text-slate-500">
            Reuses the Zoho OAuth refresh token you already have from connecting Zoho elsewhere in this app.
          </p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className="text-sm">
              Connection name
              <input
                className="mt-1 w-full rounded border px-2 py-1"
                value={zohoConnName}
                onChange={(e) => setZohoConnName(e.target.value)}
              />
            </label>
            <label className="text-sm">
              Zoho organization ID
              <input
                className="mt-1 w-full rounded border px-2 py-1"
                value={zohoOrgId}
                onChange={(e) => setZohoOrgId(e.target.value)}
              />
            </label>
            <label className="text-sm sm:col-span-2">
              Refresh token
              <input
                type="password"
                className="mt-1 w-full rounded border px-2 py-1"
                value={zohoRefreshToken}
                onChange={(e) => setZohoRefreshToken(e.target.value)}
              />
            </label>
            <label className="text-sm">
              Default currency
              <input
                className="mt-1 w-full rounded border px-2 py-1"
                value={zohoCurrency}
                onChange={(e) => setZohoCurrency(e.target.value)}
              />
            </label>
          </div>
          <button
            disabled={busy || !zohoOrgId.trim() || !zohoRefreshToken.trim()}
            onClick={async () => {
              setBusy(true);
              try {
                await erpService.saveZohoConnection({
                  connection_name: zohoConnName,
                  zoho_organization_id: zohoOrgId,
                  zoho_refresh_token: zohoRefreshToken,
                  default_currency: zohoCurrency,
                });
                toast.success("Zoho connection saved");
                await refreshConnections();
              } catch (e: unknown) {
                toast.error((e as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Could not connect to Zoho");
              } finally {
                setBusy(false);
              }
            }}
            className="mt-4 rounded-lg bg-slate-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
          >
            Save Zoho connection
          </button>

          <div className="mt-5 flex flex-wrap gap-3 border-t pt-4">
            <select
              className="rounded border px-2 py-1 text-sm"
              value={selectedZohoConnId ?? ""}
              onChange={(e) => setSelectedZohoConnId(Number(e.target.value) || null)}
            >
              <option value="">Select saved Zoho connection</option>
              {connections
                .filter((c) => c.erp_type === "zoho")
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.connection_name}
                  </option>
                ))}
            </select>
            <button
              disabled={busy || !selectedZohoConnId}
              onClick={async () => {
                if (!selectedZohoConnId) return;
                setBusy(true);
                try {
                  const r = await erpService.importFromZoho(selectedZohoConnId, periodFrom, periodTo);
                  toast.success(`Imported ${r.lines_count} lines — TB #${r.trial_balance_id}`);
                  setLastDiff(r.revision_diff ?? null);
                  await refreshLogs();
                  await refreshConnections();
                } catch (e: unknown) {
                  const detail = (e as { response?: { status?: number; data?: { detail?: string } } })?.response;
                  if (detail?.status === 401) toast.error("Zoho token expired or revoked — reconnect this connection");
                  else if (detail?.status === 429) toast.error("Zoho rate limit reached — try again shortly");
                  else toast.error(detail?.data?.detail || "Zoho import failed");
                } finally {
                  setBusy(false);
                }
              }}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              Import from Zoho (uses the dates above)
            </button>
          </div>
        </section>

        <section className="rounded-xl border bg-white p-5 shadow-sm">
          <h2 className="text-lg font-semibold text-slate-900">Connected systems &amp; recurring sync</h2>
          <p className="mt-1 text-xs text-slate-500">
            Recurring sync is off by default for every connection. Turning it on here only affects that one
            connection — a manual "Sync now" always works regardless of this setting.
          </p>
          <div className="mt-3 overflow-x-auto text-sm">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b text-slate-500">
                  <th className="py-2 pr-2">System</th>
                  <th className="py-2 pr-2">Connection</th>
                  <th className="py-2 pr-2">Status</th>
                  <th className="py-2 pr-2">Last sync</th>
                  <th className="py-2 pr-2">Recurring sync</th>
                  <th className="py-2 pr-2">Next sync</th>
                  <th className="py-2 pr-2" />
                </tr>
              </thead>
              <tbody>
                {connections.map((c) => (
                  <tr key={c.id} className="border-b border-slate-100">
                    <td className="py-2 pr-2 capitalize">{c.erp_type}</td>
                    <td className="py-2 pr-2">{c.connection_name}</td>
                    <td className="py-2 pr-2">
                      {c.sync_in_progress ? (
                        <span className="text-indigo-600">syncing…</span>
                      ) : c.last_sync_status === "failed" ? (
                        <span className="text-red-700" title={c.last_error ?? ""}>
                          failed{c.sync_retry_count ? ` (retry ${c.sync_retry_count})` : ""}
                        </span>
                      ) : c.last_sync_status === "success" ? (
                        <span className="text-emerald-700">ok</span>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                    <td className="py-2 pr-2">{c.last_sync_at ? new Date(c.last_sync_at).toLocaleString() : "never"}</td>
                    <td className="py-2 pr-2">
                      <label className="inline-flex items-center gap-1">
                        <input
                          type="checkbox"
                          checked={c.auto_sync}
                          disabled={busy}
                          onChange={async (e) => {
                            setBusy(true);
                            try {
                              await erpService.configureSchedule(c.id, e.target.checked, c.sync_interval_minutes || 60);
                              toast.success(e.target.checked ? "Recurring sync enabled" : "Recurring sync disabled");
                              await refreshConnections();
                            } catch {
                              toast.error("Could not update schedule");
                            } finally {
                              setBusy(false);
                            }
                          }}
                        />
                        every {c.sync_interval_minutes ?? 60} min
                      </label>
                    </td>
                    <td className="py-2 pr-2">
                      {c.auto_sync && c.next_sync_at ? new Date(c.next_sync_at).toLocaleString() : "—"}
                    </td>
                    <td className="py-2 pr-2">
                      <button
                        disabled={busy || c.sync_in_progress}
                        onClick={async () => {
                          setBusy(true);
                          try {
                            const r = await erpService.syncNow(c.id);
                            if (r.status === "success") {
                              toast.success("Sync complete");
                              setLastDiff(r.revision_diff ?? null);
                            } else {
                              toast.error(r.error || "Sync failed");
                            }
                            await refreshConnections();
                            await refreshLogs();
                          } catch (e: unknown) {
                            toast.error((e as { response?: { data?: { detail?: string } } })?.response?.data?.detail || "Sync failed");
                          } finally {
                            setBusy(false);
                          }
                        }}
                        className="rounded bg-slate-800 px-2 py-1 text-xs font-semibold text-white disabled:opacity-50"
                      >
                        Sync now
                      </button>
                    </td>
                  </tr>
                ))}
                {connections.length === 0 && (
                  <tr>
                    <td colSpan={7} className="py-3 text-center text-slate-400">
                      No connections yet
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-4 text-sm text-slate-600">
          <span className="font-semibold text-slate-800">A note on sources:</span> a trial balance pulled from a
          connected system here is always a distinct, separately-tracked revision chain from one uploaded as a
          file on the{" "}
          <Link to="/ifrs-statement" className="text-indigo-600 underline">
            IFRS statements
          </Link>{" "}
          page — the two are never silently combined.
        </section>
      </div>
    </div>
  );
}
