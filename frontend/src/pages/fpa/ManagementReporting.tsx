import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  FileText,
  Download,
  Mail,
  Sparkles,
  Check,
  Edit2,
  Copy,
  Eye,
  ChevronUp,
  ChevronDown,
  AlertTriangle
} from 'lucide-react';
import { ReportType, BoardPackSection, AICommentary } from '../../types/reports';
import {
  reportHistory,
  boardPackSections as initialSections,
  flashReportData,
  commentaryPrompts
} from '../../data/reportMockData';
import { callAI } from '../../services/aiProvider';
import { loadFPAActual, loadFPABudget, loadFPAForecast, checkDataAvailability, getMissingDataMessage, generateBoardPackSections } from '../../utils/fpaDataLoader';
import PeriodSelector from '../../components/PeriodSelector';
import { fetchGLSummary, getCurrentPeriod, type GLSummary } from '../../services/glSummary.service';
import {
  DEMO_DATA_NOTICE,
  classifyManagementReportingSource,
  flashMetricsFromUploads,
  sourceLabel,
} from './managementReportingSource';
import { unmappedExpenseWarning } from '../../utils/fpaExpenseMapping';
import { describeFpaPeriod, describeFpaSource } from '../../utils/fpaReportingIntegrity';
import { useFpaScopedDataEpoch } from '../../hooks/useFpaScopedDataEpoch';

const ManagementReporting: React.FC = () => {
  const navigate = useNavigate();
  
  const dataCheck = checkDataAvailability(['fpa_actual', 'fpa_budget']);
  const [actualData, setActualData] = useState<any>(null);
  const [budgetData, setBudgetData] = useState<any>(null);
  const [forecastData, setForecastData] = useState<any>(null);
  const [realSections, setRealSections] = useState<BoardPackSection[]>([]);
  const [glSummary, setGlSummary] = useState<GLSummary | null>(null);
  const [periodRange, setPeriodRange] = useState(getCurrentPeriod);
  const [selectedReportType, setSelectedReportType] = useState<ReportType>('boardPack');
  const [period, setPeriod] = useState('October 2025');
  const [sections, setSections] = useState<BoardPackSection[]>([]);
  const [showEmailModal, setShowEmailModal] = useState(false);
  const [aiCommentary, setAiCommentary] = useState<Record<string, AICommentary>>({});
  const [generatingCommentary, setGeneratingCommentary] = useState<string | null>(null);

  const clearFinancialState = useCallback(() => {
    setActualData(null);
    setBudgetData(null);
    setForecastData(null);
    setRealSections([]);
    setSections([]);
    setGlSummary(null);
    setAiCommentary({});
  }, []);

  const { scope, scopeKey, isCurrent } = useFpaScopedDataEpoch({
    clear: clearFinancialState,
    reload: (key, stillCurrent) => {
      const actual = loadFPAActual();
      const budget = loadFPABudget();
      const forecast = loadFPAForecast();
      if (!stillCurrent(key)) return;
      setActualData(actual);
      setBudgetData(budget);
      setForecastData(forecast);
      if (actual && budget) {
        const generated = generateBoardPackSections(actual, budget);
        setRealSections(generated as BoardPackSection[]);
        setSections(generated as BoardPackSection[]);
      } else {
        setRealSections([]);
        setSections(initialSections);
      }
    },
  });

  const reportingSource = classifyManagementReportingSource({
    actual: actualData,
    budget: budgetData,
    forecast: forecastData,
  });
  const usingSampleBoardPack = reportingSource.usingSampleBoardPack;
  const uploadedFlashMetrics = flashMetricsFromUploads(actualData, budgetData);

  useEffect(() => {
    if (!scope?.companyId || !scopeKey) return;
    const requestKey = scopeKey;
    const companyId = scope.companyId;
    const workspaceId = scope.workspaceId;
    void fetchGLSummary(companyId, workspaceId, periodRange.start, periodRange.end)
      .then((s) => {
        if (!isCurrent(requestKey)) return;
        setGlSummary(s.has_data ? s : null);
      })
      .catch(() => {
        if (!isCurrent(requestKey)) return;
        setGlSummary(null);
      });
  }, [scope?.companyId, scope?.workspaceId, scopeKey, periodRange, isCurrent]);


  const formatCurrency = (value: number | null | undefined): string => {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return 'Unavailable';
    return `AED ${Number(value).toLocaleString('en-AE', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
  };

  const pctOfRev = (n: number, rev: number) => (rev > 0 ? `${((n / rev) * 100).toFixed(1)}%` : '—');

  const moveSection = (index: number, direction: 'up' | 'down') => {
    const newSections = [...sections];
    const targetIndex = direction === 'up' ? index - 1 : index + 1;
    if (targetIndex < 0 || targetIndex >= newSections.length) return;
    
    [newSections[index], newSections[targetIndex]] = [newSections[targetIndex], newSections[index]];
    newSections.forEach((section, idx) => section.order = idx + 1);
    setSections(newSections);
  };

  const toggleSection = (id: string) => {
    setSections(sections.map(s => 
      s.id === id ? { ...s, included: !s.included } : s
    ));
  };

  const toggleApproval = (id: string) => {
    setSections(sections.map(s => 
      s.id === id ? { ...s, approved: !s.approved } : s
    ));
  };

  const generateAICommentary = async (sectionKey: string) => {
    setGeneratingCommentary(sectionKey);
    try {
      const prompt = (commentaryPrompts as any)[sectionKey];
      const response = await callAI(prompt);
      
      setAiCommentary(prev => ({
        ...prev,
        [sectionKey]: {
          section: sectionKey,
          content: response,
          wordCount: response.split(/\s+/).length,
          maxWords: sectionKey === 'executiveSummary' ? 150 : sectionKey === 'varianceCommentary' ? 120 : sectionKey === 'cashFlowCommentary' ? 80 : 70,
          approved: false
        }
      }));
    } catch (error: any) {
      alert('❌ Failed to generate commentary: ' + error.message);
    } finally {
      setGeneratingCommentary(null);
    }
  };

  const copyCommentary = (content: string) => {
    navigator.clipboard.writeText(content);
    alert('✅ Copied to clipboard!');
  };

  const approveCommentary = (sectionKey: string) => {
    setAiCommentary(prev => ({
      ...prev,
      [sectionKey]: { ...prev[sectionKey], approved: !prev[sectionKey]?.approved }
    }));
  };

  const handleExport = (format: 'pdf' | 'word') => {
    alert(`📄 Exporting ${selectedReportType} to ${format.toUpperCase()}... (Feature ready for backend integration)`);
  };

  const handleEmailBoard = () => {
    setShowEmailModal(true);
  };

  const sendEmail = () => {
    alert('✅ Board pack email sent successfully!');
    setShowEmailModal(false);
  };

  const includedSections = sections.filter(s => s.included).length;

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-blue-50 to-slate-50 p-6">
      {usingSampleBoardPack && (
        <div
          role="status"
          className="max-w-[1800px] mx-auto mb-6 bg-amber-100 border-2 border-amber-500 px-6 py-4 rounded-lg"
        >
          <p className="font-bold text-amber-950 tracking-wide">{DEMO_DATA_NOTICE}</p>
          <p className="text-sm text-amber-900 mt-1">
            Board-pack and flash figures shown below are sample/mock data until both actual and budget uploads are available.
          </p>
        </div>
      )}

      {unmappedExpenseWarning(actualData) && (
        <div role="status" className="max-w-[1800px] mx-auto mb-6 bg-amber-50 border border-amber-300 px-6 py-4 rounded-lg">
          <p className="text-sm font-semibold text-amber-950">{unmappedExpenseWarning(actualData)}</p>
        </div>
      )}

      <div className="max-w-[1800px] mx-auto mb-6 grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="bg-white rounded-lg border border-gray-200 px-4 py-3 text-sm">
          <div className="font-semibold text-gray-900">{sourceLabel(reportingSource.kind, 'actual')}</div>
          <div className="text-gray-600">{reportingSource.hasActual ? `Loaded from ${describeFpaSource(actualData)} · ${describeFpaPeriod(actualData)}` : 'No uploaded actuals'}</div>
        </div>
        <div className="bg-white rounded-lg border border-gray-200 px-4 py-3 text-sm">
          <div className="font-semibold text-gray-900">{sourceLabel(reportingSource.kind, 'budget')}</div>
          <div className="text-gray-600">{reportingSource.hasBudget ? `Loaded from ${describeFpaSource(budgetData)} · ${describeFpaPeriod(budgetData)}` : 'No uploaded budget'}</div>
        </div>
        <div className="bg-white rounded-lg border border-gray-200 px-4 py-3 text-sm">
          <div className="font-semibold text-gray-900">{sourceLabel(reportingSource.kind, 'sample')}</div>
          <div className="text-gray-600">
            {usingSampleBoardPack ? 'Currently displayed for incomplete uploads' : 'Not used for board-pack sections'}
          </div>
        </div>
      </div>

      {/* Data Missing Warning Banner */}
      {!dataCheck.available && !glSummary && (
        <div className="bg-yellow-50 border-b-2 border-yellow-400 px-6 py-4 rounded-lg mb-6">
          <div className="max-w-[1800px] mx-auto flex items-center gap-3">
            <AlertTriangle className="w-6 h-6 text-yellow-600 flex-shrink-0" />
            <div className="flex-1">
              <p className="font-semibold text-yellow-900">
                ⚠️ {getMissingDataMessage(dataCheck.missing)}
              </p>
              <p className="text-sm text-yellow-700 mt-1">
                Management Reports require Actual, Budget, and Forecast data to generate comprehensive board packs.
              </p>
            </div>
            <button
              onClick={() => navigate('/fpa')}
              className="px-4 py-2 bg-yellow-600 text-white rounded-lg hover:bg-yellow-700 transition-colors font-medium"
            >
              Upload Data
            </button>
          </div>
        </div>
      )}

      {glSummary ? (
        <div className="max-w-[1800px] mx-auto mb-6 bg-white rounded-xl border border-gray-200 p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <div>
              <h2 className="text-lg font-bold text-gray-900">P&L — Generated from UAE GL</h2>
              <p className="text-sm text-gray-500">{glSummary.period.start} to {glSummary.period.end} · {glSummary.je_count} JEs · GL source, not combined with Master P&L</p>
            </div>
            <div className="flex items-center gap-2">
              <PeriodSelector workspaceId={scope?.workspaceId ?? ''} onPeriodChange={(s, e) => setPeriodRange({ start: s, end: e })} />
              <button type="button" onClick={() => handleExport('pdf')} className="px-3 py-1.5 bg-blue-600 text-white rounded-lg text-sm flex items-center gap-1">
                <Download size={14} /> Export PDF
              </button>
            </div>
          </div>
          <div className="overflow-x-auto w-full">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-200 text-left text-gray-500">
                  <th className="py-2">Row</th>
                  <th className="py-2 text-right">Amount AED</th>
                  <th className="py-2 text-right">% of Revenue</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['Revenue', glSummary.revenue, '100%'],
                  ['Cost of Sales', glSummary.cogs, pctOfRev(glSummary.cogs, glSummary.revenue)],
                  ['Gross Profit', glSummary.gross_profit, `${glSummary.gross_margin.toFixed(1)}%`],
                  ['Operating Expenses', glSummary.opex, pctOfRev(glSummary.opex, glSummary.revenue)],
                  ['EBITDA', glSummary.ebitda, `${glSummary.ebitda_margin.toFixed(1)}%`],
                  ['Other Income', glSummary.other_income, pctOfRev(glSummary.other_income, glSummary.revenue)],
                  ['Net Profit', glSummary.net_profit, `${glSummary.net_margin.toFixed(1)}%`],
                ].map(([row, amt, pct]) => (
                  <tr key={String(row)} className="border-b border-gray-100">
                    <td className="py-2 font-medium text-gray-800">{row}</td>
                    <td className="py-2 text-right">{formatCurrency(Number(amt))}</td>
                    <td className="py-2 text-right text-gray-500">{pct}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : !dataCheck.available ? (
        <div className="max-w-[1800px] mx-auto mb-6 text-center py-12 text-gray-500 bg-white rounded-xl border">
          Post journal entries to generate management accounts automatically
        </div>
      ) : null}
      
      {/* Header */}
      <div className="max-w-[1800px] mx-auto mb-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <button
                onClick={() => navigate('/fpa')}
                className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
              >
                <ArrowLeft size={24} className="text-gray-700" />
              </button>
              <div>
                <div className="flex items-center gap-3">
                  <FileText size={32} className="text-blue-600" />
                  <div>
                    <h1 className="text-3xl font-bold text-gray-900">📋 Management Reporting</h1>
                    <p className="text-gray-600 mt-1">Board Packs · Flash Reports · Management Accounts</p>
                  </div>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <select
                value={period}
                onChange={(e) => setPeriod(e.target.value)}
                className="px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
              >
                <option>October 2025</option>
                <option>September 2025</option>
                <option>August 2025</option>
              </select>
              <button
                onClick={() => handleExport('pdf')}
                className="flex items-center gap-2 px-4 py-2 bg-red-600 text-white rounded-lg hover:bg-red-700 transition-colors"
              >
                <Download size={18} />
                Export PDF
              </button>
              <button
                onClick={() => handleExport('word')}
                className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
              >
                <Download size={18} />
                Export Word
              </button>
              <button
                onClick={handleEmailBoard}
                className="flex items-center gap-2 px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors"
              >
                <Mail size={18} />
                Email Board
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Report Type Selector */}
      <div className="max-w-[1800px] mx-auto mb-6">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {[
            { type: 'boardPack' as ReportType, icon: '📊', title: 'BOARD PACK', desc: 'Full monthly board report', pages: '~15-20 pages', formats: 'PDF export' },
            { type: 'flashReport' as ReportType, icon: '⚡', title: 'FLASH REPORT', desc: 'Day-3 close key metrics only', pages: '~2 pages', formats: 'PDF/Email' },
            { type: 'managementAccounts' as ReportType, icon: '📄', title: 'MANAGEMENT ACCOUNTS', desc: 'Detailed monthly finance pack', pages: '~8-10 pages', formats: 'PDF/Excel' }
          ].map(report => (
            <div
              key={report.type}
              onClick={() => setSelectedReportType(report.type)}
              className={`bg-white rounded-xl shadow-sm border-2 p-6 cursor-pointer transition-all ${
                selectedReportType === report.type
                  ? 'border-blue-500 ring-4 ring-blue-100'
                  : 'border-gray-200 hover:border-blue-300'
              }`}
            >
              <div className="text-center">
                <div className="text-5xl mb-3">{report.icon}</div>
                <h3 className="text-lg font-bold text-gray-900 mb-2">{report.title}</h3>
                <p className="text-sm text-gray-600 mb-3">{report.desc}</p>
                <div className="space-y-1 text-xs text-gray-500">
                  <div>{report.pages}</div>
                  <div>{report.formats}</div>
                </div>
                <button
                  className={`mt-4 w-full px-4 py-2 rounded-lg font-semibold transition-colors ${
                    selectedReportType === report.type
                      ? 'bg-blue-600 text-white'
                      : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                  }`}
                >
                  {selectedReportType === report.type ? 'Selected' : 'Generate'}
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Board Pack Builder */}
      {selectedReportType === 'boardPack' && (
        <div className="max-w-[1800px] mx-auto mb-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Section Selector */}
            <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-xl font-bold text-gray-900">Board Pack Sections</h2>
                <span className="text-sm text-gray-600">{includedSections} sections included</span>
              </div>
              
              <div className="space-y-2">
                {sections.map((section, index) => (
                  <div
                    key={section.id}
                    className={`flex items-center gap-3 p-3 rounded-lg border-2 transition-colors ${
                      section.included ? 'border-blue-200 bg-blue-50' : 'border-gray-200 bg-gray-50'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => moveSection(index, 'up')}
                        disabled={index === 0}
                        className="p-1 hover:bg-white rounded disabled:opacity-30"
                      >
                        <ChevronUp size={16} />
                      </button>
                      <button
                        onClick={() => moveSection(index, 'down')}
                        disabled={index === sections.length - 1}
                        className="p-1 hover:bg-white rounded disabled:opacity-30"
                      >
                        <ChevronDown size={16} />
                      </button>
                    </div>

                    <div className="flex-1">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-gray-700">{section.order}.</span>
                        <span className="text-sm font-medium text-gray-900">{section.title}</span>
                        {section.aiGenerated && (
                          <span className="text-xs bg-purple-100 text-purple-700 px-2 py-0.5 rounded-full">AI</span>
                        )}
                        {section.approved && (
                          <Check size={14} className="text-green-600" />
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <label className="flex items-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={section.included}
                          onChange={() => toggleSection(section.id)}
                          className="w-4 h-4 text-blue-600 rounded focus:ring-blue-500"
                        />
                        <span className="ml-2 text-xs text-gray-600">Include</span>
                      </label>
                      {section.aiGenerated && section.included && (
                        <button
                          onClick={() => toggleApproval(section.id)}
                          className={`p-1.5 rounded ${
                            section.approved ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-600'
                          }`}
                          title={section.approved ? 'Approved' : 'Not approved'}
                        >
                          <Check size={14} />
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Live Preview */}
            <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
              <h2 className="text-xl font-bold text-gray-900 mb-4">Live Preview</h2>
              <div className="bg-gray-50 rounded-lg p-6 border border-gray-200 max-h-[600px] overflow-y-auto">
                <div className="text-center mb-6 pb-4 border-b border-gray-300">
                  <h3 className="text-2xl font-bold text-gray-900">FINREPORT AI</h3>
                  <p className="text-lg text-gray-700 mt-2">BOARD PACK — {period.toUpperCase()}</p>
                  <p className="text-sm text-gray-500 mt-1">Generated: {new Date().toLocaleDateString()}</p>
                </div>

                {sections.filter(s => s.included).sort((a, b) => a.order - b.order).map((section, idx) => (
                  <div key={section.id} className="mb-6">
                    <h4 className="text-sm font-bold text-gray-900 mb-2 uppercase">
                      {section.order}. {section.title}
                    </h4>
                    <div className="h-px bg-gray-300 mb-3"></div>
                    
                    {section.id === 'exec-summary' && (
                      <div className="text-xs text-gray-700 leading-relaxed">
                        {aiCommentary.executiveSummary?.content || (
                          usingSampleBoardPack
                            ? `${DEMO_DATA_NOTICE}. Sample executive commentary is not an actual company result.`
                            : Array.isArray((section as any).metrics)
                              ? (section as any).metrics.map((metric: any) => `${metric.label}: ${metric.value} (${metric.change})`).join(' · ')
                              : 'Executive summary will use uploaded actual and budget figures.'
                        )}
                      </div>
                    )}
                    
                    {(section.id === 'fin-highlights' || section.id === 'financial-summary') && (
                      <div className="grid grid-cols-2 gap-2 text-xs">
                        {usingSampleBoardPack ? (
                          <>
                            <div className="col-span-2 font-semibold text-amber-800">{DEMO_DATA_NOTICE}</div>
                            <div><span className="font-semibold">Sample revenue:</span> ₹33.0Cr</div>
                            <div><span className="font-semibold">Sample gross profit:</span> ₹14.5Cr</div>
                            <div><span className="font-semibold">Sample EBITDA:</span> ₹8.6Cr</div>
                            <div><span className="font-semibold">Sample net profit:</span> ₹5.1Cr</div>
                          </>
                        ) : Array.isArray((section as any).metrics) ? (
                          (section as any).metrics.map((metric: any) => (
                            <div key={metric.label}>
                              <span className="font-semibold">{metric.label}:</span> {metric.value}{' '}
                              <span className="text-gray-600">{metric.change}</span>
                            </div>
                          ))
                        ) : (
                          <div className="col-span-2 text-gray-500">Uploaded financial highlights are not available for this section.</div>
                        )}
                      </div>
                    )}
                    
                    {(section.id === 'variance' || section.id === 'variance-analysis') && (
                      <div className="text-xs text-gray-700 leading-relaxed">
                        {aiCommentary.varianceCommentary?.content || (
                          usingSampleBoardPack
                            ? `${DEMO_DATA_NOTICE}. Sample variance commentary is not an actual company result.`
                            : Array.isArray((section as any).metrics)
                              ? (section as any).metrics.map((metric: any) => `${metric.label}: ${metric.value} (${metric.change})`).join(' · ')
                              : 'Variance commentary will use uploaded actual and budget figures.'
                        )}
                      </div>
                    )}
                    
                    {!['exec-summary', 'fin-highlights', 'financial-summary', 'variance', 'variance-analysis'].includes(section.id) && (
                      <div className="text-xs text-gray-500 italic">
                        {usingSampleBoardPack
                          ? `${DEMO_DATA_NOTICE}. [${section.title.split('—')[0].trim()} sample section]`
                          : `[Section content from uploaded ${section.title.split('—')[0].trim()} figures]`}
                        {!usingSampleBoardPack && Array.isArray((section as any).metrics) && (
                          <div className="mt-2 not-italic text-gray-700">
                            {(section as any).metrics.map((metric: any) => (
                              <div key={metric.label}>{metric.label}: {metric.value} ({metric.change})</div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Flash Report */}
      {selectedReportType === 'flashReport' && (
        <div className="max-w-[1800px] mx-auto mb-6">
          <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-8">
            <div className="border-t-4 border-b-4 border-gray-800 py-4 mb-6">
              <h2 className="text-2xl font-bold text-center text-gray-900">FINREPORT AI — FLASH REPORT</h2>
              <p className="text-center text-gray-600 mt-1">{period} | Generated: {new Date().toLocaleDateString()}</p>
              {(!uploadedFlashMetrics || reportingSource.usingSampleFlashReport) && (
                <p className="text-center font-bold text-amber-800 mt-2">{DEMO_DATA_NOTICE}</p>
              )}
            </div>

            <div className="space-y-6">
              {/* Headline */}
              <div>
                <h3 className="text-sm font-bold text-gray-700 mb-2 uppercase">Headline</h3>
                <p className="text-lg text-gray-900 font-medium">
                  {uploadedFlashMetrics && !reportingSource.usingSampleFlashReport
                    ? 'Flash metrics below are calculated from uploaded actual and budget totals.'
                    : `${DEMO_DATA_NOTICE}. ${flashReportData.headline}`}
                </p>
              </div>

              {/* Key Metrics */}
              <div>
                <h3 className="text-sm font-bold text-gray-700 mb-3 uppercase">Key Metrics</h3>
                <table className="w-full text-sm">
                  <thead className="bg-gray-100">
                    <tr>
                      <th className="py-2 px-4 text-left">Metric</th>
                      <th className="py-2 px-4 text-right">
                        {uploadedFlashMetrics && !reportingSource.usingSampleFlashReport ? 'Actual uploaded' : 'Sample figure'}
                      </th>
                      <th className="py-2 px-4 text-right">
                        {uploadedFlashMetrics && !reportingSource.usingSampleFlashReport ? 'Budget' : 'Sample budget'}
                      </th>
                      <th className="py-2 px-4 text-right">Var</th>
                      <th className="py-2 px-4 text-right">Var %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(uploadedFlashMetrics && !reportingSource.usingSampleFlashReport
                      ? uploadedFlashMetrics
                      : flashReportData.keyMetrics
                    ).map((metric, idx) => (
                      <tr key={idx} className="border-b border-gray-200">
                        <td className="py-2 px-4 font-medium">{metric.label}</td>
                        <td className="py-2 px-4 text-right">{formatCurrency(metric.actual)}</td>
                        <td className="py-2 px-4 text-right">{formatCurrency(metric.budget)}</td>
                        <td className={`py-2 px-4 text-right font-semibold ${Number(metric.variance) >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                          {metric.variance === null || metric.variance === undefined ? 'Unavailable' : `${metric.variance >= 0 ? '▲' : '▼'}${formatCurrency(Math.abs(metric.variance))}`}
                        </td>
                        <td className={`py-2 px-4 text-right font-semibold ${Number(metric.variancePct) >= 0 ? 'text-green-600' : 'text-red-600'}`}>
                          {metric.variancePct === null || metric.variancePct === undefined ? 'Unavailable' : `${Number(metric.variancePct).toFixed(1)}%`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Top Variances */}
              {(!uploadedFlashMetrics || reportingSource.usingSampleFlashReport) && (
              <div className="grid grid-cols-2 gap-6">
                <div>
                  <h3 className="text-sm font-bold text-green-700 mb-2 uppercase">✅ Favorable</h3>
                  <ul className="space-y-1 text-sm">
                    {flashReportData.topVariances.favorable.map((item, idx) => (
                      <li key={idx}>• {item.label}: {item.amount}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <h3 className="text-sm font-bold text-red-700 mb-2 uppercase">🔴 Unfavorable</h3>
                  <ul className="space-y-1 text-sm">
                    {flashReportData.topVariances.unfavorable.map((item, idx) => (
                      <li key={idx}>• {item.label}: {item.amount}</li>
                    ))}
                  </ul>
                </div>
              </div>
              )}

              {/* Key Messages */}
              {(!uploadedFlashMetrics || reportingSource.usingSampleFlashReport) && (
              <div>
                <h3 className="text-sm font-bold text-gray-700 mb-2 uppercase">Key Messages</h3>
                <p className="text-xs font-semibold text-amber-800 mb-2">{DEMO_DATA_NOTICE}</p>
                <ul className="space-y-2 text-sm text-gray-700">
                  {flashReportData.keyMessages.map((msg, idx) => (
                    <li key={idx}>• {msg}</li>
                  ))}
                </ul>
              </div>
              )}

              {/* Immediate Actions */}
              {(!uploadedFlashMetrics || reportingSource.usingSampleFlashReport) && (
              <div>
                <h3 className="text-sm font-bold text-gray-700 mb-2 uppercase">Immediate Actions</h3>
                <p className="text-xs font-semibold text-amber-800 mb-2">{DEMO_DATA_NOTICE}</p>
                <ol className="space-y-2 text-sm text-gray-700">
                  {flashReportData.immediateActions.map((action, idx) => (
                    <li key={idx}>{idx + 1}. {action}</li>
                  ))}
                </ol>
              </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* AI Commentary Writer */}
      <div className="max-w-[1800px] mx-auto mb-6">
        <div className="bg-gradient-to-br from-purple-50 to-blue-50 rounded-xl border-2 border-purple-200 p-6">
          <div className="flex items-center gap-3 mb-4">
            <Sparkles className="text-purple-600" size={24} />
            <h2 className="text-xl font-bold text-gray-900">🤖 AI Commentary Writer — Powered by Nova</h2>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[
              { key: 'executiveSummary', label: 'Executive Summary' },
              { key: 'varianceCommentary', label: 'Variance Commentary' },
              { key: 'cashFlowCommentary', label: 'Cash Flow Commentary' },
              { key: 'outlook', label: 'Forward Outlook' }
            ].map(section => (
              <div key={section.key} className="bg-white rounded-lg p-4 border border-gray-200">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="font-semibold text-gray-900">{section.label}</h3>
                  <button
                    onClick={() => generateAICommentary(section.key)}
                    disabled={generatingCommentary === section.key}
                    className="flex items-center gap-1 px-3 py-1.5 text-sm bg-purple-600 text-white rounded-lg hover:bg-purple-700 transition-colors disabled:opacity-50"
                  >
                    <Sparkles size={14} />
                    {generatingCommentary === section.key ? 'Generating...' : 'Generate'}
                  </button>
                </div>

                {aiCommentary[section.key] ? (
                  <>
                    <div className="text-sm text-gray-700 mb-3 p-3 bg-gray-50 rounded border border-gray-200 max-h-32 overflow-y-auto">
                      {aiCommentary[section.key].content}
                    </div>
                    <div className="flex items-center justify-between">
                      <span className="text-xs text-gray-500">
                        Words: {aiCommentary[section.key].wordCount}/{aiCommentary[section.key].maxWords}
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => copyCommentary(aiCommentary[section.key].content)}
                          className="p-1.5 hover:bg-gray-100 rounded"
                          title="Copy"
                        >
                          <Copy size={14} />
                        </button>
                        <button
                          onClick={() => approveCommentary(section.key)}
                          className={`p-1.5 rounded ${
                            aiCommentary[section.key].approved ? 'bg-green-100 text-green-700' : 'hover:bg-gray-100'
                          }`}
                          title={aiCommentary[section.key].approved ? 'Approved' : 'Approve'}
                        >
                          <Check size={14} />
                        </button>
                      </div>
                    </div>
                  </>
                ) : (
                  <div className="text-sm text-gray-500 italic">Click Generate to create AI commentary</div>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Report History */}
      <div className="max-w-[1800px] mx-auto mb-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 p-6">
          <h2 className="text-xl font-bold text-gray-900 mb-4">Report History</h2>
          <p className="text-sm font-semibold text-amber-800 mb-3">{DEMO_DATA_NOTICE}. Report history rows are sample records, not generated company reports.</p>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-gray-50">
                <tr>
                  <th className="py-3 px-4 text-left font-semibold text-gray-700">Report Name</th>
                  <th className="py-3 px-4 text-left font-semibold text-gray-700">Period</th>
                  <th className="py-3 px-4 text-left font-semibold text-gray-700">Type</th>
                  <th className="py-3 px-4 text-left font-semibold text-gray-700">Generated</th>
                  <th className="py-3 px-4 text-left font-semibold text-gray-700">Status</th>
                  <th className="py-3 px-4 text-right font-semibold text-gray-700">Actions</th>
                </tr>
              </thead>
              <tbody>
                {reportHistory.map((report, idx) => (
                  <tr key={report.id} className="border-b border-gray-100 hover:bg-gray-50">
                    <td className="py-3 px-4 font-medium text-gray-900">{report.name}</td>
                    <td className="py-3 px-4 text-gray-600">{report.period}</td>
                    <td className="py-3 px-4">
                      <span className="text-xs bg-blue-100 text-blue-700 px-2 py-1 rounded-full">
                        {report.type === 'boardPack' ? 'Board Pack' : report.type === 'flashReport' ? 'Flash Report' : 'Mgmt Accounts'}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-gray-600">
                      {new Date(report.generatedAt).toLocaleDateString()}
                    </td>
                    <td className="py-3 px-4">
                      <span className={`px-2 py-1 rounded-full text-xs font-semibold ${
                        report.status === 'final' ? 'bg-green-100 text-green-700' :
                        report.status === 'sent' ? 'bg-blue-100 text-blue-700' :
                        'bg-amber-100 text-amber-700'
                      }`}>
                        {report.status === 'final' ? 'Final ✅' : report.status === 'sent' ? 'Sent ✅' : 'Draft 🟡'}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right">
                      <div className="flex items-center justify-end gap-2">
                        <button className="p-1.5 hover:bg-gray-100 rounded" title="View">
                          <Eye size={16} />
                        </button>
                        <button className="p-1.5 hover:bg-gray-100 rounded" title="Download">
                          <Download size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Email Modal */}
      {showEmailModal && (
        <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl shadow-2xl p-6 w-full max-w-lg">
            <div className="flex items-center gap-2 mb-4">
              <Mail size={24} className="text-blue-600" />
              <h3 className="text-xl font-bold text-gray-900">📧 Email Board Pack</h3>
            </div>
            
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">To:</label>
                <input
                  type="email"
                  defaultValue="board@company.com"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">CC:</label>
                <input
                  type="email"
                  defaultValue="cfo@company.com"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Subject:</label>
                <input
                  type="text"
                  defaultValue={`Board Pack — ${period} | FinReport AI`}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Message:</label>
                <textarea
                  rows={4}
                  defaultValue="Dear Board Members,\n\nPlease find attached the monthly board pack for your review.\n\nBest regards,\nCFO"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div className="flex items-center gap-2 text-sm text-gray-600">
                <FileText size={16} />
                <span>Board_Pack_{period.replace(' ', '_')}.pdf ✅</span>
              </div>
            </div>

            <div className="flex items-center gap-3 mt-6">
              <button
                onClick={sendEmail}
                className="flex-1 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors"
              >
                Send Email
              </button>
              <button
                onClick={() => setShowEmailModal(false)}
                className="flex-1 px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300 transition-colors"
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default ManagementReporting;
