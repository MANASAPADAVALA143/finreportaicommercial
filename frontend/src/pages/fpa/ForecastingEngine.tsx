import React, { useState, useMemo, useEffect, useRef, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  Download,
  Sparkles,
  TrendingUp,
  DollarSign,
  Wallet,
  FileSpreadsheet,
  Edit2,
  Check,
  X,
  AlertCircle
} from 'lucide-react';
import { Scenario } from '../../types/forecast';
import ScenarioToggle from '../../components/fpa/forecast/ScenarioToggle';
import {
  revenueForecastData,
  expenseForecastData,
  headcountForecastData,
  cashFlowForecastData,
  cashFlowAlerts,
  arSchedule,
  apSchedule,
  scenarioMultipliers
} from '../../data/forecastMockData';
import { loadFPAActual, loadFPABudget, loadFPAForecast, loadFPADepartments, loadFpaCurrencyPreference, checkDataAvailability, generateForecastFromReal, hasFpaLineData, syncFpaMasterFromApi } from '../../utils/fpaDataLoader';
import { readFpaScopedRecord } from '../../utils/fpaScopedStorage';
import {
  DEMO_FORECAST_NOTICE,
  classifyForecastSource,
  displayForecastAmount,
  expenseDepartmentName,
  forecastSourceLabel,
  forecastYoY,
  isBackendGeneratedForecastInput,
  revenueRowsFromUploadedForecast,
  shouldPublishForecast,
} from './forecastingSource';
import { unmappedExpenseWarning } from '../../utils/fpaExpenseMapping';
import {
  ComposedChart,
  Bar,
  Line,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  ReferenceLine
} from 'recharts';
import { callAI } from '../../services/aiProvider';
import * as XLSX from 'xlsx';
import { postCfoAgentRun } from '../../services/cfoAgents';
import { useFpaScopedDataEpoch } from '../../hooks/useFpaScopedDataEpoch';

const ForecastingEngine: React.FC = () => {
  const navigate = useNavigate();
  
  // Check data availability
  const dataCheck = checkDataAvailability(['fpa_actual', 'fpa_budget']);
  const [actualData, setActualData] = useState<any>(null);
  const [budgetData, setBudgetData] = useState<any>(null);
  const [forecastMonthlyData, setForecastMonthlyData] = useState<any>(null);
  const [departmentData, setDepartmentData] = useState<any>(null);
  const [realForecastData, setRealForecastData] = useState<any>(null);
  const [syncedFromApi, setSyncedFromApi] = useState(false);
  const [scenarioFileName, setScenarioFileName] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'revenue' | 'expense' | 'cashflow'>('revenue');
  const [scenario, setScenario] = useState<Scenario>('base');
  const [forecastPeriod, setForecastPeriod] = useState('FY2026');
  const [method, setMethod] = useState('AI-Assisted');
  const [aiGenerating, setAiGenerating] = useState(false);
  const [aiInsights, setAiInsights] = useState<string | null>(null);
  const lastForecastCfoKey = useRef<string | null>(null);

  const { scope } = useFpaScopedDataEpoch({
    clear: () => {
      setActualData(null);
      setBudgetData(null);
      setForecastMonthlyData(null);
      setDepartmentData(null);
      setRealForecastData(null);
      setSyncedFromApi(false);
      setScenarioFileName(null);
      setAiInsights(null);
    },
    reload: async (key, stillCurrent) => {
      const companyId = key.split('|')[1] || '';
      let fromApi = false;
      if (!hasFpaLineData() && companyId) {
        const sync = await syncFpaMasterFromApi(companyId);
        fromApi = Boolean(sync?.ok);
      }
      if (!stillCurrent(key)) return;
      const actual = loadFPAActual();
      const storedBudget = loadFPABudget();
      const budget = storedBudget || actual;
      const monthly = loadFPAForecast();
      if (!stillCurrent(key)) return;
      setActualData(actual);
      setBudgetData(storedBudget);
      setForecastMonthlyData(monthly);
      setDepartmentData(loadFPADepartments());
      setSyncedFromApi(fromApi);
      try {
        const scenarioPayload = readFpaScopedRecord('finreportai_fpa_data');
        setScenarioFileName(scenarioPayload?.fileName || null);
      } catch {
        setScenarioFileName(null);
      }
      if (actual || budget) {
        const generated = generateForecastFromReal(actual || budget, budget || actual, monthly);
        if (generated.revenue?.length > 0 || generated.expenses?.length > 0) {
          setRealForecastData(generated);
        } else {
          setRealForecastData(null);
        }
      } else {
        setRealForecastData(null);
      }
    },
  });
  const tenantId = scope?.companyId || '';

  // Apply scenario multipliers to data
  const multiplier = scenarioMultipliers[scenario];
  
  const backendGenerated = isBackendGeneratedForecastInput({
    actual: actualData,
    budget: budgetData,
    scenarioFileName,
    syncedFromApi,
  });
  const uploadedForecastRows = revenueRowsFromUploadedForecast(forecastMonthlyData);
  const forecastSource = classifyForecastSource({
    actual: actualData,
    budget: budgetData,
    forecast: forecastMonthlyData,
    departments: departmentData,
    backendGenerated,
  });
  const usingSampleRevenue = forecastSource.usingSampleRevenue;
  const usingSampleExpenses = forecastSource.usingSampleExpenses || !(realForecastData?.expenses?.length);
  const showingSampleForecast = usingSampleRevenue || usingSampleExpenses || forecastSource.usingSampleCashFlow || forecastSource.usingSampleHeadcount;

  // Prefer generated company forecasts, then uploaded forecast series, then labelled sample data.
  const baseRevenueData = realForecastData?.revenue?.length
    ? realForecastData.revenue
    : uploadedForecastRows?.length
      ? uploadedForecastRows
      : revenueForecastData;
  const baseExpenseData = realForecastData?.expenses?.length ? realForecastData.expenses : expenseForecastData;
  
  const adjustedRevenueData = useMemo(() => {
    return baseRevenueData.map((row: any) => ({
      ...row,
      forecast: row.isActual ? row.forecast : Math.round(row.forecast * multiplier.revenue),
      variance_vs_budget: row.isActual ? row.variance_vs_budget : ((row.forecast * multiplier.revenue - row.budget) / row.budget * 100)
    }));
  }, [scenario, multiplier, baseRevenueData]);

  const adjustedExpenseData = useMemo(() => {
    return baseExpenseData.map((row: any) => ({
      ...row,
      fy26: row.fy26 === null || row.fy26 === undefined ? null : Math.round(row.fy26 * multiplier.expenses),
      variance: row.fy26 === null || row.fy26 === undefined || row.budget === null || row.budget === undefined ? null : Math.round(row.fy26 * multiplier.expenses - row.budget),
      variancePct: row.fy26 === null || row.fy26 === undefined || !row.budget ? null : ((row.fy26 * multiplier.expenses - row.budget) / row.budget * 100)
    }));
  }, [scenario, multiplier, baseExpenseData]);

  // Read currency from localStorage (set by Variance Analysis page or global switcher)
  const activeCurrency = (loadFpaCurrencyPreference() || '').toUpperCase();
  const CURRENCY_SYMBOLS: Record<string, string> = { AED: 'AED ', INR: '₹', USD: '$', EUR: '€', GBP: '£' };
  const curSym = CURRENCY_SYMBOLS[activeCurrency] || activeCurrency + ' ';

  const formatCurrency = (value: number): string => {
    if (!Number.isFinite(value)) return '—';
    if (!activeCurrency) return `${value.toLocaleString('en-US')} (currency unavailable)`;
    const abs = Math.abs(value);
    if (activeCurrency === 'INR') {
      // Indian format: Crores / Lakhs
      if (abs >= 10_000_000) return `₹${(value / 10_000_000).toFixed(2)}Cr`;
      return `₹${(value / 100_000).toFixed(2)}L`;
    }
    // AED / USD / EUR / GBP — use M/K
    if (abs >= 1_000_000) return `${curSym}${(value / 1_000_000).toFixed(2)}M`;
    if (abs >= 1_000)     return `${curSym}${(value / 1_000).toFixed(0)}K`;
    return `${curSym}${value.toFixed(0)}`;
  };

  const generateAIForecast = async () => {
    setAiGenerating(true);
    try {
      // Use real uploaded data when available
      const realBudget = budgetData as any;
      const realActual = actualData as any;
      const hasRealData = realBudget?.totalRevenue > 0 || realActual?.totalRevenue > 0;

      const baseRevenue   = realBudget?.totalRevenue || realActual?.totalRevenue
        || adjustedRevenueData.reduce((s: number, r: any) => s + (r.budget || r.forecast || 0), 0);
      const baseExpenses  = realBudget?.totalExpenses || realActual?.totalExpenses
        || adjustedExpenseData.reduce((s: number, r: any) => s + (r.budget || r.fy26 || 0), 0);
      const baseEbitda    = realBudget?.ebitda || (baseRevenue - baseExpenses);
      const priorRevenue  = realBudget?.priorYearRevenue || baseRevenue * 0.9;

      const revForecast   = Math.round(baseRevenue  * multiplier.revenue);
      const expForecast   = Math.round(baseExpenses * multiplier.expenses);
      const ebitdaForecast = revForecast - expForecast;
      const ebitdaMargin  = revForecast > 0 ? (ebitdaForecast / revForecast * 100).toFixed(1) : '0';

      const prompt = `You are a financial forecasting expert for Al Futtaim Digital Services LLC (UAE technology company).
All figures in AED. Provide insights for the ${scenario.toUpperCase()} case FY2026 forecast.

${hasRealData ? '✅ Using REAL uploaded data from the budget file.' : '⚠️ Using estimated data — upload Budget file for accurate forecast.'}

BASE DATA (from ${hasRealData ? 'uploaded budget' : 'sample data'}):
- Prior Year Revenue: ${formatCurrency(priorRevenue)}
- Budget Revenue: ${formatCurrency(baseRevenue)}
- Budget Expenses: ${formatCurrency(baseExpenses)}
- Budget EBITDA: ${formatCurrency(baseEbitda)}

FY2026 ${scenario.toUpperCase()} CASE FORECAST:
- Revenue: ${formatCurrency(revForecast)} (${((revForecast/baseRevenue - 1)*100).toFixed(1)}% vs budget)
- Expenses: ${formatCurrency(expForecast)}
- EBITDA: ${formatCurrency(ebitdaForecast)} (${ebitdaMargin}% margin)
- Revenue multiplier applied: ${(multiplier.revenue * 100).toFixed(0)}%

Provide CFO-level insights (max 200 words):
1. Key assumptions driving this ${scenario} case
2. Top 2 risks to the forecast
3. One specific action to improve EBITDA margin
4. Confidence level (High/Medium/Low) and why`;

      const response = await callAI(prompt);
      setAiInsights(response);
    } catch (error: any) {
      alert('❌ Failed to generate forecast: ' + error.message);
    } finally {
      setAiGenerating(false);
    }
  };

  const handleExport = () => {
    try {
      const workbook = XLSX.utils.book_new();
      
      // Revenue sheet
      const revenueSheet = XLSX.utils.json_to_sheet(adjustedRevenueData.map((row: any) => ({
        Month: row.month,
        'Actual/Forecast': formatCurrency(row.actual || row.forecast),
        Budget: formatCurrency(row.budget),
        'Last Year': formatCurrency(row.lastYear),
        'vs Budget %': Number(row.variance_vs_budget || 0).toFixed(1) + '%',
        'vs LY %': Number(row.variance_vs_ly || 0).toFixed(1) + '%',
        Confidence: row.confidence ? row.confidence + '%' : 'N/A',
        Source: usingSampleRevenue ? DEMO_FORECAST_NOTICE : forecastSourceLabel(forecastSource, 'revenue'),
      })));
      XLSX.utils.book_append_sheet(workbook, revenueSheet, 'Revenue Forecast');

      // Expense sheet
      const expenseSheet = XLSX.utils.json_to_sheet(adjustedExpenseData.map((row: any) => ({
        Department: expenseDepartmentName(row),
        'Oct 25': formatCurrency(row.oct),
        'Nov 25': formatCurrency(row.nov),
        'Dec 25': formatCurrency(row.dec),
        'Q1 FY26': formatCurrency(row.q1),
        'Q2 FY26': formatCurrency(row.q2),
        'FY26 Total': formatCurrency(row.fy26),
        Budget: formatCurrency(row.budget),
        'Variance %': Number(row.variancePct || 0).toFixed(1) + '%',
        Source: usingSampleExpenses ? DEMO_FORECAST_NOTICE : forecastSourceLabel(forecastSource, 'expense'),
      })));
      XLSX.utils.book_append_sheet(workbook, expenseSheet, 'Expense Forecast');

      // Cash flow sheet
      const cashSheet = XLSX.utils.json_to_sheet(cashFlowForecastData.map(row => ({
        Week: row.weekLabel,
        Opening: formatCurrency(row.openingBalance),
        Inflows: formatCurrency(row.inflows.total),
        Outflows: formatCurrency(row.outflows.total),
        'Net CF': formatCurrency(row.netCashFlow),
        Closing: formatCurrency(row.closingBalance),
        Status: row.belowBuffer ? '🔴 Alert' : '🟢 OK',
        Source: DEMO_FORECAST_NOTICE,
      })));
      XLSX.utils.book_append_sheet(workbook, cashSheet, '13-Week Cash Flow');

      XLSX.writeFile(workbook, `Forecast_${scenario}_${new Date().toISOString().split('T')[0]}.xlsx`);
      alert('✅ Forecast exported to Excel successfully!');
    } catch (error: any) {
      alert('❌ Failed to export: ' + error.message);
    }
  };

  const totalRevenueForecast = adjustedRevenueData.reduce((sum: number, row: any) => sum + row.forecast, 0);
  const totalExpenseForecast = adjustedExpenseData.some((row: any) => row.fy26 === null || row.fy26 === undefined)
    ? Number.NaN
    : adjustedExpenseData.reduce((sum: number, row: any) => sum + row.fy26, 0);
  const netProfitForecast = totalRevenueForecast - totalExpenseForecast;
  const netMargin = totalRevenueForecast > 0 ? (netProfitForecast / totalRevenueForecast) * 100 : 0;
  if (netMargin > 50) {
    console.warn('Net margin unrealistic:', netMargin.toFixed(1) + '% — check expense data scaling (e.g. Lakhs vs Crores)');
  }

  const pushForecastToCommandCenter = useCallback(async () => {
    const totalRev = adjustedRevenueData.reduce((sum: number, row: any) => sum + (Number(row.forecast) || 0), 0);
    if (totalRev <= 0) return;
    const refBudget = adjustedRevenueData.reduce((sum: number, row: any) => sum + (Number(row.budget) || 0), 0);
    const ytd = adjustedRevenueData
      .filter((row: any) => row.isActual)
      .reduce((sum: number, row: any) => sum + (Number(row.actual) || Number(row.forecast) || 0), 0);
    await postCfoAgentRun(
      'fpa_forecast',
      {
        revenue_forecast: totalRev,
        forecast_fy_total: totalRev,
        reference_budget: refBudget,
        forecast_data: adjustedRevenueData,
        model_used: `${method}/${scenario}`,
        period: forecastPeriod,
        ytd_actual: ytd,
        months_elapsed: 10,
        months_remaining_in_fy: 2,
        company_id: tenantId,
      },
      tenantId
    );
  }, [adjustedRevenueData, method, scenario, forecastPeriod, tenantId]);

  useEffect(() => {
    if (totalRevenueForecast <= 0) return;
    if (!shouldPublishForecast(forecastSource) || usingSampleRevenue) return;
    const key = `${forecastPeriod}:${scenario}:${totalRevenueForecast.toFixed(0)}:${netProfitForecast.toFixed(0)}`;
    if (lastForecastCfoKey.current === key) return;
    lastForecastCfoKey.current = key;
    void pushForecastToCommandCenter().catch((e) => console.warn('[CFO] fpa_forecast', e));
  }, [forecastPeriod, scenario, totalRevenueForecast, netProfitForecast, pushForecastToCommandCenter, forecastSource, usingSampleRevenue]);

  const revenueYoY = forecastYoY(adjustedRevenueData);
  const formatAmount = (value: unknown): string => {
    const amount = displayForecastAmount(value);
    return amount === null ? '—' : formatCurrency(amount);
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-slate-50 p-6">
      {showingSampleForecast && (
        <div
          role="status"
          className="max-w-[1800px] mx-auto mb-6 bg-amber-100 border-2 border-amber-500 px-6 py-4 rounded-lg"
        >
          <p className="font-bold text-amber-950 tracking-wide">{DEMO_FORECAST_NOTICE}</p>
          <p className="text-sm text-amber-900 mt-1">
            {forecastSource.kind === 'missing'
              ? 'No uploaded actual, budget, or forecast series is available. Figures marked as sample are demo projections, not live company forecasts.'
              : 'Sample cash-flow, headcount, or incomplete forecast figures are demo data and are not live company projections.'}
          </p>
        </div>
      )}

      <div className="max-w-[1800px] mx-auto mb-6 grid grid-cols-1 md:grid-cols-4 gap-3">
        <div className="bg-white rounded-lg border border-gray-200 px-4 py-3 text-sm">
          <div className="font-semibold text-gray-900">{forecastSourceLabel(forecastSource, 'revenue')}</div>
          <div className="text-gray-600">{forecastSource.hasActual ? 'Actual inputs loaded' : 'Actual inputs missing'}</div>
        </div>
        <div className="bg-white rounded-lg border border-gray-200 px-4 py-3 text-sm">
          <div className="font-semibold text-gray-900">{forecastSourceLabel({ ...forecastSource, usingSampleExpenses }, 'expense')}</div>
          <div className="text-gray-600">{forecastSource.hasBudget ? 'Budget inputs loaded' : 'Budget inputs missing'}</div>
        </div>
        <div className="bg-white rounded-lg border border-gray-200 px-4 py-3 text-sm">
          <div className="font-semibold text-gray-900">{forecastSourceLabel(forecastSource, 'cash')}</div>
          <div className="text-gray-600">13-week cash flow uses sample figures</div>
        </div>
        <div className="bg-white rounded-lg border border-gray-200 px-4 py-3 text-sm">
          <div className="font-semibold text-gray-900">{forecastSourceLabel(forecastSource, 'sample')}</div>
          <div className="text-gray-600">
            {forecastSource.hasForecastUpload ? 'Uploaded forecast file present' : 'No uploaded forecast file'}
          </div>
        </div>
      </div>

      {(forecastSource.kind === 'missing' || forecastSource.kind === 'partial') && (
        <div className="max-w-[1800px] mx-auto mb-6 bg-yellow-50 border-b-2 border-yellow-400 px-6 py-4 rounded-lg">
          <p className="font-semibold text-yellow-900">
            {forecastSource.kind === 'missing'
              ? 'Upload actual, budget, or forecast data to generate a company forecast'
              : 'Forecast inputs are incomplete. Available company figures are shown separately from sample projections.'}
          </p>
          <p className="text-sm text-yellow-700 mt-1">
            {!forecastSource.hasActual ? 'Actual data is missing. ' : ''}
            {!forecastSource.hasBudget ? 'Budget data is missing. ' : ''}
            {!forecastSource.hasForecastUpload ? 'Forecast upload is missing.' : ''}
          </p>
        </div>
      )}

      {/* Header */}
      <div className="max-w-[1800px] mx-auto mb-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-4">
              <button
                onClick={() => navigate('/fpa')}
                className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
              >
                <ArrowLeft size={24} className="text-gray-700" />
              </button>
              <div>
                <div className="flex items-center gap-3">
                  <TrendingUp size={32} className="text-blue-600" />
                  <div>
                    <h1 className="text-3xl font-bold text-gray-900">🔮 Forecasting Engine</h1>
                    <p className="text-gray-600 mt-1">Revenue · Expenses · Cash Flow</p>
                  </div>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <button
                onClick={generateAIForecast}
                disabled={aiGenerating}
                className="flex items-center gap-2 px-4 py-2 bg-gradient-to-r from-purple-600 to-blue-600 text-white rounded-lg hover:from-purple-700 hover:to-blue-700 transition-colors disabled:opacity-50"
              >
                <Sparkles size={18} />
                {aiGenerating ? 'Generating...' : 'AI Forecast'}
              </button>
              <button
                onClick={handleExport}
                className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
              >
                <Download size={18} />
                Export
              </button>
            </div>
          </div>

          {/* Controls */}
          <div className="flex items-center gap-6">
            <div className="flex items-center gap-2">
              <span className="text-sm font-medium text-gray-700">Forecast Period:</span>
              <select
                value={forecastPeriod}
                onChange={(e) => setForecastPeriod(e.target.value)}
                className="px-3 py-1.5 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white text-gray-700"
              >
                <option>FY2026</option>
                <option>FY2027</option>
                <option>Q1 FY26</option>
                <option>Q2 FY26</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-sm font-medium text-gray-700">Method:</span>
              <select
                value={method}
                onChange={(e) => setMethod(e.target.value)}
                className="px-3 py-1.5 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white text-gray-700"
              >
                <option>AI-Assisted</option>
                <option>Trend-Based</option>
                <option>Manual Entry</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      {unmappedExpenseWarning(actualData) && (
        <div role="status" className="max-w-[1800px] mx-auto mb-6 bg-amber-50 border border-amber-300 px-6 py-4 rounded-lg">
          <p className="text-sm font-semibold text-amber-950">{unmappedExpenseWarning(actualData)}</p>
        </div>
      )}

      {/* Scenario Toggle */}
      <div className="max-w-[1800px] mx-auto mb-6">
        <ScenarioToggle scenario={scenario} onScenarioChange={setScenario} />
      </div>

      {/* Summary Cards */}
      <div className="max-w-[1800px] mx-auto mb-6">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-6">
          <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
            <div className="flex items-center gap-2 mb-2">
              <TrendingUp className="text-blue-600" size={20} />
              <span className="text-sm font-medium text-gray-600">FY2026 Revenue Forecast</span>
            </div>
            <div className="text-3xl font-bold text-gray-900 mb-1">
              {formatCurrency(totalRevenueForecast)}
            </div>
            <div className="text-sm text-gray-500">
              {usingSampleRevenue
                ? `${DEMO_FORECAST_NOTICE}. Sample YoY is not a company result.`
                : revenueYoY === null
                  ? 'YoY comparison unavailable'
                  : `vs prior year: ${revenueYoY >= 0 ? '+' : ''}${revenueYoY.toFixed(1)}% YoY`}
            </div>
          </div>

          <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
            <div className="flex items-center gap-2 mb-2">
              <DollarSign className="text-red-600" size={20} />
              <span className="text-sm font-medium text-gray-600">FY2026 Expense Forecast</span>
            </div>
            <div className="text-3xl font-bold text-gray-900 mb-1">
              {formatCurrency(totalExpenseForecast)}
            </div>
            <div className="text-sm text-gray-500">
              {usingSampleExpenses
                ? `${DEMO_FORECAST_NOTICE}. Sample YoY is not a company result.`
                : forecastSourceLabel(forecastSource, 'expense')}
            </div>
          </div>

          <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
            <div className="flex items-center gap-2 mb-2">
              <Wallet className="text-green-600" size={20} />
              <span className="text-sm font-medium text-gray-600">Net Profit Forecast</span>
            </div>
            <div className="text-3xl font-bold text-gray-900 mb-1">
              {formatCurrency(netProfitForecast)}
            </div>
            <div className="text-sm text-gray-500">
              Margin: {totalRevenueForecast > 0 ? ((netProfitForecast / totalRevenueForecast) * 100).toFixed(1) : '0.0'}%
              {(usingSampleRevenue || usingSampleExpenses) ? ` · ${DEMO_FORECAST_NOTICE}` : ''}
            </div>
          </div>

          <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
            <div className="flex items-center gap-2 mb-2">
              <Wallet className="text-purple-600" size={20} />
              <span className="text-sm font-medium text-gray-600">Week 13 Cash</span>
            </div>
            <div className="text-3xl font-bold text-gray-900 mb-1">
              {formatCurrency(3400000)}
            </div>
            <div className="text-sm text-amber-700">
              {DEMO_FORECAST_NOTICE}. Sample cash, not a company projection.
              {displayForecastAmount(actualData?.cashAndEquivalents) !== null
                ? ` Uploaded cash position: ${formatCurrency(Number(actualData.cashAndEquivalents))}.`
                : ''}
            </div>
          </div>
        </div>
      </div>

      {/* AI Insights */}
      {aiInsights && (
        <div className="max-w-[1800px] mx-auto mb-6">
          <div className="bg-gradient-to-br from-purple-50 to-blue-50 rounded-xl border-2 border-purple-200 p-6">
            <div className="flex items-center gap-2 mb-3">
              <Sparkles className="text-purple-600" size={20} />
              <h3 className="font-bold text-gray-900">AI Forecast Insights ({scenario.toUpperCase()} Case)</h3>
            </div>
            {(usingSampleRevenue || usingSampleExpenses) && (
              <p className="text-sm font-semibold text-amber-800 mb-2">{DEMO_FORECAST_NOTICE}. AI commentary based on sample inputs is not a live company forecast.</p>
            )}
            <p className="text-sm text-gray-700 whitespace-pre-line">{aiInsights}</p>
          </div>
        </div>
      )}

      {/* Tabs */}
      <div className="max-w-[1800px] mx-auto mb-6">
        <div className="flex items-center gap-2 border-b border-gray-200">
          <button
            onClick={() => setActiveTab('revenue')}
            className={`px-6 py-3 font-semibold transition-colors ${
              activeTab === 'revenue'
                ? 'text-blue-600 border-b-2 border-blue-600'
                : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            Revenue Forecast
          </button>
          <button
            onClick={() => setActiveTab('expense')}
            className={`px-6 py-3 font-semibold transition-colors ${
              activeTab === 'expense'
                ? 'text-blue-600 border-b-2 border-blue-600'
                : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            Expense Forecast
          </button>
          <button
            onClick={() => setActiveTab('cashflow')}
            className={`px-6 py-3 font-semibold transition-colors ${
              activeTab === 'cashflow'
                ? 'text-blue-600 border-b-2 border-blue-600'
                : 'text-gray-600 hover:text-gray-900'
            }`}
          >
            13-Week Cash Flow
          </button>
        </div>
      </div>

      {/* Tab Content */}
      <div className="max-w-[1800px] mx-auto">
        {/* Revenue Tab */}
        {activeTab === 'revenue' && (
          <div className="space-y-6">
            {/* Revenue Table */}
            <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Monthly Revenue Forecast</h3>
              <p className="text-sm font-semibold text-amber-800 mb-3">
                {usingSampleRevenue ? `${DEMO_FORECAST_NOTICE}. ` : ''}
                {forecastSourceLabel(forecastSource, 'revenue')}
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="py-3 px-4 text-left font-semibold text-gray-700">Month</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Actual/Forecast</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Budget</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Last Year</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">vs Budget</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">vs LY</th>
                      <th className="py-3 px-4 text-center font-semibold text-gray-700">Confidence</th>
                      <th className="py-3 px-4 text-center font-semibold text-gray-700">Method</th>
                    </tr>
                  </thead>
                  <tbody>
                    {adjustedRevenueData.map((row: any, idx: number) => (
                      <tr key={idx} className="border-b border-gray-100 hover:bg-gray-50">
                        <td className="py-3 px-4 font-medium text-gray-900">{row.month}</td>
                        <td className="py-3 px-4 text-right">
                          <div className="flex items-center justify-end gap-2">
                            <span>{formatCurrency(row.actual || row.forecast)}</span>
                            <span className={`text-xs px-2 py-0.5 rounded ${
                              usingSampleRevenue ? 'bg-amber-100 text-amber-800' : row.isActual ? 'bg-gray-100 text-gray-700' : 'bg-blue-100 text-blue-700'
                            }`}>
                              {usingSampleRevenue ? 'Sample' : row.isActual ? 'A' : 'F'}
                            </span>
                          </div>
                        </td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatCurrency(row.budget)}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatCurrency(row.lastYear)}</td>
                        <td className={`py-3 px-4 text-right font-semibold ${
                          row.variance_vs_budget >= 0 ? 'text-green-600' : 'text-red-600'
                        }`}>
                          {row.variance_vs_budget > 0 ? '+' : ''}{row.variance_vs_budget.toFixed(1)}%
                        </td>
                        <td className={`py-3 px-4 text-right font-semibold ${
                          row.variance_vs_ly >= 0 ? 'text-green-600' : 'text-red-600'
                        }`}>
                          {row.variance_vs_ly > 0 ? '+' : ''}{row.variance_vs_ly.toFixed(1)}%
                        </td>
                        <td className="py-3 px-4 text-center">
                          {row.confidence ? (
                            <div className="flex items-center justify-center gap-1">
                              <span className={`w-2 h-2 rounded-full ${
                                row.confidence >= 85 ? 'bg-green-500' : row.confidence >= 70 ? 'bg-amber-500' : 'bg-red-500'
                              }`}></span>
                              <span>{row.confidence}%</span>
                            </div>
                          ) : '—'}
                        </td>
                        <td className="py-3 px-4 text-center text-gray-600">
                          {usingSampleRevenue ? 'Sample' : row.method ? (typeof row.method === 'string' ? row.method.replace('_', ' ') : row.method) : 'AI Forecast'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Revenue Chart */}
            <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Revenue Forecast Chart</h3>
              {usingSampleRevenue && (
                <p className="text-sm font-semibold text-amber-800 mb-3">{DEMO_FORECAST_NOTICE}. Chart shows sample revenue, not a live company projection.</p>
              )}
              <ResponsiveContainer width="100%" height={350}>
                <ComposedChart data={adjustedRevenueData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" />
                  <XAxis dataKey="month" tick={{ fontSize: 12 }} />
                  <YAxis tickFormatter={(val) => formatCurrency(val)} tick={{ fontSize: 12 }} />
                  <Tooltip
                    formatter={(value: any) => formatCurrency(value)}
                    contentStyle={{ backgroundColor: '#fff', border: '1px solid #E5E7EB', borderRadius: '8px' }}
                  />
                  <Legend />
                  <ReferenceLine x="Nov 25" stroke="#EF4444" strokeDasharray="3 3" label="Today" />
                  <Bar dataKey="forecast" name="Forecast" fill="#3B82F6" />
                  <Line type="monotone" dataKey="budget" name="Budget" stroke="#F59E0B" strokeWidth={2} strokeDasharray="5 5" />
                  <Line type="monotone" dataKey="lastYear" name="Last Year" stroke="#9CA3AF" strokeWidth={2} strokeDasharray="3 3" />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}

        {/* Expense Tab */}
        {activeTab === 'expense' && (
          <div className="space-y-6">
            {/* Expense Table */}
            <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Expense Forecast by Department</h3>
              <p className="text-sm font-semibold text-amber-800 mb-3">
                {usingSampleExpenses ? `${DEMO_FORECAST_NOTICE}. ` : ''}
                {forecastSourceLabel({ ...forecastSource, usingSampleExpenses }, 'expense')}
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="py-3 px-4 text-left font-semibold text-gray-700">Department</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Oct (A)</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Nov (F)</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Dec (F)</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Q1 (F)</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Q2 (F)</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">FY26 (F)</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Budget</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Var %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {adjustedExpenseData.map((row: any, idx: number) => (
                      <tr key={idx} className="border-b border-gray-100 hover:bg-gray-50">
                        <td className="py-3 px-4 font-medium text-gray-900">{expenseDepartmentName(row)}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatAmount(row.oct)}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatAmount(row.nov)}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatAmount(row.dec)}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatAmount(displayForecastAmount(row.q1) === null ? null : Number(row.q1) * multiplier.expenses)}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatAmount(displayForecastAmount(row.q2) === null ? null : Number(row.q2) * multiplier.expenses)}</td>
                        <td className="py-3 px-4 text-right font-semibold text-gray-900">{formatAmount(row.fy26)}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatAmount(row.budget)}</td>
                        <td className={`py-3 px-4 text-right font-semibold ${
                          Number(row.variancePct) > 0 ? 'text-green-600' : 'text-red-600'
                        }`}>
                          {displayForecastAmount(row.variancePct) === null ? '—' : `${Number(row.variancePct) > 0 ? '+' : ''}${Number(row.variancePct).toFixed(1)}%`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Headcount Forecast */}
            <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Headcount Forecast</h3>
              <p className="text-sm font-semibold text-amber-800 mb-3">
                {forecastSource.usingSampleHeadcount ? `${DEMO_FORECAST_NOTICE}. ` : ''}
                {forecastSourceLabel(forecastSource, 'headcount')}
              </p>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="py-3 px-4 text-left font-semibold text-gray-700">Department</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Current</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">+New Hires</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">-Attrition</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Q1 End</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Q2 End</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">FY26 End</th>
                    </tr>
                  </thead>
                  <tbody>
                    {headcountForecastData.map((row, idx) => (
                      <tr key={idx} className="border-b border-gray-100 hover:bg-gray-50">
                        <td className="py-3 px-4 font-medium text-gray-900">{row.department}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{row.current}</td>
                        <td className="py-3 px-4 text-right text-green-600">+{row.newHires}</td>
                        <td className="py-3 px-4 text-right text-red-600">-{row.attrition}</td>
                        <td className="py-3 px-4 text-right font-semibold text-gray-900">{row.q1End}</td>
                        <td className="py-3 px-4 text-right font-semibold text-gray-900">{row.q2End}</td>
                        <td className="py-3 px-4 text-right font-bold text-blue-600">{row.fy26End}</td>
                      </tr>
                    ))}
                    <tr className="bg-blue-50 font-bold">
                      <td className="py-3 px-4 text-gray-900">Total</td>
                      <td className="py-3 px-4 text-right text-gray-900">
                        {headcountForecastData.reduce((sum, row) => sum + row.current, 0)}
                      </td>
                      <td className="py-3 px-4 text-right text-green-600">
                        +{headcountForecastData.reduce((sum, row) => sum + row.newHires, 0)}
                      </td>
                      <td className="py-3 px-4 text-right text-red-600">
                        -{headcountForecastData.reduce((sum, row) => sum + row.attrition, 0)}
                      </td>
                      <td className="py-3 px-4 text-right text-gray-900">
                        {headcountForecastData.reduce((sum, row) => sum + row.q1End, 0)}
                      </td>
                      <td className="py-3 px-4 text-right text-gray-900">
                        {headcountForecastData.reduce((sum, row) => sum + row.q2End, 0)}
                      </td>
                      <td className="py-3 px-4 text-right text-blue-600">
                        {headcountForecastData.reduce((sum, row) => sum + row.fy26End, 0)}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* Cash Flow Tab */}
        {activeTab === 'cashflow' && (
          <div className="space-y-6">
            <div className="bg-amber-100 border-2 border-amber-500 px-6 py-4 rounded-lg">
              <p className="font-bold text-amber-950">{DEMO_FORECAST_NOTICE}</p>
              <p className="text-sm text-amber-900 mt-1">13-week cash flow, alerts, and AR/AP schedules are sample figures, not live company projections.</p>
            </div>
            {/* Cash Flow Alerts */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              {cashFlowAlerts.filter(alert => alert.severity === 'critical' || alert.severity === 'warning').slice(0, 3).map(alert => (
                <div
                  key={alert.week}
                  className={`p-4 rounded-lg border-2 ${
                    alert.severity === 'critical'
                      ? 'border-red-200 bg-red-50'
                      : 'border-amber-200 bg-amber-50'
                  }`}
                >
                  <div className="flex items-center gap-2 mb-2">
                    <AlertCircle className={alert.severity === 'critical' ? 'text-red-600' : 'text-amber-600'} size={20} />
                    <span className="font-bold text-gray-900">{alert.weekLabel}</span>
                  </div>
                  <p className="text-sm text-gray-700 mb-2">{alert.message}</p>
                  {alert.action && (
                    <div className="text-xs text-gray-600 bg-white px-2 py-1 rounded border border-gray-200">
                      <span className="font-semibold">Action:</span> {alert.action}
                    </div>
                  )}
                </div>
              ))}
            </div>

            {/* Cash Flow Table */}
            <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">13-Week Rolling Cash Flow</h3>
              <p className="text-sm font-semibold text-amber-800 mb-3">{DEMO_FORECAST_NOTICE}. Sample cash flow, not a company projection.</p>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="py-3 px-4 text-left font-semibold text-gray-700">Week</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Opening</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Inflows</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Outflows</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Net CF</th>
                      <th className="py-3 px-4 text-right font-semibold text-gray-700">Closing</th>
                      <th className="py-3 px-4 text-center font-semibold text-gray-700">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cashFlowForecastData.map((row, idx) => (
                      <tr key={idx} className={`border-b border-gray-100 ${row.belowBuffer ? 'bg-red-50' : 'hover:bg-gray-50'}`}>
                        <td className="py-3 px-4 font-medium text-gray-900">{row.weekLabel}</td>
                        <td className="py-3 px-4 text-right text-gray-600">{formatCurrency(row.openingBalance)}</td>
                        <td className="py-3 px-4 text-right text-green-600">{formatCurrency(row.inflows.total)}</td>
                        <td className="py-3 px-4 text-right text-red-600">{formatCurrency(row.outflows.total)}</td>
                        <td className={`py-3 px-4 text-right font-semibold ${
                          row.netCashFlow >= 0 ? 'text-green-600' : 'text-red-600'
                        }`}>
                          {row.netCashFlow >= 0 ? '+' : ''}{formatCurrency(row.netCashFlow)}
                        </td>
                        <td className="py-3 px-4 text-right font-bold text-gray-900">{formatCurrency(row.closingBalance)}</td>
                        <td className="py-3 px-4 text-center text-2xl">
                          {row.belowBuffer ? '🔴' : '🟢'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Cash Flow Chart */}
            <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
              <h3 className="text-lg font-bold text-gray-900 mb-4">Cash Flow Waterfall</h3>
              <p className="text-sm font-semibold text-amber-800 mb-3">{DEMO_FORECAST_NOTICE}. Sample cash-flow chart.</p>
              <ResponsiveContainer width="100%" height={350}>
                <ComposedChart data={cashFlowForecastData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" />
                  <XAxis dataKey="weekLabel" tick={{ fontSize: 11 }} angle={-45} textAnchor="end" height={80} />
                  <YAxis tickFormatter={(val) => formatCurrency(val)} tick={{ fontSize: 12 }} />
                  <Tooltip
                    formatter={(value: any) => formatCurrency(value)}
                    contentStyle={{ backgroundColor: '#fff', border: '1px solid #E5E7EB', borderRadius: '8px' }}
                  />
                  <Legend />
                  <ReferenceLine y={1000000} stroke="#EF4444" strokeDasharray="5 5" label="Min Buffer" />
                  <Area
                    type="monotone"
                    dataKey="closingBalance"
                    name="Closing Balance"
                    fill="#3B82F6"
                    stroke="#3B82F6"
                    fillOpacity={0.3}
                  />
                  <Bar dataKey="inflows.total" name="Inflows" fill="#10B981" />
                  <Bar dataKey="outflows.total" name="Outflows" fill="#EF4444" />
                </ComposedChart>
              </ResponsiveContainer>
            </div>

            {/* AR/AP Schedule */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
                <h3 className="text-lg font-bold text-gray-900 mb-4">AR Collections Schedule</h3>
                <p className="text-sm font-semibold text-amber-800 mb-3">{DEMO_FORECAST_NOTICE}. Sample AR schedule.</p>
                <div className="space-y-3">
                  <div className="flex justify-between items-center py-2 border-b border-gray-200">
                    <span className="text-sm text-gray-600">Overdue (&gt;60 days)</span>
                    <span className="font-bold text-red-600">{formatCurrency(arSchedule.overdue)}</span>
                  </div>
                  <div className="flex justify-between items-center py-2 border-b border-gray-200">
                    <span className="text-sm text-gray-600">Due this week</span>
                    <span className="font-bold text-gray-900">{formatCurrency(arSchedule.dueThisWeek)}</span>
                  </div>
                  <div className="flex justify-between items-center py-2 border-b border-gray-200">
                    <span className="text-sm text-gray-600">Due next 2 weeks</span>
                    <span className="font-bold text-gray-900">{formatCurrency(arSchedule.dueNext2Weeks)}</span>
                  </div>
                  <div className="flex justify-between items-center py-2">
                    <span className="text-sm text-gray-600">Due this month</span>
                    <span className="font-bold text-blue-600">{formatCurrency(arSchedule.dueThisMonth)}</span>
                  </div>
                </div>
              </div>

              <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
                <h3 className="text-lg font-bold text-gray-900 mb-4">AP Payments Schedule</h3>
                <p className="text-sm font-semibold text-amber-800 mb-3">{DEMO_FORECAST_NOTICE}. Sample AP schedule.</p>
                <div className="space-y-3">
                  <div className="flex justify-between items-center py-2 border-b border-gray-200">
                    <span className="text-sm text-gray-600">Due this week</span>
                    <span className="font-bold text-gray-900">{formatCurrency(apSchedule.dueThisWeek)}</span>
                  </div>
                  <div className="flex justify-between items-center py-2 border-b border-gray-200">
                    <span className="text-sm text-gray-600">Due next 2 weeks</span>
                    <span className="font-bold text-gray-900">{formatCurrency(apSchedule.dueNext2Weeks)}</span>
                  </div>
                  <div className="flex justify-between items-center py-2 border-b border-gray-200">
                    <span className="text-sm text-gray-600">Payroll (Week 4)</span>
                    <span className="font-bold text-red-600">{formatCurrency(3200000)}</span>
                  </div>
                  <div className="flex justify-between items-center py-2">
                    <span className="text-sm text-gray-600">Tax payment (Week 6)</span>
                    <span className="font-bold text-red-600">{formatCurrency(1700000)}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default ForecastingEngine;
