--
-- PostgreSQL database dump
--

\restrict JSrF5PoWxp8phaeBkSScMYbdxVcJp9nNEglQlQA88TV8vmr1l3Vh5KXwxNhKgJd

-- Dumped from database version 16.16
-- Dumped by pg_dump version 16.16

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

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: account_holders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.account_holders (
    holder_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    person_id uuid NOT NULL,
    account_id uuid NOT NULL,
    ownership_type character varying(30) NOT NULL,
    verification_status character varying(30) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_account_holders_ownership_type CHECK (((ownership_type)::text = ANY ((ARRAY['primary'::character varying, 'joint'::character varying, 'unknown'::character varying])::text[]))),
    CONSTRAINT ck_account_holders_verification_status CHECK (((verification_status)::text = ANY ((ARRAY['verified'::character varying, 'auto_verified'::character varying, 'pending_review'::character varying, 'rejected'::character varying])::text[])))
);


--
-- Name: ai_call_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_call_logs (
    call_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    prompt_id character varying(64) NOT NULL,
    prompt_version character varying(40) NOT NULL,
    prompt_source character varying(20) NOT NULL,
    engine character varying(20) NOT NULL,
    model_name character varying(100),
    model_version character varying(100),
    status character varying(20) NOT NULL,
    error_code character varying(50),
    attempts integer NOT NULL,
    item_count integer,
    duration_ms integer NOT NULL,
    prompt_tokens integer NOT NULL,
    output_tokens integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid,
    CONSTRAINT ck_ai_call_logs_call_status CHECK (((status)::text = ANY ((ARRAY['ok'::character varying, 'invalid_response'::character varying, 'timeout'::character varying, 'unavailable'::character varying, 'error'::character varying, 'input_invalid'::character varying])::text[])))
);


--
-- Name: ai_model_settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ai_model_settings (
    setting_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    model_name character varying(100) NOT NULL,
    temperature numeric(3,2) NOT NULL,
    num_ctx integer NOT NULL,
    review_threshold numeric(3,2) NOT NULL,
    transfer_threshold numeric(3,2) NOT NULL,
    batch_size integer NOT NULL,
    max_concurrency integer NOT NULL,
    request_timeout_seconds integer NOT NULL,
    max_retries integer NOT NULL,
    chunk_size_lines integer NOT NULL,
    enable_cache boolean NOT NULL,
    updated_by uuid,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    prompt_engine character varying(20) DEFAULT 'json'::character varying NOT NULL,
    CONSTRAINT ck_ai_model_settings_batch_size CHECK (((batch_size >= 1) AND (batch_size <= 50))),
    CONSTRAINT ck_ai_model_settings_chunk_size CHECK (((chunk_size_lines >= 10) AND (chunk_size_lines <= 200))),
    CONSTRAINT ck_ai_model_settings_max_concurrency CHECK (((max_concurrency >= 1) AND (max_concurrency <= 8))),
    CONSTRAINT ck_ai_model_settings_prompt_engine CHECK (((prompt_engine)::text = ANY ((ARRAY['json'::character varying, 'legacy_text'::character varying])::text[]))),
    CONSTRAINT ck_ai_model_settings_review_threshold CHECK (((review_threshold >= (0)::numeric) AND (review_threshold <= (1)::numeric))),
    CONSTRAINT ck_ai_model_settings_temperature CHECK (((temperature >= (0)::numeric) AND (temperature <= (2)::numeric))),
    CONSTRAINT ck_ai_model_settings_transfer_threshold CHECK (((transfer_threshold >= (0)::numeric) AND (transfer_threshold <= (1)::numeric)))
);


--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: audit_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_logs (
    audit_id uuid NOT NULL,
    workspace_id uuid,
    user_id uuid,
    action character varying(100) NOT NULL,
    entity_type character varying(50),
    entity_id uuid,
    before_data jsonb,
    after_data jsonb,
    ip_address character varying(64),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid
);


--
-- Name: bank_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bank_accounts (
    account_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    bank_id uuid NOT NULL,
    account_number text,
    account_fingerprint character varying(128),
    account_last4 character varying(4),
    is_masked boolean NOT NULL,
    account_type character varying(50),
    customer_id character varying(100),
    branch_name character varying(255),
    ifsc_code character varying(20),
    currency character varying(3),
    verification_status character varying(30) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_bank_accounts_currency_iso CHECK (((currency IS NULL) OR ((currency)::text ~ '^[A-Z]{3}$'::text))),
    CONSTRAINT ck_bank_accounts_verification_status CHECK (((verification_status)::text = ANY ((ARRAY['verified'::character varying, 'auto_verified'::character varying, 'pending_review'::character varying, 'rejected'::character varying])::text[])))
);


--
-- Name: bank_statements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bank_statements (
    statement_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    file_id uuid NOT NULL,
    segment_index integer NOT NULL,
    segment_label character varying(255),
    statement_date date,
    start_date date,
    end_date date,
    currency character varying(3),
    opening_balance numeric(20,4),
    closing_balance numeric(20,4),
    total_transactions integer NOT NULL,
    new_transactions integer NOT NULL,
    duplicate_transactions integer NOT NULL,
    reconciliation_status character varying(20) NOT NULL,
    processing_status character varying(30) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_bank_statements_period_order CHECK (((end_date IS NULL) OR (start_date IS NULL) OR (end_date >= start_date))),
    CONSTRAINT ck_bank_statements_processing_status CHECK (((processing_status)::text = ANY ((ARRAY['finalized'::character varying, 'classifying'::character varying, 'completed'::character varying, 'duplicate'::character varying])::text[]))),
    CONSTRAINT ck_bank_statements_reconciliation_status CHECK (((reconciliation_status)::text = ANY ((ARRAY['balanced'::character varying, 'mismatch'::character varying, 'unknown'::character varying])::text[]))),
    CONSTRAINT ck_bank_statements_total_nonneg CHECK ((total_transactions >= 0))
);


--
-- Name: banks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.banks (
    bank_id uuid NOT NULL,
    bank_name character varying(255) NOT NULL,
    normalized_name character varying(255) NOT NULL,
    bank_code character varying(50),
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: case_members; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.case_members (
    case_id uuid NOT NULL,
    user_id uuid NOT NULL,
    added_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: case_number_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.case_number_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: cases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cases (
    case_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    case_number character varying(30) NOT NULL,
    name character varying(200) NOT NULL,
    description text,
    status character varying(20) NOT NULL,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_cases_status CHECK (((status)::text = ANY ((ARRAY['open'::character varying, 'closed'::character varying])::text[])))
);


--
-- Name: categories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.categories (
    category_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    category_name character varying(100) NOT NULL,
    description text,
    category_type character varying(30) NOT NULL,
    allowed_direction character varying(10) NOT NULL,
    is_active boolean NOT NULL,
    is_system boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_categories_allowed_direction CHECK (((allowed_direction)::text = ANY ((ARRAY['debit'::character varying, 'credit'::character varying, 'both'::character varying])::text[]))),
    CONSTRAINT ck_categories_category_type CHECK (((category_type)::text = ANY ((ARRAY['income'::character varying, 'expense'::character varying, 'liability'::character varying, 'business'::character varying, 'investment'::character varying, 'transfer'::character varying, 'cash'::character varying, 'refund'::character varying, 'neutral'::character varying])::text[])))
);


--
-- Name: category_suggestions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.category_suggestions (
    suggestion_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    suggested_category character varying(100) NOT NULL,
    suggested_subcategory character varying(100),
    category_type character varying(30),
    reason text,
    occurrences integer NOT NULL,
    example_transaction_id uuid,
    status character varying(20) NOT NULL,
    created_category_id uuid,
    reviewed_by uuid,
    reviewed_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_category_suggestions_status CHECK (((status)::text = ANY ((ARRAY['pending'::character varying, 'approved'::character varying, 'rejected'::character varying])::text[])))
);


--
-- Name: classification_cache; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.classification_cache (
    cache_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    cache_key character varying(128) NOT NULL,
    transaction_type character varying(20) NOT NULL,
    category_id uuid NOT NULL,
    subcategory_id uuid,
    merchant_name character varying(255),
    payment_channel character varying(50),
    confidence_score numeric(5,4) NOT NULL,
    source character varying(20) NOT NULL,
    hit_count integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_classification_cache_source CHECK (((source)::text = ANY ((ARRAY['ai_validated'::character varying, 'manual'::character varying])::text[])))
);


--
-- Name: extraction_staging; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.extraction_staging (
    staging_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    file_id uuid NOT NULL,
    segment_index integer NOT NULL,
    segment_label character varying(255),
    extraction_mode character varying(20) NOT NULL,
    status character varying(20) NOT NULL,
    structure jsonb,
    entities_encrypted text,
    statement_info jsonb,
    transactions jsonb,
    transaction_count integer NOT NULL,
    skipped_rows jsonb,
    validation_errors jsonb,
    warnings jsonb,
    statement_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    ai_provenance jsonb,
    relationship_suggestions jsonb,
    case_id uuid NOT NULL,
    CONSTRAINT ck_extraction_staging_mode CHECK (((extraction_mode)::text = ANY ((ARRAY['table'::character varying, 'text'::character varying])::text[]))),
    CONSTRAINT ck_extraction_staging_status CHECK (((status)::text = ANY ((ARRAY['extracted'::character varying, 'needs_review'::character varying, 'finalized'::character varying, 'rejected'::character varying, 'failed'::character varying])::text[])))
);


--
-- Name: manual_review_queue; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.manual_review_queue (
    review_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    review_type character varying(40) NOT NULL,
    entity_type character varying(40),
    entity_id uuid,
    file_id uuid,
    staging_id uuid,
    title character varying(255) NOT NULL,
    source_data jsonb,
    ai_result jsonb,
    priority integer NOT NULL,
    status character varying(20) NOT NULL,
    resolution jsonb,
    resolved_by uuid,
    resolved_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_manual_review_queue_review_type CHECK (((review_type)::text = ANY ((ARRAY['account_verification'::character varying, 'unidentified_account_holder'::character varying, 'unverified_account_ownership'::character varying, 'possible_duplicate_person'::character varying, 'missing_information'::character varying, 'extraction_error'::character varying, 'potential_duplicate'::character varying, 'low_confidence_classification'::character varying, 'category_suggestion'::character varying, 'uncertain_transfer'::character varying])::text[]))),
    CONSTRAINT ck_manual_review_queue_status CHECK (((status)::text = ANY ((ARRAY['pending'::character varying, 'approved'::character varying, 'rejected'::character varying, 'corrected'::character varying, 'dismissed'::character varying])::text[])))
);


--
-- Name: model_benchmarks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.model_benchmarks (
    benchmark_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    model_name character varying(100) NOT NULL,
    sample_size integer NOT NULL,
    category_accuracy numeric(5,4),
    avg_latency_ms integer,
    total_seconds numeric(10,2),
    model_memory_mb integer,
    details jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: personal_information; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.personal_information (
    person_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    full_name character varying(255),
    normalized_name character varying(255),
    pan_number text,
    pan_fingerprint character varying(128),
    date_of_birth date,
    address text,
    email character varying(255),
    mobile_number character varying(30),
    verification_status character varying(30) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_personal_information_verification_status CHECK (((verification_status)::text = ANY ((ARRAY['verified'::character varying, 'auto_verified'::character varying, 'pending_review'::character varying, 'rejected'::character varying])::text[])))
);


--
-- Name: processing_jobs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.processing_jobs (
    job_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    file_id uuid,
    statement_id uuid,
    job_type character varying(30) NOT NULL,
    celery_task_id character varying(155),
    total_records integer NOT NULL,
    processed_records integer NOT NULL,
    failed_records integer NOT NULL,
    job_status character varying(20) NOT NULL,
    progress_message text,
    error_message text,
    cancel_requested boolean NOT NULL,
    attempts integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    case_id uuid NOT NULL,
    CONSTRAINT ck_processing_jobs_counts_nonneg CHECK (((processed_records >= 0) AND (failed_records >= 0) AND (total_records >= 0))),
    CONSTRAINT ck_processing_jobs_job_status CHECK (((job_status)::text = ANY ((ARRAY['queued'::character varying, 'running'::character varying, 'completed'::character varying, 'partial'::character varying, 'failed'::character varying, 'cancelled'::character varying])::text[]))),
    CONSTRAINT ck_processing_jobs_job_type CHECK (((job_type)::text = ANY ((ARRAY['extraction'::character varying, 'classification'::character varying, 'transfer_detection'::character varying])::text[])))
);


--
-- Name: prompt_test_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.prompt_test_runs (
    run_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    prompt_id character varying(64) NOT NULL,
    prompt_version character varying(40) NOT NULL,
    is_draft boolean NOT NULL,
    model_name character varying(100),
    model_version character varying(100),
    input_data jsonb,
    expected_output jsonb,
    actual_output jsonb,
    raw_response text,
    schema_valid boolean NOT NULL,
    matches_expected boolean,
    comparison jsonb,
    error text,
    duration_ms integer,
    prompt_tokens integer,
    output_tokens integer,
    attempts integer,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: prompt_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.prompt_versions (
    version_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    prompt_id character varying(64) NOT NULL,
    version character varying(40) NOT NULL,
    base_version character varying(40) NOT NULL,
    content jsonb NOT NULL,
    is_active boolean NOT NULL,
    change_note text,
    created_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    activated_at timestamp with time zone
);


--
-- Name: subcategories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.subcategories (
    subcategory_id uuid NOT NULL,
    category_id uuid NOT NULL,
    subcategory_name character varying(100) NOT NULL,
    description text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: transaction_classifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transaction_classifications (
    classification_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    transaction_id uuid NOT NULL,
    category_id uuid NOT NULL,
    subcategory_id uuid,
    merchant_name character varying(255),
    confidence_score numeric(5,4) NOT NULL,
    classification_reason text NOT NULL,
    model_name character varying(100) NOT NULL,
    model_version character varying(100),
    prompt_version character varying(120) NOT NULL,
    classification_status character varying(30) NOT NULL,
    needs_review boolean NOT NULL,
    manually_verified boolean NOT NULL,
    is_current boolean NOT NULL,
    classified_by uuid,
    classified_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_transaction_classifications_classification_status CHECK (((classification_status)::text = ANY ((ARRAY['ai_classified'::character varying, 'cache_reused'::character varying, 'manual'::character varying, 'ai_needs_review'::character varying, 'fallback'::character varying])::text[]))),
    CONSTRAINT ck_transaction_classifications_confidence_range CHECK (((confidence_score >= (0)::numeric) AND (confidence_score <= (1)::numeric)))
);


--
-- Name: transaction_sources; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transaction_sources (
    source_id uuid NOT NULL,
    transaction_id uuid NOT NULL,
    statement_id uuid NOT NULL,
    source_row_number integer,
    source_page_number integer,
    match_type character varying(20) NOT NULL,
    original_record jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_transaction_sources_match_type CHECK (((match_type)::text = ANY ((ARRAY['original'::character varying, 'overlap_exact'::character varying, 'overlap_strong'::character varying, 'overlap_weak'::character varying])::text[])))
);


--
-- Name: transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transactions (
    transaction_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    account_id uuid NOT NULL,
    statement_id uuid NOT NULL,
    transaction_date date NOT NULL,
    value_date date,
    description text NOT NULL,
    debit_amount numeric(20,4),
    credit_amount numeric(20,4),
    balance numeric(20,4),
    currency character varying(3),
    reference_number character varying(255),
    payment_channel character varying(50),
    counterparty_name character varying(255),
    transaction_type character varying(20) NOT NULL,
    transaction_fingerprint character varying(128) NOT NULL,
    source_order integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_transactions_amount_direction CHECK (((((transaction_type)::text = 'debit'::text) AND (debit_amount IS NOT NULL) AND (debit_amount >= (0)::numeric) AND (credit_amount IS NULL)) OR (((transaction_type)::text = 'credit'::text) AND (credit_amount IS NOT NULL) AND (credit_amount >= (0)::numeric) AND (debit_amount IS NULL)))),
    CONSTRAINT ck_transactions_transaction_type CHECK (((transaction_type)::text = ANY ((ARRAY['debit'::character varying, 'credit'::character varying])::text[])))
);


--
-- Name: transfer_matches; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transfer_matches (
    transfer_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    debit_transaction_id uuid NOT NULL,
    credit_transaction_id uuid NOT NULL,
    matching_amount numeric(20,4) NOT NULL,
    matching_reason text NOT NULL,
    confidence_score numeric(5,4),
    verification_status character varying(30) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    CONSTRAINT ck_transfer_matches_amount_nonneg CHECK ((matching_amount >= (0)::numeric)),
    CONSTRAINT ck_transfer_matches_distinct_legs CHECK ((debit_transaction_id <> credit_transaction_id)),
    CONSTRAINT ck_transfer_matches_verification_status CHECK (((verification_status)::text = ANY ((ARRAY['confirmed'::character varying, 'pending_review'::character varying, 'rejected'::character varying])::text[])))
);


--
-- Name: upload_batches; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.upload_batches (
    batch_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    case_id uuid NOT NULL,
    source_type character varying(20) NOT NULL,
    folder_name character varying(255),
    total_files integer NOT NULL,
    new_files integer NOT NULL,
    modified_files integer NOT NULL,
    skipped_files integer NOT NULL,
    rejected_files integer NOT NULL,
    uploaded_by uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_upload_batches_source_type CHECK (((source_type)::text = ANY ((ARRAY['files'::character varying, 'folder'::character varying])::text[])))
);


--
-- Name: uploaded_files; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.uploaded_files (
    file_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    file_name character varying(255) NOT NULL,
    file_type character varying(30) NOT NULL,
    file_path text NOT NULL,
    file_hash character varying(128) NOT NULL,
    file_size bigint NOT NULL,
    processing_status character varying(30) NOT NULL,
    status_message text,
    duplicate_of_file_id uuid,
    ocr_used boolean NOT NULL,
    page_count integer,
    uploaded_by uuid,
    uploaded_at timestamp with time zone DEFAULT now() NOT NULL,
    case_id uuid NOT NULL,
    batch_id uuid,
    relative_path character varying(1024),
    CONSTRAINT ck_uploaded_files_file_size CHECK ((file_size >= 0)),
    CONSTRAINT ck_uploaded_files_processing_status CHECK (((processing_status)::text = ANY ((ARRAY['uploaded'::character varying, 'queued'::character varying, 'extracting'::character varying, 'understanding'::character varying, 'validating'::character varying, 'needs_review'::character varying, 'finalizing'::character varying, 'classifying'::character varying, 'completed'::character varying, 'partial'::character varying, 'failed'::character varying, 'duplicate'::character varying, 'cancelled'::character varying])::text[])))
);


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    user_id uuid NOT NULL,
    email character varying(255) NOT NULL,
    full_name character varying(255) NOT NULL,
    password_hash character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_login_at timestamp with time zone,
    token_version integer DEFAULT 0 NOT NULL,
    password_changed_at timestamp with time zone
);


--
-- Name: workspace_members; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspace_members (
    member_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    role character varying(20) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_workspace_members_role CHECK (((role)::text = ANY ((ARRAY['owner'::character varying, 'admin'::character varying, 'analyst'::character varying, 'reviewer'::character varying, 'viewer'::character varying])::text[])))
);


--
-- Name: workspaces; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspaces (
    workspace_id uuid NOT NULL,
    name character varying(150) NOT NULL,
    created_by uuid,
    retention_days integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_workspaces_retention_positive CHECK (((retention_days IS NULL) OR (retention_days > 0)))
);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: account_holders pk_account_holders; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_holders
    ADD CONSTRAINT pk_account_holders PRIMARY KEY (holder_id);


--
-- Name: ai_call_logs pk_ai_call_logs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_call_logs
    ADD CONSTRAINT pk_ai_call_logs PRIMARY KEY (call_id);


--
-- Name: ai_model_settings pk_ai_model_settings; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_model_settings
    ADD CONSTRAINT pk_ai_model_settings PRIMARY KEY (setting_id);


--
-- Name: audit_logs pk_audit_logs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT pk_audit_logs PRIMARY KEY (audit_id);


--
-- Name: bank_accounts pk_bank_accounts; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_accounts
    ADD CONSTRAINT pk_bank_accounts PRIMARY KEY (account_id);


--
-- Name: bank_statements pk_bank_statements; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT pk_bank_statements PRIMARY KEY (statement_id);


--
-- Name: banks pk_banks; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.banks
    ADD CONSTRAINT pk_banks PRIMARY KEY (bank_id);


--
-- Name: case_members pk_case_members; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.case_members
    ADD CONSTRAINT pk_case_members PRIMARY KEY (case_id, user_id);


--
-- Name: cases pk_cases; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cases
    ADD CONSTRAINT pk_cases PRIMARY KEY (case_id);


--
-- Name: categories pk_categories; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categories
    ADD CONSTRAINT pk_categories PRIMARY KEY (category_id);


--
-- Name: category_suggestions pk_category_suggestions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category_suggestions
    ADD CONSTRAINT pk_category_suggestions PRIMARY KEY (suggestion_id);


--
-- Name: classification_cache pk_classification_cache; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classification_cache
    ADD CONSTRAINT pk_classification_cache PRIMARY KEY (cache_id);


--
-- Name: extraction_staging pk_extraction_staging; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_staging
    ADD CONSTRAINT pk_extraction_staging PRIMARY KEY (staging_id);


--
-- Name: manual_review_queue pk_manual_review_queue; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.manual_review_queue
    ADD CONSTRAINT pk_manual_review_queue PRIMARY KEY (review_id);


--
-- Name: model_benchmarks pk_model_benchmarks; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.model_benchmarks
    ADD CONSTRAINT pk_model_benchmarks PRIMARY KEY (benchmark_id);


--
-- Name: personal_information pk_personal_information; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.personal_information
    ADD CONSTRAINT pk_personal_information PRIMARY KEY (person_id);


--
-- Name: processing_jobs pk_processing_jobs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.processing_jobs
    ADD CONSTRAINT pk_processing_jobs PRIMARY KEY (job_id);


--
-- Name: prompt_test_runs pk_prompt_test_runs; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.prompt_test_runs
    ADD CONSTRAINT pk_prompt_test_runs PRIMARY KEY (run_id);


--
-- Name: prompt_versions pk_prompt_versions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.prompt_versions
    ADD CONSTRAINT pk_prompt_versions PRIMARY KEY (version_id);


--
-- Name: subcategories pk_subcategories; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subcategories
    ADD CONSTRAINT pk_subcategories PRIMARY KEY (subcategory_id);


--
-- Name: transaction_classifications pk_transaction_classifications; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_classifications
    ADD CONSTRAINT pk_transaction_classifications PRIMARY KEY (classification_id);


--
-- Name: transaction_sources pk_transaction_sources; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_sources
    ADD CONSTRAINT pk_transaction_sources PRIMARY KEY (source_id);


--
-- Name: transactions pk_transactions; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT pk_transactions PRIMARY KEY (transaction_id);


--
-- Name: transfer_matches pk_transfer_matches; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transfer_matches
    ADD CONSTRAINT pk_transfer_matches PRIMARY KEY (transfer_id);


--
-- Name: upload_batches pk_upload_batches; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.upload_batches
    ADD CONSTRAINT pk_upload_batches PRIMARY KEY (batch_id);


--
-- Name: uploaded_files pk_uploaded_files; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploaded_files
    ADD CONSTRAINT pk_uploaded_files PRIMARY KEY (file_id);


--
-- Name: users pk_users; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT pk_users PRIMARY KEY (user_id);


--
-- Name: workspace_members pk_workspace_members; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_members
    ADD CONSTRAINT pk_workspace_members PRIMARY KEY (member_id);


--
-- Name: workspaces pk_workspaces; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspaces
    ADD CONSTRAINT pk_workspaces PRIMARY KEY (workspace_id);


--
-- Name: bank_accounts uq_account_case; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_accounts
    ADD CONSTRAINT uq_account_case UNIQUE (account_id, case_id);


--
-- Name: bank_accounts uq_account_ws; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_accounts
    ADD CONSTRAINT uq_account_ws UNIQUE (account_id, workspace_id);


--
-- Name: ai_model_settings uq_ai_model_settings_workspace_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_model_settings
    ADD CONSTRAINT uq_ai_model_settings_workspace_id UNIQUE (workspace_id);


--
-- Name: banks uq_banks_normalized_name; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.banks
    ADD CONSTRAINT uq_banks_normalized_name UNIQUE (normalized_name);


--
-- Name: upload_batches uq_batch_case; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.upload_batches
    ADD CONSTRAINT uq_batch_case UNIQUE (batch_id, case_id);


--
-- Name: classification_cache uq_cache_case_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classification_cache
    ADD CONSTRAINT uq_cache_case_key UNIQUE (case_id, cache_key);


--
-- Name: cases uq_case_ws; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cases
    ADD CONSTRAINT uq_case_ws UNIQUE (case_id, workspace_id);


--
-- Name: cases uq_cases_case_number; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cases
    ADD CONSTRAINT uq_cases_case_number UNIQUE (case_number);


--
-- Name: categories uq_category_ws; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categories
    ADD CONSTRAINT uq_category_ws UNIQUE (category_id, workspace_id);


--
-- Name: uploaded_files uq_file_case; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploaded_files
    ADD CONSTRAINT uq_file_case UNIQUE (file_id, case_id);


--
-- Name: uploaded_files uq_file_ws; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploaded_files
    ADD CONSTRAINT uq_file_ws UNIQUE (file_id, workspace_id);


--
-- Name: account_holders uq_holder_person_account; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_holders
    ADD CONSTRAINT uq_holder_person_account UNIQUE (person_id, account_id);


--
-- Name: personal_information uq_person_case; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.personal_information
    ADD CONSTRAINT uq_person_case UNIQUE (person_id, case_id);


--
-- Name: personal_information uq_person_ws; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.personal_information
    ADD CONSTRAINT uq_person_ws UNIQUE (person_id, workspace_id);


--
-- Name: prompt_versions uq_prompt_version; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.prompt_versions
    ADD CONSTRAINT uq_prompt_version UNIQUE (workspace_id, prompt_id, version);


--
-- Name: transaction_sources uq_source_txn_statement; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_sources
    ADD CONSTRAINT uq_source_txn_statement UNIQUE (transaction_id, statement_id);


--
-- Name: extraction_staging uq_staging_file_segment; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_staging
    ADD CONSTRAINT uq_staging_file_segment UNIQUE (file_id, segment_index);


--
-- Name: bank_statements uq_statement_account; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT uq_statement_account UNIQUE (statement_id, account_id);


--
-- Name: bank_statements uq_statement_case; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT uq_statement_case UNIQUE (statement_id, case_id);


--
-- Name: bank_statements uq_statement_file_segment; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT uq_statement_file_segment UNIQUE (file_id, segment_index);


--
-- Name: subcategories uq_subcategory_category; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subcategories
    ADD CONSTRAINT uq_subcategory_category UNIQUE (subcategory_id, category_id);


--
-- Name: transfer_matches uq_transfer_pair; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transfer_matches
    ADD CONSTRAINT uq_transfer_pair UNIQUE (debit_transaction_id, credit_transaction_id);


--
-- Name: transactions uq_txn_account_fingerprint; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT uq_txn_account_fingerprint UNIQUE (account_id, transaction_fingerprint);


--
-- Name: transactions uq_txn_case; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT uq_txn_case UNIQUE (transaction_id, case_id);


--
-- Name: transactions uq_txn_ws; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT uq_txn_ws UNIQUE (transaction_id, workspace_id);


--
-- Name: users uq_users_email; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT uq_users_email UNIQUE (email);


--
-- Name: workspace_members uq_workspace_members_workspace_id_user_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_members
    ADD CONSTRAINT uq_workspace_members_workspace_id_user_id UNIQUE (workspace_id, user_id);


--
-- Name: ix_account_holders_account_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_account_holders_account_id ON public.account_holders USING btree (account_id);


--
-- Name: ix_account_holders_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_account_holders_case_id ON public.account_holders USING btree (case_id);


--
-- Name: ix_account_holders_person_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_account_holders_person_id ON public.account_holders USING btree (person_id);


--
-- Name: ix_account_holders_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_account_holders_workspace_id ON public.account_holders USING btree (workspace_id);


--
-- Name: ix_ai_call_logs_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_call_logs_case_id ON public.ai_call_logs USING btree (case_id);


--
-- Name: ix_ai_call_ws_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_call_ws_created ON public.ai_call_logs USING btree (workspace_id, created_at);


--
-- Name: ix_ai_call_ws_prompt; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ai_call_ws_prompt ON public.ai_call_logs USING btree (workspace_id, prompt_id);


--
-- Name: ix_audit_logs_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_case_id ON public.audit_logs USING btree (case_id);


--
-- Name: ix_audit_logs_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_user_id ON public.audit_logs USING btree (user_id);


--
-- Name: ix_audit_logs_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_workspace_id ON public.audit_logs USING btree (workspace_id);


--
-- Name: ix_audit_ws_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_ws_created ON public.audit_logs USING btree (workspace_id, created_at);


--
-- Name: ix_bank_accounts_account_fingerprint; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_accounts_account_fingerprint ON public.bank_accounts USING btree (account_fingerprint);


--
-- Name: ix_bank_accounts_bank_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_accounts_bank_id ON public.bank_accounts USING btree (bank_id);


--
-- Name: ix_bank_accounts_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_accounts_case_id ON public.bank_accounts USING btree (case_id);


--
-- Name: ix_bank_accounts_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_accounts_workspace_id ON public.bank_accounts USING btree (workspace_id);


--
-- Name: ix_bank_statements_account_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_statements_account_id ON public.bank_statements USING btree (account_id);


--
-- Name: ix_bank_statements_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_statements_case_id ON public.bank_statements USING btree (case_id);


--
-- Name: ix_bank_statements_file_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_statements_file_id ON public.bank_statements USING btree (file_id);


--
-- Name: ix_bank_statements_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_bank_statements_workspace_id ON public.bank_statements USING btree (workspace_id);


--
-- Name: ix_case_members_added_by; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_case_members_added_by ON public.case_members USING btree (added_by);


--
-- Name: ix_case_members_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_case_members_user_id ON public.case_members USING btree (user_id);


--
-- Name: ix_cases_created_by; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cases_created_by ON public.cases USING btree (created_by);


--
-- Name: ix_cases_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cases_workspace_id ON public.cases USING btree (workspace_id);


--
-- Name: ix_categories_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_categories_workspace_id ON public.categories USING btree (workspace_id);


--
-- Name: ix_category_suggestions_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_category_suggestions_case_id ON public.category_suggestions USING btree (case_id);


--
-- Name: ix_category_suggestions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_category_suggestions_workspace_id ON public.category_suggestions USING btree (workspace_id);


--
-- Name: ix_classification_cache_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_classification_cache_case_id ON public.classification_cache USING btree (case_id);


--
-- Name: ix_classification_cache_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_classification_cache_workspace_id ON public.classification_cache USING btree (workspace_id);


--
-- Name: ix_cls_case_current; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cls_case_current ON public.transaction_classifications USING btree (case_id, category_id) WHERE is_current;


--
-- Name: ix_cls_ws_current; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cls_ws_current ON public.transaction_classifications USING btree (workspace_id, category_id) WHERE is_current;


--
-- Name: ix_extraction_staging_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_extraction_staging_case_id ON public.extraction_staging USING btree (case_id);


--
-- Name: ix_extraction_staging_file_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_extraction_staging_file_id ON public.extraction_staging USING btree (file_id);


--
-- Name: ix_extraction_staging_statement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_extraction_staging_statement_id ON public.extraction_staging USING btree (statement_id);


--
-- Name: ix_extraction_staging_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_extraction_staging_workspace_id ON public.extraction_staging USING btree (workspace_id);


--
-- Name: ix_file_case_path; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_file_case_path ON public.uploaded_files USING btree (case_id, relative_path);


--
-- Name: ix_file_ws_hash; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_file_ws_hash ON public.uploaded_files USING btree (workspace_id, file_hash);


--
-- Name: ix_job_case_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_job_case_status ON public.processing_jobs USING btree (case_id, job_status);


--
-- Name: ix_job_ws_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_job_ws_status ON public.processing_jobs USING btree (workspace_id, job_status);


--
-- Name: ix_manual_review_queue_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_manual_review_queue_case_id ON public.manual_review_queue USING btree (case_id);


--
-- Name: ix_manual_review_queue_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_manual_review_queue_entity_id ON public.manual_review_queue USING btree (entity_id);


--
-- Name: ix_manual_review_queue_file_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_manual_review_queue_file_id ON public.manual_review_queue USING btree (file_id);


--
-- Name: ix_manual_review_queue_staging_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_manual_review_queue_staging_id ON public.manual_review_queue USING btree (staging_id);


--
-- Name: ix_manual_review_queue_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_manual_review_queue_workspace_id ON public.manual_review_queue USING btree (workspace_id);


--
-- Name: ix_model_benchmarks_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_model_benchmarks_workspace_id ON public.model_benchmarks USING btree (workspace_id);


--
-- Name: ix_person_case_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_person_case_name ON public.personal_information USING btree (case_id, normalized_name);


--
-- Name: ix_personal_information_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_personal_information_case_id ON public.personal_information USING btree (case_id);


--
-- Name: ix_personal_information_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_personal_information_workspace_id ON public.personal_information USING btree (workspace_id);


--
-- Name: ix_processing_jobs_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_processing_jobs_case_id ON public.processing_jobs USING btree (case_id);


--
-- Name: ix_processing_jobs_file_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_processing_jobs_file_id ON public.processing_jobs USING btree (file_id);


--
-- Name: ix_processing_jobs_statement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_processing_jobs_statement_id ON public.processing_jobs USING btree (statement_id);


--
-- Name: ix_processing_jobs_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_processing_jobs_workspace_id ON public.processing_jobs USING btree (workspace_id);


--
-- Name: ix_prompt_test_runs_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_prompt_test_runs_workspace_id ON public.prompt_test_runs USING btree (workspace_id);


--
-- Name: ix_prompt_test_ws_prompt; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_prompt_test_ws_prompt ON public.prompt_test_runs USING btree (workspace_id, prompt_id, created_at);


--
-- Name: ix_prompt_versions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_prompt_versions_workspace_id ON public.prompt_versions USING btree (workspace_id);


--
-- Name: ix_review_case_status_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_review_case_status_type ON public.manual_review_queue USING btree (case_id, status, review_type);


--
-- Name: ix_review_ws_status_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_review_ws_status_type ON public.manual_review_queue USING btree (workspace_id, status, review_type);


--
-- Name: ix_subcategories_category_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_subcategories_category_id ON public.subcategories USING btree (category_id);


--
-- Name: ix_transaction_classifications_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_classifications_case_id ON public.transaction_classifications USING btree (case_id);


--
-- Name: ix_transaction_classifications_category_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_classifications_category_id ON public.transaction_classifications USING btree (category_id);


--
-- Name: ix_transaction_classifications_subcategory_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_classifications_subcategory_id ON public.transaction_classifications USING btree (subcategory_id);


--
-- Name: ix_transaction_classifications_transaction_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_classifications_transaction_id ON public.transaction_classifications USING btree (transaction_id);


--
-- Name: ix_transaction_classifications_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_classifications_workspace_id ON public.transaction_classifications USING btree (workspace_id);


--
-- Name: ix_transaction_sources_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_sources_case_id ON public.transaction_sources USING btree (case_id);


--
-- Name: ix_transaction_sources_statement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_sources_statement_id ON public.transaction_sources USING btree (statement_id);


--
-- Name: ix_transaction_sources_transaction_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transaction_sources_transaction_id ON public.transaction_sources USING btree (transaction_id);


--
-- Name: ix_transactions_account_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_account_id ON public.transactions USING btree (account_id);


--
-- Name: ix_transactions_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_case_id ON public.transactions USING btree (case_id);


--
-- Name: ix_transactions_statement_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_statement_id ON public.transactions USING btree (statement_id);


--
-- Name: ix_transactions_transaction_fingerprint; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_transaction_fingerprint ON public.transactions USING btree (transaction_fingerprint);


--
-- Name: ix_transactions_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_workspace_id ON public.transactions USING btree (workspace_id);


--
-- Name: ix_transfer_matches_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transfer_matches_case_id ON public.transfer_matches USING btree (case_id);


--
-- Name: ix_transfer_matches_credit_transaction_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transfer_matches_credit_transaction_id ON public.transfer_matches USING btree (credit_transaction_id);


--
-- Name: ix_transfer_matches_debit_transaction_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transfer_matches_debit_transaction_id ON public.transfer_matches USING btree (debit_transaction_id);


--
-- Name: ix_transfer_matches_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transfer_matches_workspace_id ON public.transfer_matches USING btree (workspace_id);


--
-- Name: ix_txn_account_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_txn_account_date ON public.transactions USING btree (account_id, transaction_date);


--
-- Name: ix_txn_case_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_txn_case_date ON public.transactions USING btree (case_id, transaction_date);


--
-- Name: ix_txn_ws_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_txn_ws_date ON public.transactions USING btree (workspace_id, transaction_date);


--
-- Name: ix_upload_batches_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_upload_batches_case_id ON public.upload_batches USING btree (case_id);


--
-- Name: ix_upload_batches_uploaded_by; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_upload_batches_uploaded_by ON public.upload_batches USING btree (uploaded_by);


--
-- Name: ix_upload_batches_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_upload_batches_workspace_id ON public.upload_batches USING btree (workspace_id);


--
-- Name: ix_uploaded_files_batch_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uploaded_files_batch_id ON public.uploaded_files USING btree (batch_id);


--
-- Name: ix_uploaded_files_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uploaded_files_case_id ON public.uploaded_files USING btree (case_id);


--
-- Name: ix_uploaded_files_uploaded_by; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uploaded_files_uploaded_by ON public.uploaded_files USING btree (uploaded_by);


--
-- Name: ix_uploaded_files_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_uploaded_files_workspace_id ON public.uploaded_files USING btree (workspace_id);


--
-- Name: ix_workspace_members_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_members_user_id ON public.workspace_members USING btree (user_id);


--
-- Name: ix_workspace_members_workspace_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspace_members_workspace_id ON public.workspace_members USING btree (workspace_id);


--
-- Name: ix_workspaces_created_by; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_workspaces_created_by ON public.workspaces USING btree (created_by);


--
-- Name: uq_account_case_fingerprint; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_account_case_fingerprint ON public.bank_accounts USING btree (case_id, account_fingerprint) WHERE (account_fingerprint IS NOT NULL);


--
-- Name: uq_case_ws_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_case_ws_name ON public.cases USING btree (workspace_id, lower((name)::text));


--
-- Name: uq_category_ws_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_category_ws_name ON public.categories USING btree (workspace_id, lower((category_name)::text));


--
-- Name: uq_cls_current; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_cls_current ON public.transaction_classifications USING btree (transaction_id) WHERE is_current;


--
-- Name: uq_file_case_hash_active; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_file_case_hash_active ON public.uploaded_files USING btree (case_id, file_hash) WHERE ((processing_status)::text <> ALL ((ARRAY['duplicate'::character varying, 'failed'::character varying, 'cancelled'::character varying])::text[]));


--
-- Name: uq_person_case_pan_fingerprint; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_person_case_pan_fingerprint ON public.personal_information USING btree (case_id, pan_fingerprint) WHERE (pan_fingerprint IS NOT NULL);


--
-- Name: uq_prompt_active; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_prompt_active ON public.prompt_versions USING btree (workspace_id, prompt_id) WHERE is_active;


--
-- Name: uq_review_open_entity; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_review_open_entity ON public.manual_review_queue USING btree (workspace_id, review_type, entity_id) WHERE (((status)::text = 'pending'::text) AND (entity_id IS NOT NULL));


--
-- Name: uq_subcategory_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_subcategory_name ON public.subcategories USING btree (category_id, lower((subcategory_name)::text));


--
-- Name: uq_suggestion_pending; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_suggestion_pending ON public.category_suggestions USING btree (case_id, lower((suggested_category)::text), lower((COALESCE(suggested_subcategory, ''::character varying))::text)) WHERE ((status)::text = 'pending'::text);


--
-- Name: uq_transfer_credit_active; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_transfer_credit_active ON public.transfer_matches USING btree (credit_transaction_id) WHERE ((verification_status)::text <> 'rejected'::text);


--
-- Name: uq_transfer_debit_active; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_transfer_debit_active ON public.transfer_matches USING btree (debit_transaction_id) WHERE ((verification_status)::text <> 'rejected'::text);


--
-- Name: bank_accounts fk_account_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_accounts
    ADD CONSTRAINT fk_account_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: account_holders fk_account_holders_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_holders
    ADD CONSTRAINT fk_account_holders_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: ai_call_logs fk_ai_call_logs_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_call_logs
    ADD CONSTRAINT fk_ai_call_logs_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: ai_model_settings fk_ai_model_settings_updated_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_model_settings
    ADD CONSTRAINT fk_ai_model_settings_updated_by_users FOREIGN KEY (updated_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: ai_model_settings fk_ai_model_settings_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ai_model_settings
    ADD CONSTRAINT fk_ai_model_settings_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: audit_logs fk_audit_logs_case_id_cases; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT fk_audit_logs_case_id_cases FOREIGN KEY (case_id) REFERENCES public.cases(case_id) ON DELETE SET NULL;


--
-- Name: audit_logs fk_audit_logs_user_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT fk_audit_logs_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: audit_logs fk_audit_logs_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT fk_audit_logs_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: bank_accounts fk_bank_accounts_bank_id_banks; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_accounts
    ADD CONSTRAINT fk_bank_accounts_bank_id_banks FOREIGN KEY (bank_id) REFERENCES public.banks(bank_id);


--
-- Name: bank_accounts fk_bank_accounts_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_accounts
    ADD CONSTRAINT fk_bank_accounts_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: bank_statements fk_bank_statements_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT fk_bank_statements_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: upload_batches fk_batch_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.upload_batches
    ADD CONSTRAINT fk_batch_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: classification_cache fk_cache_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classification_cache
    ADD CONSTRAINT fk_cache_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: case_members fk_case_members_added_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.case_members
    ADD CONSTRAINT fk_case_members_added_by_users FOREIGN KEY (added_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: case_members fk_case_members_case_id_cases; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.case_members
    ADD CONSTRAINT fk_case_members_case_id_cases FOREIGN KEY (case_id) REFERENCES public.cases(case_id) ON DELETE CASCADE;


--
-- Name: case_members fk_case_members_user_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.case_members
    ADD CONSTRAINT fk_case_members_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(user_id) ON DELETE CASCADE;


--
-- Name: cases fk_cases_created_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cases
    ADD CONSTRAINT fk_cases_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: cases fk_cases_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cases
    ADD CONSTRAINT fk_cases_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: categories fk_categories_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categories
    ADD CONSTRAINT fk_categories_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: category_suggestions fk_category_suggestions_created_category_id_categories; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category_suggestions
    ADD CONSTRAINT fk_category_suggestions_created_category_id_categories FOREIGN KEY (created_category_id) REFERENCES public.categories(category_id) ON DELETE SET NULL;


--
-- Name: category_suggestions fk_category_suggestions_example_transaction_id_transactions; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category_suggestions
    ADD CONSTRAINT fk_category_suggestions_example_transaction_id_transactions FOREIGN KEY (example_transaction_id) REFERENCES public.transactions(transaction_id) ON DELETE SET NULL;


--
-- Name: category_suggestions fk_category_suggestions_reviewed_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category_suggestions
    ADD CONSTRAINT fk_category_suggestions_reviewed_by_users FOREIGN KEY (reviewed_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: category_suggestions fk_category_suggestions_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category_suggestions
    ADD CONSTRAINT fk_category_suggestions_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: classification_cache fk_classification_cache_category_id_categories; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classification_cache
    ADD CONSTRAINT fk_classification_cache_category_id_categories FOREIGN KEY (category_id) REFERENCES public.categories(category_id) ON DELETE CASCADE;


--
-- Name: classification_cache fk_classification_cache_subcategory_id_subcategories; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classification_cache
    ADD CONSTRAINT fk_classification_cache_subcategory_id_subcategories FOREIGN KEY (subcategory_id) REFERENCES public.subcategories(subcategory_id) ON DELETE SET NULL;


--
-- Name: classification_cache fk_classification_cache_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classification_cache
    ADD CONSTRAINT fk_classification_cache_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: transaction_classifications fk_cls_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_classifications
    ADD CONSTRAINT fk_cls_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: transaction_classifications fk_cls_category_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_classifications
    ADD CONSTRAINT fk_cls_category_ws FOREIGN KEY (category_id, workspace_id) REFERENCES public.categories(category_id, workspace_id);


--
-- Name: transaction_classifications fk_cls_subcategory_category; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_classifications
    ADD CONSTRAINT fk_cls_subcategory_category FOREIGN KEY (subcategory_id, category_id) REFERENCES public.subcategories(subcategory_id, category_id);


--
-- Name: transaction_classifications fk_cls_txn_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_classifications
    ADD CONSTRAINT fk_cls_txn_case FOREIGN KEY (transaction_id, case_id) REFERENCES public.transactions(transaction_id, case_id) ON DELETE CASCADE;


--
-- Name: transaction_classifications fk_cls_txn_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_classifications
    ADD CONSTRAINT fk_cls_txn_ws FOREIGN KEY (transaction_id, workspace_id) REFERENCES public.transactions(transaction_id, workspace_id) ON DELETE CASCADE;


--
-- Name: extraction_staging fk_extraction_staging_file_id_uploaded_files; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_staging
    ADD CONSTRAINT fk_extraction_staging_file_id_uploaded_files FOREIGN KEY (file_id) REFERENCES public.uploaded_files(file_id) ON DELETE CASCADE;


--
-- Name: extraction_staging fk_extraction_staging_statement_id_bank_statements; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_staging
    ADD CONSTRAINT fk_extraction_staging_statement_id_bank_statements FOREIGN KEY (statement_id) REFERENCES public.bank_statements(statement_id) ON DELETE SET NULL;


--
-- Name: extraction_staging fk_extraction_staging_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_staging
    ADD CONSTRAINT fk_extraction_staging_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: uploaded_files fk_file_batch_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploaded_files
    ADD CONSTRAINT fk_file_batch_case FOREIGN KEY (batch_id, case_id) REFERENCES public.upload_batches(batch_id, case_id);


--
-- Name: uploaded_files fk_file_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploaded_files
    ADD CONSTRAINT fk_file_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: account_holders fk_holder_account_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_holders
    ADD CONSTRAINT fk_holder_account_case FOREIGN KEY (account_id, case_id) REFERENCES public.bank_accounts(account_id, case_id) ON DELETE CASCADE;


--
-- Name: account_holders fk_holder_account_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_holders
    ADD CONSTRAINT fk_holder_account_ws FOREIGN KEY (account_id, workspace_id) REFERENCES public.bank_accounts(account_id, workspace_id) ON DELETE CASCADE;


--
-- Name: account_holders fk_holder_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_holders
    ADD CONSTRAINT fk_holder_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: account_holders fk_holder_person_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_holders
    ADD CONSTRAINT fk_holder_person_case FOREIGN KEY (person_id, case_id) REFERENCES public.personal_information(person_id, case_id) ON DELETE CASCADE;


--
-- Name: account_holders fk_holder_person_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.account_holders
    ADD CONSTRAINT fk_holder_person_ws FOREIGN KEY (person_id, workspace_id) REFERENCES public.personal_information(person_id, workspace_id) ON DELETE CASCADE;


--
-- Name: processing_jobs fk_job_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.processing_jobs
    ADD CONSTRAINT fk_job_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: processing_jobs fk_job_file_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.processing_jobs
    ADD CONSTRAINT fk_job_file_case FOREIGN KEY (file_id, case_id) REFERENCES public.uploaded_files(file_id, case_id) ON DELETE CASCADE;


--
-- Name: manual_review_queue fk_manual_review_queue_file_id_uploaded_files; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.manual_review_queue
    ADD CONSTRAINT fk_manual_review_queue_file_id_uploaded_files FOREIGN KEY (file_id) REFERENCES public.uploaded_files(file_id) ON DELETE CASCADE;


--
-- Name: manual_review_queue fk_manual_review_queue_resolved_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.manual_review_queue
    ADD CONSTRAINT fk_manual_review_queue_resolved_by_users FOREIGN KEY (resolved_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: manual_review_queue fk_manual_review_queue_staging_id_extraction_staging; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.manual_review_queue
    ADD CONSTRAINT fk_manual_review_queue_staging_id_extraction_staging FOREIGN KEY (staging_id) REFERENCES public.extraction_staging(staging_id) ON DELETE CASCADE;


--
-- Name: manual_review_queue fk_manual_review_queue_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.manual_review_queue
    ADD CONSTRAINT fk_manual_review_queue_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: model_benchmarks fk_model_benchmarks_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.model_benchmarks
    ADD CONSTRAINT fk_model_benchmarks_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: personal_information fk_person_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.personal_information
    ADD CONSTRAINT fk_person_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: personal_information fk_personal_information_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.personal_information
    ADD CONSTRAINT fk_personal_information_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: processing_jobs fk_processing_jobs_file_id_uploaded_files; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.processing_jobs
    ADD CONSTRAINT fk_processing_jobs_file_id_uploaded_files FOREIGN KEY (file_id) REFERENCES public.uploaded_files(file_id) ON DELETE CASCADE;


--
-- Name: processing_jobs fk_processing_jobs_statement_id_bank_statements; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.processing_jobs
    ADD CONSTRAINT fk_processing_jobs_statement_id_bank_statements FOREIGN KEY (statement_id) REFERENCES public.bank_statements(statement_id) ON DELETE SET NULL;


--
-- Name: processing_jobs fk_processing_jobs_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.processing_jobs
    ADD CONSTRAINT fk_processing_jobs_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: prompt_test_runs fk_prompt_test_runs_created_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.prompt_test_runs
    ADD CONSTRAINT fk_prompt_test_runs_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: prompt_test_runs fk_prompt_test_runs_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.prompt_test_runs
    ADD CONSTRAINT fk_prompt_test_runs_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: prompt_versions fk_prompt_versions_created_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.prompt_versions
    ADD CONSTRAINT fk_prompt_versions_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: prompt_versions fk_prompt_versions_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.prompt_versions
    ADD CONSTRAINT fk_prompt_versions_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: manual_review_queue fk_review_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.manual_review_queue
    ADD CONSTRAINT fk_review_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: manual_review_queue fk_review_file_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.manual_review_queue
    ADD CONSTRAINT fk_review_file_case FOREIGN KEY (file_id, case_id) REFERENCES public.uploaded_files(file_id, case_id) ON DELETE CASCADE;


--
-- Name: transaction_sources fk_source_statement_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_sources
    ADD CONSTRAINT fk_source_statement_case FOREIGN KEY (statement_id, case_id) REFERENCES public.bank_statements(statement_id, case_id) ON DELETE CASCADE;


--
-- Name: transaction_sources fk_source_txn_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_sources
    ADD CONSTRAINT fk_source_txn_case FOREIGN KEY (transaction_id, case_id) REFERENCES public.transactions(transaction_id, case_id) ON DELETE CASCADE;


--
-- Name: extraction_staging fk_staging_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_staging
    ADD CONSTRAINT fk_staging_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: extraction_staging fk_staging_file_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.extraction_staging
    ADD CONSTRAINT fk_staging_file_case FOREIGN KEY (file_id, case_id) REFERENCES public.uploaded_files(file_id, case_id) ON DELETE CASCADE;


--
-- Name: bank_statements fk_statement_account_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT fk_statement_account_case FOREIGN KEY (account_id, case_id) REFERENCES public.bank_accounts(account_id, case_id);


--
-- Name: bank_statements fk_statement_account_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT fk_statement_account_ws FOREIGN KEY (account_id, workspace_id) REFERENCES public.bank_accounts(account_id, workspace_id);


--
-- Name: bank_statements fk_statement_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT fk_statement_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: bank_statements fk_statement_file_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT fk_statement_file_case FOREIGN KEY (file_id, case_id) REFERENCES public.uploaded_files(file_id, case_id);


--
-- Name: bank_statements fk_statement_file_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bank_statements
    ADD CONSTRAINT fk_statement_file_ws FOREIGN KEY (file_id, workspace_id) REFERENCES public.uploaded_files(file_id, workspace_id);


--
-- Name: subcategories fk_subcategories_category_id_categories; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subcategories
    ADD CONSTRAINT fk_subcategories_category_id_categories FOREIGN KEY (category_id) REFERENCES public.categories(category_id) ON DELETE CASCADE;


--
-- Name: category_suggestions fk_suggestion_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.category_suggestions
    ADD CONSTRAINT fk_suggestion_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: transaction_classifications fk_transaction_classifications_classified_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_classifications
    ADD CONSTRAINT fk_transaction_classifications_classified_by_users FOREIGN KEY (classified_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: transaction_classifications fk_transaction_classifications_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_classifications
    ADD CONSTRAINT fk_transaction_classifications_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: transaction_sources fk_transaction_sources_case_id_cases; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_sources
    ADD CONSTRAINT fk_transaction_sources_case_id_cases FOREIGN KEY (case_id) REFERENCES public.cases(case_id) ON DELETE CASCADE;


--
-- Name: transaction_sources fk_transaction_sources_statement_id_bank_statements; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_sources
    ADD CONSTRAINT fk_transaction_sources_statement_id_bank_statements FOREIGN KEY (statement_id) REFERENCES public.bank_statements(statement_id) ON DELETE CASCADE;


--
-- Name: transaction_sources fk_transaction_sources_transaction_id_transactions; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transaction_sources
    ADD CONSTRAINT fk_transaction_sources_transaction_id_transactions FOREIGN KEY (transaction_id) REFERENCES public.transactions(transaction_id) ON DELETE CASCADE;


--
-- Name: transactions fk_transactions_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT fk_transactions_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: transfer_matches fk_transfer_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transfer_matches
    ADD CONSTRAINT fk_transfer_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: transfer_matches fk_transfer_credit_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transfer_matches
    ADD CONSTRAINT fk_transfer_credit_case FOREIGN KEY (credit_transaction_id, case_id) REFERENCES public.transactions(transaction_id, case_id) ON DELETE CASCADE;


--
-- Name: transfer_matches fk_transfer_credit_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transfer_matches
    ADD CONSTRAINT fk_transfer_credit_ws FOREIGN KEY (credit_transaction_id, workspace_id) REFERENCES public.transactions(transaction_id, workspace_id) ON DELETE CASCADE;


--
-- Name: transfer_matches fk_transfer_debit_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transfer_matches
    ADD CONSTRAINT fk_transfer_debit_case FOREIGN KEY (debit_transaction_id, case_id) REFERENCES public.transactions(transaction_id, case_id) ON DELETE CASCADE;


--
-- Name: transfer_matches fk_transfer_debit_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transfer_matches
    ADD CONSTRAINT fk_transfer_debit_ws FOREIGN KEY (debit_transaction_id, workspace_id) REFERENCES public.transactions(transaction_id, workspace_id) ON DELETE CASCADE;


--
-- Name: transfer_matches fk_transfer_matches_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transfer_matches
    ADD CONSTRAINT fk_transfer_matches_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: transactions fk_txn_account_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT fk_txn_account_case FOREIGN KEY (account_id, case_id) REFERENCES public.bank_accounts(account_id, case_id);


--
-- Name: transactions fk_txn_account_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT fk_txn_account_ws FOREIGN KEY (account_id, workspace_id) REFERENCES public.bank_accounts(account_id, workspace_id);


--
-- Name: transactions fk_txn_case_ws; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT fk_txn_case_ws FOREIGN KEY (case_id, workspace_id) REFERENCES public.cases(case_id, workspace_id) ON DELETE CASCADE;


--
-- Name: transactions fk_txn_statement_account; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT fk_txn_statement_account FOREIGN KEY (statement_id, account_id) REFERENCES public.bank_statements(statement_id, account_id);


--
-- Name: upload_batches fk_upload_batches_uploaded_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.upload_batches
    ADD CONSTRAINT fk_upload_batches_uploaded_by_users FOREIGN KEY (uploaded_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: upload_batches fk_upload_batches_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.upload_batches
    ADD CONSTRAINT fk_upload_batches_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: uploaded_files fk_uploaded_files_duplicate_of_file_id_uploaded_files; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploaded_files
    ADD CONSTRAINT fk_uploaded_files_duplicate_of_file_id_uploaded_files FOREIGN KEY (duplicate_of_file_id) REFERENCES public.uploaded_files(file_id) ON DELETE SET NULL;


--
-- Name: uploaded_files fk_uploaded_files_uploaded_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploaded_files
    ADD CONSTRAINT fk_uploaded_files_uploaded_by_users FOREIGN KEY (uploaded_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- Name: uploaded_files fk_uploaded_files_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.uploaded_files
    ADD CONSTRAINT fk_uploaded_files_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: workspace_members fk_workspace_members_user_id_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_members
    ADD CONSTRAINT fk_workspace_members_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(user_id) ON DELETE CASCADE;


--
-- Name: workspace_members fk_workspace_members_workspace_id_workspaces; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspace_members
    ADD CONSTRAINT fk_workspace_members_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES public.workspaces(workspace_id) ON DELETE CASCADE;


--
-- Name: workspaces fk_workspaces_created_by_users; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspaces
    ADD CONSTRAINT fk_workspaces_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(user_id) ON DELETE SET NULL;


--
-- PostgreSQL database dump complete
--

\unrestrict JSrF5PoWxp8phaeBkSScMYbdxVcJp9nNEglQlQA88TV8vmr1l3Vh5KXwxNhKgJd

