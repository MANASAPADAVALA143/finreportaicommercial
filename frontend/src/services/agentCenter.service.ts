import { request } from './internalAudit.service';

const ROOT = '/api/agent-center';

export type Severity = 'high' | 'medium' | 'low';
export type RunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';

export type AgentConfig = {
  assigned: boolean;
  enabled: boolean;
  model: string | null;
  disabled_tools: string[];
  max_steps: number;
  max_cost_usd: number;
  daily_cost_limit_usd: number;
  daily_run_limit: number;
  updated_by: string | null;
  updated_at: string | null;
};
export type AgentTool = { name: string; description: string; action_class: 'read' | 'analyse' | 'prepare' | 'delegate' | 'finish' };
export type Agent = {
  key: string;
  name: string;
  area: string;
  description: string;
  default_request: string;
  instructions: string;
  instructions_version: string;
  instructions_sha: string;
  tools: AgentTool[];
  config: AgentConfig;
  runs_today: number;
  cost_today_usd: number;
  last_run: { id: number; status: RunStatus; created_at: string } | null;
};
export type KillSwitch = { halted: boolean; by_server_setting: boolean; changed_by: string | null; changed_at: string | null };
export type Overview = {
  kill_switch: KillSwitch & { can_change: boolean };
  provider: { provider: string; configured: boolean; mocked: boolean; default_model: string };
  agents_enabled: number;
  agents_total: number;
  running: number;
  runs_30d: number;
  failed_30d: number;
  pending_approvals: number;
  open_findings: number;
  high_findings: number;
  cost_30d_usd: number;
  events: Record<string, string>;
  models: string[];
  action_types: Record<string, { label: string; effect: string }>;
};
export type Run = {
  id: number;
  agent_key: string;
  parent_id: number | null;
  trigger: 'manual' | 'schedule' | 'event' | 'agent';
  request_text: string;
  status: RunStatus;
  error_code: string | null;
  error: string | null;
  instructions_version: string | null;
  model: string | null;
  provider: string | null;
  steps: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cost_usd: number;
  cost_estimated: boolean;
  requested_by: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};
export type AgentFinding = {
  id: number;
  execution_id: number;
  agent_key: string;
  kind: 'exception' | 'recommendation';
  severity: Severity;
  title: string;
  detail: string;
  amount: number | null;
  refs: string[] | null;
  verified: boolean;
  status: 'open' | 'accepted' | 'dismissed';
  status_by: string | null;
  created_at: string;
};
export type Approval = {
  id: number;
  execution_id: number | null;
  agent_key: string;
  action_type: string;
  title: string;
  rationale: string;
  amount: number | null;
  payload_json: Record<string, unknown>;
  status: 'pending' | 'approved' | 'rejected' | 'executing' | 'executed' | 'failed' | 'expired';
  requested_by: string | null;
  own_request?: boolean;
  decided_by: string | null;
  decision_note: string | null;
  result_json: Record<string, unknown> | null;
  created_at: string;
  expires_at: string;
  decided_at: string | null;
};
export type RunDetail = Run & {
  output_json: { summary: string; confidence: Severity; limitations: string[] } | null;
  verification_json: { ok: boolean; figures: string[]; refs: string[] } | null;
  tool_calls: {
    id: number; step: number; tool_name: string; action_class: string; input_json: Record<string, unknown> | null;
    output_summary: string | null; outcome: 'ok' | 'error' | 'denied'; duration_ms: number | null;
  }[];
  findings: AgentFinding[];
  approvals: Approval[];
  children: { id: number; agent_key: string; status: RunStatus; cost_usd: number }[];
};
export type TriggerInput = {
  agent_key: string;
  kind: 'schedule' | 'event';
  event_type: string | null;
  cadence: 'daily' | 'weekly' | 'monthly' | null;
  run_day: number | null;
  run_hour: number | null;
  timezone: string;
  request_text: string | null;
  enabled: boolean;
};
export type Trigger = TriggerInput & { id: number; next_run_at: string | null; last_run_at: string | null; last_error: string | null };
type UsageRow = { runs: number; input_tokens: number; output_tokens: number; cost_usd: number };
export type Usage = {
  days: number;
  total: UsageRow;
  by_agent: (UsageRow & { agent_key: string })[];
  by_model: (UsageRow & { model: string | null })[];
  by_day: (UsageRow & { day: string })[];
  has_estimates: boolean;
  prices_note: string;
};
export type AuditEntry = { id: string; action: string; entity_type: string; entity_id: string | null; user_email: string | null; details: Record<string, unknown> | null; created_at: string };

const get = <T>(path: string, cid: string) => request<T>(path, cid, {}, ROOT);
const send = <T>(method: string, path: string, cid: string, body?: unknown) =>
  request<T>(path, cid, { method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) }, ROOT);

export const agentCenterApi = {
  overview: (cid: string) => get<Overview>('/overview', cid),
  setKillSwitch: (cid: string, halted: boolean) => send<KillSwitch>('PUT', '/kill-switch', cid, { halted }),
  agents: (cid: string) => get<Agent[]>('/agents', cid),
  setConfig: (cid: string, key: string, c: Omit<AgentConfig, 'assigned' | 'updated_by' | 'updated_at'>) =>
    send<AgentConfig>('PUT', `/agents/${key}/config`, cid, c),
  run: (cid: string, key: string, text: string, idempotencyKey: string) =>
    send<{ id: number; created: boolean }>('POST', `/agents/${key}/run`, cid, { request: text, idempotency_key: idempotencyKey }),
  runs: (cid: string) => get<Run[]>('/executions', cid),
  runDetail: (cid: string, id: number) => get<RunDetail>(`/executions/${id}`, cid),
  cancel: (cid: string, id: number) => send<void>('POST', `/executions/${id}/cancel`, cid),
  findings: (cid: string, status: string) => get<AgentFinding[]>(`/findings?status=${status}`, cid),
  triage: (cid: string, id: number, status: AgentFinding['status']) => send<AgentFinding>('PATCH', `/findings/${id}`, cid, { status }),
  approvals: (cid: string, status: string) => get<Approval[]>(`/approvals?status=${status}`, cid),
  decide: (cid: string, id: number, decision: 'approve' | 'reject', note: string) =>
    send<{ status: string; result?: Record<string, unknown> }>('POST', `/approvals/${id}/decision`, cid, { decision, note: note || null }),
  triggers: (cid: string) => get<Trigger[]>('/triggers', cid),
  addTrigger: (cid: string, t: TriggerInput) => send<Trigger>('POST', '/triggers', cid, t),
  editTrigger: (cid: string, id: number, t: TriggerInput) => send<Trigger>('PUT', `/triggers/${id}`, cid, t),
  removeTrigger: (cid: string, id: number) => send<void>('DELETE', `/triggers/${id}`, cid),
  usage: (cid: string) => get<Usage>('/usage', cid),
  audit: (cid: string) => get<AuditEntry[]>('/audit', cid),
};
