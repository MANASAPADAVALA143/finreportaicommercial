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
  useHostTheme,
} from "cursor/canvas";

const MATRIX = [
  {
    module: "AP",
    fe: "Strong (/ap-invoices)",
    be: "Strong (RDS + Supabase)",
    db: "Supabase + RDS mirror",
    erp: "QBO bills partial; Tally flags only",
    agent: "AI Close AP + extract",
    missing: "Unified SoT; QBO bill sync consolidation; Tally push",
    tests: "Partial (post + ACL)",
    tone: "warning" as const,
  },
  {
    module: "AR",
    fe: "Strong (UAE / India / O2C)",
    be: "Strong (UAE post/receipt/CN)",
    db: "RDS UAE AR",
    erp: "QBO AR weak; Tally weak",
    agent: "AI Close AR intel",
    missing: "India AR parity; QBO/Tally sync; shared company key",
    tests: "Strong Group A integrity",
    tone: "warning" as const,
  },
  {
    module: "QBO",
    fe: "UAE connect + AP integrations",
    be: "OAuth + TB sync (2 paths)",
    db: "uae_connected_accounts / app_settings",
    erp: "TB import primary",
    agent: "None dedicated",
    missing: "Webhooks; token encryption; JE push; single connector",
    tests: "Thin",
    tone: "danger" as const,
  },
  {
    module: "Tally",
    fe: "/erp/tally + connector",
    be: "Connect/import/push/XML",
    db: "erp_connections, tally_sync_logs",
    erp: "Stronger than QBO for push",
    agent: "None dedicated",
    missing: "Same SoT rules as QBO; India AP/AR wiring",
    tests: "Auth-focused",
    tone: "warning" as const,
  },
  {
    module: "Bank recon",
    fe: "4+ UIs",
    be: "/api/recon + UAE + CA",
    db: "RDS bank tables",
    erp: "Import paths fragmented",
    agent: "AI Close bank + recon runner",
    missing: "Single recon workspace; journal handoff",
    tests: "Auth mainly",
    tone: "danger" as const,
  },
  {
    module: "GL / Journals",
    fe: "UAE + India + R2R + simple JE",
    be: "uae_journal_service core",
    db: "RDS UAE journals",
    erp: "Tally push; QBO weak",
    agent: "JE anomaly + IFRS builders",
    missing: "Canonical ledger API; India stubs",
    tests: "Partial",
    tone: "warning" as const,
  },
  {
    module: "Trial Balance",
    fe: "UAE TB + variance + CA TB→FS",
    be: "Native TB + ERP TB sync",
    db: "Posted JE agg + uae_trial_balances",
    erp: "QBO/Tally/Zoho TB import",
    agent: "TB analysis in IFRS/CFO",
    missing: "One TB source vs ERP compare",
    tests: "Strong Decimal engine",
    tone: "warning" as const,
  },
  {
    module: "Month-end",
    fe: "Multiple close UIs",
    be: "/api/close + /api/ai-close",
    db: "RDS close models",
    erp: "Indirect",
    agent: "AI Close NEXUS",
    missing: "Single checklist calendar; evidence SoT",
    tests: "Controls/reversals",
    tone: "warning" as const,
  },
  {
    module: "Financial stmts",
    fe: "IFRS / GulfTax / FP&A / CA",
    be: "statement_generator + IFRS",
    db: "IFRS + UAE FS",
    erp: "TB-driven paths",
    agent: "IFRS NEXUS pack",
    missing: "Traceability from one posted GL",
    tests: "Strong IFRS integrity",
    tone: "warning" as const,
  },
  {
    module: "FP&A",
    fe: "Full /fpa suite",
    be: "/api/fpa/*",
    db: "FP&A models",
    erp: "Indirect",
    agent: "Variance/budget/forecast runners",
    missing: "Bind to posted GL only",
    tests: "Auth mainly",
    tone: "info" as const,
  },
  {
    module: "CFO / Agents",
    fe: "5+ CFO surfaces + Nova",
    be: "3 orchestrators",
    db: "agent_runs (RDS)",
    erp: "Platform query enums",
    agent: "NEXUS + AI Close + Command Center",
    missing: "Unified tool permissions; human gates",
    tests: "Partial",
    tone: "danger" as const,
  },
  {
    module: "India / UAE",
    fe: "Market dual + GulfTax",
    be: "Parallel route trees",
    db: "Dual defaults (IN settings vs UAE market)",
    erp: "Tally India; QBO UAE-heavy",
    agent: "Shared workforce",
    missing: "Country config pack, shared engine",
    tests: "Market ACL partial",
    tone: "warning" as const,
  },
];

const RISKS = [
  {
    id: "R1",
    risk: "Dual data plane (Supabase AP + RDS GL/AR/Bank)",
    impact: "Company IDs and postings may not share one SoT",
    mitigation: "Phase 1 company/accounting record map before new features",
    severity: "Critical",
  },
  {
    id: "R2",
    risk: "Competing QBO + Tally + internal GL without ownership rules",
    impact: "Silent duplicate bills/journals",
    mitigation: "Define SoT matrix (entity × doc type × system) before sync work",
    severity: "Critical",
  },
  {
    id: "R3",
    risk: "Fragmented bank recon and CFO UIs",
    impact: "Wrong workspace used operationally",
    mitigation: "Navigation consolidation after accounting foundation",
    severity: "High",
  },
  {
    id: "R4",
    risk: "QBO tokens plaintext; dual OAuth paths",
    impact: "Security + sync inconsistency",
    mitigation: "Encrypt at rest; consolidate connector after dependency audit",
    severity: "High",
  },
  {
    id: "R5",
    risk: "Three agent orchestrators without shared tool ACL",
    impact: "Agents may bypass finance controls if wired loosely",
    mitigation: "Agents call only gated backend tools; no direct DB writes",
    severity: "High",
  },
  {
    id: "R6",
    risk: "Frozen Supabase Phase 1/1b scripts + open grants still pending",
    impact: "Security work must not be mixed into Finance OS coding",
    mitigation: "Keep docs/security/supabase_phase1 frozen; separate track",
    severity: "High",
  },
  {
    id: "R7",
    risk: "RERA / construction industry surfaces treated as protected",
    impact: "Accidental cross-module changes",
    mitigation: "Out of scope unless explicitly authorised",
    severity: "Medium",
  },
  {
    id: "R8",
    risk: "Period lock tests mostly mocked",
    impact: "Close controls may regress unnoticed",
    mitigation: "Add real PERIOD_LOCKED tests in Phase 1",
    severity: "Medium",
  },
];

const PHASES = [
  {
    phase: "0",
    name: "Audit (this deliverable)",
    status: "Ready for review",
    gate: "Your approval before any coding",
  },
  {
    phase: "1",
    name: "Accounting foundation",
    status: "Blocked pending approval",
    gate: "Canonical company key, journal SoT, TB from posted JEs, period locks tested",
  },
  {
    phase: "2",
    name: "AP + QBO + Tally",
    status: "Blocked",
    gate: "SoT ownership for bills; idempotent sync; no silent dual posts",
  },
  {
    phase: "3",
    name: "AR + QBO + Tally",
    status: "Blocked",
    gate: "Invoice/receipt sync with same posting rules as AP",
  },
  {
    phase: "4",
    name: "Bank reconciliation",
    status: "Blocked",
    gate: "One recon workspace → journal workflow",
  },
  {
    phase: "5",
    name: "Month-end + financial statements",
    status: "Blocked",
    gate: "FS only from posted/approved GL",
  },
  {
    phase: "6",
    name: "Agentic workforce",
    status: "Blocked",
    gate: "Tool permissions + human approval for payments/JE/close",
  },
  {
    phase: "7",
    name: "CFO Command Centre",
    status: "Blocked",
    gate: "KPIs drill to posted accounting only",
  },
];

export default function GnanovaFinanceOsPhase0() {
  const theme = useHostTheme();

  return (
    <Stack gap={24} style={{ padding: 24, maxWidth: 1100 }}>
      <Stack gap={8}>
        <H1>Gnanova Finance OS — Phase 0 Audit</H1>
        <Text tone="secondary">
          Read-only repository audit of FinReportAI Commercial. No code, migrations,
          or production changes. Tally is first-class alongside QuickBooks Online.
        </Text>
        <Row gap={8} style={{ flexWrap: "wrap" }}>
          <Pill tone="warning">Implementation blocked</Pill>
          <Pill tone="neutral">Supabase Phase 1/1b frozen</Pill>
          <Pill tone="neutral">RERA / construction protected</Pill>
          <Pill tone="info">Hybrid: Supabase + RDS + FastAPI</Pill>
        </Row>
      </Stack>

      <Callout tone="warning" title="Do not start Phase 1 until you approve this audit">
        This canvas is the Phase 0 deliverable. Approve the connectivity findings and
        phased plan before any implementation. Staging/production SQL and frozen
        security scripts stay out of scope.
      </Callout>

      <Grid columns={4} gap={12}>
        <Stat value="Partial" label="Shared company/accounting SoT" tone="warning" />
        <Stat value="Partial" label="Posted txn → journal" tone="warning" />
        <Stat value="Partial" label="TB ↔ posted journals" tone="warning" />
        <Stat value="Fragmented" label="P&L/BS/CF one source" tone="danger" />
      </Grid>

      <Stack gap={8}>
        <H2>Five critical questions</H2>
        <Table
          headers={["Question", "Verdict", "Evidence"]}
          rows={[
            [
              "AP, AR, bank recon share company + accounting records?",
              "No — not reliably",
              "AP still heavily Supabase; AR/bank/journals on RDS; dual company keys",
            ],
            [
              "Every posted transaction generates the correct journal?",
              "Partial",
              "UAE AP/AR posters call uae_journal_service; India stubs; not all AP paths",
            ],
            [
              "Trial Balance reflects those journals?",
              "Partial",
              "Native TB from posted JEs exists; parallel ERP-imported TB paths compete",
            ],
            [
              "P&L / BS / CF from same validated accounting source?",
              "No — multiple generators",
              "IFRS, GulfTax FS, FP&A three-statement, CA TB→FS overlap",
            ],
            [
              "AI agents execute via controlled backend tools?",
              "Partial",
              "Three orchestrators (IFRS NEXUS, AI Close, Command Center); no single tool ACL",
            ],
          ]}
          rowTone={["danger", "warning", "warning", "danger", "warning"]}
        />
      </Stack>

      <Divider />

      <Stack gap={8}>
        <H2>Architecture (as-is)</H2>
        <Text tone="secondary" size="small">
          Source: repository inspection · Dec 2026
        </Text>
        <Grid columns={2} gap={12}>
          <Card>
            <CardHeader>Data & control planes</CardHeader>
            <CardBody>
              <Stack gap={6}>
                <Text>
                  <Text weight="semibold">Supabase:</Text> Auth, AP operational tables,
                  GulfTax slices, company/membership (Phase 1 security track frozen)
                </Text>
                <Text>
                  <Text weight="semibold">AWS RDS:</Text> UAE journals/GL/AR/bank, agents,
                  month-end, FP&A, ERP connection logs
                </Text>
                <Text>
                  <Text weight="semibold">FastAPI:</Text> Posting controls, JE engine,
                  ERP connectors, agent orchestration, company ACL
                </Text>
                <Text>
                  <Text weight="semibold">ERP:</Text> QBO (OAuth + TB; dual paths) · Tally
                  (connect/import/push/XML) · Zoho (also present)
                </Text>
              </Stack>
            </CardBody>
          </Card>
          <Card>
            <CardHeader>Product / UI reality</CardHeader>
            <CardBody>
              <Stack gap={6}>
                <Text>
                  Brand mix: Gnanova Finance OS · FinReport AI · InvoiceFlow · GulfTax ·
                  Nova
                </Text>
                <Text>
                  Three nav systems: product sidebar, suite sidebar, AP sidebar
                </Text>
                <Text>
                  Market split first-class: /uae-full + /gulftax vs /india-full + GST/TDS/Tally
                </Text>
                <Text>
                  Highest consolidation debt: bank recon (4+), CFO (5+), statements, close
                </Text>
              </Stack>
            </CardBody>
          </Card>
        </Grid>
      </Stack>

      <Stack gap={8}>
        <H2>Module connectivity matrix</H2>
        <Text tone="secondary" size="small">
          Existing capability vs missing work — not a build checklist
        </Text>
        <Table
          headers={[
            "Module",
            "Frontend",
            "Backend",
            "Database",
            "ERP",
            "Agents",
            "Missing",
            "Tests",
          ]}
          rows={MATRIX.map((m) => [
            m.module,
            m.fe,
            m.be,
            m.db,
            m.erp,
            m.agent,
            m.missing,
            m.tests,
          ])}
          rowTone={MATRIX.map((m) => m.tone)}
        />
      </Stack>

      <Stack gap={8}>
        <H2>ERP ownership rule (proposed — not implemented)</H2>
        <Callout tone="info" title="QBO and Tally must not silently compete with Gnanova GL">
          For each document type (bill, invoice, receipt, payment, journal, bank txn),
          define: system of record, sync direction, idempotency key, conflict policy, and
          whether Gnanova posts the journal or mirrors ERP. Phase 2/3 cannot start without
          this matrix approved per country (India → Tally-primary; UAE → QBO-primary, with
          optional second ERP).
        </Callout>
        <Table
          headers={["Doc type", "India default SoT", "UAE default SoT", "Gnanova GL"]}
          rows={[
            ["AP bill / invoice", "Tally (proposed)", "QBO or Gnanova (decide)", "Post only on authorised event"],
            ["AR invoice / receipt", "Tally (proposed)", "QBO or Gnanova (decide)", "Post only on authorised event"],
            ["Bank transactions", "Import → recon → JE", "Import → recon → JE", "JE after match/approval"],
            ["Manual journals", "Gnanova or Tally", "Gnanova or QBO", "Never dual-post without link"],
            ["Trial Balance", "Compare mode", "Compare mode", "Native TB from posted JEs"],
          ]}
        />
      </Stack>

      <Stack gap={8}>
        <H2>Dependency map (critical path)</H2>
        <Text>
          Company identity map → Period controls → Canonical journal/TB → AP/AR posters →
          QBO+Tally sync adapters → Bank recon → Close checklist → FS generators → Agent
          tools → CFO KPIs
        </Text>
        <Text tone="secondary" size="small">
          Branding/nav consolidation should follow foundation work, not precede it.
        </Text>
      </Stack>

      <Stack gap={8}>
        <H2>Risk register</H2>
        <Table
          headers={["ID", "Risk", "Impact", "Mitigation", "Severity"]}
          rows={RISKS.map((r) => [r.id, r.risk, r.impact, r.mitigation, r.severity])}
          rowTone={RISKS.map((r) =>
            r.severity === "Critical" ? "danger" : r.severity === "High" ? "warning" : "neutral",
          )}
        />
      </Stack>

      <Stack gap={8}>
        <H2>Phased plan (gates)</H2>
        <Table
          headers={["Phase", "Name", "Status", "Exit gate"]}
          rows={PHASES.map((p) => [p.phase, p.name, p.status, p.gate])}
          rowTone={PHASES.map((p) => (p.phase === "0" ? "success" : "neutral"))}
        />
      </Stack>

      <Stack gap={8}>
        <H2>Protected / out of scope</H2>
        <Grid columns={2} gap={12}>
          <Card>
            <CardHeader>Frozen / do not touch</CardHeader>
            <CardBody>
              <Stack gap={4}>
                <Text>docs/security/supabase_phase1/** (Phase 1/1b + staging kit)</Text>
                <Text>Production Supabase settings and SQL execution</Text>
                <Text>Deploy / credential rotation without separate approval</Text>
                <Text>Destructive data migrations</Text>
              </Stack>
            </CardBody>
          </Card>
          <Card>
            <CardHeader>Protected unless authorised</CardHeader>
            <CardBody>
              <Stack gap={4}>
                <Text>RERA OS module and construction industry surfaces</Text>
                <Text>Existing QBO reliability paths — audit before consolidate</Text>
                <Text>Group CFO Phase B (blocked on live QA per docs)</Text>
                <Text>New migrations — plan review required first</Text>
              </Stack>
            </CardBody>
          </Card>
        </Grid>
      </Stack>

      <Divider />

      <Stack gap={8}>
        <H3>Recommended next approval</H3>
        <Text>
          Approve Phase 0 findings, then authorise a Phase 1 design-only pass: company
          identity map, journal/TB source-of-truth, period-lock test plan, and QBO+Tally
          ownership matrix — still no production changes and no frozen-file edits.
        </Text>
        <Text tone="secondary" size="small" style={{ color: theme.text.tertiary }}>
          Anchors: backend/app/services/uae_journal_service.py · ap_invoice_post_service.py ·
          qbo_connector.py · tally_service.py · docs/RDS_MIGRATION_STATUS.md ·
          frontend/src/App.tsx
        </Text>
      </Stack>
    </Stack>
  );
}
