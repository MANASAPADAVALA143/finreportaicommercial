// FP&A Suite - Landing Page with Sub-Module Cards
import { useNavigate, Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import { useEffect, useState } from 'react';
import {
  buildFpaStorageFromPlRows,
  loadFPAActual,
  loadFPABudget,
  loadFPAForecast,
  loadFPAScenarios,
  loadFpaCurrencyPreference,
  persistFpaMasterPayloads,
} from '../../utils/fpaDataLoader';
import { useAuth } from '../../context/AuthContext';
import { useFpaScope } from '../../context/FpaScopeContext';
import { listApCompanies, type ApCompany } from '../../services/apCompanies.service';
import { getActiveCompanyId } from '../../context/CompanyContext';
import { workspaceHeaders } from '../../services/workspaceService';
import { backendOrigin } from '../../utils/backendOrigin';
import { clearCurrentFpaScopeRecords, getActiveFpaScope } from '../../utils/fpaScopedStorage';
import { downloadLegacyFpaRecoveryBackup } from '../../utils/fpaLegacyRecovery';

function formatUploadApiDetail(detail: unknown): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object' && 'msg' in item) return String((item as { msg: unknown }).msg);
        try {
          return JSON.stringify(item);
        } catch {
          return String(item);
        }
      })
      .join('; ');
  }
  if (detail && typeof detail === 'object') {
    try {
      return JSON.stringify(detail);
    } catch {
      return 'Upload failed';
    }
  }
  return 'Upload failed';
}

/** Parse the simple master CSV template into PL rows for scoped module feed. */
async function parseMasterCsvToPlRows(file: File): Promise<any[]> {
  const text = await file.text();
  const lines = text
    .replace(/^\uFEFF/, '')
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length < 2) return [];
  const headers = lines[0].split(',').map((h) => h.trim().toLowerCase());
  const idx = (name: string) => headers.indexOf(name);
  const iSection = idx('section');
  const iAccount = idx('account_name') >= 0 ? idx('account_name') : idx('account');
  const iType = idx('account_type');
  const iDept = idx('department');
  const iBudget = idx('budget');
  const iActual = idx('actual');
  const iCurrency = idx('currency');
  if (iAccount < 0 || (iBudget < 0 && iActual < 0)) return [];

  const rows: any[] = [];
  for (let li = 1; li < lines.length; li += 1) {
    const cols = lines[li].split(',');
    const section = iSection >= 0 ? String(cols[iSection] || '').trim().toUpperCase() : 'PL';
    if (section && section !== 'PL') continue;
    const account_name = String(cols[iAccount] || '').trim();
    if (!account_name) continue;
    rows.push({
      account_name,
      account_type: iType >= 0 ? String(cols[iType] || '').trim() : '',
      department: iDept >= 0 ? String(cols[iDept] || '').trim() : '',
      annual_budget: iBudget >= 0 ? Number(cols[iBudget]) || 0 : 0,
      annual_actual: iActual >= 0 ? Number(cols[iActual]) || 0 : 0,
      currency: iCurrency >= 0 ? String(cols[iCurrency] || '').trim() || 'AED' : 'AED',
      monthly_budgets: [],
      monthly_actuals: [],
    });
  }
  return rows;
}
import {
  BarChart3,
  TrendingUp,
  Target,
  Layers,
  Activity,
  FileText,
  ArrowLeft,
  CheckCircle,
  Clock,
  Upload,
  Download,
  Brain,
  Grid3x3,
} from 'lucide-react';
import { MultiUploadModal } from '../../components/fpa/MultiUploadModal';

export const FPASuite = () => {
  const navigate = useNavigate();
  const { accessToken } = useAuth();
  const { scope: fpaScope, ready: fpaReady, deniedReason: fpaDeniedReason } = useFpaScope();
  const [apCompanies, setApCompanies] = useState<ApCompany[]>([]);
  const [selectedCompanyId, setSelectedCompanyId] = useState('');
  const [companiesLoading, setCompaniesLoading] = useState(true);
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [showMasterUpload, setShowMasterUpload] = useState(false);
  const [masterUploading, setMasterUploading] = useState(false);
  const [masterStatus, setMasterStatus] = useState<string | null>(null);
  const [masterFile, setMasterFile] = useState<File | null>(null);
  const [exportingWorkbook, setExportingWorkbook] = useState(false);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setCompaniesLoading(true);
      const companies = await listApCompanies(accessToken);
      if (cancelled) return;
      setApCompanies(companies);
      const stored = getActiveCompanyId();
      const match = companies.find((c) => c.id === stored);
      if (match) {
        setSelectedCompanyId(match.id);
      } else if (companies.length === 1) {
        setSelectedCompanyId(companies[0].id);
      } else {
        setSelectedCompanyId('');
      }
      setCompaniesLoading(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [accessToken]);

  const downloadMasterTemplate = () => {
    const rows = [
      'section,account_name,account_type,department,budget,actual,currency',
      'PL,Product Revenue,income,Sales,1200000,1350000,AED',
      'PL,Service Revenue,income,Services,800000,760000,AED',
      'PL,Salaries & Wages,expense,HR,950000,950000,AED',
      'PL,Marketing,expense,Marketing,400000,480000,AED',
      'PL,Office Rent,expense,Admin,300000,300000,AED',
      'PL,IT Infrastructure,expense,Technology,250000,275000,AED',
    ];
    const blob = new Blob([rows.join('\n')], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'FPA_Master_Template.csv';
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleMasterUpload = async () => {
    if (!masterFile) return;
    setMasterUploading(true);
    try {
      // 1) Always feed scoped FP&A modules from the file (M02.1 isolation path).
      //    Does not require AP company sync — uses the validated active FPA scope.
      if (!fpaReady) {
        throw new Error('FP&A scope still loading. Wait a moment and retry.');
      }
      if (!getActiveFpaScope() || !fpaScope) {
        throw new Error(
          fpaDeniedReason ||
            'FP&A scope not ready. Sign in and select an authorised company, then retry.',
        );
      }
      const plRows = await parseMasterCsvToPlRows(masterFile);
      if (!plRows.length) {
        throw new Error(
          'No PL rows found. Use columns: section (PL), account_name, budget, actual.',
        );
      }
      const built = buildFpaStorageFromPlRows(plRows, { fileName: masterFile.name });
      persistFpaMasterPayloads(built, { overwrite: true });
      setMasterStatus(`Loaded ${plRows.length} PL rows into scoped FP&A storage`);

      // 2) Best-effort server upload (needs AP company id). Never block module feed on this.
      let serverMsg = '';
      if (selectedCompanyId) {
        const form = new FormData();
        form.append('file', masterFile);
        form.append('company_id', selectedCompanyId);
        form.append('replace_existing', 'true');
        const base = backendOrigin();
        // Do NOT set Content-Type — browser must add multipart boundary.
        const headers = workspaceHeaders(accessToken);
        delete headers['Content-Type'];
        try {
          const res = await fetch(`${base}/api/fpa/upload-master`, {
            method: 'POST',
            headers,
            body: form,
            credentials: 'include',
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) {
            serverMsg = formatUploadApiDetail(data?.detail) || `Server upload failed (${res.status})`;
          } else {
            // Server stores under the AP company id. FPA scope uses the auth /
            // company-setup id (often different for register-created tenants).
            // Scoped modules were already fed from the file above — do not call
            // syncFpaMasterFromApi(selectedCompanyId) or it fails the scope guard.
            serverMsg = data.message || 'Saved on server';
          }
        } catch (serverErr: any) {
          serverMsg = serverErr?.message || 'Server upload skipped';
        }
      } else {
        serverMsg = 'No AP company selected — modules were fed from the file into scoped browser storage only.';
      }

      setShowMasterUpload(false);
      setMasterFile(null);
      alert(
        `✅ Master data ready for FP&A modules (${plRows.length} PL lines).\n\n` +
          `Scoped storage updated for the active company/user.\n` +
          (serverMsg ? `\nServer: ${serverMsg}` : ''),
      );
    } catch (e: any) {
      alert('Upload failed: ' + (e?.message || String(e)));
    } finally {
      setMasterUploading(false);
    }
  };
  const fmt = (v: number | null | undefined) => (v == null || Number.isNaN(Number(v))) ? "Unavailable" : String(v);

  const buildExportPayload = () => {
    const actual = loadFPAActual() || {};
    const budget = loadFPABudget() || {};
    const forecast = loadFPAForecast() || {};
    const scenarios = loadFPAScenarios() || {};

    const present = (value: unknown) => {
      if (value === null || value === undefined || value === '') return null;
      const n = Number(value);
      return Number.isFinite(n) ? n : null;
    };
    const revenue = present(actual.totalRevenue);
    const cogs = present(actual.costOfGoodsSold);
    const opex = present(actual.totalOperatingExpenses ?? actual.totalExpenses);
    const cash = present(actual.cashAndEquivalents);
    const budgetRevenue = present(budget.totalRevenue);
    const budgetOpex = present(budget.totalOperatingExpenses ?? budget.totalExpenses);
    const currency = actual.currency || budget.currency || loadFpaCurrencyPreference() || null;

    return {
      company: 'FPA Suite',
      period: actual.period || 'Annual total',
      currency: currency || 'currency unavailable',
      source: actual.sourceLabel || actual.sourceKind || actual.fileName || 'Uploaded data',
      variance: {
        rows: [
          { account: 'Total Revenue', budget: budgetRevenue, actual: revenue },
          { account: 'Operating Expenses', budget: budgetOpex, actual: opex },
        ],
      },
      budget: {
        departments: [],
      },
      kpi: {
        actuals: { revenue, cogs, opex, cash },
      },
      forecast: {
        monthly_actuals: Array.isArray(forecast.months) && forecast.months.length >= 2
          ? forecast.months.slice(0, 6).map((m: string, i: number) => ({
              month: m,
              revenue: present(forecast.domesticRevenue?.[i]) === null && present(forecast.exportRevenue?.[i]) === null && present(forecast.serviceRevenue?.[i]) === null
                ? null
                : (present(forecast.domesticRevenue?.[i]) ?? 0) + (present(forecast.exportRevenue?.[i]) ?? 0) + (present(forecast.serviceRevenue?.[i]) ?? 0),
              costs: null,
            }))
          : [],
      },
      scenarios: {
        base: { revenue, cogs, opex },
        adjustments: {
          optimistic_rev_pct: 8,
          pessimistic_rev_pct: -8,
          assumption: true,
          scenarios_count: Array.isArray(scenarios.scenarios) ? scenarios.scenarios.length : 0,
        },
      },
      reports: {
        variance_summary: `Revenue ${fmt(revenue)} vs budget ${fmt(budgetRevenue)}. Annual totals are not period-specific figures.`,
        kpi_summary: `Cash ${fmt(cash)} and opex ${fmt(opex)}.`,
        forecast_summary: 'Exported from stored FP&A source data. Seasonal monthly splits are not generated.',
        cash_position: cash === null ? 'Unavailable' : cash > 0 ? 'Positive' : 'Recorded cash balance',
      },
    };
  };

  const handleExportExcelAddinWorkbook = async () => {
    if (exportingWorkbook) return;
    const base = backendOrigin();
    if (!base) {
      alert('Backend API URL not configured. Set VITE_API_URL and restart frontend.');
      return;
    }

    setExportingWorkbook(true);
    try {
      const payload = buildExportPayload();
      const response = await fetch(`${base}/api/excel-addin/export`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        throw new Error(`Export failed: ${response.status}`);
      }
      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'finreportai_output.xlsx';
      a.click();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      alert(err instanceof Error ? err.message : 'Export failed.');
    } finally {
      setExportingWorkbook(false);
    }
  };

  const modules = [
    {
      id: 'variance',
      title: 'Variance Analysis',
      description: 'Budget vs Actual — AI-powered variance intelligence',
      icon: BarChart3,
      route: '/dashboard/fpa/variance-analysis',
      available: true,
      color: 'from-blue-500 to-blue-600',
      bgColor: 'bg-blue-50',
      iconColor: 'text-blue-600',
      badge: 'NEW'
    },
    {
      id: 'budget',
      title: 'Budget Management',
      description: 'Create, manage, and track annual budgets across departments',
      icon: Target,
      route: '/fpa/budget',
      available: true,
      color: 'from-green-500 to-green-600',
      bgColor: 'bg-green-50',
      iconColor: 'text-green-600'
    },
    {
      id: 'forecast',
      title: 'Forecasting',
      description: 'Rolling forecasts and predictive analytics powered by AI',
      icon: TrendingUp,
      route: '/fpa/forecast',
      available: true,
      color: 'from-purple-500 to-purple-600',
      bgColor: 'bg-purple-50',
      iconColor: 'text-purple-600'
    },
    {
      id: 'scenarios',
      title: 'Scenario Planning',
      description: 'What-if analysis and sensitivity modeling for strategic decisions',
      icon: Layers,
      route: '/fpa/scenarios',
      available: true,
      color: 'from-orange-500 to-orange-600',
      bgColor: 'bg-orange-50',
      iconColor: 'text-orange-600'
    },
    {
      id: 'kpi',
      title: 'KPI Dashboard',
      description: 'Real-time KPI tracking with automated alerts and insights',
      icon: Activity,
      route: '/fpa/kpi',
      available: true,
      color: 'from-cyan-500 to-cyan-600',
      bgColor: 'bg-cyan-50',
      iconColor: 'text-cyan-600'
    },
    {
      id: 'reports',
      title: 'Management Reports',
      description: 'Automated board packs and executive reports generation',
      icon: FileText,
      route: '/fpa/reports',
      available: true,
      color: 'from-indigo-500 to-indigo-600',
      bgColor: 'bg-indigo-50',
      iconColor: 'text-indigo-600'
    },
    {
      id: 'decision',
      title: 'CFO Decision Intelligence',
      description: 'Investment ROI, Build vs Buy, Outsource vs Internal, Capital Allocation & Risk',
      icon: Brain,
      route: '/cfo-decision',
      available: true,
      color: 'from-amber-500 to-orange-600',
      bgColor: 'bg-amber-50',
      iconColor: 'text-amber-600',
      badge: 'NEW ⭐'
    },
    {
      id: 'pvm',
      title: 'PVM Analysis',
      description: 'Price · Volume · Mix bridge with AI commentary',
      icon: BarChart3,
      route: '/fpa/pvm',
      available: true,
      color: 'from-sky-500 to-cyan-600',
      bgColor: 'bg-sky-50',
      iconColor: 'text-sky-700',
      badge: 'NEW',
    },
    {
      id: 'three-statement',
      title: '3-Statement Model',
      description: 'P&L, balance sheet, and cash flow projections',
      icon: Layers,
      route: '/fpa/three-statement',
      available: true,
      color: 'from-indigo-500 to-violet-600',
      bgColor: 'bg-indigo-50',
      iconColor: 'text-indigo-700',
      badge: 'NEW',
    },
    {
      id: 'monte-carlo',
      title: 'Monte Carlo',
      description: 'Cash path simulation with percentile bands',
      icon: Activity,
      route: '/fpa/monte-carlo',
      available: true,
      color: 'from-rose-500 to-orange-600',
      bgColor: 'bg-rose-50',
      iconColor: 'text-rose-700',
      badge: 'NEW',
    },
    {
      id: 'arr',
      title: 'ARR Dashboard',
      description: 'SaaS metrics: NRR, Rule of 40, CAC payback',
      icon: TrendingUp,
      route: '/fpa/arr-dashboard',
      available: true,
      color: 'from-emerald-500 to-teal-600',
      bgColor: 'bg-emerald-50',
      iconColor: 'text-emerald-700',
      badge: 'NEW',
    },
    {
      id: 'headcount',
      title: 'Headcount Planning',
      description: 'HC vs budget, burn, and hiring plan view',
      icon: Target,
      route: '/fpa/headcount',
      available: true,
      color: 'from-fuchsia-500 to-pink-600',
      bgColor: 'bg-fuchsia-50',
      iconColor: 'text-fuchsia-700',
      badge: 'NEW',
    },
    {
      id: 'board-pack',
      title: 'Board Pack',
      description: 'Executive HTML preview and PDF export',
      icon: FileText,
      route: '/reports/board-pack',
      available: true,
      color: 'from-slate-600 to-slate-800',
      bgColor: 'bg-slate-50',
      iconColor: 'text-slate-700',
      badge: 'NEW',
    },
    {
      id: 'sensitivity',
      title: 'Sensitivity Analysis',
      description: '2D stress grid and tornado drivers',
      icon: Grid3x3,
      route: '/fpa/sensitivity',
      available: true,
      color: 'from-yellow-500 to-amber-600',
      bgColor: 'bg-yellow-50',
      iconColor: 'text-yellow-800',
      badge: 'NEW',
    },
  ];

  const handleModuleClick = (module: typeof modules[0]) => {
    if (module.available) {
      navigate(module.route);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-slate-50">
      {/* Multi-Upload Modal */}
      <MultiUploadModal
        isOpen={showUploadModal}
        onClose={() => setShowUploadModal(false)}
      />

      {/* ── Master Upload Modal ──────────────────────────────────────────── */}
      {showMasterUpload && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-2xl shadow-2xl max-w-lg w-full p-7">
            <div className="flex items-center justify-between mb-5">
              <div>
                <h2 className="text-xl font-bold text-gray-900">🚀 Upload Master FP&A File</h2>
                <p className="text-sm text-gray-500 mt-1">One file → feeds ALL modules automatically</p>
              </div>
              <button onClick={() => { setShowMasterUpload(false); setMasterFile(null); setMasterStatus(null); }} className="text-gray-400 hover:text-gray-600 text-2xl">✕</button>
            </div>

            {/* Section routing info */}
            <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-4 mb-5 text-xs space-y-1">
              <p className="font-semibold text-emerald-800 mb-2">Required columns for Variance Analysis:</p>
              <p className="text-gray-700"><code>section</code> (use PL) · <code>account_name</code> · <code>budget</code> · <code>actual</code></p>
              <p className="text-gray-500 mt-2">Optional: <code>department</code>, <code>account_type</code>, monthly <code>jan_act…dec_act</code></p>
              <button type="button" onClick={downloadMasterTemplate}
                className="mt-2 text-emerald-700 font-semibold hover:underline">
                ↓ Download master template (CSV)
              </button>
            </div>

            {/* Company selector — must match ap_companies.id */}
            <div className="mb-4">
              <label className="block text-sm font-medium text-gray-700 mb-1">Company</label>
              {companiesLoading ? (
                <p className="text-sm text-gray-500">Loading companies…</p>
              ) : apCompanies.length === 0 ? (
                <p className="text-sm text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                  No AP companies found for this workspace. Set up a company in AP InvoiceFlow first.
                </p>
              ) : (
                <select
                  value={selectedCompanyId}
                  onChange={(e) => setSelectedCompanyId(e.target.value)}
                  className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                >
                  <option value="">Select company…</option>
                  {apCompanies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              )}
            </div>

            {/* File picker */}
            <label className="flex flex-col items-center gap-2 border-2 border-dashed border-emerald-300 hover:border-emerald-500 rounded-xl p-6 cursor-pointer transition mb-4">
              <Upload className="w-8 h-8 text-emerald-500" />
              <span className="text-sm font-medium text-gray-700">{masterFile ? masterFile.name : 'Click to choose CSV or Excel file'}</span>
              <span className="text-xs text-gray-400">.csv, .xlsx, .xls accepted</span>
              <input type="file" accept=".csv,.xlsx,.xls" className="hidden"
                onChange={e => { setMasterFile(e.target.files?.[0] || null); setMasterStatus(null); }} />
            </label>

            {masterStatus && (
              <div className="bg-green-50 border border-green-200 text-green-800 rounded-lg px-4 py-3 text-sm mb-4">
                ✅ {masterStatus}
              </div>
            )}

            <div className="flex gap-3">
              <button onClick={() => { setShowMasterUpload(false); setMasterFile(null); setMasterStatus(null); }}
                className="flex-1 py-2.5 rounded-xl border border-gray-300 text-gray-700 hover:bg-gray-50 text-sm font-medium">
                Cancel
              </button>
              <button onClick={handleMasterUpload} disabled={!masterFile || masterUploading}
                className="flex-1 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm font-semibold">
                {masterUploading ? '⏳ Uploading…' : '🚀 Upload & Feed All Modules'}
              </button>
            </div>
          </div>
        </div>
      )}
      
      {/* Header */}
      <div className="bg-white border-b border-gray-200 shadow-sm">
        <div className="max-w-7xl mx-auto px-6 py-6">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-4">
              <button
                onClick={() => navigate('/dashboard')}
                className="p-2 hover:bg-gray-100 rounded-lg transition"
              >
                <ArrowLeft className="w-5 h-5 text-gray-600" />
              </button>
              <div>
                <h1 className="text-3xl font-bold text-gray-900">FP&A Suite</h1>
                <p className="text-gray-600 mt-1">Financial Planning & Analysis Tools</p>
                <div className="mt-2 flex flex-wrap gap-3 text-sm">
                  <Link
                    to="/excel-suite"
                    className="font-semibold text-emerald-700 hover:text-emerald-800 hover:underline"
                  >
                    Excel AI Suite →
                  </Link>
                  <Link
                    to="/command-center"
                    className="font-semibold text-violet-700 hover:text-violet-800 hover:underline inline-flex items-center gap-1"
                  >
                    AGENTIC Command Center
                    <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-violet-200 text-violet-900">NEW</span>
                  </Link>
                </div>
              </div>
            </div>
            
            {/* Master Upload — ONE file feeds ALL modules */}
            <button
              type="button"
              onClick={() => setShowMasterUpload(true)}
              className="flex items-center gap-2 px-5 py-2.5 rounded-lg transition-colors shadow-sm bg-emerald-700 text-white hover:bg-emerald-600 font-semibold"
              title="Upload ONE master CSV/Excel — feeds all FP&A modules automatically"
            >
              <Upload className="w-4 h-4" />
              <span>🚀 Upload Master Data</span>
            </button>

            {/* Upload Data - opens modal for this section only */}
            <button
              type="button"
              onClick={() => setShowUploadModal(true)}
              className="flex items-center gap-2 px-4 py-2 rounded-lg transition-colors shadow-sm bg-blue-600 text-white hover:bg-blue-700"
            >
              <Upload className="w-4 h-4" />
              <span>Upload by Module</span>
            </button>
            <button
              type="button"
              onClick={handleExportExcelAddinWorkbook}
              disabled={exportingWorkbook}
              className="ml-3 flex items-center gap-2 px-4 py-2 rounded-lg transition-colors shadow-sm bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-70"
            >
              <Download className="w-4 h-4" />
              <span>{exportingWorkbook ? 'Exporting...' : 'Export Excel Add-in Workbook'}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                const bundle = downloadLegacyFpaRecoveryBackup();
                alert(`Legacy FP&A recovery backup downloaded (${bundle.items.length} present keys). Legacy records were not modified.`);
              }}
              className="ml-3 flex items-center gap-2 px-4 py-2 rounded-lg transition-colors shadow-sm bg-slate-700 text-white hover:bg-slate-600"
              title="Export unscoped legacy FP&A browser records for recovery. Does not modify storage."
            >
              <Download className="w-4 h-4" />
              <span>Export Legacy Recovery</span>
            </button>
          </div>
          
          {/* Master data status banner */}
          {(() => {
            try {
              const a = loadFPAActual() || {};
              const cur = a.currency || loadFpaCurrencyPreference() || 'currency unavailable';
              if (a?.totalRevenue > 0) {
                const fmtAmount = (n: number | null | undefined) => n === null || n === undefined || !Number.isFinite(Number(n)) ? 'Unavailable' : `${cur} ${Number(n).toLocaleString('en-US')}`;
                return (
                  <div className="bg-emerald-50 border border-emerald-300 rounded-lg p-4 mt-4 flex items-center justify-between">
                    <div>
                      <p className="text-sm font-semibold text-emerald-800">
                        Stored FP&A data loaded · Source: {a.sourceLabel || a.fileName || 'Uploaded data'} · Period: {a.period || 'Annual total'}
                      </p>
                      <p className="text-xs text-emerald-600 mt-0.5">
                        Revenue: {fmtAmount(a.totalRevenue)} · Expenses: {fmtAmount(a.totalExpenses)} · Currency: {cur} · {a.rowCount || 0} line items
                      </p>
                    </div>
                    <button onClick={() => { clearCurrentFpaScopeRecords(['fpa_actual', 'fpa_actual_tb', 'fpa_budget', 'fpa_budget_tb']); window.location.reload(); }}
                      className="text-xs text-emerald-600 hover:text-red-600 underline ml-4">Clear data</button>
                  </div>
                );
              }
            } catch (_e) { /* ignore */ }
            return (
              <div className="bg-gradient-to-r from-blue-50 to-purple-50 border border-blue-200 rounded-lg p-4 mt-4">
                <p className="text-sm text-blue-900">
                  <strong>💡 One upload, all modules:</strong> Click <strong>🚀 Upload Master Data</strong> to feed Variance Analysis, Budget, Forecasting, Scenario Planning, KPI Dashboard and Board Pack simultaneously.
                </p>
              </div>
            );
          })()}
          
          {/* Stats */}
          <div className="flex items-center gap-6 text-sm mt-4">
            <div className="flex items-center gap-2">
              <CheckCircle className="w-4 h-4 text-green-600" />
              <span className="text-gray-700">
                <span className="font-semibold">{modules.length}</span> modules
              </span>
            </div>
            <div className="flex items-center gap-2">
              <Clock className="w-4 h-4 text-gray-400" />
              <span className="text-gray-700">
                <span className="font-semibold">FP&amp;A Suite</span> — core + extended tools
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Module Cards */}
      <div className="max-w-7xl mx-auto px-6 py-8">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {modules.map((module, index) => {
            const Icon = module.icon;
            
            return (
              <motion.div
                key={module.id}
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.4, delay: index * 0.1 }}
                onClick={() => handleModuleClick(module)}
                className={`relative group ${
                  module.available 
                    ? 'cursor-pointer hover:shadow-xl hover:scale-105' 
                    : 'cursor-not-allowed opacity-75'
                } transition-all duration-300`}
              >
                {/* Card */}
                <div className="bg-white rounded-xl border-2 border-gray-200 overflow-hidden h-full">
                  {/* Gradient Header */}
                  <div className={`h-2 bg-gradient-to-r ${module.color}`}></div>
                  
                  {/* Content */}
                  <div className="p-6">
                    {/* Icon & Status */}
                    <div className="flex items-start justify-between mb-4">
                      <div className={`p-3 rounded-lg ${module.bgColor}`}>
                        <Icon className={`w-8 h-8 ${module.iconColor}`} />
                      </div>
                      
                      {module.available ? (
                        <div className="flex flex-col items-end gap-1">
                          <span className="px-3 py-1 bg-green-100 text-green-700 text-xs font-semibold rounded-full">
                            ✓ Active
                          </span>
                          {module.badge && (
                            <span className="px-2 py-0.5 bg-amber-100 text-amber-700 text-xs font-bold rounded-full">
                              {module.badge}
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="px-3 py-1 bg-amber-100 text-amber-700 text-xs font-semibold rounded-full">
                          Coming Soon
                        </span>
                      )}
                    </div>

                    {/* Title & Description */}
                    <h3 className="text-xl font-bold text-gray-900 mb-2">
                      {module.title}
                    </h3>
                    <p className="text-sm text-gray-600 leading-relaxed">
                      {module.description}
                    </p>

                    {/* Action Footer */}
                    {module.available && (
                      <div className="mt-6 pt-4 border-t border-gray-100">
                        <div className="flex items-center justify-between">
                          <span className="text-sm font-medium text-blue-600 group-hover:text-blue-700">
                            Open Module →
                          </span>
                          <div className="w-8 h-8 rounded-full bg-blue-100 group-hover:bg-blue-200 transition flex items-center justify-center">
                            <ArrowLeft className="w-4 h-4 text-blue-600 transform rotate-180" />
                          </div>
                        </div>
                      </div>
                    )}

                    {!module.available && (
                      <div className="mt-6 pt-4 border-t border-gray-100">
                        <div className="text-xs text-gray-500 italic">
                          Module under development
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                {/* Hover Effect Overlay */}
                {module.available && (
                  <div className="absolute inset-0 bg-gradient-to-br from-blue-500/5 to-blue-600/5 opacity-0 group-hover:opacity-100 transition-opacity duration-300 rounded-xl pointer-events-none"></div>
                )}
              </motion.div>
            );
          })}
        </div>

        {/* Footer Info */}
        <div className="mt-12 bg-white rounded-xl border border-gray-200 p-6">
          <div className="flex items-start gap-4">
            <div className="p-3 bg-blue-100 rounded-lg">
              <Activity className="w-6 h-6 text-blue-600" />
            </div>
            <div>
              <h3 className="font-bold text-gray-900 mb-2">About FP&A Suite</h3>
              <p className="text-sm text-gray-600 leading-relaxed">
                The FP&A Suite is your comprehensive financial planning and analysis toolkit. 
                Active modules: <span className="font-semibold">Variance Analysis</span> (budget vs actual), 
                <span className="font-semibold"> Budget Management</span> (annual planning), 
                <span className="font-semibold"> KPI Dashboard</span> (CFO morning view), 
                <span className="font-semibold"> Forecasting Engine</span> (revenue/expense/cash), and 
                <span className="font-semibold"> Scenario Planning</span> (what-if analysis). 
                Management reporting coming soon.
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
