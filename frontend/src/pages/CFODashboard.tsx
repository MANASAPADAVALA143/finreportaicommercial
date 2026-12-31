// CFO Dashboard - Strategic Command Center
import { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import axios from 'axios';
import { joinApiUrl, isBackendConfigured } from '../utils/backendOrigin';
import {
  TrendingUp, TrendingDown, DollarSign, AlertCircle, Download,
  RefreshCw, ArrowLeft, Target, BarChart3,
  Activity, Bell, CheckCircle, Zap, FileText, Clock,
  Settings, MessageSquare, X, Upload, Receipt, AlertTriangle,
  Timer, ExternalLink
} from 'lucide-react';
import { fetchAPKPIs, emptyAPKPIs, type APKPIs } from '../lib/invoiceFlowApi';
import {
  AreaChart, Area, BarChart, Bar, PieChart as RechartsPie,
  Pie, Cell, RadarChart, Radar, PolarGrid, PolarAngleAxis,
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  Legend, ResponsiveContainer
} from 'recharts';
import { useNavigate } from 'react-router-dom';

interface DashboardData {
  healthScore: {
    overall: number;
    trend: number;
    breakdown: {
      liquidity: number;
      profitability: number;
      efficiency: number;
      stability: number;
    };
  };
  cash: {
    current: number;
    trend: number;
    runway: number;
    history: number[];
  };
  revenue: {
    monthly: number;
    arr: number;
    growth: number;
    history: number[];
  };
  expenses: {
    monthly: number;
    trend: number;
    categories: Array<{
      name: string;
      value: number;
      percentage: number;
    }>;
  };
  insights: Array<{
    icon: string;
    text: string;
    severity: string;
  }>;
  alerts: Array<{
    severity: string;
    message: string;
    time: string;
    action: string;
  }>;
  recentActivity: Array<{
    icon: string;
    action: string;
    time: string;
  }>;
  recommendations: Array<{
    priority: string;
    text: string;
    impact: string;
  }>;
  ratios: {
    currentRatio: number;
    quickRatio: number;
    debtToEquity: number;
    roe: number;
    operatingMargin: number;
  };
}


interface LiveDashboard {
  source: 'LIVE_GL'; period: string; company_id: string | null;
  revenue: number; expenses: number; net_profit: number; gross_margin: number | null;
  total_assets: number; total_liabilities: number; total_equity: number;
  unmapped_balance: number; balance_check: { balanced: boolean; difference: number };
  cash_position: number; ar_outstanding: number; ap_outstanding: number; net_working_capital: number;
  cash_runway_weeks: number | null; alerts: { code: string; message: string }[];
}

const money = (n: number) => (n < 0 ? '-' : '') + 'AED ' + Math.abs(n).toLocaleString('en-AE', { maximumFractionDigits: 0 });

function LiveLedgerDashboard({ data, onRefresh, onExport }: {
  data: LiveDashboard; onRefresh: () => void; onExport: (format: 'pdf' | 'excel' | 'csv') => void;
}) {
  const groups: [string, [string, string][]][] = [
    [`Profit and loss, ${data.period}`, [
      ['Revenue', money(data.revenue)], ['Expenses', money(data.expenses)], ['Net profit', money(data.net_profit)],
      ['Gross margin', data.gross_margin == null ? '—' : `${data.gross_margin}%`],
    ]],
    ['Balance sheet', [
      ['Total assets', money(data.total_assets)], ['Total liabilities', money(data.total_liabilities)],
      ['Total equity', money(data.total_equity)],
    ]],
    ['Cash and working capital', [
      ['Cash', money(data.cash_position)], ['Receivables', money(data.ar_outstanding)],
      ['Payables', money(data.ap_outstanding)], ['Net working capital', money(data.net_working_capital)],
      ['Cash runway', data.cash_runway_weeks == null ? '—' : data.cash_runway_weeks >= 13 ? '13+ weeks' : `${data.cash_runway_weeks} weeks`],
    ]],
  ];
  return (
    <div className="max-w-6xl mx-auto p-6 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">CFO Dashboard</h1>
          <p className="text-sm text-gray-600">
            From the posted ledger — {data.company_id ? `scoped to company ${data.company_id}` : 'all companies in this workspace (no company filter applied)'}
          </p>
        </div>
        <div className="flex gap-2">
          {(['csv', 'excel', 'pdf'] as const).map(f => (
            <button key={f} onClick={() => onExport(f)} className="px-3 py-1.5 text-sm border border-gray-300 rounded-lg bg-white text-gray-700">
              {f === 'pdf' ? 'Text' : f.toUpperCase()}
            </button>
          ))}
          <button onClick={onRefresh} className="px-3 py-1.5 text-sm rounded-lg bg-indigo-600 text-white">Refresh</button>
        </div>
      </div>
      {data.alerts.map(a => (
        <div key={a.code} className="rounded-lg border border-yellow-300 bg-yellow-50 px-4 py-3 text-sm text-yellow-800">{a.message}</div>
      ))}
      {!data.balance_check.balanced && (
        <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800">
          Balance sheet does not balance: difference {money(data.balance_check.difference)}.
          {data.unmapped_balance !== 0 && (
            <> {money(Math.abs(data.unmapped_balance))} of posted balance is on GL account codes not found in the Chart of Accounts for this scope, and is excluded from both totals above.</>
          )}
        </div>
      )}
      {groups.map(([title, items]) => (
        <section key={title}>
          <h2 className="text-sm font-semibold text-gray-700 mb-2">{title}</h2>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            {items.map(([label, value]) => (
              <div key={label} className="bg-white border border-gray-200 rounded-xl p-4">
                <div className="text-xs text-gray-500">{label}</div>
                <div className="text-lg font-bold text-gray-900">{value}</div>
              </div>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

export const CFODashboard = () => {
  const navigate = useNavigate();
  const [timeRange, setTimeRange] = useState<'week' | 'month' | 'quarter' | 'year'>('month');
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<DashboardData | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [showChatBot, setShowChatBot] = useState(false);
  const [apKPIs, setApKPIs] = useState<APKPIs>(emptyAPKPIs);

  useEffect(() => {
    fetchDashboardData();
    // Load AP Overview KPIs from InvoiceFlow Supabase
    fetchAPKPIs().then(setApKPIs).catch(() => setApKPIs({ ...emptyAPKPIs, loading: false }));
  }, [timeRange]);

  const fetchDashboardData = async () => {
    if (!isBackendConfigured()) {
      setFetchError('Backend API not configured. Set VITE_API_URL and redeploy.');
      return;
    }
    setLoading(true);
    setFetchError(null);
    try {
      const response = await axios.get(
        joinApiUrl(`/api/cfo/dashboard?time_range=${timeRange}`)
      );
      setData(response.data);
    } catch (err: unknown) {
      console.error('Failed to fetch dashboard data:', err);
      const msg = err instanceof Error ? err.message : String(err);
      setFetchError(`Dashboard data unavailable: ${msg}`);
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  const handleExport = async (format: 'pdf' | 'excel' | 'csv') => {
    try {
      // Use query parameters instead of request body
      const response = await axios.post(
        joinApiUrl(`/api/cfo/export?format=${format}&time_range=${timeRange}`),
        {},
        { responseType: 'blob' }
      );
      
      // Determine file extension
      const extension = format === 'excel' ? 'xlsx' : format === 'pdf' ? 'txt' : 'csv';
      
      // Create download link
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `cfo-dashboard-${new Date().toISOString().split('T')[0]}.${extension}`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      
      // Clean up
      window.URL.revokeObjectURL(url);
      
      console.log(`✅ Successfully exported dashboard as ${format}`);
    } catch (error) {
      console.error('Export failed:', error);
      alert(`Export failed: ${error instanceof Error ? error.message : 'Unknown error'}`);
    }
  };

  if (loading) {
    return <LoadingSkeleton />;
  }

  const live = data as unknown as LiveDashboard | null;
  if (live?.source === 'LIVE_GL') {
    return <LiveLedgerDashboard data={live} onRefresh={fetchDashboardData} onExport={handleExport} />;
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-slate-50 pb-12">
      {fetchError && (
        <div className="max-w-7xl mx-auto px-6 pt-4">
          <div className="flex items-start gap-3 p-4 bg-amber-50 border border-amber-300 rounded-xl text-sm text-amber-900">
            <AlertTriangle className="w-5 h-5 mt-0.5 flex-shrink-0 text-amber-600" />
            <div>
              <p className="font-semibold">CFO Dashboard data unavailable</p>
              <p className="mt-1 text-amber-800">{fetchError}</p>
              <p className="mt-1 text-amber-700 text-xs">
                <code>/api/cfo/dashboard</code> has no live ledger source (HTTP 501 when unavailable).
                Financial KPIs, charts and insights below are not shown to avoid displaying fabricated figures.
              </p>
            </div>
          </div>
        </div>
      )}
      {/* HEADER */}
      <div className="bg-white border-b border-gray-200 shadow-sm sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            {/* Left: Back + Title */}
            <div className="flex items-center gap-4">
              <button
                onClick={() => navigate('/dashboard')}
                className="p-2 hover:bg-gray-100 rounded-lg transition"
              >
                <ArrowLeft className="w-5 h-5" />
              </button>
              <div>
                <h1 className="text-2xl font-bold text-gray-900">
                  CFO Dashboard - Strategic Command Center
                </h1>
                <p className="text-sm text-gray-600">
                  Figures come from the posted ledger
                </p>
              </div>
            </div>

            {/* Right: Actions */}
            <div className="flex items-center gap-3">
              {/* Time Range Selector */}
              <div className="flex bg-gray-100 rounded-lg p-1">
                {(['week', 'month', 'quarter', 'year'] as const).map((range) => (
                  <button
                    key={range}
                    onClick={() => setTimeRange(range)}
                    className={`px-4 py-1.5 rounded-md text-sm font-medium transition ${
                      timeRange === range
                        ? 'bg-white text-blue-600 shadow'
                        : 'text-gray-600 hover:text-gray-900'
                    }`}
                  >
                    {range.charAt(0).toUpperCase() + range.slice(1)}
                  </button>
                ))}
              </div>

              {/* Go to Dashboard (each section has its own upload) */}
              <button
                onClick={() => navigate('/dashboard')}
                className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition"
              >
                <Upload className="w-4 h-4" />
                <span>Go to sections</span>
              </button>

              {/* Export Dropdown */}
              <div className="relative group">
                <button className="flex items-center gap-2 px-4 py-2 bg-white border border-gray-300 rounded-lg hover:bg-gray-50">
                  <Download className="w-4 h-4" />
                  <span>Export</span>
                </button>
                <div className="absolute right-0 mt-2 w-40 bg-white border border-gray-200 rounded-lg shadow-lg opacity-0 invisible group-hover:opacity-100 group-hover:visible transition">
                  <button onClick={() => handleExport('pdf')} className="w-full px-4 py-2 text-left hover:bg-gray-50">PDF Report</button>
                  <button onClick={() => handleExport('excel')} className="w-full px-4 py-2 text-left hover:bg-gray-50">Excel Data</button>
                  <button onClick={() => handleExport('csv')} className="w-full px-4 py-2 text-left hover:bg-gray-50">CSV Export</button>
                </div>
              </div>

              {/* Refresh */}
              <button
                onClick={fetchDashboardData}
                className="p-2 hover:bg-gray-100 rounded-lg transition"
                disabled={loading}
              >
                <RefreshCw className={`w-5 h-5 ${loading ? 'animate-spin' : ''}`} />
              </button>

              {/* Settings */}
              <button className="p-2 hover:bg-gray-100 rounded-lg transition">
                <Settings className="w-5 h-5" />
              </button>
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-6 py-8">
        {/* KPI CARDS */}
        {!data && !loading && (
          <div className="mb-8 p-8 bg-white rounded-2xl shadow border border-gray-100 text-center text-gray-500">
            <BarChart3 className="w-10 h-10 mx-auto mb-3 text-gray-300" />
            <p className="font-medium text-gray-700">Financial KPIs not available</p>
            <p className="text-sm mt-1">Connect the <code className="text-xs bg-gray-100 px-1 rounded">/api/cfo/dashboard</code> endpoint to display live financial metrics.</p>
          </div>
        )}
        {data && <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
          {/* Card 1: Financial Health Score */}
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.1 }}
            className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 hover:shadow-2xl transition-all"
          >
            <div className="flex items-center justify-between mb-4">
              <div className="text-sm text-gray-600">Financial Health</div>
              <Target className="w-5 h-5 text-blue-500" />
            </div>
            <div className="flex items-center gap-4">
              {/* Circular Progress */}
              <div className="relative w-20 h-20">
                <svg className="transform -rotate-90 w-20 h-20">
                  <circle
                    cx="40"
                    cy="40"
                    r="36"
                    stroke="#E5E7EB"
                    strokeWidth="8"
                    fill="none"
                  />
                  <circle
                    cx="40"
                    cy="40"
                    r="36"
                    stroke={
                      (data?.healthScore.overall || 0) >= 80 ? '#10B981' :
                      (data?.healthScore.overall || 0) >= 60 ? '#F59E0B' : '#EF4444'
                    }
                    strokeWidth="8"
                    fill="none"
                    strokeDasharray={`${(data?.healthScore.overall || 0) * 2.26} 226`}
                    strokeLinecap="round"
                  />
                </svg>
                <div className="absolute inset-0 flex items-center justify-center">
                  <span className="text-xl font-bold">{data?.healthScore.overall}</span>
                </div>
              </div>
              <div>
                <div className="text-3xl font-bold text-gray-900">
                  {data?.healthScore.overall}/100
                </div>
                <div className="flex items-center text-sm text-green-600 mt-1">
                  <TrendingUp className="w-4 h-4 mr-1" />
                  +{data?.healthScore.trend}% vs last month
                </div>
              </div>
            </div>
            {/* Mini Breakdown */}
            <div className="mt-4 pt-4 border-t border-gray-100 grid grid-cols-2 gap-2 text-xs">
              <div>
                <span className="text-gray-500">Liquidity:</span>
                <span className="ml-1 font-semibold">{data?.healthScore.breakdown.liquidity}</span>
              </div>
              <div>
                <span className="text-gray-500">Profit:</span>
                <span className="ml-1 font-semibold">{data?.healthScore.breakdown.profitability}</span>
              </div>
              <div>
                <span className="text-gray-500">Efficiency:</span>
                <span className="ml-1 font-semibold">{data?.healthScore.breakdown.efficiency}</span>
              </div>
              <div>
                <span className="text-gray-500">Stability:</span>
                <span className="ml-1 font-semibold">{data?.healthScore.breakdown.stability}</span>
              </div>
            </div>
          </motion.div>

          {/* Card 2: Cash Position */}
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.2 }}
            className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 hover:shadow-2xl transition-all"
          >
            <div className="flex items-center justify-between mb-4">
              <div className="text-sm text-gray-600">Cash Position</div>
              <DollarSign className="w-5 h-5 text-green-500" />
            </div>
            <div className="text-3xl font-bold text-gray-900 mb-2">
              ${(data?.cash.current || 0).toLocaleString()}
            </div>
            <div className="flex items-center text-sm text-green-600 mb-4">
              <TrendingUp className="w-4 h-4 mr-1" />
              +{data?.cash.trend}% vs last week
            </div>
            {/* Mini Sparkline */}
            <ResponsiveContainer width="100%" height={50}>
              <AreaChart data={(data?.cash.history || []).map((val) => ({ value: val }))}>
                <Area type="monotone" dataKey="value" stroke="#10B981" fill="#10B981" fillOpacity={0.2} />
              </AreaChart>
            </ResponsiveContainer>
            <div className="mt-3 text-sm text-gray-600">
              Runway: <span className="font-semibold text-gray-900">{data?.cash.runway} months</span>
              {(data?.cash.runway || 0) < 12 && (
                <span className="ml-2 text-amber-600">⚠️ Low</span>
              )}
            </div>
          </motion.div>

          {/* Card 3: Burn Rate */}
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.3 }}
            className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 hover:shadow-2xl transition-all"
          >
            <div className="flex items-center justify-between mb-4">
              <div className="text-sm text-gray-600">Monthly Burn Rate</div>
              <Activity className="w-5 h-5 text-red-500" />
            </div>
            <div className="text-3xl font-bold text-gray-900 mb-2">
              ${(data?.expenses.monthly || 0).toLocaleString()}/mo
            </div>
            <div className="flex items-center text-sm text-red-600 mb-4">
              <TrendingDown className="w-4 h-4 mr-1" />
              +{data?.expenses.trend}% vs last month
            </div>
            <div className="text-sm text-gray-600">
              Runway: <span className="font-semibold text-gray-900">{data?.cash.runway} months</span>
            </div>
          </motion.div>

          {/* Card 4: ARR */}
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.4 }}
            className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 hover:shadow-2xl transition-all"
          >
            <div className="flex items-center justify-between mb-4">
              <div className="text-sm text-gray-600">Annual Run Rate</div>
              <TrendingUp className="w-5 h-5 text-blue-500" />
            </div>
            <div className="text-3xl font-bold text-gray-900 mb-2">
              ${((data?.revenue.arr || 0) / 1000000).toFixed(1)}M
            </div>
            <div className="flex items-center text-sm text-blue-600 mb-4">
              <TrendingUp className="w-4 h-4 mr-1" />
              +{data?.revenue.growth}% YoY
            </div>
            <ResponsiveContainer width="100%" height={50}>
              <LineChart data={(data?.revenue.history || []).map((val) => ({ value: val }))}>
                <Line type="monotone" dataKey="value" stroke="#3B82F6" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </motion.div>
        </div>}

        {data && <>
        {/* THREE COLUMN LAYOUT */}
        <div className="grid grid-cols-1 lg:grid-cols-10 gap-6 mb-8">
          {/* LEFT COLUMN (40%) */}
          <div className="lg:col-span-4 space-y-6">
            {/* Key Metrics Card */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Key Metrics</h3>
              <div className="space-y-4">
                {[
                  { label: 'Revenue', value: data?.revenue.monthly, trend: 12.5, color: 'blue' },
                  { label: 'Expenses', value: data?.expenses.monthly, trend: 8.2, color: 'red' },
                  { label: 'Net Profit', value: (data?.revenue.monthly || 0) - (data?.expenses.monthly || 0), trend: 25.3, color: 'green' },
                  { label: 'Operating Margin', value: (((data?.revenue.monthly || 0) - (data?.expenses.monthly || 0)) / (data?.revenue.monthly || 1) * 100), trend: 3.2, color: 'purple', isPercentage: true }
                ].map((metric, idx) => (
                  <div key={idx} className="flex items-center justify-between">
                    <div>
                      <div className="text-sm text-gray-600">{metric.label}</div>
                      <div className="text-xl font-bold text-gray-900">
                        {metric.isPercentage ? `${(metric.value || 0).toFixed(1)}%` : `$${(metric.value || 0).toLocaleString()}`}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="text-sm text-green-600 flex items-center">
                        <TrendingUp className="w-3 h-3 mr-1" />
                        {metric.trend}%
                      </div>
                      <ResponsiveContainer width={60} height={30}>
                        <LineChart data={[{v:1},{v:2},{v:1.5},{v:3},{v:2.5},{v:4}]}>
                          <Line type="monotone" dataKey="v" stroke="#3B82F6" strokeWidth={2} dot={false} />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* AI Insights Card */}
            <div className="bg-gradient-to-br from-blue-50 to-purple-50 rounded-2xl shadow-xl border border-blue-200 p-6">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-bold text-gray-900">AI Insights</h3>
                <div className="px-3 py-1 bg-blue-500 text-white text-xs font-semibold rounded-full">
                  Amazon Nova
                </div>
              </div>
              <div className="space-y-3">
                {data?.insights.map((insight, idx) => (
                  <div key={idx} className="flex items-start gap-3 p-3 bg-white rounded-lg">
                    <span className="text-2xl">{insight.icon}</span>
                    <div className="flex-1">
                      <p className="text-sm text-gray-800">{insight.text}</p>
                      <span className={`text-xs px-2 py-0.5 rounded-full mt-1 inline-block ${
                        insight.severity === 'warning' ? 'bg-amber-100 text-amber-800' :
                        insight.severity === 'critical' ? 'bg-red-100 text-red-800' :
                        'bg-blue-100 text-blue-800'
                      }`}>
                        {insight.severity}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
              <button className="w-full mt-4 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition">
                View Full Analysis
              </button>
            </div>
          </div>

          {/* MIDDLE COLUMN (30%) */}
          <div className="lg:col-span-3 space-y-6">
            {/* Quick Actions */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4 flex items-center gap-2">
                <Zap className="w-5 h-5 text-yellow-500" />
                Quick Actions
              </h3>
              <div className="space-y-2">
                {[
                  { icon: <BarChart3 className="w-4 h-4" />, text: 'Generate Q1 Forecast' },
                  { icon: <Activity className="w-4 h-4" />, text: 'Run Cash Flow Analysis' },
                  { icon: <Target className="w-4 h-4" />, text: 'Investment Review' },
                  { icon: <AlertCircle className="w-4 h-4" />, text: 'Risk Assessment' },
                  { icon: <CheckCircle className="w-4 h-4" />, text: 'Compliance Check' },
                  { icon: <FileText className="w-4 h-4" />, text: 'Board Report Generator' }
                ].map((action, idx) => (
                  <button key={idx} className="w-full flex items-center gap-3 p-3 bg-gray-50 hover:bg-gray-100 rounded-lg transition text-left">
                    <div className="text-blue-600">{action.icon}</div>
                    <span className="text-sm font-medium text-gray-700">{action.text}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* Alerts */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4 flex items-center gap-2">
                <Bell className="w-5 h-5 text-red-500" />
                Alerts & Notifications
              </h3>
              <div className="space-y-3">
                {data?.alerts.map((alert, idx) => (
                  <div key={idx} className={`p-3 rounded-lg border-l-4 ${
                    alert.severity === 'critical' ? 'bg-red-50 border-red-500' :
                    alert.severity === 'warning' ? 'bg-yellow-50 border-yellow-500' :
                    'bg-blue-50 border-blue-500'
                  }`}>
                    <div className="flex items-start justify-between mb-1">
                      <span className="text-2xl">{
                        alert.severity === 'critical' ? '🔴' :
                        alert.severity === 'warning' ? '🟡' : '🟢'
                      }</span>
                      <span className="text-xs text-gray-500">{alert.time}</span>
                    </div>
                    <p className="text-sm text-gray-800 mb-2">{alert.message}</p>
                    <button className="text-xs text-blue-600 hover:underline">
                      {alert.action} →
                    </button>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* RIGHT COLUMN (30%) */}
          <div className="lg:col-span-3 space-y-6">
            {/* Recent Activity */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Recent Activity</h3>
              <div className="space-y-3">
                {data?.recentActivity.map((activity, idx) => (
                  <div key={idx} className="flex items-start gap-3 pb-3 border-b border-gray-100 last:border-0">
                    <span className="text-xl">{activity.icon}</span>
                    <div className="flex-1">
                      <p className="text-sm text-gray-800">{activity.action}</p>
                      <p className="text-xs text-gray-500 mt-1">{activity.time}</p>
                    </div>
                  </div>
                ))}
              </div>
              <button className="text-sm text-blue-600 hover:underline mt-3">
                View All Activity →
              </button>
            </div>

            {/* Upcoming Tasks */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Upcoming Tasks</h3>
              <div className="space-y-3">
                {[
                  { task: 'Review Q4 financials', due: 'Today', priority: 'high' },
                  { task: 'Approve vendor payments', due: 'Tomorrow', priority: 'medium' },
                  { task: 'Board presentation prep', due: 'Feb 20', priority: 'high' },
                  { task: 'Annual audit kickoff', due: 'Feb 25', priority: 'low' }
                ].map((item, idx) => (
                  <div key={idx} className="flex items-start gap-3">
                    <input type="checkbox" className="mt-1" />
                    <div className="flex-1">
                      <p className="text-sm font-medium text-gray-800">{item.task}</p>
                      <div className="flex items-center gap-2 mt-1">
                        <Clock className="w-3 h-3 text-gray-400" />
                        <span className="text-xs text-gray-500">{item.due}</span>
                        <span className={`text-xs px-2 py-0.5 rounded-full ${
                          item.priority === 'high' ? 'bg-red-100 text-red-700' :
                          item.priority === 'medium' ? 'bg-yellow-100 text-yellow-700' :
                          'bg-gray-100 text-gray-700'
                        }`}>
                          {item.priority}
                        </span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* CHARTS SECTION */}
        <div className="space-y-6 mb-8">
          {/* Row 1: 2 Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Revenue vs Expenses — requires live data from /api/cfo/dashboard */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 flex flex-col items-center justify-center min-h-[300px]">
              <BarChart3 className="w-10 h-10 text-gray-200 mb-3" />
              <p className="font-medium text-gray-500">Revenue vs Expenses</p>
              <p className="text-xs text-gray-400 mt-1 text-center">Chart data unavailable — connect <code>/api/cfo/dashboard</code></p>
            </div>

            {/* Cash Flow Trend — requires live data from /api/cfo/dashboard */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 flex flex-col items-center justify-center min-h-[300px]">
              <Activity className="w-10 h-10 text-gray-200 mb-3" />
              <p className="font-medium text-gray-500">Cash Flow Trend (13 Weeks)</p>
              <p className="text-xs text-gray-400 mt-1 text-center">Chart data unavailable — connect <code>/api/cfo/dashboard</code></p>
            </div>
          </div>

          {/* Row 2: 3 Charts */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {/* Expense by Category */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Expense by Category</h3>
              <ResponsiveContainer width="100%" height={250}>
                <RechartsPie>
                  <Pie
                    data={data?.expenses.categories}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={80}
                    label
                  >
                    {data?.expenses.categories.map((_, index) => (
                      <Cell key={`cell-${index}`} fill={['#3B82F6', '#10B981', '#F59E0B', '#8B5CF6'][index % 4]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </RechartsPie>
              </ResponsiveContainer>
            </div>

            {/* Budget Utilization — requires FP&A budget data */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 flex flex-col items-center justify-center min-h-[250px]">
              <Target className="w-10 h-10 text-gray-200 mb-3" />
              <p className="font-medium text-gray-500">Budget Utilization</p>
              <p className="text-xs text-gray-400 mt-1 text-center">Requires FP&amp;A budget upload</p>
            </div>

            {/* Performance Radar — requires live data */}
            <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6 flex flex-col items-center justify-center min-h-[250px]">
              <Activity className="w-10 h-10 text-gray-200 mb-3" />
              <p className="font-medium text-gray-500">Performance Dimensions</p>
              <p className="text-xs text-gray-400 mt-1 text-center">Chart data unavailable — connect <code>/api/cfo/dashboard</code></p>
            </div>
          </div>
        </div>

        {/* BOTTOM SECTION */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Strategic Recommendations */}
          <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
            <h3 className="text-lg font-bold text-gray-900 mb-4 flex items-center gap-2">
              🎯 Strategic Recommendations
            </h3>
            <div className="space-y-4">
              {data?.recommendations.map((rec, idx) => (
                <div key={idx} className="p-4 bg-gradient-to-r from-blue-50 to-purple-50 rounded-lg border border-blue-200">
                  <div className="flex items-start justify-between mb-2">
                    <span className={`px-3 py-1 rounded-full text-xs font-semibold ${
                      rec.priority === 'high' ? 'bg-red-100 text-red-800' :
                      rec.priority === 'medium' ? 'bg-yellow-100 text-yellow-800' :
                      'bg-green-100 text-green-800'
                    }`}>
                      {rec.priority.toUpperCase()} PRIORITY
                    </span>
                  </div>
                  <p className="text-sm text-gray-800 mb-2">{rec.text}</p>
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-blue-600 font-medium">💡 Impact: {rec.impact}</span>
                    <button className="text-xs text-blue-600 hover:underline">View Details →</button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Financial Ratios */}
          <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
            <h3 className="text-lg font-bold text-gray-900 mb-4">Financial Ratios</h3>
            <div className="grid grid-cols-2 gap-4">
              {[
                { label: 'Current Ratio', value: data?.ratios.currentRatio, tooltip: 'Current Assets / Current Liabilities', target: 2.0 },
                { label: 'Quick Ratio', value: data?.ratios.quickRatio, tooltip: '(Current Assets - Inventory) / Current Liabilities', target: 1.5 },
                { label: 'Debt-to-Equity', value: data?.ratios.debtToEquity, tooltip: 'Total Debt / Total Equity', target: 0.5 },
                { label: 'ROE', value: data?.ratios.roe, tooltip: 'Net Income / Shareholders Equity', target: 15, isPercentage: true },
                { label: 'Operating Margin', value: data?.ratios.operatingMargin, tooltip: 'Operating Income / Revenue', target: 25, isPercentage: true }
              ].map((ratio, idx) => (
                <div key={idx} className="p-4 bg-gray-50 rounded-lg group relative">
                  <div className="text-xs text-gray-600 mb-1">{ratio.label}</div>
                  <div className="text-2xl font-bold text-gray-900">
                    {ratio.isPercentage ? `${ratio.value}%` : ratio.value?.toFixed(1)}
                  </div>
                  <div className="flex items-center text-xs text-green-600 mt-1">
                    <TrendingUp className="w-3 h-3 mr-1" />
                    {ratio.isPercentage 
                      ? `Target: ${ratio.target}%`
                      : `Target: ${ratio.target}`
                    }
                  </div>
                  {/* Tooltip */}
                  <div className="absolute bottom-full left-0 mb-2 px-3 py-2 bg-gray-900 text-white text-xs rounded-lg opacity-0 invisible group-hover:opacity-100 group-hover:visible transition w-48 z-10">
                    {ratio.tooltip}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
        </>}
      </div>

      {/* AP OVERVIEW SECTION */}
      <div className="max-w-7xl mx-auto px-6 pb-8">
        <div className="bg-white rounded-2xl shadow-xl border border-gray-100 p-6">
          {/* Section header */}
          <div className="flex items-center justify-between mb-6">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 bg-indigo-100 rounded-xl flex items-center justify-center">
                <Receipt className="w-5 h-5 text-indigo-600" />
              </div>
              <div>
                <h2 className="text-lg font-bold text-gray-900">AP Overview</h2>
                <p className="text-xs text-gray-500">Live AP data from FinReportAI · refreshed on load</p>
              </div>
            </div>
            <a
              href="/ap-invoices"
              className="flex items-center gap-1.5 text-xs text-indigo-600 hover:text-indigo-800 font-medium transition"
            >
              Open AP Invoices
            </a>
          </div>

          {apKPIs.error && (
            <p className="text-xs text-red-500 mb-4">
              ⚠ Could not load AP data: {apKPIs.error}
            </p>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
            {/* 1 — Open Invoices */}
            <motion.div
              initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.05 }}
              className="bg-blue-50 rounded-xl p-4 border border-blue-100"
            >
              <div className="flex items-center gap-2 mb-2">
                <FileText className="w-4 h-4 text-blue-500" />
                <span className="text-xs font-medium text-blue-700">Open Invoices</span>
              </div>
              {apKPIs.loading ? (
                <div className="h-7 w-16 bg-blue-100 animate-pulse rounded" />
              ) : (
                <div className="text-2xl font-bold text-blue-900">{apKPIs.openInvoices}</div>
              )}
              <p className="text-xs text-blue-500 mt-1">Awaiting approval</p>
            </motion.div>

            {/* 2 — Overdue Amount */}
            <motion.div
              initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.10 }}
              className="bg-red-50 rounded-xl p-4 border border-red-100"
            >
              <div className="flex items-center gap-2 mb-2">
                <AlertTriangle className="w-4 h-4 text-red-500" />
                <span className="text-xs font-medium text-red-700">Overdue Amount</span>
              </div>
              {apKPIs.loading ? (
                <div className="h-7 w-24 bg-red-100 animate-pulse rounded" />
              ) : (
                <div className="text-2xl font-bold text-red-900">
                  ₹{apKPIs.overdueAmount.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                </div>
              )}
              <p className="text-xs text-red-500 mt-1">Past due date</p>
            </motion.div>

            {/* 3 — This Month AP Spend */}
            <motion.div
              initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 }}
              className="bg-emerald-50 rounded-xl p-4 border border-emerald-100"
            >
              <div className="flex items-center gap-2 mb-2">
                <DollarSign className="w-4 h-4 text-emerald-500" />
                <span className="text-xs font-medium text-emerald-700">Month AP Spend</span>
              </div>
              {apKPIs.loading ? (
                <div className="h-7 w-24 bg-emerald-100 animate-pulse rounded" />
              ) : (
                <div className="text-2xl font-bold text-emerald-900">
                  ₹{apKPIs.thisMonthSpend.toLocaleString('en-IN', { maximumFractionDigits: 0 })}
                </div>
              )}
              <p className="text-xs text-emerald-500 mt-1">Current month</p>
            </motion.div>

            {/* 4 — Duplicate Alerts */}
            <motion.div
              initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.20 }}
              className="bg-amber-50 rounded-xl p-4 border border-amber-100"
            >
              <div className="flex items-center gap-2 mb-2">
                <AlertCircle className="w-4 h-4 text-amber-500" />
                <span className="text-xs font-medium text-amber-700">Duplicate Alerts</span>
              </div>
              {apKPIs.loading ? (
                <div className="h-7 w-10 bg-amber-100 animate-pulse rounded" />
              ) : (
                <div className="text-2xl font-bold text-amber-900">{apKPIs.duplicateAlerts}</div>
              )}
              <p className="text-xs text-amber-500 mt-1">High-risk invoices</p>
            </motion.div>

            {/* 5 — Avg Processing Time */}
            <motion.div
              initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.25 }}
              className="bg-purple-50 rounded-xl p-4 border border-purple-100"
            >
              <div className="flex items-center gap-2 mb-2">
                <Timer className="w-4 h-4 text-purple-500" />
                <span className="text-xs font-medium text-purple-700">Avg Processing</span>
              </div>
              {apKPIs.loading ? (
                <div className="h-7 w-16 bg-purple-100 animate-pulse rounded" />
              ) : (
                <div className="text-2xl font-bold text-purple-900">
                  {apKPIs.avgProcessingDays} <span className="text-base font-medium">days</span>
                </div>
              )}
              <p className="text-xs text-purple-500 mt-1">Invoice → Approved</p>
            </motion.div>
          </div>
        </div>
      </div>

      {/* FLOATING CHAT BUTTON */}
      <button
        onClick={() => setShowChatBot(!showChatBot)}
        className="fixed bottom-6 right-6 w-14 h-14 bg-gradient-to-r from-blue-600 to-purple-600 rounded-full shadow-2xl flex items-center justify-center hover:scale-110 transition-transform z-50"
      >
        <MessageSquare className="w-6 h-6 text-white" />
      </button>

      {/* CHAT MODAL (if open) */}
      {showChatBot && (
        <div className="fixed bottom-24 right-6 w-96 h-[500px] bg-white rounded-2xl shadow-2xl border border-gray-200 z-50">
          <div className="p-4 border-b border-gray-200 flex items-center justify-between">
            <div>
              <h3 className="font-bold text-gray-900">Ask CFO AI</h3>
              <p className="text-xs text-gray-600">Powered by AI</p>
            </div>
            <button onClick={() => setShowChatBot(false)}>
              <X className="w-5 h-5" />
            </button>
          </div>
          <div className="p-4 h-[calc(100%-120px)] overflow-y-auto">
            <p className="text-sm text-gray-500 text-center mt-20">Start a conversation...</p>
          </div>
          <div className="p-4 border-t border-gray-200">
            <input
              type="text"
              placeholder="Ask anything about your financials..."
              className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        </div>
      )}
    </div>
  );
};

// Loading Skeleton Component
const LoadingSkeleton = () => {
  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-slate-50 p-8">
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="h-16 bg-gray-200 rounded-lg animate-pulse"></div>
        <div className="grid grid-cols-4 gap-6">
          {[1,2,3,4].map(i => (
            <div key={i} className="h-40 bg-gray-200 rounded-2xl animate-pulse"></div>
          ))}
        </div>
      </div>
    </div>
  );
};
