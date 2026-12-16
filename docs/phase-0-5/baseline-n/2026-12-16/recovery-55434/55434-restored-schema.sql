--
-- PostgreSQL database dump
--

\restrict CGDAz5qjpCc1eIkbuyHRhmCVk2GUgJXIAYSmbPsqlzdZUUqscQDgqlM131frmKE

-- Dumped from database version 16.16 (Debian 16.16-1.pgdg13+1)
-- Dumped by pg_dump version 16.16 (Debian 16.16-1.pgdg13+1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS '';


--
-- Name: userrole; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.userrole AS ENUM (
    'super_admin',
    'cfo',
    'finance_manager',
    'accountant',
    'auditor'
);


--
-- Name: workspacerole; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.workspacerole AS ENUM (
    'owner',
    'finance_manager',
    'accountant',
    'auditor',
    'viewer'
);


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: account_baselines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.account_baselines (
    id integer NOT NULL,
    client_id character varying NOT NULL,
    account character varying NOT NULL,
    mean_amount double precision,
    std_amount double precision,
    median_amount double precision,
    p10_amount double precision,
    p90_amount double precision,
    lower_fence double precision,
    upper_fence double precision,
    weekend_rate double precision,
    known_users json,
    entry_count integer,
    months_covered integer,
    created_at timestamp without time zone,
    updated_at timestamp without time zone
);


--
-- Name: account_baselines_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.account_baselines_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: account_baselines_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.account_baselines_id_seq OWNED BY public.account_baselines.id;


--
-- Name: accounting_audit_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accounting_audit_log (
    id integer NOT NULL,
    tenant_id character varying(36),
    "timestamp" timestamp without time zone,
    user_id character varying(100),
    action_type character varying(100),
    entity_type character varying(50),
    entity_id character varying(100),
    old_value text,
    new_value text,
    s3_backup_key character varying(500)
);


--
-- Name: accounting_audit_log_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.accounting_audit_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: accounting_audit_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.accounting_audit_log_id_seq OWNED BY public.accounting_audit_log.id;


--
-- Name: accounting_controls; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accounting_controls (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36),
    je_approval_threshold_aed numeric(15,2),
    allow_backdating boolean NOT NULL,
    max_backdate_days integer NOT NULL,
    require_docs_account_ids text,
    dual_approval_account_ids text,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: accounting_conversations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accounting_conversations (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    user_email character varying(255) NOT NULL,
    title character varying(200),
    jurisdiction character varying(16),
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: accounting_conversations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.accounting_conversations_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: accounting_conversations_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.accounting_conversations_id_seq OWNED BY public.accounting_conversations.id;


--
-- Name: accounting_memos; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accounting_memos (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    user_email character varying(255) NOT NULL,
    title character varying(200) NOT NULL,
    status character varying(32) NOT NULL,
    transaction_description text,
    jurisdiction character varying(16),
    accounting_topic character varying(128),
    section_executive_summary text,
    section_background text,
    section_applicable_standards text,
    section_accounting_analysis text,
    section_conclusion text,
    section_journal_entries text,
    section_disclosures text,
    section_assumptions text,
    requires_partner_review boolean NOT NULL,
    ai_generated boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: accounting_memos_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.accounting_memos_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: accounting_memos_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.accounting_memos_id_seq OWNED BY public.accounting_memos.id;


--
-- Name: accounting_messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accounting_messages (
    id integer NOT NULL,
    conversation_id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    role character varying(16) NOT NULL,
    content text NOT NULL,
    answer_json text,
    requires_review boolean,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: accounting_messages_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.accounting_messages_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: accounting_messages_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.accounting_messages_id_seq OWNED BY public.accounting_messages.id;


--
-- Name: accounting_periods; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accounting_periods (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36),
    period_number integer NOT NULL,
    period_name character varying(32) NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    status character varying(20) NOT NULL,
    locked_by character varying(36),
    locked_at timestamp without time zone,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: accrual_suggestions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accrual_suggestions (
    id integer NOT NULL,
    tenant_id character varying(36),
    period character varying(7),
    description character varying(500),
    amount_aed double precision,
    debit_account character varying(20),
    credit_account character varying(20),
    confidence_pct double precision,
    reason character varying(500),
    status character varying(20),
    created_at timestamp without time zone
);


--
-- Name: accrual_suggestions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.accrual_suggestions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: accrual_suggestions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.accrual_suggestions_id_seq OWNED BY public.accrual_suggestions.id;


--
-- Name: accuracy_metrics; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.accuracy_metrics (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    month integer NOT NULL,
    year integer NOT NULL,
    total_transactions integer,
    auto_approved integer,
    staff_corrected integer,
    flagged integer,
    anomalies_real integer,
    anomalies_false_positive integer,
    accuracy_pct double precision
);


--
-- Name: accuracy_metrics_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.accuracy_metrics_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: accuracy_metrics_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.accuracy_metrics_id_seq OWNED BY public.accuracy_metrics.id;


--
-- Name: agent_human_reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_human_reviews (
    id integer NOT NULL,
    agent_run_id integer NOT NULL,
    item text NOT NULL,
    status character varying(8) NOT NULL,
    resolution text,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: agent_human_reviews_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_human_reviews_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_human_reviews_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_human_reviews_id_seq OWNED BY public.agent_human_reviews.id;


--
-- Name: agent_run_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_run_logs (
    id integer NOT NULL,
    agent_run_id integer NOT NULL,
    agent_id character varying(32) NOT NULL,
    message text NOT NULL,
    "timestamp" timestamp without time zone NOT NULL
);


--
-- Name: agent_run_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_run_logs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_run_logs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_run_logs_id_seq OWNED BY public.agent_run_logs.id;


--
-- Name: agent_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_runs (
    id integer NOT NULL,
    run_id character varying(64) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    trial_balance_id integer NOT NULL,
    prior_trial_balance_id integer,
    manual_prior_json json,
    status character varying(9) NOT NULL,
    progress_pct double precision NOT NULL,
    current_agent character varying(32),
    agents_completed json,
    output json,
    pause_reason character varying(64),
    resume_from_agent character varying(32),
    error_message text,
    started_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: agent_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_runs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_runs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_runs_id_seq OWNED BY public.agent_runs.id;


--
-- Name: agent_validation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_validation (
    id integer NOT NULL,
    agent_run_id integer NOT NULL,
    check_name character varying(128) NOT NULL,
    passed boolean NOT NULL,
    error text
);


--
-- Name: agent_validation_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_validation_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_validation_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_validation_id_seq OWNED BY public.agent_validation.id;


--
-- Name: ai_cfo_approval_requests; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_cfo_approval_requests (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    investigation_id integer,
    finding_id integer,
    action_type character varying(40) NOT NULL,
    title character varying(300) NOT NULL,
    rationale text NOT NULL,
    payload_json json,
    amount double precision,
    status character varying(16) NOT NULL,
    requested_by character varying(255),
    decided_by character varying(255),
    decision_note text,
    created_at timestamp with time zone DEFAULT now(),
    decided_at timestamp with time zone
);


--
-- Name: ai_cfo_approval_requests_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_cfo_approval_requests_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_cfo_approval_requests_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_cfo_approval_requests_id_seq OWNED BY public.ai_cfo_approval_requests.id;


--
-- Name: ai_cfo_findings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_cfo_findings (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    fingerprint character varying(200) NOT NULL,
    kind character varying(32) NOT NULL,
    period character varying(7) NOT NULL,
    account_code character varying(20),
    account_name character varying(200),
    title character varying(300) NOT NULL,
    detection_reason text NOT NULL,
    severity character varying(16) NOT NULL,
    amount double precision,
    metrics_json json,
    evidence_refs json,
    status character varying(16) NOT NULL,
    status_note text,
    detected_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: ai_cfo_findings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_cfo_findings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_cfo_findings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_cfo_findings_id_seq OWNED BY public.ai_cfo_findings.id;


--
-- Name: ai_cfo_investigations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_cfo_investigations (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    finding_id integer,
    agent character varying(40) NOT NULL,
    question text NOT NULL,
    status character varying(16) NOT NULL,
    result_json json,
    answer_markdown text,
    unverified_refs json,
    error text,
    model character varying(64),
    steps integer NOT NULL,
    requested_by character varying(255),
    created_at timestamp with time zone DEFAULT now(),
    started_at timestamp with time zone,
    finished_at timestamp with time zone
);


--
-- Name: ai_cfo_investigations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_cfo_investigations_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_cfo_investigations_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_cfo_investigations_id_seq OWNED BY public.ai_cfo_investigations.id;


--
-- Name: ai_cfo_tool_calls; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_cfo_tool_calls (
    id integer NOT NULL,
    investigation_id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    step integer NOT NULL,
    tool_name character varying(64) NOT NULL,
    action_class character varying(16) NOT NULL,
    input_json json,
    output_summary text,
    refs json,
    is_error integer NOT NULL,
    duration_ms integer,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: ai_cfo_tool_calls_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_cfo_tool_calls_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_cfo_tool_calls_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_cfo_tool_calls_id_seq OWNED BY public.ai_cfo_tool_calls.id;


--
-- Name: ai_close_controls; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_close_controls (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    require_segregation boolean NOT NULL,
    manager_limit double precision,
    ecl_rates json,
    seasonality json,
    updated_by character varying(255),
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: ai_close_controls_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_close_controls_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_close_controls_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_close_controls_id_seq OWNED BY public.ai_close_controls.id;


--
-- Name: ai_close_exceptions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_close_exceptions (
    id integer NOT NULL,
    run_id integer NOT NULL,
    task_id integer,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    agent character varying(40) NOT NULL,
    entity_id character varying(50),
    fingerprint character varying(200) NOT NULL,
    category character varying(40) NOT NULL,
    severity character varying(16) NOT NULL,
    title character varying(300) NOT NULL,
    detail text,
    amount double precision,
    source_refs json,
    status character varying(16) NOT NULL,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: ai_close_exceptions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_close_exceptions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_close_exceptions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_close_exceptions_id_seq OWNED BY public.ai_close_exceptions.id;


--
-- Name: ai_close_fx_rates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_close_fx_rates (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    period character varying(7) NOT NULL,
    currency character varying(3) NOT NULL,
    reporting_currency character varying(3) NOT NULL,
    closing_rate double precision NOT NULL,
    average_rate double precision NOT NULL,
    source character varying(120),
    history json,
    updated_by character varying(255),
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: ai_close_fx_rates_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_close_fx_rates_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_close_fx_rates_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_close_fx_rates_id_seq OWNED BY public.ai_close_fx_rates.id;


--
-- Name: ai_close_fx_settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_close_fx_settings (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    maintainers json,
    updated_by character varying(255),
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: ai_close_fx_settings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_close_fx_settings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_close_fx_settings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_close_fx_settings_id_seq OWNED BY public.ai_close_fx_settings.id;


--
-- Name: ai_close_journal_proposals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_close_journal_proposals (
    id integer NOT NULL,
    run_id integer NOT NULL,
    task_id integer,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    agent character varying(40) NOT NULL,
    fingerprint character varying(200) NOT NULL,
    journal_entry_id character varying(36) NOT NULL,
    entry_number character varying(30),
    title character varying(300) NOT NULL,
    rationale text NOT NULL,
    amount double precision,
    source_refs json,
    status character varying(24) NOT NULL,
    prepared_by character varying(100) NOT NULL,
    requested_by character varying(255),
    decided_by character varying(255),
    decided_at timestamp with time zone,
    decision_note text,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: ai_close_journal_proposals_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_close_journal_proposals_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_close_journal_proposals_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_close_journal_proposals_id_seq OWNED BY public.ai_close_journal_proposals.id;


--
-- Name: ai_close_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_close_runs (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    period character varying(7) NOT NULL,
    scope character varying(10),
    entity_ids json,
    agents json NOT NULL,
    status character varying(32) NOT NULL,
    requested_by character varying(255),
    kpis_json json,
    freshness_json json,
    error text,
    close_approved_by character varying(255),
    close_approved_at timestamp with time zone,
    close_note text,
    trigger character varying(16),
    schedule_id integer,
    ask_json json,
    notified_json json,
    created_at timestamp with time zone DEFAULT now(),
    started_at timestamp with time zone,
    finished_at timestamp with time zone
);


--
-- Name: ai_close_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_close_runs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_close_runs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_close_runs_id_seq OWNED BY public.ai_close_runs.id;


--
-- Name: ai_close_schedules; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_close_schedules (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    enabled boolean NOT NULL,
    scope character varying(10) NOT NULL,
    entity_ids json,
    agents json NOT NULL,
    run_day integer NOT NULL,
    run_hour integer NOT NULL,
    timezone character varying(64) NOT NULL,
    notify_emails json,
    slack_webhook_url character varying(500),
    notify_when character varying(16) NOT NULL,
    last_run_period character varying(7),
    last_run_id integer,
    last_run_at timestamp with time zone,
    last_error text,
    created_by character varying(255),
    updated_by character varying(255),
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone DEFAULT now()
);


--
-- Name: ai_close_schedules_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_close_schedules_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_close_schedules_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_close_schedules_id_seq OWNED BY public.ai_close_schedules.id;


--
-- Name: ai_close_tasks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_close_tasks (
    id integer NOT NULL,
    run_id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    agent character varying(40) NOT NULL,
    title character varying(200) NOT NULL,
    depends_on json,
    wave integer NOT NULL,
    status character varying(32) NOT NULL,
    attempts integer NOT NULL,
    records_processed integer,
    exceptions_count integer,
    output_json json,
    validation_json json,
    messages_json json,
    error text,
    started_at timestamp with time zone,
    finished_at timestamp with time zone,
    duration_ms integer
);


--
-- Name: ai_close_tasks_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ai_close_tasks_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ai_close_tasks_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ai_close_tasks_id_seq OWNED BY public.ai_close_tasks.id;


--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: ap_audit_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ap_audit_logs (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    invoice_id character varying(36),
    action character varying(128) NOT NULL,
    user_id character varying(36),
    details jsonb,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: ap_companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ap_companies (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    name character varying(256) NOT NULL,
    slug character varying(128) NOT NULL,
    market character varying(16),
    accounting_standard character varying(32),
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone
);


--
-- Name: ap_invoice_line_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ap_invoice_line_items (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    invoice_id character varying(36) NOT NULL,
    description text NOT NULL,
    quantity numeric(10,2) NOT NULL,
    unit_price numeric(15,2) NOT NULL,
    total numeric(15,2) NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: ap_invoices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ap_invoices (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    invoice_number character varying(128) NOT NULL,
    invoice_date date NOT NULL,
    due_date date NOT NULL,
    vendor_name character varying(256) NOT NULL,
    vendor_email character varying(256),
    total_amount numeric(15,2) NOT NULL,
    subtotal_amount numeric(15,2),
    currency character varying(8),
    status character varying(32),
    tax_amount numeric(15,2),
    vat_amount numeric(15,2),
    vat_rate numeric(5,2),
    vat_treatment character varying(64),
    vendor_trn character varying(32),
    po_number character varying(64),
    file_url text,
    risk_score numeric(5,2),
    risk_flags jsonb,
    gulftax_decision character varying(64),
    extra jsonb,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone,
    created_by character varying(36)
);


--
-- Name: ap_payment_run_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ap_payment_run_items (
    id character varying(36) NOT NULL,
    payment_run_id character varying(36) NOT NULL,
    invoice_id character varying(36) NOT NULL,
    vendor_name character varying(256),
    amount_aed numeric(15,2) DEFAULT 0 NOT NULL,
    property_id character varying(36),
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);


--
-- Name: ap_payment_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ap_payment_runs (
    id character varying(36) NOT NULL,
    run_number character varying(32) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    created_by character varying(200),
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    submitted_at timestamp without time zone,
    approved_by character varying(200),
    approved_at timestamp without time zone,
    executed_at timestamp without time zone,
    status character varying(32) DEFAULT 'draft'::character varying NOT NULL,
    rejection_reason text,
    total_invoices integer DEFAULT 0 NOT NULL,
    total_net_aed numeric(15,2) DEFAULT 0 NOT NULL,
    total_vat_aed numeric(15,2) DEFAULT 0 NOT NULL,
    total_gross_aed numeric(15,2) DEFAULT 0 NOT NULL,
    invoice_ids json DEFAULT '[]'::json NOT NULL,
    journal_entry_id character varying(36),
    extra json,
    payment_date date,
    notes text,
    bank_account character varying(128)
);


--
-- Name: audit_caro_clauses; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_caro_clauses (
    id integer NOT NULL,
    clause_no character varying(16) NOT NULL,
    matter character varying(200) NOT NULL,
    description text NOT NULL,
    sort_order integer NOT NULL
);


--
-- Name: audit_caro_clauses_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_caro_clauses_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_caro_clauses_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_caro_clauses_id_seq OWNED BY public.audit_caro_clauses.id;


--
-- Name: audit_caro_responses; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_caro_responses (
    id integer NOT NULL,
    engagement_id integer NOT NULL,
    clause_id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    response character varying(8),
    explanation text,
    updated_by character varying(255),
    updated_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: audit_caro_responses_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_caro_responses_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_caro_responses_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_caro_responses_id_seq OWNED BY public.audit_caro_responses.id;


--
-- Name: audit_engagements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_engagements (
    id integer NOT NULL,
    workspace_id character varying(50),
    company_id character varying(50),
    engagement_ref character varying(30),
    title character varying(300) NOT NULL,
    audit_unit character varying(200),
    scope text,
    objectives text,
    lead_auditor character varying(100),
    team_members json,
    status character varying(20) NOT NULL,
    planned_start character varying(20),
    planned_end character varying(20),
    actual_start character varying(20),
    actual_end character varying(20),
    budget_hours double precision,
    actual_hours double precision,
    risk_rating character varying(20),
    findings_count integer,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone
);


--
-- Name: audit_engagements_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_engagements_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_engagements_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_engagements_id_seq OWNED BY public.audit_engagements.id;


--
-- Name: audit_finding_due_date_revisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_finding_due_date_revisions (
    id integer NOT NULL,
    finding_id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    original_due_date character varying(20),
    revised_due_date character varying(20) NOT NULL,
    reason text NOT NULL,
    revised_by character varying(255),
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: audit_finding_due_date_revisions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_finding_due_date_revisions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_finding_due_date_revisions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_finding_due_date_revisions_id_seq OWNED BY public.audit_finding_due_date_revisions.id;


--
-- Name: audit_finding_followups; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_finding_followups (
    id integer NOT NULL,
    finding_id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    contacted_at date NOT NULL,
    contacted_person character varying(200),
    response_notes text,
    logged_by character varying(255),
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: audit_finding_followups_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_finding_followups_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_finding_followups_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_finding_followups_id_seq OWNED BY public.audit_finding_followups.id;


--
-- Name: audit_findings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_findings (
    id integer NOT NULL,
    workspace_id character varying(50),
    company_id character varying(50),
    engagement_id integer,
    finding_ref character varying(30),
    title character varying(300) NOT NULL,
    description text,
    risk_rating character varying(20) NOT NULL,
    root_cause character varying(100),
    control_gap text,
    recommendation text,
    management_response text,
    action_owner character varying(100),
    action_due_date character varying(20),
    status character varying(20) NOT NULL,
    is_repeat boolean,
    repeat_from_year character varying(10),
    evidence_ref character varying(200),
    escalation_level character varying(32),
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone
);


--
-- Name: audit_findings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_findings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_findings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_findings_id_seq OWNED BY public.audit_findings.id;


--
-- Name: audit_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_logs (
    id integer NOT NULL,
    user_id integer,
    action character varying NOT NULL,
    resource character varying,
    details json,
    ip_address character varying,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: audit_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_logs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_logs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_logs_id_seq OWNED BY public.audit_logs.id;


--
-- Name: audit_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_runs (
    id integer NOT NULL,
    workspace_id character varying(128),
    agent_type character varying(50) NOT NULL,
    client_name character varying(100),
    file_name character varying(200),
    run_timestamp timestamp with time zone DEFAULT now(),
    result_summary text,
    full_result json,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: audit_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_runs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_runs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_runs_id_seq OWNED BY public.audit_runs.id;


--
-- Name: audit_universe; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_universe (
    id integer NOT NULL,
    workspace_id character varying(50),
    company_id character varying(50),
    unit_name character varying(200) NOT NULL,
    department character varying(100),
    process_owner character varying(100),
    inherent_risk character varying(20),
    control_effectiveness character varying(20),
    residual_risk character varying(20),
    audit_frequency character varying(20),
    last_audited character varying(20),
    next_planned character varying(20),
    notes text,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone
);


--
-- Name: audit_universe_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_universe_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_universe_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_universe_id_seq OWNED BY public.audit_universe.id;


--
-- Name: audit_workpaper_evidence; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_workpaper_evidence (
    id integer NOT NULL,
    procedure_id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    file_name character varying(255) NOT NULL,
    storage_path character varying(500) NOT NULL,
    file_size bigint,
    content_type character varying(100),
    uploaded_by character varying(255),
    notes text,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: audit_workpaper_evidence_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_workpaper_evidence_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_workpaper_evidence_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_workpaper_evidence_id_seq OWNED BY public.audit_workpaper_evidence.id;


--
-- Name: audit_workpaper_procedures; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_workpaper_procedures (
    id integer NOT NULL,
    engagement_id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    title character varying(300) NOT NULL,
    description text,
    assigned_to character varying(100),
    status character varying(20) NOT NULL,
    notes text,
    completed_by character varying(255),
    completed_at timestamp with time zone,
    sort_order integer NOT NULL,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone
);


--
-- Name: audit_workpaper_procedures_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_workpaper_procedures_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_workpaper_procedures_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_workpaper_procedures_id_seq OWNED BY public.audit_workpaper_procedures.id;


--
-- Name: bad_debt_relief_claims; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bad_debt_relief_claims (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_id character varying(36) NOT NULL,
    invoice_number character varying(128) NOT NULL,
    invoice_date date NOT NULL,
    due_date date NOT NULL,
    invoice_amount numeric(15,2) NOT NULL,
    vat_amount numeric(15,2) NOT NULL,
    status character varying(32),
    eligible boolean,
    eligibility_reason text,
    claim_period character varying(16),
    extra jsonb,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone
);


--
-- Name: bank_recon_matches; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bank_recon_matches (
    id integer NOT NULL,
    tenant_id character varying(36),
    period character varying(7),
    gl_reference character varying(200),
    bank_reference character varying(200),
    amount double precision,
    match_tier integer,
    match_type character varying(50),
    status character varying(20),
    gl_date character varying(20),
    bank_date character varying(20),
    suggested_je text,
    created_at timestamp without time zone
);


--
-- Name: bank_recon_matches_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.bank_recon_matches_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: bank_recon_matches_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.bank_recon_matches_id_seq OWNED BY public.bank_recon_matches.id;


--
-- Name: bank_transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bank_transactions (
    id integer NOT NULL,
    workspace_id integer NOT NULL,
    txn_date date NOT NULL,
    value_date date,
    amount numeric(18,4) NOT NULL,
    debit_credit character varying(1) NOT NULL,
    description text,
    bank_reference character varying(512),
    counterparty character varying(512),
    bank_account_number character varying(128),
    bank_name character varying(256),
    status character varying(16) NOT NULL,
    match_id integer,
    exception_reason text,
    is_reconciling_item boolean NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: bank_transactions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.bank_transactions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: bank_transactions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.bank_transactions_id_seq OWNED BY public.bank_transactions.id;


--
-- Name: board_packs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.board_packs (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    trial_balance_id integer NOT NULL,
    company_name character varying(512) NOT NULL,
    period_end date,
    currency character varying(8) NOT NULL,
    status character varying(10) NOT NULL,
    pdf_path character varying(2048) NOT NULL,
    public_token character varying(64) NOT NULL,
    watermark character varying(32) NOT NULL,
    generated_at timestamp without time zone NOT NULL,
    reviewed_by character varying(256),
    reviewed_at timestamp without time zone,
    shared_at timestamp without time zone,
    view_count integer NOT NULL
);


--
-- Name: board_packs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.board_packs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: board_packs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.board_packs_id_seq OWNED BY public.board_packs.id;


--
-- Name: book_transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.book_transactions (
    id integer NOT NULL,
    workspace_id integer NOT NULL,
    txn_date date NOT NULL,
    value_date date,
    posting_date date,
    amount numeric(18,4) NOT NULL,
    debit_credit character varying(1) NOT NULL,
    description text,
    reference character varying(512),
    gl_account character varying(128),
    cost_center character varying(128),
    document_number character varying(256),
    source_system character varying(64),
    status character varying(16) NOT NULL,
    match_id integer,
    exception_reason text,
    is_reconciling_item boolean NOT NULL,
    reconciling_item_type character varying(32),
    created_at timestamp without time zone NOT NULL
);


--
-- Name: book_transactions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.book_transactions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: book_transactions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.book_transactions_id_seq OWNED BY public.book_transactions.id;


--
-- Name: bookkeeping_client_profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bookkeeping_client_profiles (
    client_id character varying(128) NOT NULL,
    weekend_operations boolean NOT NULL,
    receipt_threshold double precision NOT NULL,
    chart_of_accounts json,
    updated_at timestamp without time zone
);


--
-- Name: bookkeeping_reconciliation_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bookkeeping_reconciliation_runs (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    variance_amount double precision NOT NULL,
    escalated boolean NOT NULL,
    summary_json json,
    created_at timestamp without time zone
);


--
-- Name: bookkeeping_reconciliation_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.bookkeeping_reconciliation_runs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: bookkeeping_reconciliation_runs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.bookkeeping_reconciliation_runs_id_seq OWNED BY public.bookkeeping_reconciliation_runs.id;


--
-- Name: bookkeeping_transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bookkeeping_transactions (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    period_year integer,
    period_month integer,
    txn_date timestamp without time zone NOT NULL,
    description text,
    amount double precision NOT NULL,
    type character varying(32),
    category character varying(256),
    confidence double precision,
    flag_for_review boolean NOT NULL,
    auto_approved boolean NOT NULL,
    anomaly_flags json,
    receipt_url character varying(1024),
    vendor_name character varying(512),
    bank_account_id character varying(128),
    created_at timestamp without time zone
);


--
-- Name: bookkeeping_transactions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.bookkeeping_transactions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: bookkeeping_transactions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.bookkeeping_transactions_id_seq OWNED BY public.bookkeeping_transactions.id;


--
-- Name: cfo_agent_alerts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cfo_agent_alerts (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    agent_name character varying(64) NOT NULL,
    severity character varying(7) NOT NULL,
    title character varying(512) NOT NULL,
    body text,
    status character varying(9) NOT NULL,
    cfo_agent_run_id integer,
    meta_json json,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: cfo_agent_alerts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.cfo_agent_alerts_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: cfo_agent_alerts_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.cfo_agent_alerts_id_seq OWNED BY public.cfo_agent_alerts.id;


--
-- Name: cfo_agent_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cfo_agent_logs (
    id integer NOT NULL,
    cfo_agent_run_id integer NOT NULL,
    level character varying(16) NOT NULL,
    message text NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: cfo_agent_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.cfo_agent_logs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: cfo_agent_logs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.cfo_agent_logs_id_seq OWNED BY public.cfo_agent_logs.id;


--
-- Name: cfo_agent_outputs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cfo_agent_outputs (
    id integer NOT NULL,
    cfo_agent_run_id integer NOT NULL,
    output_type character varying(64) NOT NULL,
    payload_json json NOT NULL,
    validation_passed boolean NOT NULL,
    validation_errors_json json,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: cfo_agent_outputs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.cfo_agent_outputs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: cfo_agent_outputs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.cfo_agent_outputs_id_seq OWNED BY public.cfo_agent_outputs.id;


--
-- Name: cfo_agent_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cfo_agent_runs (
    id integer NOT NULL,
    run_id character varying(64) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    agent_name character varying(64) NOT NULL,
    status character varying(12) NOT NULL,
    context_json json,
    error_message text,
    retry_count integer NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: cfo_agent_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.cfo_agent_runs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: cfo_agent_runs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.cfo_agent_runs_id_seq OWNED BY public.cfo_agent_runs.id;


--
-- Name: cfo_briefings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cfo_briefings (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    briefing_date date NOT NULL,
    content_json json NOT NULL,
    raw_text text,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: cfo_briefings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.cfo_briefings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: cfo_briefings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.cfo_briefings_id_seq OWNED BY public.cfo_briefings.id;


--
-- Name: client_coa; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.client_coa (
    id integer NOT NULL,
    client_id character varying NOT NULL,
    ledger_name character varying NOT NULL,
    ledger_group character varying,
    created_at timestamp without time zone
);


--
-- Name: client_coa_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.client_coa_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: client_coa_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.client_coa_id_seq OWNED BY public.client_coa.id;


--
-- Name: client_profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.client_profiles (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    client_name character varying(512) NOT NULL,
    industry character varying(256),
    fiscal_year_end character varying(64),
    months_of_data integer NOT NULL,
    account_baselines json,
    user_baselines json,
    vendor_baselines json,
    timing_baselines json,
    amount_threshold_multiplier double precision NOT NULL,
    weekend_penalty_score double precision NOT NULL,
    round_number_penalty double precision NOT NULL,
    new_vendor_penalty double precision NOT NULL,
    total_entries_analysed integer NOT NULL,
    total_flagged integer NOT NULL,
    total_approved integer NOT NULL,
    total_rejected integer NOT NULL,
    false_positive_rate double precision,
    learning_status character varying(32) NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: client_profiles_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.client_profiles_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: client_profiles_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.client_profiles_id_seq OWNED BY public.client_profiles.id;


--
-- Name: client_rules; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.client_rules (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    vendor_pattern character varying(512) NOT NULL,
    category character varying(256) NOT NULL,
    confidence_boost double precision,
    source character varying(64),
    created_at timestamp without time zone
);


--
-- Name: client_rules_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.client_rules_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: client_rules_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.client_rules_id_seq OWNED BY public.client_rules.id;


--
-- Name: client_vendors; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.client_vendors (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    vendor_name character varying(512) NOT NULL,
    category character varying(256),
    avg_amount double precision,
    last_seen timestamp without time zone,
    transaction_count integer
);


--
-- Name: client_vendors_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.client_vendors_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: client_vendors_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.client_vendors_id_seq OWNED BY public.client_vendors.id;


--
-- Name: close_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.close_runs (
    run_id character varying(64) NOT NULL,
    workspace_id character varying(128),
    entity_id character varying(128) NOT NULL,
    period character varying(32) NOT NULL,
    company_name character varying(256),
    currency character varying(8) NOT NULL,
    status character varying(32) NOT NULL,
    checks_json json NOT NULL,
    snapshot_json json NOT NULL,
    audit_trail json NOT NULL,
    total_seconds double precision,
    created_at timestamp without time zone NOT NULL,
    approved_by character varying(256),
    approved_at timestamp without time zone
);


--
-- Name: companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.companies (
    id character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    trade_license_number character varying(100),
    trn character varying(50),
    entity_type character varying(50) NOT NULL,
    free_zone_name character varying(255),
    is_qfzp boolean,
    vat_registered boolean,
    ct_registered boolean,
    annual_revenue_aed double precision,
    asp_appointed boolean,
    country character varying(50),
    currency character varying(10),
    fiscal_year_start integer,
    vat_registered_date date,
    plan character varying(50),
    settings json,
    external_id character varying(64),
    workspace_id character varying(64),
    slug character varying(128),
    created_at timestamp with time zone DEFAULT now(),
    industry character varying,
    total_uploads integer,
    last_upload timestamp without time zone
);


--
-- Name: company_config; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.company_config (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_id character varying(36) NOT NULL,
    config jsonb NOT NULL,
    updated_at timestamp without time zone
);


--
-- Name: company_profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.company_profiles (
    id integer NOT NULL,
    company_id character varying NOT NULL,
    account character varying NOT NULL,
    avg_amount double precision,
    std_amount double precision,
    median_amount double precision,
    p75_amount double precision,
    p90_amount double precision,
    p95_amount double precision,
    min_amount double precision,
    max_amount double precision,
    entry_count integer,
    weekend_rate double precision,
    manual_rate double precision,
    month_end_rate double precision,
    common_users json,
    monthly_avg json,
    last_updated timestamp without time zone
);


--
-- Name: company_profiles_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.company_profiles_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: company_profiles_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.company_profiles_id_seq OWNED BY public.company_profiles.id;


--
-- Name: compliance_checks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.compliance_checks (
    id integer NOT NULL,
    trial_balance_id integer NOT NULL,
    check_code character varying(32) NOT NULL,
    check_description character varying(1024) NOT NULL,
    standard character varying(128) NOT NULL,
    result character varying(14) NOT NULL,
    severity character varying(8) NOT NULL,
    details text,
    recommendation text,
    checked_at timestamp without time zone NOT NULL
);


--
-- Name: compliance_checks_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.compliance_checks_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: compliance_checks_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.compliance_checks_id_seq OWNED BY public.compliance_checks.id;


--
-- Name: connector_clients; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.connector_clients (
    id integer NOT NULL,
    entity_id character varying(128) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    api_key_sha256 character varying(64) NOT NULL,
    label character varying(256),
    is_active boolean NOT NULL,
    notes text,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: connector_clients_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.connector_clients_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: connector_clients_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.connector_clients_id_seq OWNED BY public.connector_clients.id;


--
-- Name: consolidation_eliminations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.consolidation_eliminations (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    period_id character varying(36) NOT NULL,
    account_category character varying(64) NOT NULL,
    elimination_type character varying(4) DEFAULT 'both'::character varying NOT NULL,
    company_from_id character varying(36),
    company_to_id character varying(36),
    amount numeric(15,2) NOT NULL,
    note text,
    created_by uuid,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: cost_centers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cost_centers (
    id uuid NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_id uuid NOT NULL,
    name character varying(256) NOT NULL,
    code character varying(64) NOT NULL,
    description text,
    is_active boolean NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: ct_bridge_results; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ct_bridge_results (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    trial_balance_id integer NOT NULL,
    ifrs_pbt numeric(18,2) NOT NULL,
    adjustments_json json,
    taxable_income numeric(18,2) NOT NULL,
    ct_rate numeric(6,4) NOT NULL,
    ct_liability numeric(18,2) NOT NULL,
    free_zone_eligible boolean NOT NULL,
    small_business_relief boolean NOT NULL,
    inputs_json json,
    calculated_at timestamp without time zone NOT NULL
);


--
-- Name: ct_bridge_results_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ct_bridge_results_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ct_bridge_results_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ct_bridge_results_id_seq OWNED BY public.ct_bridge_results.id;


--
-- Name: ct_returns; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ct_returns (
    id integer NOT NULL,
    company_id character varying(255) NOT NULL,
    tax_period_start date NOT NULL,
    tax_period_end date NOT NULL,
    accounting_profit numeric(15,2),
    addbacks json,
    deductions json,
    taxable_income numeric(15,2),
    tax_rate numeric(5,2),
    tax_payable numeric(15,2),
    qfzp_eligible boolean NOT NULL,
    free_zone_income numeric(15,2) NOT NULL,
    status character varying(50) NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: ct_returns_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ct_returns_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ct_returns_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ct_returns_id_seq OWNED BY public.ct_returns.id;


--
-- Name: designated_zone_transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.designated_zone_transactions (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    supplier_location character varying(64) NOT NULL,
    customer_location character varying(64) NOT NULL,
    transaction_type character varying(64) NOT NULL,
    vat_treatment character varying(64) NOT NULL,
    vat_rate numeric(5,2),
    explanation text NOT NULL,
    warning text,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: disclosure_notes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.disclosure_notes (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    trial_balance_id integer NOT NULL,
    note_number integer NOT NULL,
    note_code character varying(8) NOT NULL,
    note_title character varying(512) NOT NULL,
    status character varying(13) NOT NULL,
    ai_generated_content text,
    user_edited_content text,
    is_user_edited boolean NOT NULL,
    word_count integer NOT NULL,
    generated_at timestamp without time zone,
    edited_at timestamp without time zone,
    edited_by character varying(256)
);


--
-- Name: disclosure_notes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.disclosure_notes_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: disclosure_notes_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.disclosure_notes_id_seq OWNED BY public.disclosure_notes.id;


--
-- Name: disclosure_sections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.disclosure_sections (
    id integer NOT NULL,
    note_id integer NOT NULL,
    section_title character varying(512) NOT NULL,
    content text,
    display_order integer NOT NULL,
    is_table boolean NOT NULL,
    table_data json
);


--
-- Name: disclosure_sections_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.disclosure_sections_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: disclosure_sections_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.disclosure_sections_id_seq OWNED BY public.disclosure_sections.id;


--
-- Name: earnings_reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.earnings_reviews (
    review_id character varying(40) NOT NULL,
    entity_id character varying(128) NOT NULL,
    period character varying(64) NOT NULL,
    period_type character varying(16) NOT NULL,
    currency character varying(8) NOT NULL,
    company_name character varying(256),
    status character varying(24) NOT NULL,
    variances_json json NOT NULL,
    commentary_json json NOT NULL,
    quality_score double precision,
    flags_json json NOT NULL,
    headline_verdict character varying(32),
    total_seconds double precision,
    created_at timestamp without time zone NOT NULL,
    approved_by character varying(256),
    approved_at timestamp without time zone,
    snapshot_json json NOT NULL
);


--
-- Name: einvoicing_assessments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.einvoicing_assessments (
    id integer NOT NULL,
    company_id character varying(255) NOT NULL,
    assessed_at timestamp with time zone NOT NULL,
    overall_score integer,
    readiness_level character varying(20),
    gap_areas json,
    recommendations json,
    raw_payload json,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: einvoicing_assessments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.einvoicing_assessments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: einvoicing_assessments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.einvoicing_assessments_id_seq OWNED BY public.einvoicing_assessments.id;


--
-- Name: einvoicing_submissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.einvoicing_submissions (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    invoice_id character varying(36),
    invoice_number character varying(128) NOT NULL,
    record_type character varying(32) NOT NULL,
    submission_status character varying(20) NOT NULL,
    xml_payload text,
    submitted_at timestamp without time zone,
    asp_reference character varying(128),
    error_message text,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: erp_connections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.erp_connections (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    entity_id character varying(128),
    erp_type character varying(10) NOT NULL,
    connection_name character varying(512) NOT NULL,
    tally_host character varying(256) NOT NULL,
    tally_port integer NOT NULL,
    tally_company_name character varying(512) NOT NULL,
    tally_version character varying(128),
    status character varying(12) NOT NULL,
    last_connected_at timestamp without time zone,
    last_sync_at timestamp without time zone,
    last_error text,
    default_currency character varying(8) NOT NULL,
    fiscal_year_start character varying(32) NOT NULL,
    auto_sync boolean NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: erp_connections_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.erp_connections_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: erp_connections_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.erp_connections_id_seq OWNED BY public.erp_connections.id;


--
-- Name: financial_models; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.financial_models (
    model_id character varying(36) NOT NULL,
    entity_id character varying(128) NOT NULL,
    company_name character varying(256) NOT NULL,
    currency character varying(8) NOT NULL,
    base_year integer NOT NULL,
    forecast_years integer NOT NULL,
    status character varying(24) NOT NULL,
    assumptions_json json NOT NULL,
    model_json json NOT NULL,
    checks_json json NOT NULL,
    scenarios_json json NOT NULL,
    audit_trail json NOT NULL,
    total_seconds double precision,
    created_at timestamp without time zone NOT NULL,
    approved_by character varying(256),
    approved_at timestamp without time zone
);


--
-- Name: financial_reports; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.financial_reports (
    id integer NOT NULL,
    user_id integer,
    report_type character varying NOT NULL,
    period_start timestamp with time zone,
    period_end timestamp with time zone,
    data json,
    insights json,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: financial_reports_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.financial_reports_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: financial_reports_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.financial_reports_id_seq OWNED BY public.financial_reports.id;


--
-- Name: financial_statements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.financial_statements (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_key character varying(512) NOT NULL,
    company_name character varying(512) NOT NULL,
    fiscal_year integer NOT NULL,
    period_end date,
    trial_balance_id integer,
    status character varying(32) NOT NULL,
    statements_payload json,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL,
    notes text
);


--
-- Name: financial_statements_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.financial_statements_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: financial_statements_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.financial_statements_id_seq OWNED BY public.financial_statements.id;


--
-- Name: fpa_analysis_results; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fpa_analysis_results (
    id integer NOT NULL,
    user_id character varying(128),
    module character varying(64) NOT NULL,
    result_json text NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: fpa_analysis_results_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.fpa_analysis_results_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: fpa_analysis_results_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.fpa_analysis_results_id_seq OWNED BY public.fpa_analysis_results.id;


--
-- Name: fpa_master_data; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fpa_master_data (
    id integer NOT NULL,
    upload_id character varying(64) NOT NULL,
    uploaded_at timestamp without time zone,
    section character varying(16) NOT NULL,
    currency character varying(8) NOT NULL,
    fiscal_year character varying(16),
    account_code character varying(32),
    account_name character varying(255) NOT NULL,
    account_type character varying(32),
    category character varying(128),
    department character varying(128),
    owner character varying(128),
    monthly_actuals text,
    monthly_budgets text,
    fy_prior_actual double precision,
    opening_cash double precision,
    notes text,
    company_id character varying(36) NOT NULL
);


--
-- Name: fpa_master_data_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.fpa_master_data_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: fpa_master_data_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.fpa_master_data_id_seq OWNED BY public.fpa_master_data.id;


--
-- Name: fta_submission_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fta_submission_log (
    id integer NOT NULL,
    vat_return_id integer NOT NULL,
    attempted_at timestamp with time zone NOT NULL,
    submission_status character varying(50) NOT NULL,
    payload_snapshot json NOT NULL,
    response_raw json
);


--
-- Name: fta_submission_log_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.fta_submission_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: fta_submission_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.fta_submission_log_id_seq OWNED BY public.fta_submission_log.id;


--
-- Name: generated_statements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.generated_statements (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    trial_balance_id integer NOT NULL,
    statement_type character varying(26) NOT NULL,
    period_start date,
    period_end date,
    currency character varying(8) NOT NULL,
    status character varying(32) NOT NULL,
    generated_at timestamp without time zone NOT NULL,
    generated_by_ai boolean NOT NULL,
    reviewed boolean NOT NULL
);


--
-- Name: generated_statements_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.generated_statements_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: generated_statements_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.generated_statements_id_seq OWNED BY public.generated_statements.id;


--
-- Name: gl_balances; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gl_balances (
    id integer NOT NULL,
    account_code character varying(20) NOT NULL,
    period character varying(7),
    opening_balance double precision,
    debit_total double precision,
    credit_total double precision,
    closing_balance double precision
);


--
-- Name: gl_balances_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gl_balances_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gl_balances_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gl_balances_id_seq OWNED BY public.gl_balances.id;


--
-- Name: gl_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gl_entries (
    id integer NOT NULL,
    tenant_id character varying(36),
    je_id character varying(50),
    account_code character varying(20) NOT NULL,
    account_name character varying(200),
    debit double precision,
    credit double precision,
    period character varying(7),
    posted_at timestamp without time zone,
    source character varying(50)
);


--
-- Name: gl_entries_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gl_entries_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gl_entries_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gl_entries_id_seq OWNED BY public.gl_entries.id;


--
-- Name: gl_import_results; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gl_import_results (
    id integer NOT NULL,
    company_id character varying(255),
    parse_date timestamp with time zone NOT NULL,
    total_rows integer,
    standard_rated integer,
    zero_rated integer,
    exempt integer,
    reverse_charge integer,
    out_of_scope integer,
    needs_review integer,
    est_vat_on_sales_aed integer,
    est_input_tax_aed integer,
    rc_vat_aed integer,
    estimated_box8_aed integer,
    parsed_rows json NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: gl_import_results_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gl_import_results_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gl_import_results_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gl_import_results_id_seq OWNED BY public.gl_import_results.id;


--
-- Name: gl_mappings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gl_mappings (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_id character varying(128),
    trial_balance_id integer NOT NULL,
    trial_balance_line_id integer NOT NULL,
    gl_code character varying(64) NOT NULL,
    gl_description character varying(512) NOT NULL,
    ifrs_statement character varying(26) NOT NULL,
    ifrs_line_item character varying(512) NOT NULL,
    ifrs_section character varying(512) NOT NULL,
    ifrs_sub_section character varying(512),
    mapping_source character varying(18) NOT NULL,
    ai_confidence_score double precision NOT NULL,
    ai_reasoning text,
    is_confirmed boolean NOT NULL,
    confirmed_by character varying(256),
    confirmed_at timestamp without time zone,
    needs_review boolean NOT NULL,
    validator_checked boolean NOT NULL,
    validator_passed boolean NOT NULL,
    validator_issues json,
    validator_score double precision,
    is_contra boolean NOT NULL,
    locked boolean NOT NULL
);


--
-- Name: gl_mappings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gl_mappings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gl_mappings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gl_mappings_id_seq OWNED BY public.gl_mappings.id;


--
-- Name: gl_reconciliations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gl_reconciliations (
    recon_id character varying(40) NOT NULL,
    workspace_id character varying(128),
    entity_id character varying(128) NOT NULL,
    period character varying(32) NOT NULL,
    account_code character varying(64) NOT NULL,
    account_name character varying(256),
    currency character varying(8) NOT NULL,
    company_name character varying(256),
    status character varying(24) NOT NULL,
    summary_json json NOT NULL,
    matches_json json NOT NULL,
    unmatched_gl json NOT NULL,
    unmatched_bank json NOT NULL,
    suggested_jes json NOT NULL,
    audit_trail json NOT NULL,
    total_seconds double precision,
    created_at timestamp without time zone NOT NULL,
    approved_by character varying(256),
    approved_at timestamp without time zone,
    snapshot_json json NOT NULL
);


--
-- Name: goods_receipts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.goods_receipts (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    grn_number character varying(64) NOT NULL,
    po_id character varying(36),
    status character varying(32),
    extra jsonb,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: group_entity_ownership; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.group_entity_ownership (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    owner_company_id character varying(36),
    ownership_percent numeric(7,4) NOT NULL,
    effective_from date NOT NULL,
    effective_to date,
    created_by character varying(200),
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: group_financial_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.group_financial_snapshots (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    period character varying(7) NOT NULL,
    reporting_currency character varying(3) NOT NULL,
    company_set_key character varying(64) NOT NULL,
    company_ids json NOT NULL,
    status character varying(20) NOT NULL,
    kpis json NOT NULL,
    methodology json NOT NULL,
    limitations json,
    created_by character varying(200),
    created_at timestamp without time zone NOT NULL
);


--
-- Name: group_intercompany_matches; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.group_intercompany_matches (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    snapshot_id character varying(36) NOT NULL,
    period character varying(7) NOT NULL,
    reporting_currency character varying(3) NOT NULL,
    reference character varying(100) NOT NULL,
    seller_company_id character varying(36),
    buyer_company_id character varying(36),
    seller_name character varying(256),
    buyer_name character varying(256),
    seller_amount numeric(18,2),
    buyer_amount numeric(18,2),
    eliminated_amount numeric(18,2),
    difference numeric(18,2),
    status character varying(32) NOT NULL,
    source_refs json,
    methodology text,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: gulftax_audit_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gulftax_audit_logs (
    id integer NOT NULL,
    company_id character varying(255),
    "timestamp" timestamp with time zone DEFAULT now() NOT NULL,
    actor character varying(255) NOT NULL,
    entity_type character varying(50),
    entity_id integer,
    action character varying(100) NOT NULL,
    before_state json,
    after_state json,
    created_at timestamp with time zone NOT NULL,
    entity character varying(255)
);


--
-- Name: gulftax_audit_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gulftax_audit_logs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gulftax_audit_logs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gulftax_audit_logs_id_seq OWNED BY public.gulftax_audit_logs.id;


--
-- Name: gulftax_ct_returns; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gulftax_ct_returns (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL,
    revenue numeric(15,2),
    accounting_profit numeric(15,2),
    non_deductible_expenses numeric(15,2),
    taxable_income numeric(15,2),
    ct_payable_aed numeric(15,2),
    sbr_eligible boolean NOT NULL,
    qfzp_eligible boolean NOT NULL,
    free_zone_status character varying(32),
    free_zone_income numeric(15,2),
    breakdown jsonb,
    status character varying(20) NOT NULL,
    override_reason text,
    approved_at timestamp without time zone,
    filed_at timestamp without time zone,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: gulftax_invoices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gulftax_invoices (
    id integer NOT NULL,
    company_id character varying(255) NOT NULL,
    filename character varying(255),
    vendor_name character varying(255),
    vendor_trn character varying(50),
    invoice_number character varying(100),
    invoice_date character varying(20),
    line_items json,
    subtotal_aed double precision,
    vat_amount_aed double precision,
    total_aed double precision,
    extracted_json json,
    vat_treatment character varying(50),
    confidence double precision,
    risk_flags json,
    overall_risk character varying(20),
    status character varying(30) NOT NULL,
    reviewed_by character varying(255),
    review_reason text,
    reviewed_at timestamp with time zone,
    zoho_bill_id character varying(100),
    created_at timestamp with time zone NOT NULL
);


--
-- Name: gulftax_invoices_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gulftax_invoices_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gulftax_invoices_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gulftax_invoices_id_seq OWNED BY public.gulftax_invoices.id;


--
-- Name: gulftax_transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gulftax_transactions (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_id character varying(36) NOT NULL,
    source character varying(32),
    ap_invoice_id character varying(36),
    tax_period character varying(16) NOT NULL,
    transaction_date date NOT NULL,
    vendor_name character varying(256),
    vendor_trn character varying(32),
    invoice_number character varying(128),
    gross_amount numeric(15,2) NOT NULL,
    vat_amount numeric(15,2),
    vat_category character varying(64) NOT NULL,
    fta_box character varying(8),
    direction character varying(16),
    status character varying(16),
    designated_zone boolean,
    transaction_kind character varying(16),
    dz_supplier_location character varying(64),
    dz_customer_location character varying(64),
    created_at timestamp without time zone NOT NULL
);


--
-- Name: ic_reference_sequences; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ic_reference_sequences (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    period character varying(7) NOT NULL,
    last_seq integer NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: ifrs15_contracts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ifrs15_contracts (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36),
    contract_number character varying(64) NOT NULL,
    customer_name character varying(200) NOT NULL,
    contract_date character varying(10),
    contract_value_aed numeric(15,2),
    performance_obligations text,
    total_recognised_aed numeric(15,2),
    total_remaining_aed numeric(15,2),
    contract_liability_aed numeric(15,2),
    contract_asset_aed numeric(15,2),
    calculation_json text,
    status character varying(20),
    je_posted boolean,
    created_at timestamp without time zone,
    updated_at timestamp without time zone
);


--
-- Name: ifrs16_leases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ifrs16_leases (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36),
    lease_name character varying(200) NOT NULL,
    asset_description character varying(500),
    asset_class character varying(50),
    commencement_date date NOT NULL,
    lease_term_months integer NOT NULL,
    lease_payments_aed numeric(15,2),
    payment_frequency character varying(20),
    incremental_borrowing_rate numeric(8,6),
    rou_asset_initial numeric(15,2),
    lease_liability_initial numeric(15,2),
    rou_asset_current numeric(15,2),
    lease_liability_current numeric(15,2),
    accumulated_depreciation numeric(15,2),
    depreciation_ytd numeric(15,2),
    interest_ytd numeric(15,2),
    status character varying(20),
    next_remeasurement_date date,
    contract_file_url character varying(512),
    je_posted boolean,
    last_je_date date,
    calculation_json text,
    created_at timestamp without time zone,
    updated_at timestamp without time zone
);


--
-- Name: ifrs9_assets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ifrs9_assets (
    id character varying(36) NOT NULL,
    portfolio_id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36),
    asset_name character varying(200) NOT NULL,
    counterparty character varying(200),
    exposure_aed numeric(15,2),
    origination_date character varying(10),
    maturity_date character varying(10),
    credit_rating character varying(20),
    days_past_due numeric(6,0),
    stage character varying(10),
    pd_12month numeric(10,6),
    pd_lifetime numeric(10,6),
    lgd numeric(6,4),
    ead numeric(15,2),
    ecl_12month_aed numeric(15,2),
    ecl_lifetime_aed numeric(15,2),
    ecl_recognised_aed numeric(15,2),
    significant_increase_in_credit_risk boolean,
    created_at timestamp without time zone,
    updated_at timestamp without time zone
);


--
-- Name: ifrs9_portfolios; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ifrs9_portfolios (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36),
    portfolio_name character varying(200) NOT NULL,
    asset_class character varying(50),
    total_exposure_aed numeric(15,2),
    stage1_aed numeric(15,2),
    stage2_aed numeric(15,2),
    stage3_aed numeric(15,2),
    ecl_stage1_aed numeric(15,2),
    ecl_stage2_aed numeric(15,2),
    ecl_stage3_aed numeric(15,2),
    total_ecl_aed numeric(15,2),
    calculation_date character varying(10),
    je_posted boolean,
    created_at timestamp without time zone
);


--
-- Name: ifrs_line_item_master; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ifrs_line_item_master (
    id integer NOT NULL,
    name character varying(512) NOT NULL,
    statement character varying(128) NOT NULL,
    section character varying(256) NOT NULL,
    sub_section character varying(256),
    standard character varying(128),
    is_calculated boolean NOT NULL,
    display_order integer NOT NULL
);


--
-- Name: ifrs_line_item_master_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ifrs_line_item_master_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ifrs_line_item_master_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ifrs_line_item_master_id_seq OWNED BY public.ifrs_line_item_master.id;


--
-- Name: ifrs_line_items_legacy; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ifrs_line_items_legacy (
    id integer NOT NULL,
    name character varying(512) NOT NULL,
    statement character varying(128) NOT NULL,
    section character varying(256),
    sub_section character varying(256),
    standard character varying(128),
    is_calculated boolean NOT NULL
);


--
-- Name: ifrs_line_items_legacy_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ifrs_line_items_legacy_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ifrs_line_items_legacy_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ifrs_line_items_legacy_id_seq OWNED BY public.ifrs_line_items_legacy.id;


--
-- Name: ifrs_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ifrs_links (
    id integer NOT NULL,
    trial_balance_line_id integer NOT NULL,
    statement_line_item_id integer NOT NULL,
    statement_type character varying(64) NOT NULL,
    amount_contribution numeric(18,2) NOT NULL
);


--
-- Name: ifrs_links_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ifrs_links_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ifrs_links_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ifrs_links_id_seq OWNED BY public.ifrs_links.id;


--
-- Name: ifrs_links_legacy; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ifrs_links_legacy (
    id integer NOT NULL,
    trial_balance_line_id integer NOT NULL,
    ifrs_line_item_id integer NOT NULL,
    statement_type character varying(64) NOT NULL
);


--
-- Name: ifrs_links_legacy_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ifrs_links_legacy_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ifrs_links_legacy_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ifrs_links_legacy_id_seq OWNED BY public.ifrs_links_legacy.id;


--
-- Name: india_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_accounts (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    code character varying(20) NOT NULL,
    name character varying(200) NOT NULL,
    account_type character varying(50) NOT NULL,
    sub_type character varying(80),
    parent_code character varying(20),
    currency character varying(3),
    is_gst boolean,
    gst_type character varying(20),
    is_tds boolean,
    is_active boolean,
    created_at timestamp without time zone
);


--
-- Name: india_customers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_customers (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    name character varying(200) NOT NULL,
    gstin character varying(15),
    pan character varying(10),
    email character varying(200),
    phone character varying(20),
    state_code character varying(2),
    state_name character varying(100),
    credit_limit numeric(18,2),
    payment_terms_days integer,
    is_active boolean,
    created_at timestamp without time zone
);


--
-- Name: india_employees; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_employees (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    employee_code character varying(20) NOT NULL,
    name character varying(200) NOT NULL,
    pan character varying(10),
    uan character varying(12),
    esi_number character varying(20),
    department character varying(100),
    designation character varying(100),
    date_of_joining date,
    basic_salary numeric(18,2),
    hra numeric(18,2),
    special_allowance numeric(18,2),
    gross_salary numeric(18,2),
    pf_applicable boolean,
    esi_applicable boolean,
    pt_applicable boolean,
    pt_state character varying(50),
    status character varying(20),
    created_at timestamp without time zone
);


--
-- Name: india_fixed_assets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_fixed_assets (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    asset_code character varying(20) NOT NULL,
    name character varying(200) NOT NULL,
    category character varying(50) NOT NULL,
    purchase_date date NOT NULL,
    purchase_cost numeric(18,2) NOT NULL,
    residual_value numeric(18,2),
    useful_life_years integer,
    depreciation_method character varying(20),
    wdv_rate numeric(5,2),
    accumulated_depreciation numeric(18,2),
    net_book_value numeric(18,2),
    status character varying(20),
    created_at timestamp without time zone
);


--
-- Name: india_gst_returns; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_gst_returns (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    return_type character varying(10) NOT NULL,
    period character varying(7) NOT NULL,
    financial_year character varying(7),
    gstin character varying(15),
    b2b_taxable numeric(18,2),
    b2c_taxable numeric(18,2),
    total_taxable numeric(18,2),
    total_cgst numeric(18,2),
    total_sgst numeric(18,2),
    total_igst numeric(18,2),
    total_cess numeric(18,2),
    total_tax numeric(18,2),
    itc_cgst numeric(18,2),
    itc_sgst numeric(18,2),
    itc_igst numeric(18,2),
    net_cgst_payable numeric(18,2),
    net_sgst_payable numeric(18,2),
    net_igst_payable numeric(18,2),
    total_payable numeric(18,2),
    status character varying(20),
    filed_at timestamp without time zone,
    arn character varying(50),
    ai_summary text,
    created_at timestamp without time zone
);


--
-- Name: india_journal_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_journal_entries (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    entry_date date NOT NULL,
    period character varying(7) NOT NULL,
    description character varying(500) NOT NULL,
    reference character varying(100),
    source character varying(50),
    status character varying(20),
    total_debit numeric(18,2),
    narration text,
    created_at timestamp without time zone,
    posted_at timestamp without time zone
);


--
-- Name: india_journal_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_journal_lines (
    id character varying(36) NOT NULL,
    entry_id character varying(36) NOT NULL,
    account_code character varying(20) NOT NULL,
    description character varying(300),
    debit numeric(18,2),
    credit numeric(18,2)
);


--
-- Name: india_payroll_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_payroll_runs (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    period character varying(7) NOT NULL,
    total_employees integer,
    total_gross numeric(18,2),
    total_basic numeric(18,2),
    total_pf_employee numeric(18,2),
    total_pf_employer numeric(18,2),
    total_esi_employee numeric(18,2),
    total_esi_employer numeric(18,2),
    total_pt numeric(18,2),
    total_tds numeric(18,2),
    total_net_pay numeric(18,2),
    total_gratuity_provision numeric(18,2),
    status character varying(20),
    journal_entry_id character varying(36),
    created_at timestamp without time zone
);


--
-- Name: india_payslips; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_payslips (
    id character varying(36) NOT NULL,
    run_id character varying(36) NOT NULL,
    employee_id character varying(36) NOT NULL,
    basic numeric(18,2),
    hra numeric(18,2),
    special_allowance numeric(18,2),
    gross numeric(18,2),
    pf_employee numeric(18,2),
    pf_employer numeric(18,2),
    esi_employee numeric(18,2),
    esi_employer numeric(18,2),
    professional_tax numeric(18,2),
    tds_month numeric(18,2),
    total_deductions numeric(18,2),
    net_pay numeric(18,2),
    gratuity_provision numeric(18,2)
);


--
-- Name: india_period_close; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_period_close (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    period character varying(7) NOT NULL,
    status character varying(20),
    gstr1_filed boolean,
    gstr3b_filed boolean,
    tds_deposited boolean,
    payroll_posted boolean,
    fixed_assets_depreciated boolean,
    bank_recon_done boolean,
    ar_reviewed boolean,
    ap_reviewed boolean,
    itc_reconciled boolean,
    tb_reconciled boolean,
    closed_at timestamp without time zone,
    created_at timestamp without time zone
);


--
-- Name: india_purchase_invoice_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_purchase_invoice_lines (
    id character varying(36) NOT NULL,
    invoice_id character varying(36) NOT NULL,
    description character varying(300) NOT NULL,
    hsn_sac character varying(8),
    quantity numeric(12,3),
    unit_price numeric(18,2) NOT NULL,
    gst_rate numeric(5,2),
    line_subtotal numeric(18,2),
    line_cgst numeric(18,2),
    line_sgst numeric(18,2),
    line_igst numeric(18,2),
    line_total numeric(18,2),
    itc_eligible boolean
);


--
-- Name: india_purchase_invoices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_purchase_invoices (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    invoice_number character varying(50) NOT NULL,
    vendor_id character varying(36) NOT NULL,
    invoice_date date NOT NULL,
    due_date date NOT NULL,
    supply_type character varying(20),
    subtotal numeric(18,2),
    cgst_amount numeric(18,2),
    sgst_amount numeric(18,2),
    igst_amount numeric(18,2),
    total_amount numeric(18,2),
    itc_eligible boolean,
    itc_claimed numeric(18,2),
    tds_deducted numeric(18,2),
    tds_section character varying(10),
    outstanding numeric(18,2),
    status character varying(20),
    journal_entry_id character varying(36),
    created_at timestamp without time zone
);


--
-- Name: india_sales_invoice_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_sales_invoice_lines (
    id character varying(36) NOT NULL,
    invoice_id character varying(36) NOT NULL,
    description character varying(300) NOT NULL,
    hsn_sac character varying(8),
    quantity numeric(12,3),
    unit_price numeric(18,2) NOT NULL,
    gst_rate numeric(5,2),
    line_subtotal numeric(18,2),
    line_cgst numeric(18,2),
    line_sgst numeric(18,2),
    line_igst numeric(18,2),
    line_total numeric(18,2)
);


--
-- Name: india_sales_invoices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_sales_invoices (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    invoice_number character varying(50) NOT NULL,
    customer_id character varying(36) NOT NULL,
    invoice_date date NOT NULL,
    due_date date NOT NULL,
    supply_type character varying(20),
    place_of_supply character varying(2),
    subtotal numeric(18,2),
    cgst_amount numeric(18,2),
    sgst_amount numeric(18,2),
    igst_amount numeric(18,2),
    cess_amount numeric(18,2),
    total_amount numeric(18,2),
    outstanding numeric(18,2),
    status character varying(20),
    journal_entry_id character varying(36),
    e_invoice_irn character varying(100),
    created_at timestamp without time zone
);


--
-- Name: india_tds_certificates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_tds_certificates (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    certificate_no character varying(50) NOT NULL,
    financial_year character varying(7) NOT NULL,
    quarter character varying(2) NOT NULL,
    vendor_id character varying(36),
    deductee_name character varying(200) NOT NULL,
    deductee_pan character varying(10),
    section character varying(10) NOT NULL,
    total_payment numeric(18,2),
    total_tds numeric(18,2),
    issued_date date,
    created_at timestamp without time zone
);


--
-- Name: india_tds_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_tds_entries (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    period character varying(7) NOT NULL,
    vendor_id character varying(36),
    deductee_name character varying(200) NOT NULL,
    deductee_pan character varying(10),
    section character varying(10) NOT NULL,
    nature character varying(100),
    payment_amount numeric(18,2) NOT NULL,
    tds_rate numeric(5,2) NOT NULL,
    tds_amount numeric(18,2) NOT NULL,
    surcharge numeric(18,2),
    health_edu_cess numeric(18,2),
    net_tds numeric(18,2) NOT NULL,
    deposit_date date,
    challan_number character varying(50),
    status character varying(20),
    journal_entry_id character varying(36),
    created_at timestamp without time zone
);


--
-- Name: india_vendors; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.india_vendors (
    id character varying(36) NOT NULL,
    tenant_id character varying(100) NOT NULL,
    name character varying(200) NOT NULL,
    gstin character varying(15),
    pan character varying(10),
    email character varying(200),
    phone character varying(20),
    state_code character varying(2),
    state_name character varying(100),
    tds_applicable boolean,
    tds_section character varying(10),
    payment_terms_days integer,
    is_active boolean,
    created_at timestamp without time zone
);


--
-- Name: industry_config; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.industry_config (
    id uuid NOT NULL,
    industry character varying(64) NOT NULL,
    industry_label character varying(128) NOT NULL,
    cost_center_label character varying(64) NOT NULL,
    cost_center_placeholder character varying(128) NOT NULL,
    ap_label character varying(128) NOT NULL,
    ar_label character varying(128) NOT NULL,
    sidebar_theme character varying(64) NOT NULL,
    show_ifrs15 boolean NOT NULL,
    show_ifrs16 boolean NOT NULL,
    show_rera boolean NOT NULL,
    show_ejari boolean NOT NULL,
    show_property_tagging boolean NOT NULL,
    show_site_tagging boolean NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: investment_holdings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.investment_holdings (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(50) NOT NULL,
    code character varying(60) NOT NULL,
    name character varying(200) NOT NULL,
    asset_class character varying(30) NOT NULL,
    ifrs9_category character varying(20) NOT NULL,
    issuer character varying(200),
    sector character varying(100),
    country character varying(60),
    currency character varying(3) NOT NULL,
    quantity double precision,
    cost double precision NOT NULL,
    acquired_on date,
    maturity_date date,
    coupon_rate double precision,
    notes text,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: investment_holdings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.investment_holdings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: investment_holdings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.investment_holdings_id_seq OWNED BY public.investment_holdings.id;


--
-- Name: investment_valuations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.investment_valuations (
    id integer NOT NULL,
    holding_id integer NOT NULL,
    as_of date NOT NULL,
    price double precision,
    market_value double precision NOT NULL,
    local_value double precision,
    income double precision,
    source character varying(60),
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: investment_valuations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.investment_valuations_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: investment_valuations_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.investment_valuations_id_seq OWNED BY public.investment_valuations.id;


--
-- Name: je_account_baseline; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.je_account_baseline (
    id integer NOT NULL,
    company_id character varying(100),
    account character varying(100),
    mean_amount double precision,
    std_amount double precision,
    median_amount double precision,
    p25_amount double precision,
    p75_amount double precision,
    min_amount double precision,
    max_amount double precision,
    total_entries integer,
    months_loaded integer,
    avg_entries_month double precision,
    normal_users json,
    normal_sources json,
    normal_entities json,
    weekend_pct double precision,
    afterhours_pct double precision,
    monthend_pct double precision,
    manual_pct double precision,
    round_num_pct double precision,
    benford_chi2 double precision,
    benford_normal double precision,
    meta_json json,
    updated_at timestamp without time zone
);


--
-- Name: je_account_baseline_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.je_account_baseline_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: je_account_baseline_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.je_account_baseline_id_seq OWNED BY public.je_account_baseline.id;


--
-- Name: je_account_monthly_stats; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.je_account_monthly_stats (
    id integer NOT NULL,
    company_id character varying(100) NOT NULL,
    account character varying(100) NOT NULL,
    account_name character varying(200),
    month character varying(7) NOT NULL,
    total_amount double precision,
    avg_amount double precision,
    std_dev double precision,
    min_amount double precision,
    max_amount double precision,
    entry_count integer,
    updated_at timestamp without time zone
);


--
-- Name: je_account_monthly_stats_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.je_account_monthly_stats_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: je_account_monthly_stats_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.je_account_monthly_stats_id_seq OWNED BY public.je_account_monthly_stats.id;


--
-- Name: je_anomaly_reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.je_anomaly_reviews (
    id integer NOT NULL,
    workspace_id character varying(50) NOT NULL,
    company_id character varying(100) NOT NULL,
    journal_id character varying(100) NOT NULL,
    account character varying(100),
    account_name character varying(200),
    amount double precision,
    posting_date character varying(30),
    user_id character varying(100),
    description text,
    risk_score double precision NOT NULL,
    severity character varying(20) NOT NULL,
    explanation text,
    ai_observation text,
    top_reasons json,
    status character varying(20) NOT NULL,
    auditor_comment text,
    reviewed_by character varying(255),
    reviewed_at timestamp without time zone,
    finding_id integer,
    created_at timestamp without time zone,
    updated_at timestamp without time zone
);


--
-- Name: je_anomaly_reviews_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.je_anomaly_reviews_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: je_anomaly_reviews_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.je_anomaly_reviews_id_seq OWNED BY public.je_anomaly_reviews.id;


--
-- Name: je_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.je_history (
    id integer NOT NULL,
    company_id character varying(100),
    upload_month character varying(7),
    upload_batch character varying(50),
    journal_id character varying(100),
    posting_date date,
    posting_hour integer,
    posting_dow integer,
    account character varying(100),
    account_name character varying(200),
    amount double precision,
    user_id character varying(100),
    source character varying(50),
    description text,
    entity character varying(50),
    created_at timestamp without time zone
);


--
-- Name: je_history_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.je_history_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: je_history_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.je_history_id_seq OWNED BY public.je_history.id;


--
-- Name: je_narratives; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.je_narratives (
    id integer NOT NULL,
    company_id character varying(100) NOT NULL,
    journal_id character varying(100) NOT NULL,
    risk_level character varying(20),
    composite_score double precision,
    narrative text NOT NULL,
    model_used character varying(100),
    created_at timestamp without time zone
);


--
-- Name: je_narratives_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.je_narratives_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: je_narratives_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.je_narratives_id_seq OWNED BY public.je_narratives.id;


--
-- Name: journal_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.journal_entries (
    id integer NOT NULL,
    user_id integer,
    entry_date timestamp with time zone NOT NULL,
    description text NOT NULL,
    account character varying NOT NULL,
    debit double precision,
    credit double precision,
    reference character varying,
    status character varying,
    fraud_score double precision,
    anomaly_detected boolean,
    metadata json,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: journal_entries_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.journal_entries_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: journal_entries_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.journal_entries_id_seq OWNED BY public.journal_entries.id;


--
-- Name: journal_entry_feedback; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.journal_entry_feedback (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    entry_id character varying(256) NOT NULL,
    gl_account character varying(512) NOT NULL,
    amount double precision NOT NULL,
    posted_by character varying(256) NOT NULL,
    posting_date timestamp without time zone,
    description text,
    original_risk_score double precision NOT NULL,
    original_risk_level character varying(32) NOT NULL,
    original_risk_reasons json,
    feedback character varying(32) NOT NULL,
    feedback_comment text,
    reviewed_by character varying(256) NOT NULL,
    reviewed_at timestamp without time zone NOT NULL,
    threshold_adjusted boolean NOT NULL,
    adjustment_note text
);


--
-- Name: journal_entry_feedback_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.journal_entry_feedback_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: journal_entry_feedback_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.journal_entry_feedback_id_seq OWNED BY public.journal_entry_feedback.id;


--
-- Name: journal_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.journal_history (
    id integer NOT NULL,
    company_id character varying NOT NULL,
    journal_id character varying,
    posting_date timestamp without time zone,
    amount double precision NOT NULL,
    account character varying NOT NULL,
    vendor character varying,
    user_id character varying,
    source character varying,
    description character varying,
    entity character varying,
    upload_batch character varying,
    uploaded_at timestamp without time zone
);


--
-- Name: journal_history_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.journal_history_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: journal_history_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.journal_history_id_seq OWNED BY public.journal_history.id;


--
-- Name: learning_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.learning_events (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    event_type character varying(64) NOT NULL,
    description text NOT NULL,
    old_value character varying(512),
    new_value character varying(512),
    triggered_by_feedback_id integer,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: learning_events_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.learning_events_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: learning_events_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.learning_events_id_seq OWNED BY public.learning_events.id;


--
-- Name: mapping_templates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mapping_templates (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    template_name character varying(256) NOT NULL,
    industry character varying(128),
    is_default boolean NOT NULL,
    is_system_template boolean NOT NULL,
    created_at timestamp without time zone NOT NULL,
    entries json
);


--
-- Name: mapping_templates_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.mapping_templates_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: mapping_templates_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.mapping_templates_id_seq OWNED BY public.mapping_templates.id;


--
-- Name: match_groups; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.match_groups (
    id integer NOT NULL,
    workspace_id integer NOT NULL,
    match_type character varying(12) NOT NULL,
    confidence_score double precision NOT NULL,
    amount_variance numeric(18,4) NOT NULL,
    date_variance_days integer,
    description_similarity double precision,
    status character varying(14) NOT NULL,
    confirmed_by character varying(256),
    confirmed_at timestamp without time zone,
    ai_reasoning text,
    metadata json,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: match_groups_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.match_groups_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: match_groups_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.match_groups_id_seq OWNED BY public.match_groups.id;


--
-- Name: missing_receipts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.missing_receipts (
    id integer NOT NULL,
    transaction_id integer NOT NULL,
    amount double precision NOT NULL,
    vendor character varying(512),
    date timestamp without time zone,
    reminder_sent_count integer,
    resolved boolean NOT NULL
);


--
-- Name: missing_receipts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.missing_receipts_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: missing_receipts_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.missing_receipts_id_seq OWNED BY public.missing_receipts.id;


--
-- Name: month_close_checklist; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.month_close_checklist (
    id integer NOT NULL,
    period character varying(7) NOT NULL,
    company_id character varying(50),
    step_name character varying(100),
    status character varying(20),
    completed_at timestamp without time zone,
    completed_by character varying(100),
    details text
);


--
-- Name: month_close_checklist_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.month_close_checklist_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: month_close_checklist_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.month_close_checklist_id_seq OWNED BY public.month_close_checklist.id;


--
-- Name: partial_exemption_calculations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.partial_exemption_calculations (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_id character varying(36) NOT NULL,
    period character varying(16) NOT NULL,
    period_type character varying(16),
    taxable_supplies numeric(15,2) NOT NULL,
    exempt_supplies numeric(15,2) NOT NULL,
    input_vat_paid numeric(15,2) NOT NULL,
    recovery_pct numeric(8,4) NOT NULL,
    recoverable_vat numeric(15,2) NOT NULL,
    irrecoverable_vat numeric(15,2) NOT NULL,
    breakdown jsonb,
    status character varying(32),
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone
);


--
-- Name: purchase_orders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.purchase_orders (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    po_number character varying(64) NOT NULL,
    vendor_name character varying(256) NOT NULL,
    total_amount numeric(15,2) NOT NULL,
    status character varying(32),
    extra jsonb,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: r2r_clients; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.r2r_clients (
    id character varying(64) NOT NULL,
    workspace_id character varying(50) NOT NULL,
    name character varying(255) NOT NULL,
    created_at timestamp without time zone
);


--
-- Name: r2r_historical_data; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.r2r_historical_data (
    id integer NOT NULL,
    company_id character varying(128) NOT NULL,
    country character varying(10) NOT NULL,
    je_id character varying(128),
    je_number character varying(64),
    date character varying(20),
    period character varying(7),
    description character varying(500),
    account_code character varying(20),
    account_name character varying(200),
    debit double precision,
    credit double precision,
    amount double precision,
    source character varying(50),
    posted_by character varying(100),
    day_of_week integer,
    hour_of_day integer,
    synced_from character varying(20),
    created_at timestamp without time zone
);


--
-- Name: r2r_historical_data_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.r2r_historical_data_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: r2r_historical_data_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.r2r_historical_data_id_seq OWNED BY public.r2r_historical_data.id;


--
-- Name: rbac_audit_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rbac_audit_log (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    action character varying(128) NOT NULL,
    module character varying(64) NOT NULL,
    details json NOT NULL,
    ip_address character varying(64),
    "timestamp" timestamp without time zone NOT NULL
);


--
-- Name: rbac_companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rbac_companies (
    id uuid NOT NULL,
    name character varying(256) NOT NULL,
    plan character varying(32) NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: rbac_users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rbac_users (
    id uuid NOT NULL,
    company_id uuid NOT NULL,
    name character varying(256) NOT NULL,
    email character varying(256) NOT NULL,
    password_hash character varying(512) NOT NULL,
    role public.userrole NOT NULL,
    product_role character varying(32) NOT NULL,
    tenant_id character varying(36),
    is_active boolean NOT NULL,
    created_at timestamp without time zone NOT NULL,
    last_login timestamp without time zone
);


--
-- Name: recon_adjustments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.recon_adjustments (
    id integer NOT NULL,
    workspace_id integer NOT NULL,
    adjustment_type character varying(25) NOT NULL,
    description text,
    amount numeric(18,4) NOT NULL,
    affects_side character varying(4) NOT NULL,
    journal_entry_required boolean NOT NULL,
    je_posted boolean NOT NULL,
    posted_by character varying(256),
    posted_at timestamp without time zone,
    created_by character varying(256),
    created_at timestamp without time zone NOT NULL
);


--
-- Name: recon_adjustments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.recon_adjustments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recon_adjustments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.recon_adjustments_id_seq OWNED BY public.recon_adjustments.id;


--
-- Name: recon_audit_trail; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.recon_audit_trail (
    id integer NOT NULL,
    workspace_id integer NOT NULL,
    action character varying(20) NOT NULL,
    performed_by character varying(256),
    performed_at timestamp without time zone NOT NULL,
    details json,
    ip_address character varying(64)
);


--
-- Name: recon_audit_trail_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.recon_audit_trail_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recon_audit_trail_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.recon_audit_trail_id_seq OWNED BY public.recon_audit_trail.id;


--
-- Name: recon_exceptions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.recon_exceptions (
    id integer NOT NULL,
    workspace_id integer NOT NULL,
    exception_type character varying(21) NOT NULL,
    severity character varying(8) NOT NULL,
    description text,
    bank_txn_id integer,
    book_txn_id integer,
    amount numeric(18,4),
    age_days integer,
    assigned_to character varying(256),
    resolution_notes text,
    resolved boolean NOT NULL,
    resolved_at timestamp without time zone,
    resolved_by character varying(256),
    created_at timestamp without time zone NOT NULL
);


--
-- Name: recon_exceptions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.recon_exceptions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recon_exceptions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.recon_exceptions_id_seq OWNED BY public.recon_exceptions.id;


--
-- Name: recon_workspaces; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.recon_workspaces (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    workspace_name character varying(512) NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL,
    recon_type character varying(15) NOT NULL,
    currency character varying(8) NOT NULL,
    status character varying(14) NOT NULL,
    assigned_preparer_id character varying(256),
    assigned_reviewer_id character varying(256),
    due_date date,
    completed_date date,
    sign_off_preparer boolean NOT NULL,
    sign_off_reviewer boolean NOT NULL,
    total_book_balance numeric(18,4),
    total_bank_balance numeric(18,4),
    outstanding_deposits numeric(18,4) NOT NULL,
    outstanding_cheques numeric(18,4) NOT NULL,
    adjusted_book_balance numeric(18,4),
    adjusted_bank_balance numeric(18,4),
    variance numeric(18,4) NOT NULL,
    is_reconciled boolean NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: recon_workspaces_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.recon_workspaces_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: recon_workspaces_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.recon_workspaces_id_seq OWNED BY public.recon_workspaces.id;


--
-- Name: reconciliation_results; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.reconciliation_results (
    id integer NOT NULL,
    company_id character varying(255) NOT NULL,
    vat_return_id integer,
    tax_period character varying(16),
    period_start date,
    period_end date,
    total_invoices_aed double precision,
    total_output_vat_aed double precision,
    vat_return_output_aed double precision,
    difference_aed double precision,
    mismatches json,
    box_breakdown json,
    status character varying(50),
    source character varying(64),
    override_reason character varying(2000),
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: reconciliation_results_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.reconciliation_results_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: reconciliation_results_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.reconciliation_results_id_seq OWNED BY public.reconciliation_results.id;


--
-- Name: reconciliation_signoffs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.reconciliation_signoffs (
    id integer NOT NULL,
    client_id character varying(128) NOT NULL,
    period_month integer NOT NULL,
    period_year integer NOT NULL,
    signed_by character varying(256) NOT NULL,
    signed_at timestamp without time zone,
    variance_amount double precision,
    notes text
);


--
-- Name: reconciliation_signoffs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.reconciliation_signoffs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: reconciliation_signoffs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.reconciliation_signoffs_id_seq OWNED BY public.reconciliation_signoffs.id;


--
-- Name: rera_bookings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rera_bookings (
    id character varying(36) NOT NULL,
    project_id character varying(36) NOT NULL,
    unit_number character varying(64),
    customer_name character varying(256),
    customer_email character varying(256),
    customer_phone character varying(32),
    total_value numeric(18,2),
    booking_date date,
    payment_schedule jsonb NOT NULL,
    status character varying(32) NOT NULL,
    oqood_status character varying(32) NOT NULL,
    spa_id character varying(128),
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: rera_escrow_transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rera_escrow_transactions (
    id character varying(36) NOT NULL,
    project_id character varying(36) NOT NULL,
    type character varying(16) NOT NULL,
    amount numeric(18,2) NOT NULL,
    transaction_date date,
    purpose character varying(256),
    approved_by character varying(256),
    reference_no character varying(128),
    source_payment_id character varying(36),
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: rera_payments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rera_payments (
    id character varying(36) NOT NULL,
    project_id character varying(36) NOT NULL,
    booking_id character varying(36) NOT NULL,
    installment_number integer,
    gross_amount numeric(18,2) NOT NULL,
    gst_amount numeric(18,2) NOT NULL,
    vat_amount numeric(18,2) NOT NULL,
    tds_amount numeric(18,2) NOT NULL,
    net_amount numeric(18,2) NOT NULL,
    escrow_split numeric(18,2) NOT NULL,
    payment_date date,
    payment_mode character varying(32) NOT NULL,
    status character varying(32) NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: rera_projects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rera_projects (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    name character varying(256) NOT NULL,
    rera_number character varying(64) NOT NULL,
    location character varying(256),
    total_units integer,
    total_project_cost numeric(18,2),
    total_collections_target numeric(18,2),
    escrow_percentage numeric(5,2) NOT NULL,
    construction_progress numeric(5,2) NOT NULL,
    utilization_percentage numeric(5,2) NOT NULL,
    escrow_balance numeric(18,2) NOT NULL,
    withdrawn numeric(18,2) NOT NULL,
    total_collected numeric(18,2) NOT NULL,
    start_date date,
    completion_date date,
    status character varying(32) NOT NULL,
    developer_pan character varying(16),
    promoter_din character varying(8),
    gstin character varying(20),
    trn_number character varying(20),
    qpr_deadline date,
    currency character varying(3) NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: rera_qpr_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rera_qpr_records (
    id character varying(36) NOT NULL,
    project_id character varying(36) NOT NULL,
    quarter character varying(16) NOT NULL,
    total_collections numeric(18,2) NOT NULL,
    escrow_deposited numeric(18,2) NOT NULL,
    withdrawals numeric(18,2) NOT NULL,
    construction_progress numeric(5,2) NOT NULL,
    utilization numeric(5,2) NOT NULL,
    status character varying(16) NOT NULL,
    generated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: rera_risk_flags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rera_risk_flags (
    id character varying(36) NOT NULL,
    project_id character varying(36) NOT NULL,
    severity character varying(16) NOT NULL,
    category character varying(32) NOT NULL,
    title character varying(256) NOT NULL,
    description text,
    resolved boolean NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: rera_webhook_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rera_webhook_events (
    id character varying(36) NOT NULL,
    idempotency_key character varying(256) NOT NULL,
    workspace_id character varying(36),
    spa_id character varying(128) NOT NULL,
    event_type character varying(64),
    event_timestamp timestamp without time zone,
    received_at timestamp without time zone DEFAULT now() NOT NULL,
    source character varying(32) NOT NULL,
    data jsonb,
    zoho_raw jsonb,
    is_dlq boolean NOT NULL,
    dlq_reason text
);


--
-- Name: rev_rec_leakage_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rev_rec_leakage_snapshots (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36),
    period character varying(7) NOT NULL,
    leakage_total double precision NOT NULL,
    leakage_pct double precision NOT NULL,
    expected_revenue_total double precision NOT NULL,
    item_count integer NOT NULL,
    prior_period character varying(7),
    prior_leakage_total double precision,
    trend_amount double precision,
    trend_direction character varying(16),
    items_json json NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: risk_flags; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.risk_flags (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    trial_balance_id integer NOT NULL,
    severity character varying(16) NOT NULL,
    title character varying(512) NOT NULL,
    metric_name character varying(256),
    metric_value character varying(256),
    recommendation text,
    sort_order integer NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: risk_flags_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.risk_flags_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: risk_flags_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.risk_flags_id_seq OWNED BY public.risk_flags.id;


--
-- Name: scoring_results; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.scoring_results (
    id integer NOT NULL,
    company_id character varying NOT NULL,
    journal_id character varying,
    upload_batch character varying,
    final_score double precision,
    risk_level character varying,
    ml_score double precision,
    stat_score double precision,
    rules_score double precision,
    ai_score double precision,
    rule_flags json,
    ai_explanation text,
    user_label boolean,
    reviewed_by character varying,
    reviewed_at timestamp without time zone,
    created_at timestamp without time zone
);


--
-- Name: scoring_results_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.scoring_results_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: scoring_results_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.scoring_results_id_seq OWNED BY public.scoring_results.id;


--
-- Name: statement_commentaries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.statement_commentaries (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    trial_balance_id integer NOT NULL,
    commentary_type character varying(64) NOT NULL,
    content text NOT NULL,
    edited_content text,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: statement_commentaries_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.statement_commentaries_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: statement_commentaries_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.statement_commentaries_id_seq OWNED BY public.statement_commentaries.id;


--
-- Name: statement_line_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.statement_line_items (
    id integer NOT NULL,
    statement_id integer NOT NULL,
    ifrs_section character varying(256) NOT NULL,
    ifrs_sub_section character varying(256),
    ifrs_line_item character varying(512) NOT NULL,
    amount numeric(18,2) NOT NULL,
    is_calculated boolean NOT NULL,
    is_subtotal boolean NOT NULL,
    is_total boolean NOT NULL,
    is_manual_override boolean NOT NULL,
    display_order integer NOT NULL,
    indent_level integer NOT NULL
);


--
-- Name: statement_line_items_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.statement_line_items_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: statement_line_items_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.statement_line_items_id_seq OWNED BY public.statement_line_items.id;


--
-- Name: subledger_transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.subledger_transactions (
    id integer NOT NULL,
    workspace_id integer NOT NULL,
    txn_date date NOT NULL,
    amount numeric(18,4) NOT NULL,
    debit_credit character varying(1) NOT NULL,
    description text,
    subledger_type character varying(32),
    document_reference character varying(512),
    status character varying(16) NOT NULL,
    match_id integer,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: subledger_transactions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.subledger_transactions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: subledger_transactions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.subledger_transactions_id_seq OWNED BY public.subledger_transactions.id;


--
-- Name: tally_sync_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tally_sync_logs (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    connection_id integer,
    sync_type character varying(13) NOT NULL,
    period_from date,
    period_to date,
    company_name character varying(512),
    rows_imported integer NOT NULL,
    status character varying(9) NOT NULL,
    error_message text,
    trial_balance_id integer,
    started_at timestamp without time zone NOT NULL,
    completed_at timestamp without time zone
);


--
-- Name: tally_sync_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.tally_sync_logs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: tally_sync_logs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.tally_sync_logs_id_seq OWNED BY public.tally_sync_logs.id;


--
-- Name: tenants; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.tenants (
    id character varying(36) NOT NULL,
    name character varying(256) NOT NULL,
    plan character varying(32) NOT NULL,
    is_demo boolean NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: transaction_categories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transaction_categories (
    id integer NOT NULL,
    transaction_id integer NOT NULL,
    category character varying(256) NOT NULL,
    confidence double precision NOT NULL,
    method character varying(32) NOT NULL,
    claude_reason text,
    staff_corrected boolean NOT NULL,
    corrected_to character varying(256),
    corrected_at timestamp without time zone
);


--
-- Name: transaction_categories_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.transaction_categories_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: transaction_categories_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.transaction_categories_id_seq OWNED BY public.transaction_categories.id;


--
-- Name: transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transactions (
    id integer NOT NULL,
    company_id character varying(255) NOT NULL,
    date date NOT NULL,
    description text NOT NULL,
    amount_aed double precision NOT NULL,
    vendor_or_customer character varying(255),
    invoice_number character varying(100),
    vat_treatment character varying(50),
    transaction_type character varying(20) NOT NULL,
    vat_amount_aed double precision,
    confidence_score double precision,
    ai_reasoning text,
    box_number integer,
    classification_flags json,
    is_verified boolean,
    verification_history json,
    source character varying(50),
    source_file_name character varying(255),
    source_metadata json,
    vendor_trn character varying(50),
    source_invoice_id integer,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: transactions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.transactions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: transactions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.transactions_id_seq OWNED BY public.transactions.id;


--
-- Name: trial_balance_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.trial_balance_lines (
    id integer NOT NULL,
    trial_balance_id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    gl_code character varying(64) NOT NULL,
    gl_description character varying(512) NOT NULL,
    debit_amount double precision NOT NULL,
    credit_amount double precision NOT NULL,
    net_amount double precision NOT NULL,
    account_type character varying(9) NOT NULL
);


--
-- Name: trial_balance_lines_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.trial_balance_lines_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: trial_balance_lines_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.trial_balance_lines_id_seq OWNED BY public.trial_balance_lines.id;


--
-- Name: trial_balances; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.trial_balances (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_name character varying(512) NOT NULL,
    period_start date,
    period_end date,
    currency character varying(8) NOT NULL,
    uploaded_by character varying(256),
    uploaded_at timestamp without time zone NOT NULL,
    status character varying(20) NOT NULL,
    file_name character varying(512) NOT NULL,
    file_path character varying(1024),
    prior_trial_balance_id integer
);


--
-- Name: trial_balances_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.trial_balances_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: trial_balances_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.trial_balances_id_seq OWNED BY public.trial_balances.id;


--
-- Name: uae_account_classifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_account_classifications (
    id character varying(36) NOT NULL,
    workspace_id character varying(64) NOT NULL,
    company_id character varying(36),
    account_id character varying(36),
    account_code character varying(20) NOT NULL,
    account_name character varying(200) NOT NULL,
    balance numeric(18,2),
    bs_pl_main character varying(64),
    bs_pl_sub character varying(128),
    fs_note_number integer,
    fs_note_heading text,
    cash_flow_category character varying(32),
    cit_category character varying(64),
    cit_add_back boolean,
    classification_status character varying(20) NOT NULL,
    classified_by character varying(16),
    ai_confidence numeric(5,2),
    ai_reasoning text,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: uae_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_accounts (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36),
    code character varying(20) NOT NULL,
    name character varying(200) NOT NULL,
    account_type character varying(50),
    sub_type character varying(50),
    currency character varying(3),
    is_vat_applicable boolean,
    vat_rate numeric(5,2),
    ifrs_mapping character varying(100),
    is_active boolean,
    parent_id character varying(36),
    created_at timestamp without time zone
);


--
-- Name: uae_accruals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_accruals (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    description character varying(300),
    accrual_type character varying(50),
    amount numeric(15,2),
    period character varying(7),
    reversal_period character varying(7),
    debit_account_code character varying(20),
    credit_account_code character varying(20),
    journal_entry_id character varying(36),
    reversal_journal_id character varying(36),
    status character varying(20),
    ai_suggested boolean,
    ai_basis character varying(300),
    ai_confidence numeric(5,2),
    mandatory boolean,
    source_document character varying(200),
    created_at timestamp without time zone
);


--
-- Name: uae_bank_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_bank_accounts (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36),
    bank_name character varying(100),
    account_number character varying(30),
    iban character varying(35),
    currency character varying(3),
    gl_account_id character varying(36),
    last_reconciled_date date,
    last_reconciled_balance numeric(15,2),
    is_active boolean,
    created_at timestamp without time zone
);


--
-- Name: uae_bank_statement_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_bank_statement_lines (
    id character varying(36) NOT NULL,
    statement_id character varying(36) NOT NULL,
    transaction_date date,
    value_date date,
    description character varying(500),
    reference character varying(100),
    debit numeric(15,2),
    credit numeric(15,2),
    balance numeric(15,2),
    matched_journal_line_id character varying(36),
    match_status character varying(20),
    match_confidence numeric(5,2),
    ai_suggested_account character varying(200),
    ai_narration character varying(500)
);


--
-- Name: uae_bank_statements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_bank_statements (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    bank_account_id character varying(36),
    statement_date date,
    opening_balance numeric(15,2),
    closing_balance numeric(15,2),
    uploaded_at timestamp without time zone,
    status character varying(20)
);


--
-- Name: uae_company_profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_company_profiles (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_name character varying(256) NOT NULL,
    trade_name character varying(256),
    legal_type character varying(64),
    trn character varying(20),
    license_number character varying(64),
    license_authority character varying(128),
    base_currency character varying(3) NOT NULL,
    parent_company_id character varying(36),
    reporting_standard character varying(32) NOT NULL,
    financial_year_start integer NOT NULL,
    industry character varying(64),
    address text,
    phone character varying(32),
    email character varying(200),
    website character varying(256),
    logo_url character varying(512),
    status character varying(20) NOT NULL,
    setup_step integer NOT NULL,
    coa_option character varying(20),
    opening_balance_date date,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: uae_connected_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_connected_accounts (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    source character varying(10) NOT NULL,
    company_name character varying(512) NOT NULL,
    company_id_external character varying(256),
    currency_code character varying(8) NOT NULL,
    country character varying(64),
    access_token text,
    refresh_token text,
    token_expires_at timestamp without time zone,
    api_domain character varying(256),
    is_active boolean NOT NULL,
    last_synced_at timestamp without time zone,
    last_error text,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: uae_connected_accounts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.uae_connected_accounts_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: uae_connected_accounts_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.uae_connected_accounts_id_seq OWNED BY public.uae_connected_accounts.id;


--
-- Name: uae_credit_notes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_credit_notes (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36),
    customer_id character varying(36),
    parent_invoice_id character varying(36) NOT NULL,
    credit_note_number character varying(30) NOT NULL,
    amount numeric(15,2) NOT NULL,
    reason text,
    status character varying(20),
    issued_date date,
    created_at timestamp without time zone
);


--
-- Name: uae_customers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_customers (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    trn character varying(20),
    email character varying(200),
    phone character varying(30),
    address text,
    emirate character varying(50),
    currency character varying(3),
    payment_terms_days integer,
    credit_limit numeric(15,2),
    is_active boolean,
    created_at timestamp without time zone
);


--
-- Name: uae_fixed_assets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_fixed_assets (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36),
    asset_code character varying(20),
    name character varying(200),
    category character varying(100),
    purchase_date date,
    purchase_cost numeric(15,2),
    residual_value numeric(15,2),
    useful_life_years integer,
    depreciation_method character varying(30),
    accumulated_depreciation numeric(15,2),
    net_book_value numeric(15,2),
    ct_depreciation_rate numeric(5,2),
    ct_accumulated_depreciation numeric(15,2),
    location character varying(100),
    status character varying(20),
    gl_account_id character varying(36),
    disposal_date date,
    disposal_proceeds numeric(15,2),
    created_at timestamp without time zone
);


--
-- Name: uae_journal_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_journal_entries (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36),
    entry_number character varying(30),
    entry_date date NOT NULL,
    period character varying(7),
    description character varying(500),
    reference character varying(100),
    source character varying(50),
    status character varying(20),
    is_recurring boolean,
    posted_at timestamp without time zone,
    approved_by character varying(200),
    approved_at timestamp without time zone,
    rejection_reason character varying(500),
    created_at timestamp without time zone
);


--
-- Name: uae_journal_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_journal_lines (
    id character varying(36) NOT NULL,
    journal_entry_id character varying(36) NOT NULL,
    account_id character varying(36),
    account_code character varying(20),
    account_name character varying(200),
    description character varying(300),
    debit numeric(15,2),
    credit numeric(15,2),
    vat_amount numeric(15,2),
    cost_center character varying(50),
    currency character varying(3)
);


--
-- Name: uae_period_closes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_period_closes (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    period character varying(7),
    status character varying(20),
    tb_reconciled boolean,
    bank_recon_done boolean,
    accruals_posted boolean,
    fixed_assets_depreciated boolean,
    vat_reconciled boolean,
    ar_reviewed boolean,
    ap_reviewed boolean,
    ifrs_statements_generated boolean,
    management_accounts_done boolean,
    multi_currency_revaluation boolean,
    intercompany_balances_reconciled boolean,
    ifrs_adjustments_posted boolean,
    audit_trail_exported boolean,
    closed_at timestamp without time zone,
    created_at timestamp without time zone
);


--
-- Name: uae_purchase_invoice_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_purchase_invoice_lines (
    id character varying(36) NOT NULL,
    invoice_id character varying(36) NOT NULL,
    description character varying(300) NOT NULL,
    quantity numeric(10,3),
    unit_price numeric(15,2) NOT NULL,
    line_total numeric(15,2),
    vat_rate numeric(5,2),
    vat_amount numeric(15,2),
    account_code character varying(20)
);


--
-- Name: uae_purchase_invoices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_purchase_invoices (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    workspace_id character varying(36),
    company_id character varying(36),
    invoice_number character varying(50) NOT NULL,
    vendor_id character varying(36) NOT NULL,
    invoice_date date NOT NULL,
    due_date date NOT NULL,
    subtotal numeric(15,2),
    vat_amount numeric(15,2),
    total_amount numeric(15,2),
    outstanding numeric(15,2),
    status character varying(20),
    vat_treatment character varying(30),
    journal_entry_id character varying(36),
    source character varying(30),
    notes text,
    created_at timestamp without time zone
);


--
-- Name: uae_recurring_invoices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_recurring_invoices (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36),
    customer_id character varying(36) NOT NULL,
    description character varying(500) NOT NULL,
    amount numeric(15,2) NOT NULL,
    vat_rate numeric(5,2),
    recurrence_type character varying(20) NOT NULL,
    "interval" integer,
    start_date date NOT NULL,
    next_due_date date NOT NULL,
    end_date date,
    status character varying(20),
    last_generated_at timestamp without time zone,
    generated_count integer,
    created_at timestamp without time zone
);


--
-- Name: uae_sales_invoice_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_sales_invoice_lines (
    id character varying(36) NOT NULL,
    invoice_id character varying(36) NOT NULL,
    description character varying(300),
    quantity numeric(10,3),
    unit_price numeric(15,2),
    line_total numeric(15,2),
    vat_rate numeric(5,2),
    vat_amount numeric(15,2),
    account_id character varying(36)
);


--
-- Name: uae_sales_invoices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_sales_invoices (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36),
    invoice_number character varying(30),
    customer_id character varying(36),
    invoice_date date,
    due_date date,
    period character varying(7),
    subtotal numeric(15,2),
    vat_amount numeric(15,2),
    total_amount numeric(15,2),
    paid_amount numeric(15,2),
    outstanding numeric(15,2),
    status character varying(20),
    seller_trn character varying(20),
    buyer_trn character varying(20),
    supply_type character varying(30),
    vat_treatment character varying(64),
    gulftax_decision character varying(32),
    gulftax_risk_score numeric(8,2),
    gulftax_confidence numeric(8,4),
    trn_valid boolean,
    flag_for_review boolean,
    gulftax_reasoning text,
    journal_entry_id character varying(36),
    approved_at timestamp without time zone,
    approved_by character varying(200),
    notes text,
    sent_at timestamp without time zone,
    paid_date date,
    payment_reference character varying(100),
    overdue_notified_at timestamp without time zone,
    last_dunning_level integer,
    last_dunning_sent_at timestamp without time zone,
    dunning_count integer,
    recurring_template_id character varying(36),
    created_at timestamp without time zone,
    updated_at timestamp without time zone
);


--
-- Name: uae_trial_balance_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_trial_balance_lines (
    id integer NOT NULL,
    trial_balance_id integer NOT NULL,
    account_code character varying(64) NOT NULL,
    account_name character varying(512) NOT NULL,
    account_type character varying(128) NOT NULL,
    debit numeric(18,2) NOT NULL,
    credit numeric(18,2) NOT NULL,
    net_balance numeric(18,2) NOT NULL
);


--
-- Name: uae_trial_balance_lines_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.uae_trial_balance_lines_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: uae_trial_balance_lines_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.uae_trial_balance_lines_id_seq OWNED BY public.uae_trial_balance_lines.id;


--
-- Name: uae_trial_balances; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_trial_balances (
    id integer NOT NULL,
    tenant_id character varying(64) NOT NULL,
    connected_account_id integer NOT NULL,
    source character varying(10) NOT NULL,
    company_name character varying(512) NOT NULL,
    period_start character varying(16) NOT NULL,
    period_end character varying(16) NOT NULL,
    currency character varying(8) NOT NULL,
    account_count integer NOT NULL,
    total_debits numeric(18,2),
    total_credits numeric(18,2),
    is_balanced boolean,
    ifrs_trial_balance_id integer,
    raw_data_json json,
    synced_at timestamp without time zone NOT NULL
);


--
-- Name: uae_trial_balances_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.uae_trial_balances_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: uae_trial_balances_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.uae_trial_balances_id_seq OWNED BY public.uae_trial_balances.id;


--
-- Name: uae_vendors; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uae_vendors (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    workspace_id character varying(36),
    name character varying(200) NOT NULL,
    trn character varying(20),
    email character varying(200),
    phone character varying(30),
    address text,
    emirate character varying(50),
    currency character varying(3),
    payment_terms_days integer,
    is_active boolean,
    created_at timestamp without time zone
);


--
-- Name: user_companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.user_companies (
    id integer NOT NULL,
    user_id character varying(255) NOT NULL,
    company_id character varying(255) NOT NULL,
    role character varying(20) NOT NULL,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: user_companies_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.user_companies_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: user_companies_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.user_companies_id_seq OWNED BY public.user_companies.id;


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    id integer NOT NULL,
    email character varying NOT NULL,
    hashed_password character varying NOT NULL,
    full_name character varying,
    company character varying,
    role character varying,
    is_active boolean,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone
);


--
-- Name: users_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.users_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: users_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.users_id_seq OWNED BY public.users.id;


--
-- Name: vat_return_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vat_return_entries (
    id character varying(36) NOT NULL,
    tenant_id character varying(64) NOT NULL,
    company_id character varying(36) NOT NULL,
    period character varying(16) NOT NULL,
    source character varying(32),
    transaction_id character varying(64),
    vendor_name character varying(256),
    net_amount numeric(15,2),
    vat_amount numeric(15,2),
    vat_treatment character varying(64),
    box_number numeric(4,0),
    created_at timestamp without time zone NOT NULL
);


--
-- Name: vat_returns; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vat_returns (
    id integer NOT NULL,
    company_id character varying(255) NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL,
    box1_standard_rated_supplies double precision,
    box2_vat_on_supplies double precision,
    box3_zero_rated_supplies double precision,
    box4_exempt_supplies double precision,
    box5_total_taxable_supplies double precision,
    box6_taxable_expenses double precision,
    box7_vat_on_expenses double precision,
    box8_vat_payable_or_refundable double precision,
    box9_standard_rated_purchases double precision,
    box10_zero_rated_purchases double precision,
    box11_exempt_purchases double precision,
    status character varying(50),
    submission_status character varying(50) NOT NULL,
    submitted_at timestamp with time zone,
    fta_reference_number character varying(255),
    submission_error character varying(500),
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: vat_returns_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.vat_returns_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: vat_returns_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.vat_returns_id_seq OWNED BY public.vat_returns.id;


--
-- Name: vendors; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.vendors (
    id character varying(36) NOT NULL,
    tenant_id character varying(36) NOT NULL,
    company_id character varying(36) NOT NULL,
    name character varying(256) NOT NULL,
    email character varying(256),
    trn character varying(32),
    extra jsonb,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: workspace_audit_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_audit_log (
    id character varying(36) NOT NULL,
    workspace_id character varying(100) NOT NULL,
    company_id character varying(100),
    action character varying(50) NOT NULL,
    entity_type character varying(50) NOT NULL,
    entity_id character varying(100),
    user_email character varying(200),
    details json,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: workspace_members; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_members (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    user_id uuid NOT NULL,
    role public.workspacerole DEFAULT 'accountant'::public.workspacerole NOT NULL,
    created_at timestamp without time zone DEFAULT (now() AT TIME ZONE 'utc'::text) NOT NULL
);


--
-- Name: workspace_notifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_notifications (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    company_id character varying(36),
    type character varying(50) NOT NULL,
    severity character varying(20),
    title character varying(200) NOT NULL,
    body text,
    link character varying(300),
    is_read boolean NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: workspace_user_roles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_user_roles (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    user_id uuid NOT NULL,
    module character varying(64) NOT NULL,
    role character varying(64) NOT NULL,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: workspace_vat_settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_vat_settings (
    id character varying(36) NOT NULL,
    workspace_id character varying(36) NOT NULL,
    entity_type character varying(32),
    vat_registered boolean,
    standard_rate character varying(10),
    filing_frequency character varying(20),
    notes text,
    created_at timestamp without time zone NOT NULL
);


--
-- Name: workspaces; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspaces (
    id character varying(36) NOT NULL,
    name character varying(256) NOT NULL,
    legal_entity_name character varying(256) NOT NULL,
    trn_number character varying(20),
    country character varying(64) NOT NULL,
    currency character varying(3) NOT NULL,
    fiscal_year_start_month integer NOT NULL,
    fiscal_year_end_month integer NOT NULL,
    industry character varying(128),
    industry_label character varying(128),
    is_active boolean NOT NULL,
    created_at timestamp without time zone NOT NULL,
    updated_at timestamp without time zone NOT NULL
);


--
-- Name: account_baselines id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_baselines ALTER COLUMN id SET DEFAULT nextval('public.account_baselines_id_seq'::regclass);


--
-- Name: accounting_audit_log id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_audit_log ALTER COLUMN id SET DEFAULT nextval('public.accounting_audit_log_id_seq'::regclass);


--
-- Name: accounting_conversations id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_conversations ALTER COLUMN id SET DEFAULT nextval('public.accounting_conversations_id_seq'::regclass);


--
-- Name: accounting_memos id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_memos ALTER COLUMN id SET DEFAULT nextval('public.accounting_memos_id_seq'::regclass);


--
-- Name: accounting_messages id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_messages ALTER COLUMN id SET DEFAULT nextval('public.accounting_messages_id_seq'::regclass);


--
-- Name: accrual_suggestions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accrual_suggestions ALTER COLUMN id SET DEFAULT nextval('public.accrual_suggestions_id_seq'::regclass);


--
-- Name: accuracy_metrics id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accuracy_metrics ALTER COLUMN id SET DEFAULT nextval('public.accuracy_metrics_id_seq'::regclass);


--
-- Name: agent_human_reviews id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_human_reviews ALTER COLUMN id SET DEFAULT nextval('public.agent_human_reviews_id_seq'::regclass);


--
-- Name: agent_run_logs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_run_logs ALTER COLUMN id SET DEFAULT nextval('public.agent_run_logs_id_seq'::regclass);


--
-- Name: agent_runs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs ALTER COLUMN id SET DEFAULT nextval('public.agent_runs_id_seq'::regclass);


--
-- Name: agent_validation id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_validation ALTER COLUMN id SET DEFAULT nextval('public.agent_validation_id_seq'::regclass);


--
-- Name: ai_cfo_approval_requests id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_approval_requests ALTER COLUMN id SET DEFAULT nextval('public.ai_cfo_approval_requests_id_seq'::regclass);


--
-- Name: ai_cfo_findings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_findings ALTER COLUMN id SET DEFAULT nextval('public.ai_cfo_findings_id_seq'::regclass);


--
-- Name: ai_cfo_investigations id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_investigations ALTER COLUMN id SET DEFAULT nextval('public.ai_cfo_investigations_id_seq'::regclass);


--
-- Name: ai_cfo_tool_calls id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_tool_calls ALTER COLUMN id SET DEFAULT nextval('public.ai_cfo_tool_calls_id_seq'::regclass);


--
-- Name: ai_close_controls id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_controls ALTER COLUMN id SET DEFAULT nextval('public.ai_close_controls_id_seq'::regclass);


--
-- Name: ai_close_exceptions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_exceptions ALTER COLUMN id SET DEFAULT nextval('public.ai_close_exceptions_id_seq'::regclass);


--
-- Name: ai_close_fx_rates id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_fx_rates ALTER COLUMN id SET DEFAULT nextval('public.ai_close_fx_rates_id_seq'::regclass);


--
-- Name: ai_close_fx_settings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_fx_settings ALTER COLUMN id SET DEFAULT nextval('public.ai_close_fx_settings_id_seq'::regclass);


--
-- Name: ai_close_journal_proposals id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_journal_proposals ALTER COLUMN id SET DEFAULT nextval('public.ai_close_journal_proposals_id_seq'::regclass);


--
-- Name: ai_close_runs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_runs ALTER COLUMN id SET DEFAULT nextval('public.ai_close_runs_id_seq'::regclass);


--
-- Name: ai_close_schedules id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_schedules ALTER COLUMN id SET DEFAULT nextval('public.ai_close_schedules_id_seq'::regclass);


--
-- Name: ai_close_tasks id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_tasks ALTER COLUMN id SET DEFAULT nextval('public.ai_close_tasks_id_seq'::regclass);


--
-- Name: audit_caro_clauses id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_caro_clauses ALTER COLUMN id SET DEFAULT nextval('public.audit_caro_clauses_id_seq'::regclass);


--
-- Name: audit_caro_responses id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_caro_responses ALTER COLUMN id SET DEFAULT nextval('public.audit_caro_responses_id_seq'::regclass);


--
-- Name: audit_engagements id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_engagements ALTER COLUMN id SET DEFAULT nextval('public.audit_engagements_id_seq'::regclass);


--
-- Name: audit_finding_due_date_revisions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_finding_due_date_revisions ALTER COLUMN id SET DEFAULT nextval('public.audit_finding_due_date_revisions_id_seq'::regclass);


--
-- Name: audit_finding_followups id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_finding_followups ALTER COLUMN id SET DEFAULT nextval('public.audit_finding_followups_id_seq'::regclass);


--
-- Name: audit_findings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_findings ALTER COLUMN id SET DEFAULT nextval('public.audit_findings_id_seq'::regclass);


--
-- Name: audit_logs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs ALTER COLUMN id SET DEFAULT nextval('public.audit_logs_id_seq'::regclass);


--
-- Name: audit_runs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_runs ALTER COLUMN id SET DEFAULT nextval('public.audit_runs_id_seq'::regclass);


--
-- Name: audit_universe id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_universe ALTER COLUMN id SET DEFAULT nextval('public.audit_universe_id_seq'::regclass);


--
-- Name: audit_workpaper_evidence id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_workpaper_evidence ALTER COLUMN id SET DEFAULT nextval('public.audit_workpaper_evidence_id_seq'::regclass);


--
-- Name: audit_workpaper_procedures id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_workpaper_procedures ALTER COLUMN id SET DEFAULT nextval('public.audit_workpaper_procedures_id_seq'::regclass);


--
-- Name: bank_recon_matches id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_recon_matches ALTER COLUMN id SET DEFAULT nextval('public.bank_recon_matches_id_seq'::regclass);


--
-- Name: bank_transactions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_transactions ALTER COLUMN id SET DEFAULT nextval('public.bank_transactions_id_seq'::regclass);


--
-- Name: board_packs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.board_packs ALTER COLUMN id SET DEFAULT nextval('public.board_packs_id_seq'::regclass);


--
-- Name: book_transactions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.book_transactions ALTER COLUMN id SET DEFAULT nextval('public.book_transactions_id_seq'::regclass);


--
-- Name: bookkeeping_reconciliation_runs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookkeeping_reconciliation_runs ALTER COLUMN id SET DEFAULT nextval('public.bookkeeping_reconciliation_runs_id_seq'::regclass);


--
-- Name: bookkeeping_transactions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookkeeping_transactions ALTER COLUMN id SET DEFAULT nextval('public.bookkeeping_transactions_id_seq'::regclass);


--
-- Name: cfo_agent_alerts id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_alerts ALTER COLUMN id SET DEFAULT nextval('public.cfo_agent_alerts_id_seq'::regclass);


--
-- Name: cfo_agent_logs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_logs ALTER COLUMN id SET DEFAULT nextval('public.cfo_agent_logs_id_seq'::regclass);


--
-- Name: cfo_agent_outputs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_outputs ALTER COLUMN id SET DEFAULT nextval('public.cfo_agent_outputs_id_seq'::regclass);


--
-- Name: cfo_agent_runs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_runs ALTER COLUMN id SET DEFAULT nextval('public.cfo_agent_runs_id_seq'::regclass);


--
-- Name: cfo_briefings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_briefings ALTER COLUMN id SET DEFAULT nextval('public.cfo_briefings_id_seq'::regclass);


--
-- Name: client_coa id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_coa ALTER COLUMN id SET DEFAULT nextval('public.client_coa_id_seq'::regclass);


--
-- Name: client_profiles id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_profiles ALTER COLUMN id SET DEFAULT nextval('public.client_profiles_id_seq'::regclass);


--
-- Name: client_rules id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_rules ALTER COLUMN id SET DEFAULT nextval('public.client_rules_id_seq'::regclass);


--
-- Name: client_vendors id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_vendors ALTER COLUMN id SET DEFAULT nextval('public.client_vendors_id_seq'::regclass);


--
-- Name: company_profiles id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_profiles ALTER COLUMN id SET DEFAULT nextval('public.company_profiles_id_seq'::regclass);


--
-- Name: compliance_checks id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.compliance_checks ALTER COLUMN id SET DEFAULT nextval('public.compliance_checks_id_seq'::regclass);


--
-- Name: connector_clients id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connector_clients ALTER COLUMN id SET DEFAULT nextval('public.connector_clients_id_seq'::regclass);


--
-- Name: ct_bridge_results id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ct_bridge_results ALTER COLUMN id SET DEFAULT nextval('public.ct_bridge_results_id_seq'::regclass);


--
-- Name: ct_returns id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ct_returns ALTER COLUMN id SET DEFAULT nextval('public.ct_returns_id_seq'::regclass);


--
-- Name: disclosure_notes id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.disclosure_notes ALTER COLUMN id SET DEFAULT nextval('public.disclosure_notes_id_seq'::regclass);


--
-- Name: disclosure_sections id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.disclosure_sections ALTER COLUMN id SET DEFAULT nextval('public.disclosure_sections_id_seq'::regclass);


--
-- Name: einvoicing_assessments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.einvoicing_assessments ALTER COLUMN id SET DEFAULT nextval('public.einvoicing_assessments_id_seq'::regclass);


--
-- Name: erp_connections id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.erp_connections ALTER COLUMN id SET DEFAULT nextval('public.erp_connections_id_seq'::regclass);


--
-- Name: financial_reports id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_reports ALTER COLUMN id SET DEFAULT nextval('public.financial_reports_id_seq'::regclass);


--
-- Name: financial_statements id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_statements ALTER COLUMN id SET DEFAULT nextval('public.financial_statements_id_seq'::regclass);


--
-- Name: fpa_analysis_results id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fpa_analysis_results ALTER COLUMN id SET DEFAULT nextval('public.fpa_analysis_results_id_seq'::regclass);


--
-- Name: fpa_master_data id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fpa_master_data ALTER COLUMN id SET DEFAULT nextval('public.fpa_master_data_id_seq'::regclass);


--
-- Name: fta_submission_log id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fta_submission_log ALTER COLUMN id SET DEFAULT nextval('public.fta_submission_log_id_seq'::regclass);


--
-- Name: generated_statements id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.generated_statements ALTER COLUMN id SET DEFAULT nextval('public.generated_statements_id_seq'::regclass);


--
-- Name: gl_balances id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_balances ALTER COLUMN id SET DEFAULT nextval('public.gl_balances_id_seq'::regclass);


--
-- Name: gl_entries id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_entries ALTER COLUMN id SET DEFAULT nextval('public.gl_entries_id_seq'::regclass);


--
-- Name: gl_import_results id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_import_results ALTER COLUMN id SET DEFAULT nextval('public.gl_import_results_id_seq'::regclass);


--
-- Name: gl_mappings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_mappings ALTER COLUMN id SET DEFAULT nextval('public.gl_mappings_id_seq'::regclass);


--
-- Name: gulftax_audit_logs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gulftax_audit_logs ALTER COLUMN id SET DEFAULT nextval('public.gulftax_audit_logs_id_seq'::regclass);


--
-- Name: gulftax_invoices id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gulftax_invoices ALTER COLUMN id SET DEFAULT nextval('public.gulftax_invoices_id_seq'::regclass);


--
-- Name: ifrs_line_item_master id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_line_item_master ALTER COLUMN id SET DEFAULT nextval('public.ifrs_line_item_master_id_seq'::regclass);


--
-- Name: ifrs_line_items_legacy id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_line_items_legacy ALTER COLUMN id SET DEFAULT nextval('public.ifrs_line_items_legacy_id_seq'::regclass);


--
-- Name: ifrs_links id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_links ALTER COLUMN id SET DEFAULT nextval('public.ifrs_links_id_seq'::regclass);


--
-- Name: ifrs_links_legacy id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_links_legacy ALTER COLUMN id SET DEFAULT nextval('public.ifrs_links_legacy_id_seq'::regclass);


--
-- Name: investment_holdings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.investment_holdings ALTER COLUMN id SET DEFAULT nextval('public.investment_holdings_id_seq'::regclass);


--
-- Name: investment_valuations id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.investment_valuations ALTER COLUMN id SET DEFAULT nextval('public.investment_valuations_id_seq'::regclass);


--
-- Name: je_account_baseline id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_account_baseline ALTER COLUMN id SET DEFAULT nextval('public.je_account_baseline_id_seq'::regclass);


--
-- Name: je_account_monthly_stats id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_account_monthly_stats ALTER COLUMN id SET DEFAULT nextval('public.je_account_monthly_stats_id_seq'::regclass);


--
-- Name: je_anomaly_reviews id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_anomaly_reviews ALTER COLUMN id SET DEFAULT nextval('public.je_anomaly_reviews_id_seq'::regclass);


--
-- Name: je_history id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_history ALTER COLUMN id SET DEFAULT nextval('public.je_history_id_seq'::regclass);


--
-- Name: je_narratives id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_narratives ALTER COLUMN id SET DEFAULT nextval('public.je_narratives_id_seq'::regclass);


--
-- Name: journal_entries id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.journal_entries ALTER COLUMN id SET DEFAULT nextval('public.journal_entries_id_seq'::regclass);


--
-- Name: journal_entry_feedback id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.journal_entry_feedback ALTER COLUMN id SET DEFAULT nextval('public.journal_entry_feedback_id_seq'::regclass);


--
-- Name: journal_history id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.journal_history ALTER COLUMN id SET DEFAULT nextval('public.journal_history_id_seq'::regclass);


--
-- Name: learning_events id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_events ALTER COLUMN id SET DEFAULT nextval('public.learning_events_id_seq'::regclass);


--
-- Name: mapping_templates id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mapping_templates ALTER COLUMN id SET DEFAULT nextval('public.mapping_templates_id_seq'::regclass);


--
-- Name: match_groups id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.match_groups ALTER COLUMN id SET DEFAULT nextval('public.match_groups_id_seq'::regclass);


--
-- Name: missing_receipts id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.missing_receipts ALTER COLUMN id SET DEFAULT nextval('public.missing_receipts_id_seq'::regclass);


--
-- Name: month_close_checklist id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.month_close_checklist ALTER COLUMN id SET DEFAULT nextval('public.month_close_checklist_id_seq'::regclass);


--
-- Name: r2r_historical_data id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.r2r_historical_data ALTER COLUMN id SET DEFAULT nextval('public.r2r_historical_data_id_seq'::regclass);


--
-- Name: recon_adjustments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_adjustments ALTER COLUMN id SET DEFAULT nextval('public.recon_adjustments_id_seq'::regclass);


--
-- Name: recon_audit_trail id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_audit_trail ALTER COLUMN id SET DEFAULT nextval('public.recon_audit_trail_id_seq'::regclass);


--
-- Name: recon_exceptions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_exceptions ALTER COLUMN id SET DEFAULT nextval('public.recon_exceptions_id_seq'::regclass);


--
-- Name: recon_workspaces id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_workspaces ALTER COLUMN id SET DEFAULT nextval('public.recon_workspaces_id_seq'::regclass);


--
-- Name: reconciliation_results id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reconciliation_results ALTER COLUMN id SET DEFAULT nextval('public.reconciliation_results_id_seq'::regclass);


--
-- Name: reconciliation_signoffs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reconciliation_signoffs ALTER COLUMN id SET DEFAULT nextval('public.reconciliation_signoffs_id_seq'::regclass);


--
-- Name: risk_flags id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.risk_flags ALTER COLUMN id SET DEFAULT nextval('public.risk_flags_id_seq'::regclass);


--
-- Name: scoring_results id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.scoring_results ALTER COLUMN id SET DEFAULT nextval('public.scoring_results_id_seq'::regclass);


--
-- Name: statement_commentaries id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.statement_commentaries ALTER COLUMN id SET DEFAULT nextval('public.statement_commentaries_id_seq'::regclass);


--
-- Name: statement_line_items id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.statement_line_items ALTER COLUMN id SET DEFAULT nextval('public.statement_line_items_id_seq'::regclass);


--
-- Name: subledger_transactions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subledger_transactions ALTER COLUMN id SET DEFAULT nextval('public.subledger_transactions_id_seq'::regclass);


--
-- Name: tally_sync_logs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tally_sync_logs ALTER COLUMN id SET DEFAULT nextval('public.tally_sync_logs_id_seq'::regclass);


--
-- Name: transaction_categories id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_categories ALTER COLUMN id SET DEFAULT nextval('public.transaction_categories_id_seq'::regclass);


--
-- Name: transactions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions ALTER COLUMN id SET DEFAULT nextval('public.transactions_id_seq'::regclass);


--
-- Name: trial_balance_lines id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trial_balance_lines ALTER COLUMN id SET DEFAULT nextval('public.trial_balance_lines_id_seq'::regclass);


--
-- Name: trial_balances id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trial_balances ALTER COLUMN id SET DEFAULT nextval('public.trial_balances_id_seq'::regclass);


--
-- Name: uae_connected_accounts id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_connected_accounts ALTER COLUMN id SET DEFAULT nextval('public.uae_connected_accounts_id_seq'::regclass);


--
-- Name: uae_trial_balance_lines id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_trial_balance_lines ALTER COLUMN id SET DEFAULT nextval('public.uae_trial_balance_lines_id_seq'::regclass);


--
-- Name: uae_trial_balances id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_trial_balances ALTER COLUMN id SET DEFAULT nextval('public.uae_trial_balances_id_seq'::regclass);


--
-- Name: user_companies id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_companies ALTER COLUMN id SET DEFAULT nextval('public.user_companies_id_seq'::regclass);


--
-- Name: users id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users ALTER COLUMN id SET DEFAULT nextval('public.users_id_seq'::regclass);


--
-- Name: vat_returns id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vat_returns ALTER COLUMN id SET DEFAULT nextval('public.vat_returns_id_seq'::regclass);


--
-- Name: account_baselines account_baselines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_baselines
    ADD CONSTRAINT account_baselines_pkey PRIMARY KEY (id);


--
-- Name: accounting_audit_log accounting_audit_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_audit_log
    ADD CONSTRAINT accounting_audit_log_pkey PRIMARY KEY (id);


--
-- Name: accounting_controls accounting_controls_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_controls
    ADD CONSTRAINT accounting_controls_pkey PRIMARY KEY (id);


--
-- Name: accounting_controls accounting_controls_workspace_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_controls
    ADD CONSTRAINT accounting_controls_workspace_id_key UNIQUE (workspace_id);


--
-- Name: accounting_conversations accounting_conversations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_conversations
    ADD CONSTRAINT accounting_conversations_pkey PRIMARY KEY (id);


--
-- Name: accounting_memos accounting_memos_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_memos
    ADD CONSTRAINT accounting_memos_pkey PRIMARY KEY (id);


--
-- Name: accounting_messages accounting_messages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_messages
    ADD CONSTRAINT accounting_messages_pkey PRIMARY KEY (id);


--
-- Name: accounting_periods accounting_periods_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_periods
    ADD CONSTRAINT accounting_periods_pkey PRIMARY KEY (id);


--
-- Name: accrual_suggestions accrual_suggestions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accrual_suggestions
    ADD CONSTRAINT accrual_suggestions_pkey PRIMARY KEY (id);


--
-- Name: accuracy_metrics accuracy_metrics_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accuracy_metrics
    ADD CONSTRAINT accuracy_metrics_pkey PRIMARY KEY (id);


--
-- Name: agent_human_reviews agent_human_reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_human_reviews
    ADD CONSTRAINT agent_human_reviews_pkey PRIMARY KEY (id);


--
-- Name: agent_run_logs agent_run_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_run_logs
    ADD CONSTRAINT agent_run_logs_pkey PRIMARY KEY (id);


--
-- Name: agent_runs agent_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs
    ADD CONSTRAINT agent_runs_pkey PRIMARY KEY (id);


--
-- Name: agent_validation agent_validation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_validation
    ADD CONSTRAINT agent_validation_pkey PRIMARY KEY (id);


--
-- Name: ai_cfo_approval_requests ai_cfo_approval_requests_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_approval_requests
    ADD CONSTRAINT ai_cfo_approval_requests_pkey PRIMARY KEY (id);


--
-- Name: ai_cfo_findings ai_cfo_findings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_findings
    ADD CONSTRAINT ai_cfo_findings_pkey PRIMARY KEY (id);


--
-- Name: ai_cfo_investigations ai_cfo_investigations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_investigations
    ADD CONSTRAINT ai_cfo_investigations_pkey PRIMARY KEY (id);


--
-- Name: ai_cfo_tool_calls ai_cfo_tool_calls_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_tool_calls
    ADD CONSTRAINT ai_cfo_tool_calls_pkey PRIMARY KEY (id);


--
-- Name: ai_close_controls ai_close_controls_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_controls
    ADD CONSTRAINT ai_close_controls_pkey PRIMARY KEY (id);


--
-- Name: ai_close_exceptions ai_close_exceptions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_exceptions
    ADD CONSTRAINT ai_close_exceptions_pkey PRIMARY KEY (id);


--
-- Name: ai_close_fx_rates ai_close_fx_rates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_fx_rates
    ADD CONSTRAINT ai_close_fx_rates_pkey PRIMARY KEY (id);


--
-- Name: ai_close_fx_settings ai_close_fx_settings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_fx_settings
    ADD CONSTRAINT ai_close_fx_settings_pkey PRIMARY KEY (id);


--
-- Name: ai_close_journal_proposals ai_close_journal_proposals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_journal_proposals
    ADD CONSTRAINT ai_close_journal_proposals_pkey PRIMARY KEY (id);


--
-- Name: ai_close_runs ai_close_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_runs
    ADD CONSTRAINT ai_close_runs_pkey PRIMARY KEY (id);


--
-- Name: ai_close_schedules ai_close_schedules_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_schedules
    ADD CONSTRAINT ai_close_schedules_pkey PRIMARY KEY (id);


--
-- Name: ai_close_tasks ai_close_tasks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_tasks
    ADD CONSTRAINT ai_close_tasks_pkey PRIMARY KEY (id);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: ap_audit_logs ap_audit_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_audit_logs
    ADD CONSTRAINT ap_audit_logs_pkey PRIMARY KEY (id);


--
-- Name: ap_companies ap_companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_companies
    ADD CONSTRAINT ap_companies_pkey PRIMARY KEY (id);


--
-- Name: ap_invoice_line_items ap_invoice_line_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_invoice_line_items
    ADD CONSTRAINT ap_invoice_line_items_pkey PRIMARY KEY (id);


--
-- Name: ap_invoices ap_invoices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_invoices
    ADD CONSTRAINT ap_invoices_pkey PRIMARY KEY (id);


--
-- Name: ap_payment_run_items ap_payment_run_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_payment_run_items
    ADD CONSTRAINT ap_payment_run_items_pkey PRIMARY KEY (id);


--
-- Name: ap_payment_runs ap_payment_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_payment_runs
    ADD CONSTRAINT ap_payment_runs_pkey PRIMARY KEY (id);


--
-- Name: audit_caro_clauses audit_caro_clauses_clause_no_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_caro_clauses
    ADD CONSTRAINT audit_caro_clauses_clause_no_key UNIQUE (clause_no);


--
-- Name: audit_caro_clauses audit_caro_clauses_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_caro_clauses
    ADD CONSTRAINT audit_caro_clauses_pkey PRIMARY KEY (id);


--
-- Name: audit_caro_responses audit_caro_responses_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_caro_responses
    ADD CONSTRAINT audit_caro_responses_pkey PRIMARY KEY (id);


--
-- Name: audit_engagements audit_engagements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_engagements
    ADD CONSTRAINT audit_engagements_pkey PRIMARY KEY (id);


--
-- Name: audit_finding_due_date_revisions audit_finding_due_date_revisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_finding_due_date_revisions
    ADD CONSTRAINT audit_finding_due_date_revisions_pkey PRIMARY KEY (id);


--
-- Name: audit_finding_followups audit_finding_followups_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_finding_followups
    ADD CONSTRAINT audit_finding_followups_pkey PRIMARY KEY (id);


--
-- Name: audit_findings audit_findings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_findings
    ADD CONSTRAINT audit_findings_pkey PRIMARY KEY (id);


--
-- Name: audit_logs audit_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_pkey PRIMARY KEY (id);


--
-- Name: audit_runs audit_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_runs
    ADD CONSTRAINT audit_runs_pkey PRIMARY KEY (id);


--
-- Name: audit_universe audit_universe_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_universe
    ADD CONSTRAINT audit_universe_pkey PRIMARY KEY (id);


--
-- Name: audit_workpaper_evidence audit_workpaper_evidence_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_workpaper_evidence
    ADD CONSTRAINT audit_workpaper_evidence_pkey PRIMARY KEY (id);


--
-- Name: audit_workpaper_procedures audit_workpaper_procedures_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_workpaper_procedures
    ADD CONSTRAINT audit_workpaper_procedures_pkey PRIMARY KEY (id);


--
-- Name: bad_debt_relief_claims bad_debt_relief_claims_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bad_debt_relief_claims
    ADD CONSTRAINT bad_debt_relief_claims_pkey PRIMARY KEY (id);


--
-- Name: bank_recon_matches bank_recon_matches_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_recon_matches
    ADD CONSTRAINT bank_recon_matches_pkey PRIMARY KEY (id);


--
-- Name: bank_transactions bank_transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_transactions
    ADD CONSTRAINT bank_transactions_pkey PRIMARY KEY (id);


--
-- Name: board_packs board_packs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.board_packs
    ADD CONSTRAINT board_packs_pkey PRIMARY KEY (id);


--
-- Name: book_transactions book_transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.book_transactions
    ADD CONSTRAINT book_transactions_pkey PRIMARY KEY (id);


--
-- Name: bookkeeping_client_profiles bookkeeping_client_profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookkeeping_client_profiles
    ADD CONSTRAINT bookkeeping_client_profiles_pkey PRIMARY KEY (client_id);


--
-- Name: bookkeeping_reconciliation_runs bookkeeping_reconciliation_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookkeeping_reconciliation_runs
    ADD CONSTRAINT bookkeeping_reconciliation_runs_pkey PRIMARY KEY (id);


--
-- Name: bookkeeping_transactions bookkeeping_transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookkeeping_transactions
    ADD CONSTRAINT bookkeeping_transactions_pkey PRIMARY KEY (id);


--
-- Name: cfo_agent_alerts cfo_agent_alerts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_alerts
    ADD CONSTRAINT cfo_agent_alerts_pkey PRIMARY KEY (id);


--
-- Name: cfo_agent_logs cfo_agent_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_logs
    ADD CONSTRAINT cfo_agent_logs_pkey PRIMARY KEY (id);


--
-- Name: cfo_agent_outputs cfo_agent_outputs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_outputs
    ADD CONSTRAINT cfo_agent_outputs_pkey PRIMARY KEY (id);


--
-- Name: cfo_agent_runs cfo_agent_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_runs
    ADD CONSTRAINT cfo_agent_runs_pkey PRIMARY KEY (id);


--
-- Name: cfo_briefings cfo_briefings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_briefings
    ADD CONSTRAINT cfo_briefings_pkey PRIMARY KEY (id);


--
-- Name: client_coa client_coa_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_coa
    ADD CONSTRAINT client_coa_pkey PRIMARY KEY (id);


--
-- Name: client_profiles client_profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_profiles
    ADD CONSTRAINT client_profiles_pkey PRIMARY KEY (id);


--
-- Name: client_rules client_rules_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_rules
    ADD CONSTRAINT client_rules_pkey PRIMARY KEY (id);


--
-- Name: client_vendors client_vendors_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_vendors
    ADD CONSTRAINT client_vendors_pkey PRIMARY KEY (id);


--
-- Name: close_runs close_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.close_runs
    ADD CONSTRAINT close_runs_pkey PRIMARY KEY (run_id);


--
-- Name: companies companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_pkey PRIMARY KEY (id);


--
-- Name: company_config company_config_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_config
    ADD CONSTRAINT company_config_pkey PRIMARY KEY (id);


--
-- Name: company_profiles company_profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_profiles
    ADD CONSTRAINT company_profiles_pkey PRIMARY KEY (id);


--
-- Name: compliance_checks compliance_checks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.compliance_checks
    ADD CONSTRAINT compliance_checks_pkey PRIMARY KEY (id);


--
-- Name: connector_clients connector_clients_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connector_clients
    ADD CONSTRAINT connector_clients_pkey PRIMARY KEY (id);


--
-- Name: consolidation_eliminations consolidation_eliminations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.consolidation_eliminations
    ADD CONSTRAINT consolidation_eliminations_pkey PRIMARY KEY (id);


--
-- Name: cost_centers cost_centers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cost_centers
    ADD CONSTRAINT cost_centers_pkey PRIMARY KEY (id);


--
-- Name: ct_bridge_results ct_bridge_results_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ct_bridge_results
    ADD CONSTRAINT ct_bridge_results_pkey PRIMARY KEY (id);


--
-- Name: ct_returns ct_returns_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ct_returns
    ADD CONSTRAINT ct_returns_pkey PRIMARY KEY (id);


--
-- Name: designated_zone_transactions designated_zone_transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.designated_zone_transactions
    ADD CONSTRAINT designated_zone_transactions_pkey PRIMARY KEY (id);


--
-- Name: disclosure_notes disclosure_notes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.disclosure_notes
    ADD CONSTRAINT disclosure_notes_pkey PRIMARY KEY (id);


--
-- Name: disclosure_sections disclosure_sections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.disclosure_sections
    ADD CONSTRAINT disclosure_sections_pkey PRIMARY KEY (id);


--
-- Name: earnings_reviews earnings_reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.earnings_reviews
    ADD CONSTRAINT earnings_reviews_pkey PRIMARY KEY (review_id);


--
-- Name: einvoicing_assessments einvoicing_assessments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.einvoicing_assessments
    ADD CONSTRAINT einvoicing_assessments_pkey PRIMARY KEY (id);


--
-- Name: einvoicing_submissions einvoicing_submissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.einvoicing_submissions
    ADD CONSTRAINT einvoicing_submissions_pkey PRIMARY KEY (id);


--
-- Name: erp_connections erp_connections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.erp_connections
    ADD CONSTRAINT erp_connections_pkey PRIMARY KEY (id);


--
-- Name: financial_models financial_models_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_models
    ADD CONSTRAINT financial_models_pkey PRIMARY KEY (model_id);


--
-- Name: financial_reports financial_reports_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_reports
    ADD CONSTRAINT financial_reports_pkey PRIMARY KEY (id);


--
-- Name: financial_statements financial_statements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_statements
    ADD CONSTRAINT financial_statements_pkey PRIMARY KEY (id);


--
-- Name: fpa_analysis_results fpa_analysis_results_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fpa_analysis_results
    ADD CONSTRAINT fpa_analysis_results_pkey PRIMARY KEY (id);


--
-- Name: fpa_master_data fpa_master_data_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fpa_master_data
    ADD CONSTRAINT fpa_master_data_pkey PRIMARY KEY (id);


--
-- Name: fta_submission_log fta_submission_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fta_submission_log
    ADD CONSTRAINT fta_submission_log_pkey PRIMARY KEY (id);


--
-- Name: generated_statements generated_statements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.generated_statements
    ADD CONSTRAINT generated_statements_pkey PRIMARY KEY (id);


--
-- Name: gl_balances gl_balances_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_balances
    ADD CONSTRAINT gl_balances_pkey PRIMARY KEY (id);


--
-- Name: gl_entries gl_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_entries
    ADD CONSTRAINT gl_entries_pkey PRIMARY KEY (id);


--
-- Name: gl_import_results gl_import_results_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_import_results
    ADD CONSTRAINT gl_import_results_pkey PRIMARY KEY (id);


--
-- Name: gl_mappings gl_mappings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_mappings
    ADD CONSTRAINT gl_mappings_pkey PRIMARY KEY (id);


--
-- Name: gl_reconciliations gl_reconciliations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_reconciliations
    ADD CONSTRAINT gl_reconciliations_pkey PRIMARY KEY (recon_id);


--
-- Name: goods_receipts goods_receipts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT goods_receipts_pkey PRIMARY KEY (id);


--
-- Name: group_entity_ownership group_entity_ownership_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_entity_ownership
    ADD CONSTRAINT group_entity_ownership_pkey PRIMARY KEY (id);


--
-- Name: group_financial_snapshots group_financial_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_financial_snapshots
    ADD CONSTRAINT group_financial_snapshots_pkey PRIMARY KEY (id);


--
-- Name: group_intercompany_matches group_intercompany_matches_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_intercompany_matches
    ADD CONSTRAINT group_intercompany_matches_pkey PRIMARY KEY (id);


--
-- Name: gulftax_audit_logs gulftax_audit_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gulftax_audit_logs
    ADD CONSTRAINT gulftax_audit_logs_pkey PRIMARY KEY (id);


--
-- Name: gulftax_ct_returns gulftax_ct_returns_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gulftax_ct_returns
    ADD CONSTRAINT gulftax_ct_returns_pkey PRIMARY KEY (id);


--
-- Name: gulftax_invoices gulftax_invoices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gulftax_invoices
    ADD CONSTRAINT gulftax_invoices_pkey PRIMARY KEY (id);


--
-- Name: gulftax_transactions gulftax_transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gulftax_transactions
    ADD CONSTRAINT gulftax_transactions_pkey PRIMARY KEY (id);


--
-- Name: ic_reference_sequences ic_reference_sequences_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ic_reference_sequences
    ADD CONSTRAINT ic_reference_sequences_pkey PRIMARY KEY (id);


--
-- Name: ifrs15_contracts ifrs15_contracts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs15_contracts
    ADD CONSTRAINT ifrs15_contracts_pkey PRIMARY KEY (id);


--
-- Name: ifrs16_leases ifrs16_leases_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs16_leases
    ADD CONSTRAINT ifrs16_leases_pkey PRIMARY KEY (id);


--
-- Name: ifrs9_assets ifrs9_assets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs9_assets
    ADD CONSTRAINT ifrs9_assets_pkey PRIMARY KEY (id);


--
-- Name: ifrs9_portfolios ifrs9_portfolios_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs9_portfolios
    ADD CONSTRAINT ifrs9_portfolios_pkey PRIMARY KEY (id);


--
-- Name: ifrs_line_item_master ifrs_line_item_master_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_line_item_master
    ADD CONSTRAINT ifrs_line_item_master_pkey PRIMARY KEY (id);


--
-- Name: ifrs_line_items_legacy ifrs_line_items_legacy_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_line_items_legacy
    ADD CONSTRAINT ifrs_line_items_legacy_pkey PRIMARY KEY (id);


--
-- Name: ifrs_links_legacy ifrs_links_legacy_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_links_legacy
    ADD CONSTRAINT ifrs_links_legacy_pkey PRIMARY KEY (id);


--
-- Name: ifrs_links ifrs_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_links
    ADD CONSTRAINT ifrs_links_pkey PRIMARY KEY (id);


--
-- Name: india_accounts india_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_accounts
    ADD CONSTRAINT india_accounts_pkey PRIMARY KEY (id);


--
-- Name: india_customers india_customers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_customers
    ADD CONSTRAINT india_customers_pkey PRIMARY KEY (id);


--
-- Name: india_employees india_employees_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_employees
    ADD CONSTRAINT india_employees_pkey PRIMARY KEY (id);


--
-- Name: india_fixed_assets india_fixed_assets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_fixed_assets
    ADD CONSTRAINT india_fixed_assets_pkey PRIMARY KEY (id);


--
-- Name: india_gst_returns india_gst_returns_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_gst_returns
    ADD CONSTRAINT india_gst_returns_pkey PRIMARY KEY (id);


--
-- Name: india_journal_entries india_journal_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_journal_entries
    ADD CONSTRAINT india_journal_entries_pkey PRIMARY KEY (id);


--
-- Name: india_journal_lines india_journal_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_journal_lines
    ADD CONSTRAINT india_journal_lines_pkey PRIMARY KEY (id);


--
-- Name: india_payroll_runs india_payroll_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_payroll_runs
    ADD CONSTRAINT india_payroll_runs_pkey PRIMARY KEY (id);


--
-- Name: india_payslips india_payslips_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_payslips
    ADD CONSTRAINT india_payslips_pkey PRIMARY KEY (id);


--
-- Name: india_period_close india_period_close_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_period_close
    ADD CONSTRAINT india_period_close_pkey PRIMARY KEY (id);


--
-- Name: india_purchase_invoice_lines india_purchase_invoice_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_purchase_invoice_lines
    ADD CONSTRAINT india_purchase_invoice_lines_pkey PRIMARY KEY (id);


--
-- Name: india_purchase_invoices india_purchase_invoices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_purchase_invoices
    ADD CONSTRAINT india_purchase_invoices_pkey PRIMARY KEY (id);


--
-- Name: india_sales_invoice_lines india_sales_invoice_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_sales_invoice_lines
    ADD CONSTRAINT india_sales_invoice_lines_pkey PRIMARY KEY (id);


--
-- Name: india_sales_invoices india_sales_invoices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_sales_invoices
    ADD CONSTRAINT india_sales_invoices_pkey PRIMARY KEY (id);


--
-- Name: india_tds_certificates india_tds_certificates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_tds_certificates
    ADD CONSTRAINT india_tds_certificates_pkey PRIMARY KEY (id);


--
-- Name: india_tds_entries india_tds_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_tds_entries
    ADD CONSTRAINT india_tds_entries_pkey PRIMARY KEY (id);


--
-- Name: india_vendors india_vendors_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_vendors
    ADD CONSTRAINT india_vendors_pkey PRIMARY KEY (id);


--
-- Name: industry_config industry_config_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.industry_config
    ADD CONSTRAINT industry_config_pkey PRIMARY KEY (id);


--
-- Name: investment_holdings investment_holdings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.investment_holdings
    ADD CONSTRAINT investment_holdings_pkey PRIMARY KEY (id);


--
-- Name: investment_valuations investment_valuations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.investment_valuations
    ADD CONSTRAINT investment_valuations_pkey PRIMARY KEY (id);


--
-- Name: je_account_baseline je_account_baseline_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_account_baseline
    ADD CONSTRAINT je_account_baseline_pkey PRIMARY KEY (id);


--
-- Name: je_account_monthly_stats je_account_monthly_stats_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_account_monthly_stats
    ADD CONSTRAINT je_account_monthly_stats_pkey PRIMARY KEY (id);


--
-- Name: je_anomaly_reviews je_anomaly_reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_anomaly_reviews
    ADD CONSTRAINT je_anomaly_reviews_pkey PRIMARY KEY (id);


--
-- Name: je_history je_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_history
    ADD CONSTRAINT je_history_pkey PRIMARY KEY (id);


--
-- Name: je_narratives je_narratives_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_narratives
    ADD CONSTRAINT je_narratives_pkey PRIMARY KEY (id);


--
-- Name: journal_entries journal_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.journal_entries
    ADD CONSTRAINT journal_entries_pkey PRIMARY KEY (id);


--
-- Name: journal_entry_feedback journal_entry_feedback_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.journal_entry_feedback
    ADD CONSTRAINT journal_entry_feedback_pkey PRIMARY KEY (id);


--
-- Name: journal_history journal_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.journal_history
    ADD CONSTRAINT journal_history_pkey PRIMARY KEY (id);


--
-- Name: learning_events learning_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_events
    ADD CONSTRAINT learning_events_pkey PRIMARY KEY (id);


--
-- Name: mapping_templates mapping_templates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mapping_templates
    ADD CONSTRAINT mapping_templates_pkey PRIMARY KEY (id);


--
-- Name: match_groups match_groups_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.match_groups
    ADD CONSTRAINT match_groups_pkey PRIMARY KEY (id);


--
-- Name: missing_receipts missing_receipts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.missing_receipts
    ADD CONSTRAINT missing_receipts_pkey PRIMARY KEY (id);


--
-- Name: month_close_checklist month_close_checklist_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.month_close_checklist
    ADD CONSTRAINT month_close_checklist_pkey PRIMARY KEY (id);


--
-- Name: partial_exemption_calculations partial_exemption_calculations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.partial_exemption_calculations
    ADD CONSTRAINT partial_exemption_calculations_pkey PRIMARY KEY (id);


--
-- Name: purchase_orders purchase_orders_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT purchase_orders_pkey PRIMARY KEY (id);


--
-- Name: r2r_clients r2r_clients_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.r2r_clients
    ADD CONSTRAINT r2r_clients_pkey PRIMARY KEY (id);


--
-- Name: r2r_historical_data r2r_historical_data_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.r2r_historical_data
    ADD CONSTRAINT r2r_historical_data_pkey PRIMARY KEY (id);


--
-- Name: rbac_audit_log rbac_audit_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rbac_audit_log
    ADD CONSTRAINT rbac_audit_log_pkey PRIMARY KEY (id);


--
-- Name: rbac_companies rbac_companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rbac_companies
    ADD CONSTRAINT rbac_companies_pkey PRIMARY KEY (id);


--
-- Name: rbac_users rbac_users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rbac_users
    ADD CONSTRAINT rbac_users_pkey PRIMARY KEY (id);


--
-- Name: recon_adjustments recon_adjustments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_adjustments
    ADD CONSTRAINT recon_adjustments_pkey PRIMARY KEY (id);


--
-- Name: recon_audit_trail recon_audit_trail_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_audit_trail
    ADD CONSTRAINT recon_audit_trail_pkey PRIMARY KEY (id);


--
-- Name: recon_exceptions recon_exceptions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_exceptions
    ADD CONSTRAINT recon_exceptions_pkey PRIMARY KEY (id);


--
-- Name: recon_workspaces recon_workspaces_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_workspaces
    ADD CONSTRAINT recon_workspaces_pkey PRIMARY KEY (id);


--
-- Name: reconciliation_results reconciliation_results_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reconciliation_results
    ADD CONSTRAINT reconciliation_results_pkey PRIMARY KEY (id);


--
-- Name: reconciliation_signoffs reconciliation_signoffs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reconciliation_signoffs
    ADD CONSTRAINT reconciliation_signoffs_pkey PRIMARY KEY (id);


--
-- Name: rera_bookings rera_bookings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_bookings
    ADD CONSTRAINT rera_bookings_pkey PRIMARY KEY (id);


--
-- Name: rera_escrow_transactions rera_escrow_transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_escrow_transactions
    ADD CONSTRAINT rera_escrow_transactions_pkey PRIMARY KEY (id);


--
-- Name: rera_payments rera_payments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_payments
    ADD CONSTRAINT rera_payments_pkey PRIMARY KEY (id);


--
-- Name: rera_projects rera_projects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_projects
    ADD CONSTRAINT rera_projects_pkey PRIMARY KEY (id);


--
-- Name: rera_qpr_records rera_qpr_records_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_qpr_records
    ADD CONSTRAINT rera_qpr_records_pkey PRIMARY KEY (id);


--
-- Name: rera_risk_flags rera_risk_flags_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_risk_flags
    ADD CONSTRAINT rera_risk_flags_pkey PRIMARY KEY (id);


--
-- Name: rera_webhook_events rera_webhook_events_idempotency_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_webhook_events
    ADD CONSTRAINT rera_webhook_events_idempotency_key_key UNIQUE (idempotency_key);


--
-- Name: rera_webhook_events rera_webhook_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_webhook_events
    ADD CONSTRAINT rera_webhook_events_pkey PRIMARY KEY (id);


--
-- Name: rev_rec_leakage_snapshots rev_rec_leakage_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rev_rec_leakage_snapshots
    ADD CONSTRAINT rev_rec_leakage_snapshots_pkey PRIMARY KEY (id);


--
-- Name: risk_flags risk_flags_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.risk_flags
    ADD CONSTRAINT risk_flags_pkey PRIMARY KEY (id);


--
-- Name: scoring_results scoring_results_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.scoring_results
    ADD CONSTRAINT scoring_results_pkey PRIMARY KEY (id);


--
-- Name: statement_commentaries statement_commentaries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.statement_commentaries
    ADD CONSTRAINT statement_commentaries_pkey PRIMARY KEY (id);


--
-- Name: statement_line_items statement_line_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.statement_line_items
    ADD CONSTRAINT statement_line_items_pkey PRIMARY KEY (id);


--
-- Name: subledger_transactions subledger_transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subledger_transactions
    ADD CONSTRAINT subledger_transactions_pkey PRIMARY KEY (id);


--
-- Name: tally_sync_logs tally_sync_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tally_sync_logs
    ADD CONSTRAINT tally_sync_logs_pkey PRIMARY KEY (id);


--
-- Name: tenants tenants_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tenants
    ADD CONSTRAINT tenants_pkey PRIMARY KEY (id);


--
-- Name: transaction_categories transaction_categories_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_categories
    ADD CONSTRAINT transaction_categories_pkey PRIMARY KEY (id);


--
-- Name: transactions transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_pkey PRIMARY KEY (id);


--
-- Name: trial_balance_lines trial_balance_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trial_balance_lines
    ADD CONSTRAINT trial_balance_lines_pkey PRIMARY KEY (id);


--
-- Name: trial_balances trial_balances_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trial_balances
    ADD CONSTRAINT trial_balances_pkey PRIMARY KEY (id);


--
-- Name: uae_account_classifications uae_account_classifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_account_classifications
    ADD CONSTRAINT uae_account_classifications_pkey PRIMARY KEY (id);


--
-- Name: uae_accounts uae_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_accounts
    ADD CONSTRAINT uae_accounts_pkey PRIMARY KEY (id);


--
-- Name: uae_accruals uae_accruals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_accruals
    ADD CONSTRAINT uae_accruals_pkey PRIMARY KEY (id);


--
-- Name: uae_bank_accounts uae_bank_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_bank_accounts
    ADD CONSTRAINT uae_bank_accounts_pkey PRIMARY KEY (id);


--
-- Name: uae_bank_statement_lines uae_bank_statement_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_bank_statement_lines
    ADD CONSTRAINT uae_bank_statement_lines_pkey PRIMARY KEY (id);


--
-- Name: uae_bank_statements uae_bank_statements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_bank_statements
    ADD CONSTRAINT uae_bank_statements_pkey PRIMARY KEY (id);


--
-- Name: uae_company_profiles uae_company_profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_company_profiles
    ADD CONSTRAINT uae_company_profiles_pkey PRIMARY KEY (id);


--
-- Name: uae_connected_accounts uae_connected_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_connected_accounts
    ADD CONSTRAINT uae_connected_accounts_pkey PRIMARY KEY (id);


--
-- Name: uae_credit_notes uae_credit_notes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_credit_notes
    ADD CONSTRAINT uae_credit_notes_pkey PRIMARY KEY (id);


--
-- Name: uae_customers uae_customers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_customers
    ADD CONSTRAINT uae_customers_pkey PRIMARY KEY (id);


--
-- Name: uae_fixed_assets uae_fixed_assets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_fixed_assets
    ADD CONSTRAINT uae_fixed_assets_pkey PRIMARY KEY (id);


--
-- Name: uae_journal_entries uae_journal_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_journal_entries
    ADD CONSTRAINT uae_journal_entries_pkey PRIMARY KEY (id);


--
-- Name: uae_journal_lines uae_journal_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_journal_lines
    ADD CONSTRAINT uae_journal_lines_pkey PRIMARY KEY (id);


--
-- Name: uae_period_closes uae_period_closes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_period_closes
    ADD CONSTRAINT uae_period_closes_pkey PRIMARY KEY (id);


--
-- Name: uae_purchase_invoice_lines uae_purchase_invoice_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_purchase_invoice_lines
    ADD CONSTRAINT uae_purchase_invoice_lines_pkey PRIMARY KEY (id);


--
-- Name: uae_purchase_invoices uae_purchase_invoices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_purchase_invoices
    ADD CONSTRAINT uae_purchase_invoices_pkey PRIMARY KEY (id);


--
-- Name: uae_recurring_invoices uae_recurring_invoices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_recurring_invoices
    ADD CONSTRAINT uae_recurring_invoices_pkey PRIMARY KEY (id);


--
-- Name: uae_sales_invoice_lines uae_sales_invoice_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_sales_invoice_lines
    ADD CONSTRAINT uae_sales_invoice_lines_pkey PRIMARY KEY (id);


--
-- Name: uae_sales_invoices uae_sales_invoices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_sales_invoices
    ADD CONSTRAINT uae_sales_invoices_pkey PRIMARY KEY (id);


--
-- Name: uae_trial_balance_lines uae_trial_balance_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_trial_balance_lines
    ADD CONSTRAINT uae_trial_balance_lines_pkey PRIMARY KEY (id);


--
-- Name: uae_trial_balances uae_trial_balances_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_trial_balances
    ADD CONSTRAINT uae_trial_balances_pkey PRIMARY KEY (id);


--
-- Name: uae_vendors uae_vendors_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_vendors
    ADD CONSTRAINT uae_vendors_pkey PRIMARY KEY (id);


--
-- Name: account_baselines uq_account_baseline_client_account; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_baselines
    ADD CONSTRAINT uq_account_baseline_client_account UNIQUE (client_id, account);


--
-- Name: accuracy_metrics uq_accuracy_client_period; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accuracy_metrics
    ADD CONSTRAINT uq_accuracy_client_period UNIQUE (client_id, month, year);


--
-- Name: ai_cfo_findings uq_ai_cfo_finding; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_findings
    ADD CONSTRAINT uq_ai_cfo_finding UNIQUE (workspace_id, company_id, fingerprint);


--
-- Name: ai_close_controls uq_ai_close_controls; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_controls
    ADD CONSTRAINT uq_ai_close_controls UNIQUE (workspace_id, company_id);


--
-- Name: ai_close_exceptions uq_ai_close_exception; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_exceptions
    ADD CONSTRAINT uq_ai_close_exception UNIQUE (run_id, fingerprint);


--
-- Name: ai_close_fx_rates uq_ai_close_fx_rate; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_fx_rates
    ADD CONSTRAINT uq_ai_close_fx_rate UNIQUE (workspace_id, period, currency, reporting_currency);


--
-- Name: ai_close_schedules uq_ai_close_schedule; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_schedules
    ADD CONSTRAINT uq_ai_close_schedule UNIQUE (workspace_id, company_id);


--
-- Name: ai_close_tasks uq_ai_close_task; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_tasks
    ADD CONSTRAINT uq_ai_close_task UNIQUE (run_id, agent);


--
-- Name: ap_companies uq_ap_company_tenant_slug; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_companies
    ADD CONSTRAINT uq_ap_company_tenant_slug UNIQUE (tenant_id, slug);


--
-- Name: ap_invoices uq_ap_invoice_tenant_co_num; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_invoices
    ADD CONSTRAINT uq_ap_invoice_tenant_co_num UNIQUE (tenant_id, company_id, invoice_number);


--
-- Name: audit_caro_responses uq_audit_caro_response; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_caro_responses
    ADD CONSTRAINT uq_audit_caro_response UNIQUE (engagement_id, clause_id);


--
-- Name: client_coa uq_client_coa_ledger; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_coa
    ADD CONSTRAINT uq_client_coa_ledger UNIQUE (client_id, ledger_name);


--
-- Name: client_vendors uq_client_vendor; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.client_vendors
    ADD CONSTRAINT uq_client_vendor UNIQUE (client_id, vendor_name);


--
-- Name: company_config uq_company_config; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.company_config
    ADD CONSTRAINT uq_company_config UNIQUE (tenant_id, company_id);


--
-- Name: cost_centers uq_cost_center_tenant_co_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cost_centers
    ADD CONSTRAINT uq_cost_center_tenant_co_code UNIQUE (tenant_id, company_id, code);


--
-- Name: ic_reference_sequences uq_ic_seq_ws_period; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ic_reference_sequences
    ADD CONSTRAINT uq_ic_seq_ws_period UNIQUE (workspace_id, period);


--
-- Name: investment_holdings uq_investment_holding; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.investment_holdings
    ADD CONSTRAINT uq_investment_holding UNIQUE (workspace_id, company_id, code);


--
-- Name: investment_valuations uq_investment_valuation; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.investment_valuations
    ADD CONSTRAINT uq_investment_valuation UNIQUE (holding_id, as_of);


--
-- Name: je_anomaly_reviews uq_je_anomaly_review; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_anomaly_reviews
    ADD CONSTRAINT uq_je_anomaly_review UNIQUE (company_id, journal_id);


--
-- Name: je_account_monthly_stats uq_je_monthly_stat; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.je_account_monthly_stats
    ADD CONSTRAINT uq_je_monthly_stat UNIQUE (company_id, account, month);


--
-- Name: accounting_periods uq_period; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_periods
    ADD CONSTRAINT uq_period UNIQUE (workspace_id, company_id, period_number);


--
-- Name: rev_rec_leakage_snapshots uq_rev_rec_leakage_ws_co_period; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rev_rec_leakage_snapshots
    ADD CONSTRAINT uq_rev_rec_leakage_ws_co_period UNIQUE (workspace_id, company_id, period);


--
-- Name: uae_account_classifications uq_uae_acct_class; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_account_classifications
    ADD CONSTRAINT uq_uae_acct_class UNIQUE (workspace_id, company_id, account_code);


--
-- Name: financial_statements uq_vault_tenant_company_year; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_statements
    ADD CONSTRAINT uq_vault_tenant_company_year UNIQUE (tenant_id, company_key, fiscal_year);


--
-- Name: workspace_members uq_workspace_user; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_members
    ADD CONSTRAINT uq_workspace_user UNIQUE (workspace_id, user_id);


--
-- Name: workspace_user_roles uq_ws_user_module; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_user_roles
    ADD CONSTRAINT uq_ws_user_module UNIQUE (workspace_id, user_id, module);


--
-- Name: user_companies user_companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_companies
    ADD CONSTRAINT user_companies_pkey PRIMARY KEY (id);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: vat_return_entries vat_return_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vat_return_entries
    ADD CONSTRAINT vat_return_entries_pkey PRIMARY KEY (id);


--
-- Name: vat_returns vat_returns_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vat_returns
    ADD CONSTRAINT vat_returns_pkey PRIMARY KEY (id);


--
-- Name: vendors vendors_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vendors
    ADD CONSTRAINT vendors_pkey PRIMARY KEY (id);


--
-- Name: workspace_audit_log workspace_audit_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_audit_log
    ADD CONSTRAINT workspace_audit_log_pkey PRIMARY KEY (id);


--
-- Name: workspace_members workspace_members_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_members
    ADD CONSTRAINT workspace_members_pkey PRIMARY KEY (id);


--
-- Name: workspace_notifications workspace_notifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_notifications
    ADD CONSTRAINT workspace_notifications_pkey PRIMARY KEY (id);


--
-- Name: workspace_user_roles workspace_user_roles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_user_roles
    ADD CONSTRAINT workspace_user_roles_pkey PRIMARY KEY (id);


--
-- Name: workspace_vat_settings workspace_vat_settings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_vat_settings
    ADD CONSTRAINT workspace_vat_settings_pkey PRIMARY KEY (id);


--
-- Name: workspace_vat_settings workspace_vat_settings_workspace_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_vat_settings
    ADD CONSTRAINT workspace_vat_settings_workspace_id_key UNIQUE (workspace_id);


--
-- Name: workspaces workspaces_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspaces
    ADD CONSTRAINT workspaces_pkey PRIMARY KEY (id);


--
-- Name: ix_account_baselines_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_account_baselines_client_id ON public.account_baselines USING btree (client_id);


--
-- Name: ix_accounting_audit_log_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_audit_log_tenant_id ON public.accounting_audit_log USING btree (tenant_id);


--
-- Name: ix_accounting_conversations_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_conversations_company_id ON public.accounting_conversations USING btree (company_id);


--
-- Name: ix_accounting_conversations_user_email; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_conversations_user_email ON public.accounting_conversations USING btree (user_email);


--
-- Name: ix_accounting_conversations_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_conversations_workspace_id ON public.accounting_conversations USING btree (workspace_id);


--
-- Name: ix_accounting_memos_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_memos_company_id ON public.accounting_memos USING btree (company_id);


--
-- Name: ix_accounting_memos_user_email; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_memos_user_email ON public.accounting_memos USING btree (user_email);


--
-- Name: ix_accounting_memos_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_memos_workspace_id ON public.accounting_memos USING btree (workspace_id);


--
-- Name: ix_accounting_messages_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_messages_company_id ON public.accounting_messages USING btree (company_id);


--
-- Name: ix_accounting_messages_conversation_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_messages_conversation_id ON public.accounting_messages USING btree (conversation_id);


--
-- Name: ix_accounting_messages_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_messages_workspace_id ON public.accounting_messages USING btree (workspace_id);


--
-- Name: ix_accounting_periods_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_periods_company_id ON public.accounting_periods USING btree (company_id);


--
-- Name: ix_accounting_periods_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accounting_periods_workspace_id ON public.accounting_periods USING btree (workspace_id);


--
-- Name: ix_accrual_suggestions_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accrual_suggestions_tenant_id ON public.accrual_suggestions USING btree (tenant_id);


--
-- Name: ix_accuracy_metrics_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_accuracy_metrics_client_id ON public.accuracy_metrics USING btree (client_id);


--
-- Name: ix_agent_human_reviews_agent_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_human_reviews_agent_run_id ON public.agent_human_reviews USING btree (agent_run_id);


--
-- Name: ix_agent_run_logs_agent_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_run_logs_agent_id ON public.agent_run_logs USING btree (agent_id);


--
-- Name: ix_agent_run_logs_agent_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_run_logs_agent_run_id ON public.agent_run_logs USING btree (agent_run_id);


--
-- Name: ix_agent_run_logs_timestamp; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_run_logs_timestamp ON public.agent_run_logs USING btree ("timestamp");


--
-- Name: ix_agent_runs_prior_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_runs_prior_trial_balance_id ON public.agent_runs USING btree (prior_trial_balance_id);


--
-- Name: ix_agent_runs_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_agent_runs_run_id ON public.agent_runs USING btree (run_id);


--
-- Name: ix_agent_runs_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_runs_tenant_id ON public.agent_runs USING btree (tenant_id);


--
-- Name: ix_agent_runs_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_runs_trial_balance_id ON public.agent_runs USING btree (trial_balance_id);


--
-- Name: ix_agent_validation_agent_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_validation_agent_run_id ON public.agent_validation USING btree (agent_run_id);


--
-- Name: ix_ai_cfo_approval_requests_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_approval_requests_company_id ON public.ai_cfo_approval_requests USING btree (company_id);


--
-- Name: ix_ai_cfo_approval_requests_finding_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_approval_requests_finding_id ON public.ai_cfo_approval_requests USING btree (finding_id);


--
-- Name: ix_ai_cfo_approval_requests_investigation_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_approval_requests_investigation_id ON public.ai_cfo_approval_requests USING btree (investigation_id);


--
-- Name: ix_ai_cfo_approval_requests_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_approval_requests_workspace_id ON public.ai_cfo_approval_requests USING btree (workspace_id);


--
-- Name: ix_ai_cfo_findings_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_findings_company_id ON public.ai_cfo_findings USING btree (company_id);


--
-- Name: ix_ai_cfo_findings_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_findings_workspace_id ON public.ai_cfo_findings USING btree (workspace_id);


--
-- Name: ix_ai_cfo_investigations_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_investigations_company_id ON public.ai_cfo_investigations USING btree (company_id);


--
-- Name: ix_ai_cfo_investigations_finding_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_investigations_finding_id ON public.ai_cfo_investigations USING btree (finding_id);


--
-- Name: ix_ai_cfo_investigations_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_investigations_workspace_id ON public.ai_cfo_investigations USING btree (workspace_id);


--
-- Name: ix_ai_cfo_tool_calls_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_tool_calls_company_id ON public.ai_cfo_tool_calls USING btree (company_id);


--
-- Name: ix_ai_cfo_tool_calls_investigation_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_tool_calls_investigation_id ON public.ai_cfo_tool_calls USING btree (investigation_id);


--
-- Name: ix_ai_cfo_tool_calls_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_cfo_tool_calls_workspace_id ON public.ai_cfo_tool_calls USING btree (workspace_id);


--
-- Name: ix_ai_close_controls_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_controls_company_id ON public.ai_close_controls USING btree (company_id);


--
-- Name: ix_ai_close_controls_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_controls_workspace_id ON public.ai_close_controls USING btree (workspace_id);


--
-- Name: ix_ai_close_exceptions_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_exceptions_company_id ON public.ai_close_exceptions USING btree (company_id);


--
-- Name: ix_ai_close_exceptions_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_exceptions_run_id ON public.ai_close_exceptions USING btree (run_id);


--
-- Name: ix_ai_close_exceptions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_exceptions_workspace_id ON public.ai_close_exceptions USING btree (workspace_id);


--
-- Name: ix_ai_close_fx_rates_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_fx_rates_workspace_id ON public.ai_close_fx_rates USING btree (workspace_id);


--
-- Name: ix_ai_close_fx_settings_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_ai_close_fx_settings_workspace_id ON public.ai_close_fx_settings USING btree (workspace_id);


--
-- Name: ix_ai_close_journal_proposals_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_journal_proposals_company_id ON public.ai_close_journal_proposals USING btree (company_id);


--
-- Name: ix_ai_close_journal_proposals_fingerprint; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_journal_proposals_fingerprint ON public.ai_close_journal_proposals USING btree (fingerprint);


--
-- Name: ix_ai_close_journal_proposals_journal_entry_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_journal_proposals_journal_entry_id ON public.ai_close_journal_proposals USING btree (journal_entry_id);


--
-- Name: ix_ai_close_journal_proposals_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_journal_proposals_run_id ON public.ai_close_journal_proposals USING btree (run_id);


--
-- Name: ix_ai_close_journal_proposals_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_journal_proposals_workspace_id ON public.ai_close_journal_proposals USING btree (workspace_id);


--
-- Name: ix_ai_close_runs_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_runs_company_id ON public.ai_close_runs USING btree (company_id);


--
-- Name: ix_ai_close_runs_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_runs_workspace_id ON public.ai_close_runs USING btree (workspace_id);


--
-- Name: ix_ai_close_schedules_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_schedules_company_id ON public.ai_close_schedules USING btree (company_id);


--
-- Name: ix_ai_close_schedules_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_schedules_workspace_id ON public.ai_close_schedules USING btree (workspace_id);


--
-- Name: ix_ai_close_tasks_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_tasks_company_id ON public.ai_close_tasks USING btree (company_id);


--
-- Name: ix_ai_close_tasks_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_tasks_run_id ON public.ai_close_tasks USING btree (run_id);


--
-- Name: ix_ai_close_tasks_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_close_tasks_workspace_id ON public.ai_close_tasks USING btree (workspace_id);


--
-- Name: ix_ap_audit_logs_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_audit_logs_company_id ON public.ap_audit_logs USING btree (company_id);


--
-- Name: ix_ap_audit_logs_invoice_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_audit_logs_invoice_id ON public.ap_audit_logs USING btree (invoice_id);


--
-- Name: ix_ap_audit_logs_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_audit_logs_tenant_id ON public.ap_audit_logs USING btree (tenant_id);


--
-- Name: ix_ap_companies_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_companies_tenant_id ON public.ap_companies USING btree (tenant_id);


--
-- Name: ix_ap_invoice_line_items_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_invoice_line_items_company_id ON public.ap_invoice_line_items USING btree (company_id);


--
-- Name: ix_ap_invoice_line_items_invoice_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_invoice_line_items_invoice_id ON public.ap_invoice_line_items USING btree (invoice_id);


--
-- Name: ix_ap_invoice_line_items_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_invoice_line_items_tenant_id ON public.ap_invoice_line_items USING btree (tenant_id);


--
-- Name: ix_ap_invoices_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_invoices_company_id ON public.ap_invoices USING btree (company_id);


--
-- Name: ix_ap_invoices_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_invoices_tenant_id ON public.ap_invoices USING btree (tenant_id);


--
-- Name: ix_ap_payment_run_items_invoice_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_payment_run_items_invoice_id ON public.ap_payment_run_items USING btree (invoice_id);


--
-- Name: ix_ap_payment_run_items_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_payment_run_items_run_id ON public.ap_payment_run_items USING btree (payment_run_id);


--
-- Name: ix_ap_payment_runs_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_payment_runs_company_id ON public.ap_payment_runs USING btree (company_id);


--
-- Name: ix_ap_payment_runs_run_number; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_payment_runs_run_number ON public.ap_payment_runs USING btree (run_number);


--
-- Name: ix_ap_payment_runs_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_payment_runs_status ON public.ap_payment_runs USING btree (status);


--
-- Name: ix_ap_payment_runs_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ap_payment_runs_workspace_id ON public.ap_payment_runs USING btree (workspace_id);


--
-- Name: ix_audit_caro_responses_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_caro_responses_company_id ON public.audit_caro_responses USING btree (company_id);


--
-- Name: ix_audit_caro_responses_engagement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_caro_responses_engagement_id ON public.audit_caro_responses USING btree (engagement_id);


--
-- Name: ix_audit_caro_responses_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_caro_responses_workspace_id ON public.audit_caro_responses USING btree (workspace_id);


--
-- Name: ix_audit_engagements_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_engagements_company_id ON public.audit_engagements USING btree (company_id);


--
-- Name: ix_audit_engagements_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_engagements_workspace_id ON public.audit_engagements USING btree (workspace_id);


--
-- Name: ix_audit_finding_due_date_revisions_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_finding_due_date_revisions_company_id ON public.audit_finding_due_date_revisions USING btree (company_id);


--
-- Name: ix_audit_finding_due_date_revisions_finding_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_finding_due_date_revisions_finding_id ON public.audit_finding_due_date_revisions USING btree (finding_id);


--
-- Name: ix_audit_finding_due_date_revisions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_finding_due_date_revisions_workspace_id ON public.audit_finding_due_date_revisions USING btree (workspace_id);


--
-- Name: ix_audit_finding_followups_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_finding_followups_company_id ON public.audit_finding_followups USING btree (company_id);


--
-- Name: ix_audit_finding_followups_finding_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_finding_followups_finding_id ON public.audit_finding_followups USING btree (finding_id);


--
-- Name: ix_audit_finding_followups_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_finding_followups_workspace_id ON public.audit_finding_followups USING btree (workspace_id);


--
-- Name: ix_audit_findings_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_findings_company_id ON public.audit_findings USING btree (company_id);


--
-- Name: ix_audit_findings_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_findings_workspace_id ON public.audit_findings USING btree (workspace_id);


--
-- Name: ix_audit_logs_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_id ON public.audit_logs USING btree (id);


--
-- Name: ix_audit_runs_agent_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_runs_agent_type ON public.audit_runs USING btree (agent_type);


--
-- Name: ix_audit_runs_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_runs_workspace_id ON public.audit_runs USING btree (workspace_id);


--
-- Name: ix_audit_universe_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_universe_company_id ON public.audit_universe USING btree (company_id);


--
-- Name: ix_audit_universe_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_universe_workspace_id ON public.audit_universe USING btree (workspace_id);


--
-- Name: ix_audit_workpaper_evidence_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_workpaper_evidence_company_id ON public.audit_workpaper_evidence USING btree (company_id);


--
-- Name: ix_audit_workpaper_evidence_procedure_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_workpaper_evidence_procedure_id ON public.audit_workpaper_evidence USING btree (procedure_id);


--
-- Name: ix_audit_workpaper_evidence_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_workpaper_evidence_workspace_id ON public.audit_workpaper_evidence USING btree (workspace_id);


--
-- Name: ix_audit_workpaper_procedures_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_workpaper_procedures_company_id ON public.audit_workpaper_procedures USING btree (company_id);


--
-- Name: ix_audit_workpaper_procedures_engagement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_workpaper_procedures_engagement_id ON public.audit_workpaper_procedures USING btree (engagement_id);


--
-- Name: ix_audit_workpaper_procedures_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_workpaper_procedures_workspace_id ON public.audit_workpaper_procedures USING btree (workspace_id);


--
-- Name: ix_bad_debt_relief_claims_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bad_debt_relief_claims_company_id ON public.bad_debt_relief_claims USING btree (company_id);


--
-- Name: ix_bad_debt_relief_claims_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bad_debt_relief_claims_tenant_id ON public.bad_debt_relief_claims USING btree (tenant_id);


--
-- Name: ix_bank_recon_matches_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_recon_matches_tenant_id ON public.bank_recon_matches USING btree (tenant_id);


--
-- Name: ix_bank_transactions_match_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_transactions_match_id ON public.bank_transactions USING btree (match_id);


--
-- Name: ix_bank_transactions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_transactions_workspace_id ON public.bank_transactions USING btree (workspace_id);


--
-- Name: ix_board_packs_public_token; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_board_packs_public_token ON public.board_packs USING btree (public_token);


--
-- Name: ix_board_packs_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_board_packs_tenant_id ON public.board_packs USING btree (tenant_id);


--
-- Name: ix_board_packs_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_board_packs_trial_balance_id ON public.board_packs USING btree (trial_balance_id);


--
-- Name: ix_book_transactions_match_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_book_transactions_match_id ON public.book_transactions USING btree (match_id);


--
-- Name: ix_book_transactions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_book_transactions_workspace_id ON public.book_transactions USING btree (workspace_id);


--
-- Name: ix_bookkeeping_reconciliation_runs_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bookkeeping_reconciliation_runs_client_id ON public.bookkeeping_reconciliation_runs USING btree (client_id);


--
-- Name: ix_bookkeeping_transactions_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bookkeeping_transactions_client_id ON public.bookkeeping_transactions USING btree (client_id);


--
-- Name: ix_cfo_agent_alerts_agent_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_alerts_agent_name ON public.cfo_agent_alerts USING btree (agent_name);


--
-- Name: ix_cfo_agent_alerts_cfo_agent_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_alerts_cfo_agent_run_id ON public.cfo_agent_alerts USING btree (cfo_agent_run_id);


--
-- Name: ix_cfo_agent_alerts_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_alerts_created_at ON public.cfo_agent_alerts USING btree (created_at);


--
-- Name: ix_cfo_agent_alerts_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_alerts_tenant_id ON public.cfo_agent_alerts USING btree (tenant_id);


--
-- Name: ix_cfo_agent_logs_cfo_agent_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_logs_cfo_agent_run_id ON public.cfo_agent_logs USING btree (cfo_agent_run_id);


--
-- Name: ix_cfo_agent_logs_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_logs_created_at ON public.cfo_agent_logs USING btree (created_at);


--
-- Name: ix_cfo_agent_outputs_cfo_agent_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_outputs_cfo_agent_run_id ON public.cfo_agent_outputs USING btree (cfo_agent_run_id);


--
-- Name: ix_cfo_agent_runs_agent_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_runs_agent_name ON public.cfo_agent_runs USING btree (agent_name);


--
-- Name: ix_cfo_agent_runs_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_cfo_agent_runs_run_id ON public.cfo_agent_runs USING btree (run_id);


--
-- Name: ix_cfo_agent_runs_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_agent_runs_tenant_id ON public.cfo_agent_runs USING btree (tenant_id);


--
-- Name: ix_cfo_briefings_briefing_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_briefings_briefing_date ON public.cfo_briefings USING btree (briefing_date);


--
-- Name: ix_cfo_briefings_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cfo_briefings_tenant_id ON public.cfo_briefings USING btree (tenant_id);


--
-- Name: ix_client_coa_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_client_coa_client_id ON public.client_coa USING btree (client_id);


--
-- Name: ix_client_profiles_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_client_profiles_client_id ON public.client_profiles USING btree (client_id);


--
-- Name: ix_client_rules_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_client_rules_client_id ON public.client_rules USING btree (client_id);


--
-- Name: ix_client_vendors_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_client_vendors_client_id ON public.client_vendors USING btree (client_id);


--
-- Name: ix_close_runs_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_close_runs_entity_id ON public.close_runs USING btree (entity_id);


--
-- Name: ix_close_runs_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_close_runs_period ON public.close_runs USING btree (period);


--
-- Name: ix_close_runs_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_close_runs_workspace_id ON public.close_runs USING btree (workspace_id);


--
-- Name: ix_companies_external_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_companies_external_id ON public.companies USING btree (external_id);


--
-- Name: ix_companies_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_companies_id ON public.companies USING btree (id);


--
-- Name: ix_companies_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_companies_name ON public.companies USING btree (name);


--
-- Name: ix_companies_trade_license_number; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_companies_trade_license_number ON public.companies USING btree (trade_license_number);


--
-- Name: ix_companies_trn; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_companies_trn ON public.companies USING btree (trn);


--
-- Name: ix_companies_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_companies_workspace_id ON public.companies USING btree (workspace_id);


--
-- Name: ix_company_config_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_company_config_company_id ON public.company_config USING btree (company_id);


--
-- Name: ix_company_config_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_company_config_tenant_id ON public.company_config USING btree (tenant_id);


--
-- Name: ix_company_profiles_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_company_profiles_company_id ON public.company_profiles USING btree (company_id);


--
-- Name: ix_compliance_checks_check_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_compliance_checks_check_code ON public.compliance_checks USING btree (check_code);


--
-- Name: ix_compliance_checks_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_compliance_checks_trial_balance_id ON public.compliance_checks USING btree (trial_balance_id);


--
-- Name: ix_connector_clients_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_connector_clients_entity_id ON public.connector_clients USING btree (entity_id);


--
-- Name: ix_connector_clients_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_connector_clients_tenant_id ON public.connector_clients USING btree (tenant_id);


--
-- Name: ix_consolidation_eliminations_period_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_consolidation_eliminations_period_id ON public.consolidation_eliminations USING btree (period_id);


--
-- Name: ix_consolidation_eliminations_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_consolidation_eliminations_workspace_id ON public.consolidation_eliminations USING btree (workspace_id);


--
-- Name: ix_cost_centers_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cost_centers_company_id ON public.cost_centers USING btree (company_id);


--
-- Name: ix_cost_centers_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cost_centers_tenant_id ON public.cost_centers USING btree (tenant_id);


--
-- Name: ix_ct_bridge_results_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ct_bridge_results_tenant_id ON public.ct_bridge_results USING btree (tenant_id);


--
-- Name: ix_ct_bridge_results_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ct_bridge_results_trial_balance_id ON public.ct_bridge_results USING btree (trial_balance_id);


--
-- Name: ix_ct_returns_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ct_returns_company_id ON public.ct_returns USING btree (company_id);


--
-- Name: ix_ct_returns_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ct_returns_id ON public.ct_returns USING btree (id);


--
-- Name: ix_designated_zone_transactions_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_designated_zone_transactions_company_id ON public.designated_zone_transactions USING btree (company_id);


--
-- Name: ix_designated_zone_transactions_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_designated_zone_transactions_tenant_id ON public.designated_zone_transactions USING btree (tenant_id);


--
-- Name: ix_disclosure_notes_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_disclosure_notes_tenant_id ON public.disclosure_notes USING btree (tenant_id);


--
-- Name: ix_disclosure_notes_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_disclosure_notes_trial_balance_id ON public.disclosure_notes USING btree (trial_balance_id);


--
-- Name: ix_disclosure_sections_note_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_disclosure_sections_note_id ON public.disclosure_sections USING btree (note_id);


--
-- Name: ix_earnings_reviews_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_earnings_reviews_entity_id ON public.earnings_reviews USING btree (entity_id);


--
-- Name: ix_earnings_reviews_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_earnings_reviews_period ON public.earnings_reviews USING btree (period);


--
-- Name: ix_einvoicing_assessments_assessed_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_einvoicing_assessments_assessed_at ON public.einvoicing_assessments USING btree (assessed_at);


--
-- Name: ix_einvoicing_assessments_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_einvoicing_assessments_company_id ON public.einvoicing_assessments USING btree (company_id);


--
-- Name: ix_einvoicing_assessments_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_einvoicing_assessments_id ON public.einvoicing_assessments USING btree (id);


--
-- Name: ix_einvoicing_submissions_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_einvoicing_submissions_company_id ON public.einvoicing_submissions USING btree (company_id);


--
-- Name: ix_einvoicing_submissions_invoice_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_einvoicing_submissions_invoice_id ON public.einvoicing_submissions USING btree (invoice_id);


--
-- Name: ix_einvoicing_submissions_record_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_einvoicing_submissions_record_type ON public.einvoicing_submissions USING btree (record_type);


--
-- Name: ix_einvoicing_submissions_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_einvoicing_submissions_tenant_id ON public.einvoicing_submissions USING btree (tenant_id);


--
-- Name: ix_erp_connections_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_erp_connections_entity_id ON public.erp_connections USING btree (entity_id);


--
-- Name: ix_erp_connections_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_erp_connections_tenant_id ON public.erp_connections USING btree (tenant_id);


--
-- Name: ix_financial_models_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_financial_models_entity_id ON public.financial_models USING btree (entity_id);


--
-- Name: ix_financial_reports_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_financial_reports_id ON public.financial_reports USING btree (id);


--
-- Name: ix_financial_statements_company_key; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_financial_statements_company_key ON public.financial_statements USING btree (company_key);


--
-- Name: ix_financial_statements_fiscal_year; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_financial_statements_fiscal_year ON public.financial_statements USING btree (fiscal_year);


--
-- Name: ix_financial_statements_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_financial_statements_tenant_id ON public.financial_statements USING btree (tenant_id);


--
-- Name: ix_financial_statements_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_financial_statements_trial_balance_id ON public.financial_statements USING btree (trial_balance_id);


--
-- Name: ix_fpa_analysis_results_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fpa_analysis_results_id ON public.fpa_analysis_results USING btree (id);


--
-- Name: ix_fpa_analysis_results_module; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fpa_analysis_results_module ON public.fpa_analysis_results USING btree (module);


--
-- Name: ix_fpa_analysis_results_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fpa_analysis_results_user_id ON public.fpa_analysis_results USING btree (user_id);


--
-- Name: ix_fpa_master_company_section; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fpa_master_company_section ON public.fpa_master_data USING btree (company_id, section, currency);


--
-- Name: ix_fpa_master_data_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fpa_master_data_company_id ON public.fpa_master_data USING btree (company_id);


--
-- Name: ix_fpa_master_data_section; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fpa_master_data_section ON public.fpa_master_data USING btree (section);


--
-- Name: ix_fpa_master_data_upload_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fpa_master_data_upload_id ON public.fpa_master_data USING btree (upload_id);


--
-- Name: ix_fpa_master_upload_section; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fpa_master_upload_section ON public.fpa_master_data USING btree (upload_id, section);


--
-- Name: ix_fta_submission_log_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fta_submission_log_id ON public.fta_submission_log USING btree (id);


--
-- Name: ix_fta_submission_log_vat_return_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_fta_submission_log_vat_return_id ON public.fta_submission_log USING btree (vat_return_id);


--
-- Name: ix_generated_statements_statement_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_generated_statements_statement_type ON public.generated_statements USING btree (statement_type);


--
-- Name: ix_generated_statements_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_generated_statements_tenant_id ON public.generated_statements USING btree (tenant_id);


--
-- Name: ix_generated_statements_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_generated_statements_trial_balance_id ON public.generated_statements USING btree (trial_balance_id);


--
-- Name: ix_gl_entries_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_entries_tenant_id ON public.gl_entries USING btree (tenant_id);


--
-- Name: ix_gl_import_results_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_import_results_company_id ON public.gl_import_results USING btree (company_id);


--
-- Name: ix_gl_import_results_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_import_results_id ON public.gl_import_results USING btree (id);


--
-- Name: ix_gl_mappings_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_mappings_company_id ON public.gl_mappings USING btree (company_id);


--
-- Name: ix_gl_mappings_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_mappings_tenant_id ON public.gl_mappings USING btree (tenant_id);


--
-- Name: ix_gl_mappings_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_mappings_trial_balance_id ON public.gl_mappings USING btree (trial_balance_id);


--
-- Name: ix_gl_mappings_trial_balance_line_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_mappings_trial_balance_line_id ON public.gl_mappings USING btree (trial_balance_line_id);


--
-- Name: ix_gl_reconciliations_account_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_reconciliations_account_code ON public.gl_reconciliations USING btree (account_code);


--
-- Name: ix_gl_reconciliations_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_reconciliations_entity_id ON public.gl_reconciliations USING btree (entity_id);


--
-- Name: ix_gl_reconciliations_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_reconciliations_period ON public.gl_reconciliations USING btree (period);


--
-- Name: ix_gl_reconciliations_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gl_reconciliations_workspace_id ON public.gl_reconciliations USING btree (workspace_id);


--
-- Name: ix_goods_receipts_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_goods_receipts_company_id ON public.goods_receipts USING btree (company_id);


--
-- Name: ix_goods_receipts_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_goods_receipts_tenant_id ON public.goods_receipts USING btree (tenant_id);


--
-- Name: ix_group_entity_ownership_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_entity_ownership_company_id ON public.group_entity_ownership USING btree (company_id);


--
-- Name: ix_group_entity_ownership_owner_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_entity_ownership_owner_company_id ON public.group_entity_ownership USING btree (owner_company_id);


--
-- Name: ix_group_entity_ownership_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_entity_ownership_workspace_id ON public.group_entity_ownership USING btree (workspace_id);


--
-- Name: ix_group_financial_snapshots_company_set_key; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_financial_snapshots_company_set_key ON public.group_financial_snapshots USING btree (company_set_key);


--
-- Name: ix_group_financial_snapshots_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_financial_snapshots_created_at ON public.group_financial_snapshots USING btree (created_at);


--
-- Name: ix_group_financial_snapshots_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_financial_snapshots_workspace_id ON public.group_financial_snapshots USING btree (workspace_id);


--
-- Name: ix_group_ic_snapshot; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_ic_snapshot ON public.group_intercompany_matches USING btree (snapshot_id);


--
-- Name: ix_group_ic_ws_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_ic_ws_period ON public.group_intercompany_matches USING btree (workspace_id, period);


--
-- Name: ix_group_intercompany_matches_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_intercompany_matches_workspace_id ON public.group_intercompany_matches USING btree (workspace_id);


--
-- Name: ix_group_ownership_ws_company; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_ownership_ws_company ON public.group_entity_ownership USING btree (workspace_id, company_id);


--
-- Name: ix_group_snapshot_ws_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_group_snapshot_ws_period ON public.group_financial_snapshots USING btree (workspace_id, period);


--
-- Name: ix_gulftax_audit_logs_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_audit_logs_company_id ON public.gulftax_audit_logs USING btree (company_id);


--
-- Name: ix_gulftax_audit_logs_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_audit_logs_id ON public.gulftax_audit_logs USING btree (id);


--
-- Name: ix_gulftax_ct_returns_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_ct_returns_company_id ON public.gulftax_ct_returns USING btree (company_id);


--
-- Name: ix_gulftax_ct_returns_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_ct_returns_tenant_id ON public.gulftax_ct_returns USING btree (tenant_id);


--
-- Name: ix_gulftax_invoices_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_invoices_company_id ON public.gulftax_invoices USING btree (company_id);


--
-- Name: ix_gulftax_invoices_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_invoices_id ON public.gulftax_invoices USING btree (id);


--
-- Name: ix_gulftax_invoices_invoice_number; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_invoices_invoice_number ON public.gulftax_invoices USING btree (invoice_number);


--
-- Name: ix_gulftax_invoices_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_invoices_status ON public.gulftax_invoices USING btree (status);


--
-- Name: ix_gulftax_invoices_vendor_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_invoices_vendor_name ON public.gulftax_invoices USING btree (vendor_name);


--
-- Name: ix_gulftax_transactions_ap_invoice_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_transactions_ap_invoice_id ON public.gulftax_transactions USING btree (ap_invoice_id);


--
-- Name: ix_gulftax_transactions_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_transactions_company_id ON public.gulftax_transactions USING btree (company_id);


--
-- Name: ix_gulftax_transactions_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gulftax_transactions_tenant_id ON public.gulftax_transactions USING btree (tenant_id);


--
-- Name: ix_ic_reference_sequences_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ic_reference_sequences_workspace_id ON public.ic_reference_sequences USING btree (workspace_id);


--
-- Name: ix_ifrs15_contracts_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs15_contracts_company_id ON public.ifrs15_contracts USING btree (company_id);


--
-- Name: ix_ifrs15_contracts_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs15_contracts_workspace_id ON public.ifrs15_contracts USING btree (workspace_id);


--
-- Name: ix_ifrs16_leases_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs16_leases_company_id ON public.ifrs16_leases USING btree (company_id);


--
-- Name: ix_ifrs16_leases_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs16_leases_workspace_id ON public.ifrs16_leases USING btree (workspace_id);


--
-- Name: ix_ifrs9_assets_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs9_assets_company_id ON public.ifrs9_assets USING btree (company_id);


--
-- Name: ix_ifrs9_assets_portfolio_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs9_assets_portfolio_id ON public.ifrs9_assets USING btree (portfolio_id);


--
-- Name: ix_ifrs9_assets_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs9_assets_workspace_id ON public.ifrs9_assets USING btree (workspace_id);


--
-- Name: ix_ifrs9_portfolios_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs9_portfolios_company_id ON public.ifrs9_portfolios USING btree (company_id);


--
-- Name: ix_ifrs9_portfolios_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs9_portfolios_workspace_id ON public.ifrs9_portfolios USING btree (workspace_id);


--
-- Name: ix_ifrs_line_item_master_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs_line_item_master_name ON public.ifrs_line_item_master USING btree (name);


--
-- Name: ix_ifrs_line_item_master_statement; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs_line_item_master_statement ON public.ifrs_line_item_master USING btree (statement);


--
-- Name: ix_ifrs_links_legacy_ifrs_line_item_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs_links_legacy_ifrs_line_item_id ON public.ifrs_links_legacy USING btree (ifrs_line_item_id);


--
-- Name: ix_ifrs_links_legacy_trial_balance_line_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs_links_legacy_trial_balance_line_id ON public.ifrs_links_legacy USING btree (trial_balance_line_id);


--
-- Name: ix_ifrs_links_statement_line_item_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs_links_statement_line_item_id ON public.ifrs_links USING btree (statement_line_item_id);


--
-- Name: ix_ifrs_links_trial_balance_line_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ifrs_links_trial_balance_line_id ON public.ifrs_links USING btree (trial_balance_line_id);


--
-- Name: ix_india_accounts_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_accounts_tenant_id ON public.india_accounts USING btree (tenant_id);


--
-- Name: ix_india_customers_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_customers_tenant_id ON public.india_customers USING btree (tenant_id);


--
-- Name: ix_india_employees_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_employees_tenant_id ON public.india_employees USING btree (tenant_id);


--
-- Name: ix_india_fixed_assets_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_fixed_assets_tenant_id ON public.india_fixed_assets USING btree (tenant_id);


--
-- Name: ix_india_gst_returns_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_gst_returns_tenant_id ON public.india_gst_returns USING btree (tenant_id);


--
-- Name: ix_india_journal_entries_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_journal_entries_tenant_id ON public.india_journal_entries USING btree (tenant_id);


--
-- Name: ix_india_payroll_runs_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_payroll_runs_tenant_id ON public.india_payroll_runs USING btree (tenant_id);


--
-- Name: ix_india_period_close_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_period_close_tenant_id ON public.india_period_close USING btree (tenant_id);


--
-- Name: ix_india_purchase_invoices_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_purchase_invoices_tenant_id ON public.india_purchase_invoices USING btree (tenant_id);


--
-- Name: ix_india_sales_invoices_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_sales_invoices_tenant_id ON public.india_sales_invoices USING btree (tenant_id);


--
-- Name: ix_india_tds_certificates_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_tds_certificates_tenant_id ON public.india_tds_certificates USING btree (tenant_id);


--
-- Name: ix_india_tds_entries_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_tds_entries_tenant_id ON public.india_tds_entries USING btree (tenant_id);


--
-- Name: ix_india_vendors_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_india_vendors_tenant_id ON public.india_vendors USING btree (tenant_id);


--
-- Name: ix_industry_config_industry; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_industry_config_industry ON public.industry_config USING btree (industry);


--
-- Name: ix_investment_holdings_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_investment_holdings_company_id ON public.investment_holdings USING btree (company_id);


--
-- Name: ix_investment_holdings_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_investment_holdings_workspace_id ON public.investment_holdings USING btree (workspace_id);


--
-- Name: ix_investment_valuations_holding_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_investment_valuations_holding_id ON public.investment_valuations USING btree (holding_id);


--
-- Name: ix_je_account_baseline_account; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_account_baseline_account ON public.je_account_baseline USING btree (account);


--
-- Name: ix_je_account_baseline_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_account_baseline_company_id ON public.je_account_baseline USING btree (company_id);


--
-- Name: ix_je_account_monthly_stats_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_account_monthly_stats_company_id ON public.je_account_monthly_stats USING btree (company_id);


--
-- Name: ix_je_anomaly_reviews_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_anomaly_reviews_company_id ON public.je_anomaly_reviews USING btree (company_id);


--
-- Name: ix_je_anomaly_reviews_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_anomaly_reviews_workspace_id ON public.je_anomaly_reviews USING btree (workspace_id);


--
-- Name: ix_je_history_account; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_history_account ON public.je_history USING btree (account);


--
-- Name: ix_je_history_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_history_company_id ON public.je_history USING btree (company_id);


--
-- Name: ix_je_history_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_history_id ON public.je_history USING btree (id);


--
-- Name: ix_je_narratives_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_narratives_company_id ON public.je_narratives USING btree (company_id);


--
-- Name: ix_je_narratives_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_narratives_created_at ON public.je_narratives USING btree (created_at);


--
-- Name: ix_je_narratives_journal_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_je_narratives_journal_id ON public.je_narratives USING btree (journal_id);


--
-- Name: ix_journal_entries_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_journal_entries_id ON public.journal_entries USING btree (id);


--
-- Name: ix_journal_entry_feedback_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_journal_entry_feedback_client_id ON public.journal_entry_feedback USING btree (client_id);


--
-- Name: ix_journal_entry_feedback_entry_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_journal_entry_feedback_entry_id ON public.journal_entry_feedback USING btree (entry_id);


--
-- Name: ix_journal_history_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_journal_history_company_id ON public.journal_history USING btree (company_id);


--
-- Name: ix_learning_events_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_learning_events_client_id ON public.learning_events USING btree (client_id);


--
-- Name: ix_mapping_templates_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_mapping_templates_tenant_id ON public.mapping_templates USING btree (tenant_id);


--
-- Name: ix_match_groups_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_match_groups_workspace_id ON public.match_groups USING btree (workspace_id);


--
-- Name: ix_missing_receipts_transaction_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_missing_receipts_transaction_id ON public.missing_receipts USING btree (transaction_id);


--
-- Name: ix_partial_exemption_calculations_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_partial_exemption_calculations_company_id ON public.partial_exemption_calculations USING btree (company_id);


--
-- Name: ix_partial_exemption_calculations_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_partial_exemption_calculations_tenant_id ON public.partial_exemption_calculations USING btree (tenant_id);


--
-- Name: ix_purchase_orders_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_purchase_orders_company_id ON public.purchase_orders USING btree (company_id);


--
-- Name: ix_purchase_orders_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_purchase_orders_tenant_id ON public.purchase_orders USING btree (tenant_id);


--
-- Name: ix_r2r_clients_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_r2r_clients_workspace_id ON public.r2r_clients USING btree (workspace_id);


--
-- Name: ix_r2r_historical_data_account_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_r2r_historical_data_account_code ON public.r2r_historical_data USING btree (account_code);


--
-- Name: ix_r2r_historical_data_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_r2r_historical_data_company_id ON public.r2r_historical_data USING btree (company_id);


--
-- Name: ix_r2r_historical_data_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_r2r_historical_data_period ON public.r2r_historical_data USING btree (period);


--
-- Name: ix_rbac_audit_log_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rbac_audit_log_user_id ON public.rbac_audit_log USING btree (user_id);


--
-- Name: ix_rbac_users_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rbac_users_company_id ON public.rbac_users USING btree (company_id);


--
-- Name: ix_rbac_users_email; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_rbac_users_email ON public.rbac_users USING btree (email);


--
-- Name: ix_rbac_users_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rbac_users_tenant_id ON public.rbac_users USING btree (tenant_id);


--
-- Name: ix_recon_adjustments_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recon_adjustments_workspace_id ON public.recon_adjustments USING btree (workspace_id);


--
-- Name: ix_recon_audit_trail_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recon_audit_trail_workspace_id ON public.recon_audit_trail USING btree (workspace_id);


--
-- Name: ix_recon_exceptions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recon_exceptions_workspace_id ON public.recon_exceptions USING btree (workspace_id);


--
-- Name: ix_recon_workspaces_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recon_workspaces_tenant_id ON public.recon_workspaces USING btree (tenant_id);


--
-- Name: ix_reconciliation_results_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_reconciliation_results_company_id ON public.reconciliation_results USING btree (company_id);


--
-- Name: ix_reconciliation_results_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_reconciliation_results_id ON public.reconciliation_results USING btree (id);


--
-- Name: ix_reconciliation_results_tax_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_reconciliation_results_tax_period ON public.reconciliation_results USING btree (tax_period);


--
-- Name: ix_reconciliation_results_vat_return_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_reconciliation_results_vat_return_id ON public.reconciliation_results USING btree (vat_return_id);


--
-- Name: ix_reconciliation_signoffs_client_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_reconciliation_signoffs_client_id ON public.reconciliation_signoffs USING btree (client_id);


--
-- Name: ix_rera_bookings_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_bookings_project_id ON public.rera_bookings USING btree (project_id);


--
-- Name: ix_rera_bookings_spa_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_bookings_spa_id ON public.rera_bookings USING btree (spa_id);


--
-- Name: ix_rera_escrow_transactions_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_escrow_transactions_project_id ON public.rera_escrow_transactions USING btree (project_id);


--
-- Name: ix_rera_payments_booking_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_payments_booking_id ON public.rera_payments USING btree (booking_id);


--
-- Name: ix_rera_payments_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_payments_project_id ON public.rera_payments USING btree (project_id);


--
-- Name: ix_rera_projects_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_projects_workspace_id ON public.rera_projects USING btree (workspace_id);


--
-- Name: ix_rera_qpr_records_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_qpr_records_project_id ON public.rera_qpr_records USING btree (project_id);


--
-- Name: ix_rera_risk_flags_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_risk_flags_project_id ON public.rera_risk_flags USING btree (project_id);


--
-- Name: ix_rera_webhook_events_spa_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_webhook_events_spa_id ON public.rera_webhook_events USING btree (spa_id);


--
-- Name: ix_rera_webhook_events_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rera_webhook_events_workspace_id ON public.rera_webhook_events USING btree (workspace_id);


--
-- Name: ix_rev_rec_leakage_snapshots_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rev_rec_leakage_snapshots_company_id ON public.rev_rec_leakage_snapshots USING btree (company_id);


--
-- Name: ix_rev_rec_leakage_snapshots_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rev_rec_leakage_snapshots_period ON public.rev_rec_leakage_snapshots USING btree (period);


--
-- Name: ix_rev_rec_leakage_snapshots_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rev_rec_leakage_snapshots_workspace_id ON public.rev_rec_leakage_snapshots USING btree (workspace_id);


--
-- Name: ix_risk_flags_severity; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_risk_flags_severity ON public.risk_flags USING btree (severity);


--
-- Name: ix_risk_flags_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_risk_flags_tenant_id ON public.risk_flags USING btree (tenant_id);


--
-- Name: ix_risk_flags_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_risk_flags_trial_balance_id ON public.risk_flags USING btree (trial_balance_id);


--
-- Name: ix_scoring_results_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_scoring_results_company_id ON public.scoring_results USING btree (company_id);


--
-- Name: ix_statement_commentaries_commentary_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_statement_commentaries_commentary_type ON public.statement_commentaries USING btree (commentary_type);


--
-- Name: ix_statement_commentaries_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_statement_commentaries_tenant_id ON public.statement_commentaries USING btree (tenant_id);


--
-- Name: ix_statement_commentaries_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_statement_commentaries_trial_balance_id ON public.statement_commentaries USING btree (trial_balance_id);


--
-- Name: ix_statement_line_items_statement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_statement_line_items_statement_id ON public.statement_line_items USING btree (statement_id);


--
-- Name: ix_subledger_transactions_match_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_subledger_transactions_match_id ON public.subledger_transactions USING btree (match_id);


--
-- Name: ix_subledger_transactions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_subledger_transactions_workspace_id ON public.subledger_transactions USING btree (workspace_id);


--
-- Name: ix_tally_sync_logs_connection_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tally_sync_logs_connection_id ON public.tally_sync_logs USING btree (connection_id);


--
-- Name: ix_tally_sync_logs_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tally_sync_logs_tenant_id ON public.tally_sync_logs USING btree (tenant_id);


--
-- Name: ix_tally_sync_logs_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_tally_sync_logs_trial_balance_id ON public.tally_sync_logs USING btree (trial_balance_id);


--
-- Name: ix_transaction_categories_transaction_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_categories_transaction_id ON public.transaction_categories USING btree (transaction_id);


--
-- Name: ix_transactions_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_company_id ON public.transactions USING btree (company_id);


--
-- Name: ix_transactions_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_date ON public.transactions USING btree (date);


--
-- Name: ix_transactions_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_id ON public.transactions USING btree (id);


--
-- Name: ix_transactions_source_invoice_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_source_invoice_id ON public.transactions USING btree (source_invoice_id);


--
-- Name: ix_trial_balance_lines_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_trial_balance_lines_tenant_id ON public.trial_balance_lines USING btree (tenant_id);


--
-- Name: ix_trial_balance_lines_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_trial_balance_lines_trial_balance_id ON public.trial_balance_lines USING btree (trial_balance_id);


--
-- Name: ix_trial_balances_prior_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_trial_balances_prior_trial_balance_id ON public.trial_balances USING btree (prior_trial_balance_id);


--
-- Name: ix_trial_balances_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_trial_balances_tenant_id ON public.trial_balances USING btree (tenant_id);


--
-- Name: ix_uae_account_classifications_account_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_account_classifications_account_code ON public.uae_account_classifications USING btree (account_code);


--
-- Name: ix_uae_account_classifications_account_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_account_classifications_account_id ON public.uae_account_classifications USING btree (account_id);


--
-- Name: ix_uae_account_classifications_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_account_classifications_company_id ON public.uae_account_classifications USING btree (company_id);


--
-- Name: ix_uae_account_classifications_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_account_classifications_workspace_id ON public.uae_account_classifications USING btree (workspace_id);


--
-- Name: ix_uae_accounts_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_accounts_company_id ON public.uae_accounts USING btree (company_id);


--
-- Name: ix_uae_accounts_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_accounts_tenant_id ON public.uae_accounts USING btree (tenant_id);


--
-- Name: ix_uae_accruals_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_accruals_tenant_id ON public.uae_accruals USING btree (tenant_id);


--
-- Name: ix_uae_bank_accounts_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_bank_accounts_company_id ON public.uae_bank_accounts USING btree (company_id);


--
-- Name: ix_uae_bank_accounts_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_bank_accounts_tenant_id ON public.uae_bank_accounts USING btree (tenant_id);


--
-- Name: ix_uae_bank_statements_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_bank_statements_tenant_id ON public.uae_bank_statements USING btree (tenant_id);


--
-- Name: ix_uae_company_profiles_parent_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_company_profiles_parent_company_id ON public.uae_company_profiles USING btree (parent_company_id);


--
-- Name: ix_uae_company_profiles_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_company_profiles_workspace_id ON public.uae_company_profiles USING btree (workspace_id);


--
-- Name: ix_uae_connected_accounts_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_connected_accounts_tenant_id ON public.uae_connected_accounts USING btree (tenant_id);


--
-- Name: ix_uae_credit_notes_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_credit_notes_company_id ON public.uae_credit_notes USING btree (company_id);


--
-- Name: ix_uae_credit_notes_parent_invoice_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_credit_notes_parent_invoice_id ON public.uae_credit_notes USING btree (parent_invoice_id);


--
-- Name: ix_uae_credit_notes_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_credit_notes_tenant_id ON public.uae_credit_notes USING btree (tenant_id);


--
-- Name: ix_uae_customers_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_customers_tenant_id ON public.uae_customers USING btree (tenant_id);


--
-- Name: ix_uae_fixed_assets_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_fixed_assets_company_id ON public.uae_fixed_assets USING btree (company_id);


--
-- Name: ix_uae_fixed_assets_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_fixed_assets_tenant_id ON public.uae_fixed_assets USING btree (tenant_id);


--
-- Name: ix_uae_journal_entries_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_journal_entries_company_id ON public.uae_journal_entries USING btree (company_id);


--
-- Name: ix_uae_journal_entries_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_journal_entries_tenant_id ON public.uae_journal_entries USING btree (tenant_id);


--
-- Name: ix_uae_period_closes_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_period_closes_tenant_id ON public.uae_period_closes USING btree (tenant_id);


--
-- Name: ix_uae_purchase_invoices_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_purchase_invoices_company_id ON public.uae_purchase_invoices USING btree (company_id);


--
-- Name: ix_uae_purchase_invoices_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_purchase_invoices_tenant_id ON public.uae_purchase_invoices USING btree (tenant_id);


--
-- Name: ix_uae_purchase_invoices_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_purchase_invoices_workspace_id ON public.uae_purchase_invoices USING btree (workspace_id);


--
-- Name: ix_uae_recurring_invoices_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_recurring_invoices_company_id ON public.uae_recurring_invoices USING btree (company_id);


--
-- Name: ix_uae_recurring_invoices_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_recurring_invoices_tenant_id ON public.uae_recurring_invoices USING btree (tenant_id);


--
-- Name: ix_uae_sales_invoices_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_sales_invoices_company_id ON public.uae_sales_invoices USING btree (company_id);


--
-- Name: ix_uae_sales_invoices_recurring_template_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_sales_invoices_recurring_template_id ON public.uae_sales_invoices USING btree (recurring_template_id);


--
-- Name: ix_uae_sales_invoices_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_sales_invoices_tenant_id ON public.uae_sales_invoices USING btree (tenant_id);


--
-- Name: ix_uae_trial_balance_lines_trial_balance_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_trial_balance_lines_trial_balance_id ON public.uae_trial_balance_lines USING btree (trial_balance_id);


--
-- Name: ix_uae_trial_balances_connected_account_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_trial_balances_connected_account_id ON public.uae_trial_balances USING btree (connected_account_id);


--
-- Name: ix_uae_trial_balances_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_trial_balances_tenant_id ON public.uae_trial_balances USING btree (tenant_id);


--
-- Name: ix_uae_vendors_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_vendors_tenant_id ON public.uae_vendors USING btree (tenant_id);


--
-- Name: ix_uae_vendors_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uae_vendors_workspace_id ON public.uae_vendors USING btree (workspace_id);


--
-- Name: ix_user_companies_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_companies_company_id ON public.user_companies USING btree (company_id);


--
-- Name: ix_user_companies_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_companies_id ON public.user_companies USING btree (id);


--
-- Name: ix_user_companies_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_user_companies_user_id ON public.user_companies USING btree (user_id);


--
-- Name: ix_users_email; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_users_email ON public.users USING btree (email);


--
-- Name: ix_users_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_users_id ON public.users USING btree (id);


--
-- Name: ix_vat_return_entries_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vat_return_entries_company_id ON public.vat_return_entries USING btree (company_id);


--
-- Name: ix_vat_return_entries_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vat_return_entries_tenant_id ON public.vat_return_entries USING btree (tenant_id);


--
-- Name: ix_vat_returns_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vat_returns_company_id ON public.vat_returns USING btree (company_id);


--
-- Name: ix_vat_returns_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vat_returns_id ON public.vat_returns USING btree (id);


--
-- Name: ix_vendors_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vendors_company_id ON public.vendors USING btree (company_id);


--
-- Name: ix_vendors_tenant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_vendors_tenant_id ON public.vendors USING btree (tenant_id);


--
-- Name: ix_workspace_audit_log_action; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_audit_log_action ON public.workspace_audit_log USING btree (action);


--
-- Name: ix_workspace_audit_log_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_audit_log_company_id ON public.workspace_audit_log USING btree (company_id);


--
-- Name: ix_workspace_audit_log_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_audit_log_created_at ON public.workspace_audit_log USING btree (created_at);


--
-- Name: ix_workspace_audit_log_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_audit_log_workspace_id ON public.workspace_audit_log USING btree (workspace_id);


--
-- Name: ix_workspace_members_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_members_user_id ON public.workspace_members USING btree (user_id);


--
-- Name: ix_workspace_members_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_members_workspace_id ON public.workspace_members USING btree (workspace_id);


--
-- Name: ix_workspace_notifications_company_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_notifications_company_id ON public.workspace_notifications USING btree (company_id);


--
-- Name: ix_workspace_notifications_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_notifications_workspace_id ON public.workspace_notifications USING btree (workspace_id);


--
-- Name: ix_workspace_user_roles_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_user_roles_user_id ON public.workspace_user_roles USING btree (user_id);


--
-- Name: ix_workspace_user_roles_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_user_roles_workspace_id ON public.workspace_user_roles USING btree (workspace_id);


--
-- Name: accounting_controls accounting_controls_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_controls
    ADD CONSTRAINT accounting_controls_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.uae_company_profiles(id);


--
-- Name: accounting_controls accounting_controls_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_controls
    ADD CONSTRAINT accounting_controls_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: accounting_messages accounting_messages_conversation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_messages
    ADD CONSTRAINT accounting_messages_conversation_id_fkey FOREIGN KEY (conversation_id) REFERENCES public.accounting_conversations(id) ON DELETE CASCADE;


--
-- Name: accounting_periods accounting_periods_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_periods
    ADD CONSTRAINT accounting_periods_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.uae_company_profiles(id);


--
-- Name: accounting_periods accounting_periods_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.accounting_periods
    ADD CONSTRAINT accounting_periods_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: agent_human_reviews agent_human_reviews_agent_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_human_reviews
    ADD CONSTRAINT agent_human_reviews_agent_run_id_fkey FOREIGN KEY (agent_run_id) REFERENCES public.agent_runs(id);


--
-- Name: agent_run_logs agent_run_logs_agent_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_run_logs
    ADD CONSTRAINT agent_run_logs_agent_run_id_fkey FOREIGN KEY (agent_run_id) REFERENCES public.agent_runs(id);


--
-- Name: agent_runs agent_runs_prior_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs
    ADD CONSTRAINT agent_runs_prior_trial_balance_id_fkey FOREIGN KEY (prior_trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: agent_runs agent_runs_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs
    ADD CONSTRAINT agent_runs_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: agent_validation agent_validation_agent_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_validation
    ADD CONSTRAINT agent_validation_agent_run_id_fkey FOREIGN KEY (agent_run_id) REFERENCES public.agent_runs(id);


--
-- Name: ai_cfo_approval_requests ai_cfo_approval_requests_finding_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_approval_requests
    ADD CONSTRAINT ai_cfo_approval_requests_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES public.ai_cfo_findings(id) ON DELETE SET NULL;


--
-- Name: ai_cfo_approval_requests ai_cfo_approval_requests_investigation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_approval_requests
    ADD CONSTRAINT ai_cfo_approval_requests_investigation_id_fkey FOREIGN KEY (investigation_id) REFERENCES public.ai_cfo_investigations(id) ON DELETE SET NULL;


--
-- Name: ai_cfo_investigations ai_cfo_investigations_finding_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_investigations
    ADD CONSTRAINT ai_cfo_investigations_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES public.ai_cfo_findings(id) ON DELETE SET NULL;


--
-- Name: ai_cfo_tool_calls ai_cfo_tool_calls_investigation_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_cfo_tool_calls
    ADD CONSTRAINT ai_cfo_tool_calls_investigation_id_fkey FOREIGN KEY (investigation_id) REFERENCES public.ai_cfo_investigations(id) ON DELETE CASCADE;


--
-- Name: ai_close_exceptions ai_close_exceptions_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_exceptions
    ADD CONSTRAINT ai_close_exceptions_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.ai_close_runs(id) ON DELETE CASCADE;


--
-- Name: ai_close_exceptions ai_close_exceptions_task_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_exceptions
    ADD CONSTRAINT ai_close_exceptions_task_id_fkey FOREIGN KEY (task_id) REFERENCES public.ai_close_tasks(id) ON DELETE CASCADE;


--
-- Name: ai_close_journal_proposals ai_close_journal_proposals_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_journal_proposals
    ADD CONSTRAINT ai_close_journal_proposals_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.ai_close_runs(id) ON DELETE CASCADE;


--
-- Name: ai_close_journal_proposals ai_close_journal_proposals_task_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_journal_proposals
    ADD CONSTRAINT ai_close_journal_proposals_task_id_fkey FOREIGN KEY (task_id) REFERENCES public.ai_close_tasks(id) ON DELETE SET NULL;


--
-- Name: ai_close_tasks ai_close_tasks_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_close_tasks
    ADD CONSTRAINT ai_close_tasks_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.ai_close_runs(id) ON DELETE CASCADE;


--
-- Name: ap_invoice_line_items ap_invoice_line_items_invoice_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_invoice_line_items
    ADD CONSTRAINT ap_invoice_line_items_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES public.ap_invoices(id) ON DELETE CASCADE;


--
-- Name: ap_payment_run_items ap_payment_run_items_payment_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ap_payment_run_items
    ADD CONSTRAINT ap_payment_run_items_payment_run_id_fkey FOREIGN KEY (payment_run_id) REFERENCES public.ap_payment_runs(id) ON DELETE CASCADE;


--
-- Name: audit_caro_responses audit_caro_responses_clause_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_caro_responses
    ADD CONSTRAINT audit_caro_responses_clause_id_fkey FOREIGN KEY (clause_id) REFERENCES public.audit_caro_clauses(id);


--
-- Name: audit_caro_responses audit_caro_responses_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_caro_responses
    ADD CONSTRAINT audit_caro_responses_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.audit_engagements(id) ON DELETE CASCADE;


--
-- Name: audit_finding_due_date_revisions audit_finding_due_date_revisions_finding_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_finding_due_date_revisions
    ADD CONSTRAINT audit_finding_due_date_revisions_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES public.audit_findings(id) ON DELETE CASCADE;


--
-- Name: audit_finding_followups audit_finding_followups_finding_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_finding_followups
    ADD CONSTRAINT audit_finding_followups_finding_id_fkey FOREIGN KEY (finding_id) REFERENCES public.audit_findings(id) ON DELETE CASCADE;


--
-- Name: audit_findings audit_findings_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_findings
    ADD CONSTRAINT audit_findings_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.audit_engagements(id) ON DELETE SET NULL;


--
-- Name: audit_logs audit_logs_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id);


--
-- Name: audit_workpaper_evidence audit_workpaper_evidence_procedure_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_workpaper_evidence
    ADD CONSTRAINT audit_workpaper_evidence_procedure_id_fkey FOREIGN KEY (procedure_id) REFERENCES public.audit_workpaper_procedures(id) ON DELETE CASCADE;


--
-- Name: audit_workpaper_procedures audit_workpaper_procedures_engagement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_workpaper_procedures
    ADD CONSTRAINT audit_workpaper_procedures_engagement_id_fkey FOREIGN KEY (engagement_id) REFERENCES public.audit_engagements(id) ON DELETE CASCADE;


--
-- Name: bank_transactions bank_transactions_match_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_transactions
    ADD CONSTRAINT bank_transactions_match_id_fkey FOREIGN KEY (match_id) REFERENCES public.match_groups(id) ON DELETE SET NULL;


--
-- Name: bank_transactions bank_transactions_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_transactions
    ADD CONSTRAINT bank_transactions_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.recon_workspaces(id) ON DELETE CASCADE;


--
-- Name: board_packs board_packs_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.board_packs
    ADD CONSTRAINT board_packs_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: book_transactions book_transactions_match_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.book_transactions
    ADD CONSTRAINT book_transactions_match_id_fkey FOREIGN KEY (match_id) REFERENCES public.match_groups(id) ON DELETE SET NULL;


--
-- Name: book_transactions book_transactions_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.book_transactions
    ADD CONSTRAINT book_transactions_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.recon_workspaces(id) ON DELETE CASCADE;


--
-- Name: cfo_agent_alerts cfo_agent_alerts_cfo_agent_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_alerts
    ADD CONSTRAINT cfo_agent_alerts_cfo_agent_run_id_fkey FOREIGN KEY (cfo_agent_run_id) REFERENCES public.cfo_agent_runs(id);


--
-- Name: cfo_agent_logs cfo_agent_logs_cfo_agent_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_logs
    ADD CONSTRAINT cfo_agent_logs_cfo_agent_run_id_fkey FOREIGN KEY (cfo_agent_run_id) REFERENCES public.cfo_agent_runs(id);


--
-- Name: cfo_agent_outputs cfo_agent_outputs_cfo_agent_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cfo_agent_outputs
    ADD CONSTRAINT cfo_agent_outputs_cfo_agent_run_id_fkey FOREIGN KEY (cfo_agent_run_id) REFERENCES public.cfo_agent_runs(id);


--
-- Name: compliance_checks compliance_checks_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.compliance_checks
    ADD CONSTRAINT compliance_checks_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: ct_bridge_results ct_bridge_results_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ct_bridge_results
    ADD CONSTRAINT ct_bridge_results_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: ct_returns ct_returns_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ct_returns
    ADD CONSTRAINT ct_returns_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);


--
-- Name: disclosure_notes disclosure_notes_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.disclosure_notes
    ADD CONSTRAINT disclosure_notes_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: disclosure_sections disclosure_sections_note_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.disclosure_sections
    ADD CONSTRAINT disclosure_sections_note_id_fkey FOREIGN KEY (note_id) REFERENCES public.disclosure_notes(id) ON DELETE CASCADE;


--
-- Name: einvoicing_assessments einvoicing_assessments_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.einvoicing_assessments
    ADD CONSTRAINT einvoicing_assessments_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);


--
-- Name: financial_reports financial_reports_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.financial_reports
    ADD CONSTRAINT financial_reports_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id);


--
-- Name: workspace_user_roles fk_wur_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_user_roles
    ADD CONSTRAINT fk_wur_user FOREIGN KEY (user_id) REFERENCES public.rbac_users(id);


--
-- Name: workspace_user_roles fk_wur_workspace; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_user_roles
    ADD CONSTRAINT fk_wur_workspace FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: fpa_master_data fpa_master_data_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fpa_master_data
    ADD CONSTRAINT fpa_master_data_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.ap_companies(id);


--
-- Name: fta_submission_log fta_submission_log_vat_return_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fta_submission_log
    ADD CONSTRAINT fta_submission_log_vat_return_id_fkey FOREIGN KEY (vat_return_id) REFERENCES public.vat_returns(id);


--
-- Name: generated_statements generated_statements_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.generated_statements
    ADD CONSTRAINT generated_statements_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: gl_mappings gl_mappings_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_mappings
    ADD CONSTRAINT gl_mappings_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: gl_mappings gl_mappings_trial_balance_line_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gl_mappings
    ADD CONSTRAINT gl_mappings_trial_balance_line_id_fkey FOREIGN KEY (trial_balance_line_id) REFERENCES public.trial_balance_lines(id);


--
-- Name: group_entity_ownership group_entity_ownership_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_entity_ownership
    ADD CONSTRAINT group_entity_ownership_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.uae_company_profiles(id);


--
-- Name: group_entity_ownership group_entity_ownership_owner_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_entity_ownership
    ADD CONSTRAINT group_entity_ownership_owner_company_id_fkey FOREIGN KEY (owner_company_id) REFERENCES public.uae_company_profiles(id);


--
-- Name: group_entity_ownership group_entity_ownership_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_entity_ownership
    ADD CONSTRAINT group_entity_ownership_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: group_financial_snapshots group_financial_snapshots_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_financial_snapshots
    ADD CONSTRAINT group_financial_snapshots_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: group_intercompany_matches group_intercompany_matches_snapshot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_intercompany_matches
    ADD CONSTRAINT group_intercompany_matches_snapshot_id_fkey FOREIGN KEY (snapshot_id) REFERENCES public.group_financial_snapshots(id);


--
-- Name: group_intercompany_matches group_intercompany_matches_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.group_intercompany_matches
    ADD CONSTRAINT group_intercompany_matches_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: gulftax_audit_logs gulftax_audit_logs_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gulftax_audit_logs
    ADD CONSTRAINT gulftax_audit_logs_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);


--
-- Name: gulftax_invoices gulftax_invoices_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gulftax_invoices
    ADD CONSTRAINT gulftax_invoices_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);


--
-- Name: ic_reference_sequences ic_reference_sequences_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ic_reference_sequences
    ADD CONSTRAINT ic_reference_sequences_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: ifrs9_assets ifrs9_assets_portfolio_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs9_assets
    ADD CONSTRAINT ifrs9_assets_portfolio_id_fkey FOREIGN KEY (portfolio_id) REFERENCES public.ifrs9_portfolios(id);


--
-- Name: ifrs_links_legacy ifrs_links_legacy_ifrs_line_item_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_links_legacy
    ADD CONSTRAINT ifrs_links_legacy_ifrs_line_item_id_fkey FOREIGN KEY (ifrs_line_item_id) REFERENCES public.ifrs_line_items_legacy(id);


--
-- Name: ifrs_links ifrs_links_statement_line_item_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_links
    ADD CONSTRAINT ifrs_links_statement_line_item_id_fkey FOREIGN KEY (statement_line_item_id) REFERENCES public.statement_line_items(id);


--
-- Name: ifrs_links ifrs_links_trial_balance_line_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ifrs_links
    ADD CONSTRAINT ifrs_links_trial_balance_line_id_fkey FOREIGN KEY (trial_balance_line_id) REFERENCES public.trial_balance_lines(id);


--
-- Name: india_journal_lines india_journal_lines_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_journal_lines
    ADD CONSTRAINT india_journal_lines_entry_id_fkey FOREIGN KEY (entry_id) REFERENCES public.india_journal_entries(id);


--
-- Name: india_payroll_runs india_payroll_runs_journal_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_payroll_runs
    ADD CONSTRAINT india_payroll_runs_journal_entry_id_fkey FOREIGN KEY (journal_entry_id) REFERENCES public.india_journal_entries(id);


--
-- Name: india_payslips india_payslips_employee_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_payslips
    ADD CONSTRAINT india_payslips_employee_id_fkey FOREIGN KEY (employee_id) REFERENCES public.india_employees(id);


--
-- Name: india_payslips india_payslips_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_payslips
    ADD CONSTRAINT india_payslips_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.india_payroll_runs(id);


--
-- Name: india_purchase_invoice_lines india_purchase_invoice_lines_invoice_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_purchase_invoice_lines
    ADD CONSTRAINT india_purchase_invoice_lines_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES public.india_purchase_invoices(id);


--
-- Name: india_purchase_invoices india_purchase_invoices_journal_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_purchase_invoices
    ADD CONSTRAINT india_purchase_invoices_journal_entry_id_fkey FOREIGN KEY (journal_entry_id) REFERENCES public.india_journal_entries(id);


--
-- Name: india_purchase_invoices india_purchase_invoices_vendor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_purchase_invoices
    ADD CONSTRAINT india_purchase_invoices_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES public.india_vendors(id);


--
-- Name: india_sales_invoice_lines india_sales_invoice_lines_invoice_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_sales_invoice_lines
    ADD CONSTRAINT india_sales_invoice_lines_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES public.india_sales_invoices(id);


--
-- Name: india_sales_invoices india_sales_invoices_customer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_sales_invoices
    ADD CONSTRAINT india_sales_invoices_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.india_customers(id);


--
-- Name: india_sales_invoices india_sales_invoices_journal_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_sales_invoices
    ADD CONSTRAINT india_sales_invoices_journal_entry_id_fkey FOREIGN KEY (journal_entry_id) REFERENCES public.india_journal_entries(id);


--
-- Name: india_tds_certificates india_tds_certificates_vendor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_tds_certificates
    ADD CONSTRAINT india_tds_certificates_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES public.india_vendors(id);


--
-- Name: india_tds_entries india_tds_entries_journal_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_tds_entries
    ADD CONSTRAINT india_tds_entries_journal_entry_id_fkey FOREIGN KEY (journal_entry_id) REFERENCES public.india_journal_entries(id);


--
-- Name: india_tds_entries india_tds_entries_vendor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.india_tds_entries
    ADD CONSTRAINT india_tds_entries_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES public.india_vendors(id);


--
-- Name: investment_valuations investment_valuations_holding_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.investment_valuations
    ADD CONSTRAINT investment_valuations_holding_id_fkey FOREIGN KEY (holding_id) REFERENCES public.investment_holdings(id) ON DELETE CASCADE;


--
-- Name: journal_entries journal_entries_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.journal_entries
    ADD CONSTRAINT journal_entries_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id);


--
-- Name: journal_entry_feedback journal_entry_feedback_client_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.journal_entry_feedback
    ADD CONSTRAINT journal_entry_feedback_client_id_fkey FOREIGN KEY (client_id) REFERENCES public.client_profiles(client_id);


--
-- Name: learning_events learning_events_client_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_events
    ADD CONSTRAINT learning_events_client_id_fkey FOREIGN KEY (client_id) REFERENCES public.client_profiles(client_id);


--
-- Name: learning_events learning_events_triggered_by_feedback_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.learning_events
    ADD CONSTRAINT learning_events_triggered_by_feedback_id_fkey FOREIGN KEY (triggered_by_feedback_id) REFERENCES public.journal_entry_feedback(id);


--
-- Name: match_groups match_groups_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.match_groups
    ADD CONSTRAINT match_groups_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.recon_workspaces(id) ON DELETE CASCADE;


--
-- Name: missing_receipts missing_receipts_transaction_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.missing_receipts
    ADD CONSTRAINT missing_receipts_transaction_id_fkey FOREIGN KEY (transaction_id) REFERENCES public.bookkeeping_transactions(id) ON DELETE CASCADE;


--
-- Name: rbac_audit_log rbac_audit_log_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rbac_audit_log
    ADD CONSTRAINT rbac_audit_log_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.rbac_users(id);


--
-- Name: rbac_users rbac_users_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rbac_users
    ADD CONSTRAINT rbac_users_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.rbac_companies(id);


--
-- Name: recon_adjustments recon_adjustments_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_adjustments
    ADD CONSTRAINT recon_adjustments_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.recon_workspaces(id) ON DELETE CASCADE;


--
-- Name: recon_audit_trail recon_audit_trail_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_audit_trail
    ADD CONSTRAINT recon_audit_trail_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.recon_workspaces(id) ON DELETE CASCADE;


--
-- Name: recon_exceptions recon_exceptions_bank_txn_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_exceptions
    ADD CONSTRAINT recon_exceptions_bank_txn_id_fkey FOREIGN KEY (bank_txn_id) REFERENCES public.bank_transactions(id) ON DELETE SET NULL;


--
-- Name: recon_exceptions recon_exceptions_book_txn_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_exceptions
    ADD CONSTRAINT recon_exceptions_book_txn_id_fkey FOREIGN KEY (book_txn_id) REFERENCES public.book_transactions(id) ON DELETE SET NULL;


--
-- Name: recon_exceptions recon_exceptions_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recon_exceptions
    ADD CONSTRAINT recon_exceptions_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.recon_workspaces(id) ON DELETE CASCADE;


--
-- Name: reconciliation_results reconciliation_results_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reconciliation_results
    ADD CONSTRAINT reconciliation_results_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);


--
-- Name: reconciliation_results reconciliation_results_vat_return_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reconciliation_results
    ADD CONSTRAINT reconciliation_results_vat_return_id_fkey FOREIGN KEY (vat_return_id) REFERENCES public.vat_returns(id);


--
-- Name: rera_bookings rera_bookings_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_bookings
    ADD CONSTRAINT rera_bookings_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.rera_projects(id);


--
-- Name: rera_escrow_transactions rera_escrow_transactions_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_escrow_transactions
    ADD CONSTRAINT rera_escrow_transactions_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.rera_projects(id);


--
-- Name: rera_escrow_transactions rera_escrow_transactions_source_payment_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_escrow_transactions
    ADD CONSTRAINT rera_escrow_transactions_source_payment_id_fkey FOREIGN KEY (source_payment_id) REFERENCES public.rera_payments(id);


--
-- Name: rera_payments rera_payments_booking_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_payments
    ADD CONSTRAINT rera_payments_booking_id_fkey FOREIGN KEY (booking_id) REFERENCES public.rera_bookings(id);


--
-- Name: rera_payments rera_payments_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_payments
    ADD CONSTRAINT rera_payments_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.rera_projects(id);


--
-- Name: rera_projects rera_projects_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_projects
    ADD CONSTRAINT rera_projects_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: rera_qpr_records rera_qpr_records_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_qpr_records
    ADD CONSTRAINT rera_qpr_records_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.rera_projects(id);


--
-- Name: rera_risk_flags rera_risk_flags_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_risk_flags
    ADD CONSTRAINT rera_risk_flags_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.rera_projects(id);


--
-- Name: rera_webhook_events rera_webhook_events_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rera_webhook_events
    ADD CONSTRAINT rera_webhook_events_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: risk_flags risk_flags_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.risk_flags
    ADD CONSTRAINT risk_flags_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: statement_commentaries statement_commentaries_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.statement_commentaries
    ADD CONSTRAINT statement_commentaries_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: statement_line_items statement_line_items_statement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.statement_line_items
    ADD CONSTRAINT statement_line_items_statement_id_fkey FOREIGN KEY (statement_id) REFERENCES public.generated_statements(id);


--
-- Name: subledger_transactions subledger_transactions_match_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subledger_transactions
    ADD CONSTRAINT subledger_transactions_match_id_fkey FOREIGN KEY (match_id) REFERENCES public.match_groups(id) ON DELETE SET NULL;


--
-- Name: subledger_transactions subledger_transactions_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subledger_transactions
    ADD CONSTRAINT subledger_transactions_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.recon_workspaces(id) ON DELETE CASCADE;


--
-- Name: tally_sync_logs tally_sync_logs_connection_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tally_sync_logs
    ADD CONSTRAINT tally_sync_logs_connection_id_fkey FOREIGN KEY (connection_id) REFERENCES public.erp_connections(id);


--
-- Name: tally_sync_logs tally_sync_logs_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.tally_sync_logs
    ADD CONSTRAINT tally_sync_logs_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: transaction_categories transaction_categories_transaction_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_categories
    ADD CONSTRAINT transaction_categories_transaction_id_fkey FOREIGN KEY (transaction_id) REFERENCES public.bookkeeping_transactions(id) ON DELETE CASCADE;


--
-- Name: transactions transactions_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);


--
-- Name: transactions transactions_source_invoice_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_source_invoice_id_fkey FOREIGN KEY (source_invoice_id) REFERENCES public.gulftax_invoices(id);


--
-- Name: trial_balance_lines trial_balance_lines_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.trial_balance_lines
    ADD CONSTRAINT trial_balance_lines_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.trial_balances(id);


--
-- Name: uae_accounts uae_accounts_parent_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_accounts
    ADD CONSTRAINT uae_accounts_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES public.uae_accounts(id);


--
-- Name: uae_accruals uae_accruals_journal_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_accruals
    ADD CONSTRAINT uae_accruals_journal_entry_id_fkey FOREIGN KEY (journal_entry_id) REFERENCES public.uae_journal_entries(id);


--
-- Name: uae_accruals uae_accruals_reversal_journal_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_accruals
    ADD CONSTRAINT uae_accruals_reversal_journal_id_fkey FOREIGN KEY (reversal_journal_id) REFERENCES public.uae_journal_entries(id);


--
-- Name: uae_bank_accounts uae_bank_accounts_gl_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_bank_accounts
    ADD CONSTRAINT uae_bank_accounts_gl_account_id_fkey FOREIGN KEY (gl_account_id) REFERENCES public.uae_accounts(id);


--
-- Name: uae_bank_statement_lines uae_bank_statement_lines_matched_journal_line_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_bank_statement_lines
    ADD CONSTRAINT uae_bank_statement_lines_matched_journal_line_id_fkey FOREIGN KEY (matched_journal_line_id) REFERENCES public.uae_journal_lines(id);


--
-- Name: uae_bank_statement_lines uae_bank_statement_lines_statement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_bank_statement_lines
    ADD CONSTRAINT uae_bank_statement_lines_statement_id_fkey FOREIGN KEY (statement_id) REFERENCES public.uae_bank_statements(id);


--
-- Name: uae_bank_statements uae_bank_statements_bank_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_bank_statements
    ADD CONSTRAINT uae_bank_statements_bank_account_id_fkey FOREIGN KEY (bank_account_id) REFERENCES public.uae_bank_accounts(id);


--
-- Name: uae_company_profiles uae_company_profiles_parent_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_company_profiles
    ADD CONSTRAINT uae_company_profiles_parent_company_id_fkey FOREIGN KEY (parent_company_id) REFERENCES public.uae_company_profiles(id);


--
-- Name: uae_company_profiles uae_company_profiles_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_company_profiles
    ADD CONSTRAINT uae_company_profiles_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: uae_credit_notes uae_credit_notes_customer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_credit_notes
    ADD CONSTRAINT uae_credit_notes_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.uae_customers(id);


--
-- Name: uae_credit_notes uae_credit_notes_parent_invoice_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_credit_notes
    ADD CONSTRAINT uae_credit_notes_parent_invoice_id_fkey FOREIGN KEY (parent_invoice_id) REFERENCES public.uae_sales_invoices(id);


--
-- Name: uae_fixed_assets uae_fixed_assets_gl_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_fixed_assets
    ADD CONSTRAINT uae_fixed_assets_gl_account_id_fkey FOREIGN KEY (gl_account_id) REFERENCES public.uae_accounts(id);


--
-- Name: uae_journal_lines uae_journal_lines_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_journal_lines
    ADD CONSTRAINT uae_journal_lines_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.uae_accounts(id);


--
-- Name: uae_journal_lines uae_journal_lines_journal_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_journal_lines
    ADD CONSTRAINT uae_journal_lines_journal_entry_id_fkey FOREIGN KEY (journal_entry_id) REFERENCES public.uae_journal_entries(id);


--
-- Name: uae_purchase_invoice_lines uae_purchase_invoice_lines_invoice_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_purchase_invoice_lines
    ADD CONSTRAINT uae_purchase_invoice_lines_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES public.uae_purchase_invoices(id);


--
-- Name: uae_purchase_invoices uae_purchase_invoices_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_purchase_invoices
    ADD CONSTRAINT uae_purchase_invoices_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.ap_companies(id);


--
-- Name: uae_purchase_invoices uae_purchase_invoices_journal_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_purchase_invoices
    ADD CONSTRAINT uae_purchase_invoices_journal_entry_id_fkey FOREIGN KEY (journal_entry_id) REFERENCES public.uae_journal_entries(id);


--
-- Name: uae_purchase_invoices uae_purchase_invoices_vendor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_purchase_invoices
    ADD CONSTRAINT uae_purchase_invoices_vendor_id_fkey FOREIGN KEY (vendor_id) REFERENCES public.uae_vendors(id);


--
-- Name: uae_recurring_invoices uae_recurring_invoices_customer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_recurring_invoices
    ADD CONSTRAINT uae_recurring_invoices_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.uae_customers(id);


--
-- Name: uae_sales_invoice_lines uae_sales_invoice_lines_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_sales_invoice_lines
    ADD CONSTRAINT uae_sales_invoice_lines_account_id_fkey FOREIGN KEY (account_id) REFERENCES public.uae_accounts(id);


--
-- Name: uae_sales_invoice_lines uae_sales_invoice_lines_invoice_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_sales_invoice_lines
    ADD CONSTRAINT uae_sales_invoice_lines_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES public.uae_sales_invoices(id);


--
-- Name: uae_sales_invoices uae_sales_invoices_customer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_sales_invoices
    ADD CONSTRAINT uae_sales_invoices_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.uae_customers(id);


--
-- Name: uae_sales_invoices uae_sales_invoices_journal_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_sales_invoices
    ADD CONSTRAINT uae_sales_invoices_journal_entry_id_fkey FOREIGN KEY (journal_entry_id) REFERENCES public.uae_journal_entries(id);


--
-- Name: uae_sales_invoices uae_sales_invoices_recurring_template_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_sales_invoices
    ADD CONSTRAINT uae_sales_invoices_recurring_template_id_fkey FOREIGN KEY (recurring_template_id) REFERENCES public.uae_recurring_invoices(id);


--
-- Name: uae_trial_balance_lines uae_trial_balance_lines_trial_balance_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_trial_balance_lines
    ADD CONSTRAINT uae_trial_balance_lines_trial_balance_id_fkey FOREIGN KEY (trial_balance_id) REFERENCES public.uae_trial_balances(id);


--
-- Name: uae_trial_balances uae_trial_balances_connected_account_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uae_trial_balances
    ADD CONSTRAINT uae_trial_balances_connected_account_id_fkey FOREIGN KEY (connected_account_id) REFERENCES public.uae_connected_accounts(id);


--
-- Name: user_companies user_companies_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_companies
    ADD CONSTRAINT user_companies_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id) ON DELETE CASCADE;


--
-- Name: vat_returns vat_returns_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.vat_returns
    ADD CONSTRAINT vat_returns_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(id);


--
-- Name: workspace_members workspace_members_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_members
    ADD CONSTRAINT workspace_members_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.rbac_users(id);


--
-- Name: workspace_members workspace_members_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_members
    ADD CONSTRAINT workspace_members_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- Name: workspace_vat_settings workspace_vat_settings_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_vat_settings
    ADD CONSTRAINT workspace_vat_settings_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id);


--
-- PostgreSQL database dump complete
--

\unrestrict CGDAz5qjpCc1eIkbuyHRhmCVk2GUgJXIAYSmbPsqlzdZUUqscQDgqlM131frmKE

