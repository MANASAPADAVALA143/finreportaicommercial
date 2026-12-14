import React, { useState, useMemo, useCallback, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, BarChart2, GitCompare, Dices } from 'lucide-react';
import { ScenarioControlPanel } from '../../components/scenario/ScenarioControlPanel';
import { ScenarioKPIBar } from '../../components/scenario/ScenarioKPIBar';
import { LivePLView } from '../../components/scenario/LivePLView';
import { CompareView } from '../../components/scenario/CompareView';
import { MonteCarloView } from '../../components/scenario/MonteCarloView';
import type { ScenarioType, ScenarioAssumptions, ScenarioResult } from '../../types/scenarioEngine';
import { DEFAULT_ASSUMPTIONS } from '../../types/scenarioEngine';
import { calculateScenario } from '../../services/scenarioCalculator';
import { loadFPAData } from '../../services/fpaDataService';
import { formatFpaAmount, scenarioBaseFromSource } from '../../utils/fpaReportingIntegrity';
import { loadFpaCurrencyPreference } from '../../utils/fpaDataLoader';
import { readFpaScopedRecord, writeFpaScopedRecord } from '../../utils/fpaScopedStorage';
import { useFpaScopedDataEpoch } from '../../hooks/useFpaScopedDataEpoch';
import { api } from '../../services/api';
import toast from 'react-hot-toast';

type ViewTab = 'live' | 'compare' | 'monte';

const SCENARIO_LABELS: Record<ScenarioType, string> = {
  base: 'Base',
  growth: 'Growth',
  conservative: 'Conservative',
  stress: 'Stress',
};

const BASE_REVENUE_CR = 40;
const OPENING_CASH_CR = 8;

function buildResult(
  assumptions: ScenarioAssumptions,
  type: ScenarioType,
  aiNarrative = '',
  baseRevenueCr = BASE_REVENUE_CR,
  openingCashCr = OPENING_CASH_CR,
  assumptionScale = 1,
): ScenarioResult {
  const calc = calculateScenario(assumptions, type, baseRevenueCr, openingCashCr, assumptionScale);
  return { ...calc, aiNarrative };
}

const SNAPSHOT_KEY = 'fpa_scenario_snapshots';

interface SavedSnapshot {
  id: string;
  name: string;
  scenarioType: ScenarioType;
  assumptions: ScenarioAssumptions;
  savedAt: string;
  kpis: ScenarioResult['annualKPIs'];
}

export const ScenarioEngine: React.FC = () => {
  const navigate = useNavigate();
  const [scenarioType, setScenarioType] = useState<ScenarioType>('base');
  const [assumptions, setAssumptions] = useState<ScenarioAssumptions>(DEFAULT_ASSUMPTIONS.base);
  const [viewTab, setViewTab] = useState<ViewTab>('live');
  const [fpaData, setFpaData] = useState<ReturnType<typeof loadFPAData>>(null);
  const [aiNarratives, setAiNarratives] = useState<Record<ScenarioType, string>>({
    base: '',
    growth: '',
    conservative: '',
    stress: '',
  });

  useFpaScopedDataEpoch({
    clear: () => {
      setFpaData(null);
      setAiNarratives({ base: '', growth: '', conservative: '', stress: '' });
    },
    reload: (key, stillCurrent) => {
      const next = loadFPAData();
      if (!stillCurrent(key)) return;
      setFpaData(next);
    },
  });

  const scenarioBase = scenarioBaseFromSource(fpaData as { totalRevenue?: unknown; cashAndEquivalents?: unknown; currency?: unknown } | null);
  const baseRevenueCr = scenarioBase.assumptionDefaults ? BASE_REVENUE_CR : scenarioBase.revenue;
  const openingCashMissing = !scenarioBase.assumptionDefaults && scenarioBase.cash === null;
  const openingCashCr = scenarioBase.assumptionDefaults ? OPENING_CASH_CR : (scenarioBase.cash ?? 0);
  const assumptionScale = scenarioBase.assumptionDefaults ? 1 : scenarioBase.revenue / BASE_REVENUE_CR;
  const scenarioCurrency = scenarioBase.currency || loadFpaCurrencyPreference();
  const money = (value: number) => formatFpaAmount(value, scenarioCurrency);

  const baseResult = useMemo(
    () => buildResult(DEFAULT_ASSUMPTIONS.base, 'base', '', baseRevenueCr, openingCashCr, assumptionScale),
    [baseRevenueCr, openingCashCr, assumptionScale]
  );

  const currentResult = useMemo(() => {
    const narrative = aiNarratives[scenarioType];
    return buildResult(assumptions, scenarioType, narrative, baseRevenueCr, openingCashCr, assumptionScale);
  }, [assumptions, scenarioType, aiNarratives, baseRevenueCr, openingCashCr, assumptionScale]);

  const allResults = useMemo(
    () =>
      (['base', 'growth', 'conservative', 'stress'] as ScenarioType[]).reduce(
        (acc, t) => {
          const a = t === scenarioType ? assumptions : DEFAULT_ASSUMPTIONS[t];
          acc[t] = buildResult(a, t, aiNarratives[t] || '', baseRevenueCr, openingCashCr, assumptionScale);
          return acc;
        },
        {} as Record<ScenarioType, ScenarioResult>
      ),
    [assumptions, scenarioType, aiNarratives, baseRevenueCr, openingCashCr, assumptionScale]
  );

  const generateNarrative = useCallback(async (type: ScenarioType, result: ScenarioResult) => {
    const base = allResults.base;
    const prompt = `You are a senior CFO advisor analyzing financial scenarios.

Scenario: ${type.toUpperCase()} CASE
These figures are simulated scenario outputs, not actual financial results.
Annual Revenue:    ${money(result.annualKPIs.revenue)}
Gross Margin:      ${result.annualKPIs.grossMarginPct}%
EBITDA:            ${money(result.annualKPIs.ebitda)} (${result.annualKPIs.ebitdaMarginPct}%)
Net Profit:        ${money(result.annualKPIs.netProfit)}
End Cash:          ${openingCashMissing ? 'Unavailable' : money(result.annualKPIs.endCash)}

vs Base Case:
Revenue delta:     ${money(result.annualKPIs.revenue - base.annualKPIs.revenue)}
EBITDA delta:      ${money(result.annualKPIs.ebitda - base.annualKPIs.ebitda)}

Key assumptions used:
Revenue Growth: ${result.assumptions.revenueGrowthRate}%
Churn Rate: ${result.assumptions.churnRate}%
COGS: ${result.assumptions.cogsPercent}%

Write a 3-sentence CFO-level narrative:
1. Overall performance summary vs base
2. Key driver of difference
3. One risk or recommendation

Be specific with numbers. Professional tone. No bullet points.`;

    try {
      const res = await api.analyzeWithNova(prompt);
      const text = typeof res === 'string' ? res : (res.response ?? res.analysis ?? JSON.stringify(res));
      setAiNarratives((prev) => ({ ...prev, [type]: text }));
    } catch {
      const fallback =
        `Simulated ${SCENARIO_LABELS[type]} scenario output, not an actual financial result: revenue ${money(result.annualKPIs.revenue)}, ` +
        `EBITDA ${money(result.annualKPIs.ebitda)} (${result.annualKPIs.ebitdaMarginPct.toFixed(1)}% margin). ` +
        `Net profit ${money(result.annualKPIs.netProfit)}. End cash ${openingCashMissing ? 'Unavailable' : money(result.annualKPIs.endCash)}.`;
      setAiNarratives((prev) => ({ ...prev, [type]: fallback }));
      toast.error('AI narrative unavailable, using summary');
    }
  }, [allResults.base]);

  useEffect(() => {
    if (!aiNarratives[scenarioType]) {
      generateNarrative(scenarioType, currentResult);
    }
  }, [scenarioType]);

  const handleScenarioChange = (t: ScenarioType) => {
    setScenarioType(t);
    setAssumptions(DEFAULT_ASSUMPTIONS[t]);
  };

  const handleSaveSnapshot = () => {
    const snap: SavedSnapshot = {
      id: Date.now().toString(),
      name: `${SCENARIO_LABELS[scenarioType]} - ${new Date().toLocaleString()}`,
      scenarioType,
      assumptions: { ...assumptions },
      savedAt: new Date().toISOString(),
      kpis: { ...currentResult.annualKPIs },
    };
    try {
      const stored = readFpaScopedRecord(SNAPSHOT_KEY);
      const list: SavedSnapshot[] = Array.isArray(stored?.snapshots)
        ? stored.snapshots
        : Array.isArray(stored)
          ? stored
          : [];
      list.unshift(snap);
      const ok = writeFpaScopedRecord(
        SNAPSHOT_KEY,
        { snapshots: list.slice(0, 20) },
        {
          sourceKind: 'module_upload',
          sourceLabel: 'Scenario snapshot',
          writer: 'ScenarioEngine',
          mode: 'explicit',
          period: 'n/a',
        },
      );
      if (!ok) throw new Error('scope unavailable');
      toast.success('Scenario snapshot saved');
    } catch {
      toast.error('Failed to save snapshot');
    }
  };

  return (
    <div className="min-h-screen bg-[#0A0F1E] text-[#F1F5F9]">
      <div className="border-b border-[#1E2D45] bg-[#0D1426] px-4 py-3">
        <div className="flex items-center gap-4">
          <button
            onClick={() => navigate('/fpa')}
            className="flex items-center gap-2 text-sm text-[#94A3B8] hover:text-[#F1F5F9]"
          >
            <ArrowLeft className="w-4 h-4" />
            Back
          </button>
          <div className="text-sm text-[#64748B]">FinReportAI / FP&A / Scenario Engine</div>
        </div>
      </div>

      <div className="flex h-[calc(100vh-56px)]">
        <ScenarioControlPanel
          scenarioType={scenarioType}
          assumptions={assumptions}
          onScenarioChange={handleScenarioChange}
          onAssumptionsChange={setAssumptions}
          onSaveSnapshot={handleSaveSnapshot}
        />

        <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
          <ScenarioKPIBar
            kpis={currentResult.annualKPIs}
            baseKPIs={baseResult.annualKPIs}
            isBaseCase={scenarioType === 'base'}
            currency={scenarioCurrency}
            cashUnavailable={openingCashMissing}
          />

          <div className="flex items-center gap-2 p-2 border-b border-[#1E2D45] bg-[#0D1426]">
            {(
              [
                { id: 'live' as const, label: 'Live P&L', Icon: BarChart2 },
                { id: 'compare' as const, label: 'Compare', Icon: GitCompare },
                { id: 'monte' as const, label: 'Monte Carlo', Icon: Dices },
              ] as const
            ).map(({ id, label, Icon }) => (
              <button
                key={id}
                onClick={() => setViewTab(id)}
                className={`flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                  viewTab === id
                    ? 'bg-[#3B82F6] text-white'
                    : 'text-[#94A3B8] hover:bg-[#111827] hover:text-[#F1F5F9]'
                }`}
              >
                <Icon className="w-4 h-4" />
                {label}
              </button>
            ))}
          </div>

          <div className="flex-1 overflow-y-auto p-6">
            {!fpaData && (
              <div className="mb-4 rounded-lg bg-[#1E2D45] border border-[#334155] px-4 py-3 text-sm text-[#94A3B8]">
                Upload source data to base scenarios on company figures. Until then, default base revenue (40) and opening cash (8) are scenario assumptions, not actual financial results. Currency is unavailable until a source currency is present.
              </div>
            )}
            {fpaData && (
              <div className="mb-4 rounded-lg bg-[#1E2D45] border border-[#334155] px-4 py-3 text-sm text-[#94A3B8]">
                Source revenue {money(baseRevenueCr)} is an actual source amount. Scenario outputs below are simulated. Opening cash {openingCashMissing ? 'is unavailable' : `source amount ${money(openingCashCr)}`}. Currency: {scenarioCurrency || 'currency unavailable'}.
                {scenarioBase.assumptionDefaults ? ' Displayed defaults are assumptions.' : ''}
              </div>
            )}
            {viewTab === 'live' && (
              <LivePLView
                result={currentResult}
                baseResult={baseResult}
                currency={scenarioCurrency}
                onRegenerateNarrative={() => generateNarrative(scenarioType, currentResult)}
              />
            )}
            {viewTab === 'compare' && <CompareView results={allResults} currency={scenarioCurrency} />}
            {viewTab === 'monte' && (
              <MonteCarloView
                baseAssumptions={assumptions}
                baseAnnualRevenue={baseRevenueCr}
                openingCashCr={openingCashCr}
                assumptionScale={assumptionScale}
                currency={scenarioCurrency}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
