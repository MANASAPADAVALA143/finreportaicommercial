import {
  Callout,
  Card,
  CardBody,
  CardHeader,
  Divider,
  Grid,
  H1,
  H2,
  H3,
  Pill,
  Row,
  Stack,
  Stat,
  Table,
  Text,
} from "cursor/canvas";

const MATRIX: {
  module: string;
  status: string;
  tone: "success" | "warning" | "danger" | "info";
  where: string;
  gap: string;
}[] = [
  {
    module: "01 Group Command Centre",
    status: "Enhance",
    tone: "warning",
    where: "/consolidation summary, /cfo/entity-health, /ai-cfo, /cfo-dashboard",
    gap: "No single group screen. /cfo-dashboard still falls back to sample CSV and mock metrics. Entity health is close readiness, not group P&L.",
  },
  {
    module: "02 Entity Performance",
    status: "Enhance",
    tone: "warning",
    where: "Consolidation comparison + entity health",
    gap: "Side-by-side P&L exists. No dedicated compare, drill-down, margin, or period-bridge screen.",
  },
  {
    module: "03 Group Cash & Treasury",
    status: "Partial",
    tone: "warning",
    where: "/cfo/payment-calendar, UAE bank accounts, consolidation cash_bank",
    gap: "Six-week calendar from UAE invoices, not a 13-week forecast. Entity label is fixed as UAE. GL cash and bank cash are separate and not shown together.",
  },
  {
    module: "04 Profitability & FP&A",
    status: "Reuse + group view",
    tone: "info",
    where: "/fpa/budget, forecast, scenario, variance, KPI, PVM",
    gap: "FP&A is company-scoped via ap_companies. Consolidation EBITDA is UAE-ledger only. No group profitability bridge.",
  },
  {
    module: "05 Group Working Capital",
    status: "Enhance",
    tone: "warning",
    where: "AR aging, /cfo/ar-collections, AP InvoiceFlow",
    gap: "Strong per entity. No consolidated AR, AP, DSO, DPO, or working-capital bridge.",
  },
  {
    module: "06 Intercompany & Consolidation",
    status: "Reuse engine",
    tone: "success",
    where: "/consolidation, consolidation agent, consolidation_eliminations",
    gap: "P&L and balance sheet with manual eliminations. Cash flow, ownership, and NCI are absent. IC matching lives in the close agent (IC- references), not a workspace.",
  },
  {
    module: "07 Group Risk & Controls",
    status: "Enhance",
    tone: "warning",
    where: "Audit intelligence, R2R, AI CFO findings, covenants, internal audit",
    gap: "Engines exist. No one group risk register across liquidity, margin, AR, AP, journals, intercompany, tax dates, and covenants.",
  },
  {
    module: "08 AI Group CFO Copilot",
    status: "Build",
    tone: "danger",
    where: "/ai-cfo Copilot, tools bound to LedgerScope(company_id)",
    gap: "Company answers are ledger-backed and audited. Tools cannot read another company. No group, selected-entity, or period scope.",
  },
];

export default function GroupCfoAudit() {
  return (
    <Stack gap={24}>
      <Stack gap={8}>
        <H1>Group CFO audit — existing Finance OS</H1>
        <Text tone="secondary">
          Repository inspection only. No code was changed. Source: Gnanova Finance OS / FinReportAI,
          CFO Intelligence navigation, consolidation service, UAE ledger, AI CFO tools, and CFO desk APIs.
        </Text>
      </Stack>

      <Grid columns={4} gap={16}>
        <Stat value="8" label="CFO modules in the target nav" />
        <Stat value="1" label="Engine to leave as-is: consolidation" tone="success" />
        <Stat value="6" label="Modules to connect, not rebuild" tone="warning" />
        <Stat value="0 / 5" label="End-to-end group workflows complete" tone="danger" />
      </Grid>

      <Callout tone="warning" title="Approve these three decisions before implementation">
        Treat the workspace as the group, and uae_company_profiles as the legal entities. Represent the five-entity India and UAE demo as companies on that ledger, with INR or AED as each company’s base currency, translated with the existing ai_close_fx_rates. Keep access at workspace role for this phase; a per-entity grant table waits until a CFO must be blocked from a subsidiary.
      </Callout>

      <H2>Implementation matrix</H2>
      <Text tone="secondary" size="small">
        Status is against the eight-module Group CFO navigation. “Reuse” means the calculation engine stays. “Enhance” means a group screen on top of it.
      </Text>
      <Table
        headers={["Module", "Status", "Already in the app", "Group-level gap"]}
        columnAlign={["left", "left", "left", "left"]}
        rows={MATRIX.map((r) => [
          r.module,
          r.status,
          r.where,
          r.gap,
        ])}
        rowTone={MATRIX.map((r) => r.tone)}
      />

      <H2>What stays untouched</H2>
      <Grid columns={2} gap={16}>
        <Card>
          <CardHeader>Fully implemented for a single company or UAE books</CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text>Consolidation P&L and balance sheet across active UAE companies in one workspace, with elimination amounts and a PDF.</Text>
              <Text>FP&A budget, forecast, scenarios, Monte Carlo, variance, KPI, and three-statement pages.</Text>
              <Text>AP InvoiceFlow, UAE and India AR, dunning, aging, and collections.</Text>
              <Text>GulfTax and India GST/TDS, fixed assets, IFRS 16, board pack, and the company-level AI CFO with tool audit trail.</Text>
            </Stack>
          </CardBody>
        </Card>
        <Card>
          <CardHeader>Missing as group capabilities</CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text>Group-scoped copilot and a financial intelligence API the model must call.</Text>
              <Text>Consolidated cash flow, 13-week liquidity, restricted versus available cash, and funding by entity.</Text>
              <Text>Ownership percentages and non-controlling interest.</Text>
              <Text>A durable intercompany match register and a group risk register.</Text>
              <Text>India journals inside the consolidation engine. India accounting is a separate ledger.</Text>
            </Stack>
          </CardBody>
        </Card>
      </Grid>

      <H2>Architecture</H2>
      <Text>
        Add one read service, Group Financial Intelligence, in front of the engines that already calculate. The copilot and the eight screens call that service. They do not query five ledgers on their own and they do not recalculate EBITDA.
      </Text>
      <Table
        headers={["Layer", "Responsibility", "Existing code it calls"]}
        rows={[
          ["Group CFO screens", "Eight routes under the current CFO Intelligence nav", "New pages. Old /cfo, /ai-cfo, /fpa, /consolidation routes stay"],
          ["AI Group CFO Copilot", "Scope: one company, selected companies, or the workspace", "Extend ai_cfo tools. Company tools stay bound to one LedgerScope"],
          ["Group Financial Intelligence API", "Revenue, EBITDA, cash, AP, AR, debt, risk, with period and entity list on every figure", "New service only"],
          ["Calculation engines", "Currency, eliminations, variance, close checks", "consolidation_service, ai_close FX and consolidation agent, cfo_uae_data_service, AR aging, FP&A"],
          ["Ledgers", "Posted journals per company_id", "uae_journal_entries. India tables stay out of v1 consolidation"],
        ]}
      />

      <H3>Scope object every screen and answer must carry</H3>
      <Row gap={8} wrap>
        <Pill active>workspace_id</Pill>
        <Pill>company_ids</Pill>
        <Pill>period YYYY-MM</Pill>
        <Pill>reporting_currency</Pill>
        <Pill>fx rate set</Pill>
        <Pill>ownership assumption</Pill>
      </Row>
      <Text tone="secondary" size="small">
        Workspace membership already gates company access. The intelligence service filters to companies in that workspace with status active.
      </Text>

      <Divider />

      <H2>Database changes</H2>
      <Text tone="secondary" size="small">
        Proposed objects from the brief, mapped onto tables that already exist. New tables are only where a figure must be stored for audit or where no source table exists.
      </Text>
      <Table
        headers={["Proposed object", "Decision", "Where it lives"]}
        rows={[
          ["groups", "Reuse", "workspaces. One workspace is one group."],
          ["group_entities", "Reuse", "uae_company_profiles, already scoped by workspace_id, with base_currency."],
          ["group_entity_ownership", "New, thin", "company_id, owner_company_id, percent, effective_from, effective_to. Empty means 100% owned. NCI math waits until a row is below 100%."],
          ["group_reporting_periods", "Reuse", "accounting_periods per company. Group views align on YYYY-MM. No second calendar."],
          ["group_coa_mappings", "Defer", "consolidation_service already maps the UAE chart by type and code. Add a mapping table only when a non-UAE chart must roll up."],
          ["group_currency_rates", "Reuse", "ai_close_fx_rates: workspace, period, currency, reporting currency, average and closing rate."],
          ["group_consolidation_runs", "Reuse", "ai_close_runs when the consolidation agent runs, plus consolidation_eliminations for entered amounts."],
          ["group_cash_positions", "Compute", "GL cash from consolidation cash_bank. Bank book from uae_bank_accounts, including last_reconciled_balance. Snapshot only inside the KPI table below."],
          ["group_intercompany_matches", "New", "Persist IC- pair results the consolidation agent already computes: matched, one-sided, amount difference, currency difference, elimination proposal."],
          ["group_financial_snapshots", "New", "Frozen KPI row: workspace, period, company set, currency, source, revenue, EBITDA, net profit, assets, liabilities, GL cash, bank cash, net debt, working capital. Copilot cites this row."],
        ]}
        rowTone={["success", "success", "info", "success", "neutral", "success", "success", "warning", "info", "info"]}
      />
      <Callout tone="info" title="Column to add, not a new entity table">
        Optional parent_company_id on uae_company_profiles, nullable, for the holdings structure. Reporting currency stays the workspace close currency already used by the FX rate table.
      </Callout>

      <H2>Build sequence</H2>
      <Text tone="secondary" size="small">
        Same 30-day shape as the brief, reordered so each step calls an engine that already works. Days assume UAE multi-company data is posted. India ledger unification is out of this sequence.
      </Text>
      <Table
        headers={["Days", "Work", "Deliverable", "Does not include"]}
        rows={[
          ["1–4", "Group data", "Ownership table, intercompany match table, financial snapshot table, parent_company_id. Service skeleton that calls consolidation_service.", "A groups table, a copied chart of accounts, or an India consolidation path."],
          ["5–8", "Command Centre", "One screen: eight KPIs from the snapshot, entity bars, alerts from entity health, covenants, and open IC mismatches.", "The mock /cfo-dashboard payload."],
          ["9–12", "Entity performance", "Comparison and two-entity drill-down on consolidation P&L rows, with margin and prior period.", "A second profitability engine."],
          ["13–16", "Cash and working capital", "GL cash versus reconciled bank cash, 13-week view extended from the 6-week calendar, group AR and AP totals, DSO and DPO.", "A new AP or AR ledger."],
          ["17–20", "Intercompany workspace", "Match list, one-sided items, proposed eliminations written through the existing elimination API.", "A new elimination calculator."],
          ["21–24", "Group copilot", "Scope switch on the current copilot. New read tools that call the intelligence API only. Answer, figures, entities, period, refs, drill links.", "Free-form ledger reads across companies."],
          ["25–27", "Group pack", "Consolidated P&L, balance sheet, and an indirect cash flow from two balance sheets plus P&L. Reuse the consolidation PDF and board-pack path.", "A new reporting product."],
          ["28–30", "Five-entity demo", "Five uae_company_profiles, INR and AED, posted journals, IC- pairs, one cash-short subsidiary. Walk the five CFO questions.", "Hardcoded KPI cards."],
        ]}
      />

      <H2>Group CFO acceptance, as the app stands</H2>
      <Table
        headers={["#", "Task", "Today"]}
        rows={[
          ["1", "Consolidated performance across companies", "Partial. P&L and balance sheet on /consolidation for UAE companies. Amounts are summed in account currency; the screen does not apply FX."],
          ["2", "Profitability and health by entity", "Partial. Comparison table and close-readiness health. Not a margin and status scorecard."],
          ["3", "Consolidated cash and 13-week forecast", "Missing as specified. GL cash card exists. Calendar covers about six weeks of UAE AR."],
          ["4", "Group AP, AR, and working capital", "Missing as a group view. Entity AR and AP are live."],
          ["5", "Find and resolve intercompany mismatches", "Partial. Close agent flags IC- breaks. Resolution is an elimination amount on the consolidation page."],
          ["6", "Consolidated P&L, balance sheet, and cash flow", "P&L and balance sheet yes. Cash flow no."],
          ["7", "Ask AI across the group", "Missing. Copilot is one company. Consolidation agent is a close job."],
          ["8", "Trace AI answers to records", "Yes at company level: tool calls, evidence refs, posted journals only."],
          ["9", "Monthly group management pack", "Partial. Consolidation PDF plus a board pack from trial balance and IFRS statements."],
          ["10", "Group risks and recommended actions", "Partial. Findings, covenants, and audit issues are on separate screens."],
        ]}
        rowTone={["warning", "warning", "danger", "danger", "warning", "warning", "danger", "success", "warning", "warning"]}
      />

      <Divider />
      <H3>Five demo workflows</H3>
      <Text>
        None of the five can be completed from one group conversation today. Company-level investigation, consolidation close, and the payment calendar each cover a piece. The demo is the last step, after the intelligence API returns those pieces with a period and an entity list.
      </Text>
    </Stack>
  );
}
