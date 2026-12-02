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

export default function GnanovaFinanceOsPhase1Design() {
  const theme = useHostTheme();

  return (
    <Stack gap={24} style={{ padding: 24, maxWidth: 1120 }}>
      <Stack gap={8}>
        <H1>Gnanova Finance OS — Phase 1 Design (Final)</H1>
        <Text tone="secondary">
          Design-only. D1–D4 incorporated. No code, migrations, SQL, commits,
          pushes, deployments, credential changes, or production changes.
          Supabase Phase 1/1b/1c and RERA/Construction remain out of scope.
          Wave 1A not started.
        </Text>
        <Row gap={8} style={{ flexWrap: "wrap" }}>
          <Pill tone="warning">Implementation not authorised</Pill>
          <Pill tone="info">D1–D4 locked</Pill>
          <Pill tone="neutral">Per-company ERP mode</Pill>
          <Pill tone="warning">AP QBO global path frozen</Pill>
        </Row>
      </Stack>

      {/* ========== DECISION RECORD ========== */}
      <Stack gap={10}>
        <H2>Decision record (locked)</H2>
        <Callout tone="success" title="Architecture decisions only — not implementation approval">
          These decisions update the Phase 1 design. Explicit implementation
          approval is still required before Wave 1A or any coding.
        </Callout>
        <Table
          headers={["ID", "Decision", "Locked value", "Notes"]}
          rows={[
            [
              "D1",
              "UAE default ERP mode",
              "erp_primary",
              "Prefer QBO as initial connector when books are in QBO. gnanova_primary allowed per company.",
            ],
            [
              "D2",
              "India default ERP mode",
              "erp_primary",
              "Prefer Tally as initial connector when books are in Tally. gnanova_primary allowed per company.",
            ],
            [
              "D3",
              "ERP-primary FS source",
              "Validated ERP Trial Balance",
              "QBO/Tally authoritative for posted balances. Gnanova imports, validates, generates FS. No silent blend with Gnanova journals.",
            ],
            [
              "D4",
              "AP QBO global credential path",
              "FROZEN",
              "Not for production QBO ops until company-scoped credentials, secure storage, isolation tests, OAuth ownership, token refresh/recovery verified.",
            ],
          ]}
          rowTone={["success", "success", "success", "warning"]}
        />
        <Callout tone="info" title="Per-company selection (mandatory)">
          ERP mode is selected per company, never inferred from country alone.
          Country only sets the default preferred connector (UAE→QBO, India→Tally)
          and the country pack. Example: UAE+QBO→erp_primary; UAE+Gnanova ledger→
          gnanova_primary; India+Tally→erp_primary; India+Gnanova ledger→gnanova_primary.
        </Callout>
      </Stack>

      <Grid columns={4} gap={12}>
        <Stat value="erp_primary" label="Default mode (IN + AE)" tone="info" />
        <Stat value="Validated ERP TB" label="ERP-primary FS source" tone="success" />
        <Stat value="Frozen" label="Global AP QBO path" tone="danger" />
        <Stat value="Blocked" label="Wave 1A / coding" tone="warning" />
      </Grid>

      {/* ========== ARTEFACT 1 ========== */}
      <Divider />
      <Stack gap={10}>
        <H2>1. Company Identity Map</H2>
        <Text tone="secondary" size="small">
          Target: one Gnanova Company ID with external bindings. Mode and connector
          are company attributes.
        </Text>

        <H3>As-is identity keys</H3>
        <Table
          headers={["System", "Key", "Scope today", "Problem"]}
          rows={[
            [
              "Workspace",
              "workspaces.id (= X-Workspace-ID / X-Tenant-ID)",
              "SaaS container",
              "Often treated as company; multi-company workspace ambiguous",
            ],
            [
              "Supabase AP company",
              "companies.id",
              "InvoiceFlow / AP ops",
              "workspace_id non-unique; getMyCompany may pick wrong row",
            ],
            [
              "RDS AP mirror",
              "ap_companies.id (= companies.id)",
              "tenant_id = workspace id",
              "Depends on sync; dual write risk",
            ],
            [
              "Company Setup (UAE)",
              "uae_company_profiles.id",
              "Wizard / GL banner entity",
              "May diverge from AP id; name fallback / first-row pick",
            ],
            [
              "QBO (UAE path)",
              "realmId in uae_connected_accounts",
              "Per workspace + realm",
              "No FK to Gnanova company id",
            ],
            [
              "QBO (AP path)",
              "app_settings.qb_realm_id",
              "Deployment-wide shared",
              "FROZEN (D4) — cross-company risk",
            ],
            [
              "Tally",
              "host + port + company NAME",
              "erp_connections / ERPConnection",
              "No persistent company GUID; name collision risk",
            ],
          ]}
          rowTone={[
            "warning",
            "warning",
            "warning",
            "warning",
            "warning",
            "danger",
            "warning",
          ]}
        />

        <H3>Target identity model</H3>
        <Card>
          <CardHeader>GnanovaCompany (logical)</CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text>
                <Text weight="semibold">gnanova_company_id</Text> — single UUID for
                AP, AR, bank, journals, TB, FS, agents.
              </Text>
              <Text>
                <Text weight="semibold">workspace_id</Text> — tenancy / access
                boundary (may contain multiple companies).
              </Text>
              <Text>
                <Text weight="semibold">country_pack</Text> — IN | AE (tax, CoA seeds,
                statutory reports). Does not set erp_mode by itself.
              </Text>
              <Text>
                <Text weight="semibold">erp_mode</Text> — erp_primary | gnanova_primary
                (per company; defaults from D1/D2, override allowed).
              </Text>
              <Text>
                <Text weight="semibold">preferred_erp_connector</Text> — qbo | tally |
                none (defaults: AE→qbo, IN→tally; must match bound connection).
              </Text>
              <Text>
                <Text weight="semibold">Bindings</Text> — supabase_company_id ·
                ap_companies_id · uae_profile_id · qbo_realm_id · tally_connection_id.
              </Text>
              <Text>
                Resolution rule: every write/sync path requires explicit
                gnanova_company_id; never “first company for workspace”.
              </Text>
            </Stack>
          </CardBody>
        </Card>

        <Callout tone="danger" title="D4 — AP QBO global path remains open until verified">
          Do not use global app_settings QBO credentials for production company
          operations. Required before release: company-scoped credentials, secure
          storage, cross-company isolation tests, OAuth ownership validation, token
          refresh/recovery tests, zero global app_settings dependency for company ops.
        </Callout>
      </Stack>

      {/* ========== ARTEFACT 2 ========== */}
      <Divider />
      <Stack gap={10}>
        <H2>2. Canonical accounting source-of-truth (with D1–D3)</H2>
        <Text>
          Gnanova is the finance operating layer. Posted financial authority depends
          on the company&apos;s erp_mode. Never blend ERP balances with Gnanova journals
          without controlled reconciliation.
        </Text>

        <Grid columns={2} gap={12}>
          <Card>
            <CardHeader>erp_primary (default for new IN/AE companies)</CardHeader>
            <CardBody>
              <Stack gap={4}>
                <Text>ERP (QBO or Tally) owns posted accounting balances</Text>
                <Text>Gnanova imports ERP Trial Balance</Text>
                <Text>Gnanova validates import (completeness, balance, period)</Text>
                <Text>FS generated from validated ERP TB only</Text>
                <Text>Incomplete/conflict sync → flag; block FS if not validated</Text>
                <Text>Gnanova journals do not silently alter ERP-authoritative FS</Text>
              </Stack>
            </CardBody>
          </Card>
          <Card>
            <CardHeader>gnanova_primary (opt-in per company)</CardHeader>
            <CardBody>
              <Stack gap={4}>
                <Text>Gnanova GL + posted journals are authoritative</Text>
                <Text>Internal TB from posted journals only</Text>
                <Text>FS from validated Gnanova TB/GL only</Text>
                <Text>ERP connectors optional export/import under link rules</Text>
                <Text>No silent dual post to ERP books</Text>
                <Text>Draft/unapproved invoices never enter posted FS</Text>
              </Stack>
            </CardBody>
          </Card>
        </Grid>

        <H3>Object ownership by mode</H3>
        <Table
          headers={["Object", "erp_primary", "gnanova_primary"]}
          rows={[
            [
              "Operational AP/AR docs",
              "Gnanova workflow SoT; sync to ERP under link/idempotency rules",
              "Gnanova workflow + ledger SoT",
            ],
            [
              "Posted journals / books",
              "ERP authoritative; Gnanova holds validated TB snapshot + links",
              "Gnanova canonical journals/GL",
            ],
            [
              "Trial Balance for FS",
              "Validated imported ERP TB",
              "Internal TB from posted Gnanova journals",
            ],
            [
              "Financial statements",
              "From validated ERP TB; never blend Gnanova JE deltas",
              "From validated Gnanova GL/TB only",
            ],
            [
              "Bank reconciliation",
              "Reconcile against ERP accounting records / imported balances",
              "Reconcile against Gnanova GL",
            ],
            [
              "ERP TB import",
              "Required FS input after validation",
              "Compare/recon artefact only",
            ],
          ]}
        />

        <Callout tone="info" title="Shared India + UAE engine">
          One workflow, validation, period, and reporting engine. Country packs and
          preferred_erp_connector differ; erp_mode is chosen per company.
        </Callout>
      </Stack>

      {/* ========== ARTEFACT 3 ========== */}
      <Divider />
      <Stack gap={10}>
        <H2>3. QBO + Tally ownership matrix</H2>
        <Table
          headers={[
            "Object",
            "QBO today",
            "Tally today",
            "erp_primary target",
            "gnanova_primary target",
          ]}
          rows={[
            [
              "Credentials",
              "UAE per-tenant (plaintext); AP global FROZEN",
              "Host/port/name; dual schemas",
              "Per gnanova_company_id only; encrypt; reject mismatch",
              "Same isolation rules if connector used",
            ],
            [
              "Trial Balance",
              "Import new snapshot each sync",
              "Import TB / multi-year",
              "Upsert validated snapshot → FS input",
              "Compare-only vs internal TB",
            ],
            [
              "AP bills / purchase",
              "Export push-bill (frozen path)",
              "Import + FE export vouchers",
              "Sync to ERP; no dual create without link",
              "Optional export after Gnanova post",
            ],
            [
              "AR invoices / receipts",
              "Not first-class",
              "Not first-class",
              "Sync to ERP when built; same link rules",
              "Gnanova ledger; optional export",
            ],
            [
              "Journals",
              "Not first-class",
              "Import vouchers; export push",
              "ERP books authoritative; import for analysis/links",
              "Gnanova posts; optional ERP export",
            ],
            [
              "Bank",
              "Limited / stub",
              "XML export from approved txns",
              "Import/recon vs ERP records",
              "Recon vs Gnanova GL; export optional",
            ],
            [
              "FS generation",
              "TB-driven paths fragmented",
              "TB-driven paths fragmented",
              "Only from validated ERP TB",
              "Only from Gnanova posted TB",
            ],
          ]}
          rowTone={[
            "danger",
            "warning",
            "warning",
            "neutral",
            "warning",
            "warning",
            "success",
          ]}
        />

        <Grid columns={2} gap={12}>
          <Card>
            <CardHeader>Conflict / blend policy</CardHeader>
            <CardBody>
              <Stack gap={4}>
                <Text>Link table: external_id ↔ gnanova_id + company_id</Text>
                <Text>erp_primary: never add Gnanova JE amounts into FS</Text>
                <Text>Flag incomplete sync; block FS until TB validated</Text>
                <Text>Quarantine conflicts for human resolve</Text>
                <Text>Idempotent retry with same key; no duplicates</Text>
              </Stack>
            </CardBody>
          </Card>
          <Card>
            <CardHeader>D4 freeze gate (QBO)</CardHeader>
            <CardBody>
              <Stack gap={4}>
                <Text>Company-scoped credentials</Text>
                <Text>Secure credential storage</Text>
                <Text>Cross-company isolation tests</Text>
                <Text>OAuth connection ownership validation</Text>
                <Text>Token refresh and recovery tests</Text>
                <Text>No global app_settings for company ops</Text>
              </Stack>
            </CardBody>
          </Card>
        </Grid>
      </Stack>

      {/* ========== AGENTS ========== */}
      <Divider />
      <Stack gap={10}>
        <H2>Agentic AI — mode-aware tools (design)</H2>
        <Text>
          One shared workforce. Permitted tools and accounting source change with
          erp_mode. Agents never bypass posting controls or D4 freeze.
        </Text>
        <Table
          headers={["Agent", "erp_primary", "gnanova_primary"]}
          rows={[
            [
              "AP Agent",
              "Prepare + synchronise bills to ERP (when connector unlocked)",
              "Prepare + post through Gnanova posting services",
            ],
            [
              "AR Agent",
              "Synchronise invoices and receipts to ERP",
              "Manage Gnanova AR ledger",
            ],
            [
              "Bank Agent",
              "Reconcile against ERP accounting records",
              "Reconcile against Gnanova GL",
            ],
            [
              "GL Agent",
              "Analyse imported / linked ERP ledger artefacts",
              "Operate on Gnanova GL",
            ],
            [
              "Reporting Agent",
              "Uses validated ERP TB for FS",
              "Uses Gnanova Trial Balance",
            ],
            [
              "CFO Agent",
              "Analyses unified validated ERP data",
              "Analyses Gnanova accounting data",
            ],
          ]}
        />
      </Stack>

      {/* ========== ARTEFACT 4 ========== */}
      <Divider />
      <Stack gap={10}>
        <H2>4. Period-lock architecture and test plan</H2>
        <Text tone="secondary" size="small">
          Unchanged core design; FS freeze respects erp_mode (ERP TB validation vs
          Gnanova posted TB).
        </Text>
        <Table
          headers={["Rule", "Design"]}
          rows={[
            [
              "Single period register",
              "One AccountingPeriod per (gnanova_company_id, period). Checklist is metadata, not a second lock.",
            ],
            [
              "Posting restriction (gnanova_primary)",
              "JE create/post/reverse requires period open.",
            ],
            [
              "ERP sync (erp_primary)",
              "TB import/validation allowed per sync policy; quarantine writes that would mutate locked-period artefacts without approval.",
            ],
            [
              "FS after close",
              "erp_primary: validated ERP TB only. gnanova_primary: posted Gnanova TB only. No draft invoices.",
            ],
            [
              "Reopen",
              "Elevated role + reason + dual approval; full audit evidence.",
            ],
          ]}
        />
        <H3>Test plan PL-01..15 (design — not executed)</H3>
        <Text>
          Retain PL-01..15 from prior design. Add: PL-16 erp_primary FS blocked when
          ERP TB validation fails; PL-17 gnanova_primary FS ignores ERP TB amounts;
          PL-18 D4 frozen AP QBO path rejects production sync.
        </Text>
      </Stack>

      {/* ========== ARTEFACT 5 ========== */}
      <Divider />
      <Stack gap={10}>
        <H2>5. Target architecture, risks, waves</H2>
        <Card>
          <CardHeader>Logical architecture</CardHeader>
          <CardBody>
            <Stack gap={6}>
              <Text weight="semibold">
                One Finance OS · one accounting engine · two country packs · two ERP
                connectors · one AI workforce
              </Text>
              <Text>
                Per-company erp_mode + preferred_erp_connector. FastAPI enforces ACL,
                period, validation, idempotency. Supabase Auth + current AP store
                retained until cutover proven. RDS retained — do not retire.
              </Text>
              <Text>
                QBO/Tally peer connectors company-bound. AP global QBO path frozen
                until D4 gates pass. Agents share orchestration; tools switch by mode.
              </Text>
            </Stack>
          </CardBody>
        </Card>

        <H3>Updated dependency map (post-implementation-approval only)</H3>
        <Text>
          Company identity + per-company erp_mode → D4 credential isolation → ERP TB
          import validation pipeline (erp_primary FS) → Gnanova JE façade
          (gnanova_primary) → period unification → AP/AR sync under mode → bank →
          close → FS → agent tool ACL → CFO
        </Text>

        <H3>Risk register (updated for D1–D4)</H3>
        <Table
          headers={["Risk", "Why it matters", "Mitigation"]}
          rows={[
            [
              "Country used as erp_mode proxy",
              "Wrong books for company B/D style setups",
              "Per-company erp_mode required; country only defaults connector",
            ],
            [
              "Blending ERP TB with Gnanova journals in FS",
              "Incorrect posted results (violates D3)",
              "FS generator mode switch; hard fail on blend",
            ],
            [
              "FS from unvalidated ERP TB",
              "Incomplete sync published as books",
              "Validation gate; flag + block FS",
            ],
            [
              "AP QBO global credentials used early",
              "Cross-company leak (violates D4)",
              "Path frozen; Wave 1B isolation before unlock",
            ],
            [
              "Dual company IDs diverge",
              "Wrong ERP sync / wrong FS",
              "Binding table; no first-row fallback",
            ],
            [
              "Silent dual posting",
              "Inflated books",
              "erp_mode + link table; one posted authority",
            ],
            [
              "Two period-close UIs",
              "False sense of lock",
              "Unify on AccountingPeriod",
            ],
            [
              "RDS retirement assumed",
              "Breaks journals/AR/bank/agents",
              "Keep RDS; domain cutovers with evidence",
            ],
            [
              "Supabase security track conflated",
              "Unsafe grants / skipped containment",
              "Separate frozen Phase 1/1b/1c programme",
            ],
            [
              "Agent tools ignore erp_mode",
              "Wrong post/sync behaviour",
              "Tool ACL keyed by company erp_mode",
            ],
          ]}
          rowTone={[
            "danger",
            "danger",
            "danger",
            "danger",
            "warning",
            "warning",
            "warning",
            "warning",
            "warning",
            "warning",
          ]}
        />

        <H3>Waves (not authorised)</H3>
        <Table
          headers={["Wave", "Scope", "Exit gate"]}
          rows={[
            [
              "1A",
              "gnanova_company_id resolver + per-company erp_mode / connector fields",
              "Every write path resolves one company; mode explicit",
            ],
            [
              "1B",
              "D4: company-scoped QBO/Tally credentials + isolation tests",
              "Global AP QBO path unused; isolation tests green",
            ],
            [
              "1C",
              "Period register + PL suite; mode-aware posting/sync gates",
              "PL-01..18 without mocking period lock",
            ],
            [
              "1D",
              "FS pipeline: validated ERP TB (erp_primary) vs Gnanova TB (gnanova_primary)",
              "No blend; validation blocks incomplete sync",
            ],
            [
              "2+",
              "AP/AR/bank/close/agents per Phase 0",
              "Prior gates still hold",
            ],
          ]}
        />
      </Stack>

      <Divider />
      <Stack gap={8}>
        <H3>Status</H3>
        <Table
          headers={["Item", "Status"]}
          rows={[
            ["Phase 0 audit", "Accepted"],
            ["Phase 1 design direction", "Accepted with D1–D4"],
            ["D1–D4 decision record", "Locked in this artefact"],
            ["Implementation / Wave 1A", "Not authorised"],
            ["Code / migrations / SQL / commits / deploy", "Not authorised"],
            ["Supabase Phase 1/1b/1c", "Separate frozen track"],
          ]}
          rowTone={[
            "success",
            "success",
            "success",
            "warning",
            "warning",
            "neutral",
          ]}
        />
        <Text tone="secondary" size="small" style={{ color: theme.text.tertiary }}>
          Evidence anchors unchanged: companyService.ts · ap_company_resolver.py ·
          uae_controls_service.py · uae_journal_service.py · qbo_connector.py ·
          ap_integrations.py · tally_service.py · ai_close/journals.py ·
          docs/RDS_MIGRATION_STATUS.md
        </Text>
        <Callout tone="warning" title="Stop — awaiting implementation approval">
          Design artefact updated. Do not start Wave 1A until you explicitly
          authorise implementation.
        </Callout>
      </Stack>
    </Stack>
  );
}
