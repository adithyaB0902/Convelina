-- CONVELINA schema (report Table 5.1). Run as the database owner; the app connects as consolith_app.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='consolith_app') THEN
    CREATE ROLE consolith_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END $$;

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), email varchar(254) UNIQUE NOT NULL,
  firebase_uid varchar(128), role varchar(16) NOT NULL DEFAULT 'citizen' CHECK (role IN ('citizen','officer','admin')),
  full_name varchar(200) NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE documents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES users(id),
  document_type varchar(20) NOT NULL CHECK (document_type IN ('aadhaar','pan','passport','marksheet','epfo')),
  extracted_fields jsonb NOT NULL,              -- {"enc": "<Fernet token>"}
  storage_hash varchar(64) NOT NULL, ocr_confidence real NOT NULL,
  needs_review boolean NOT NULL DEFAULT false, is_verified boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE conflicts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES users(id),
  doc_a_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  doc_b_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  field_name varchar(32) NOT NULL, severity varchar(8) NOT NULL CHECK (severity IN ('HIGH','MEDIUM','LOW')),
  similarity_score double precision NOT NULL, precedence_doc varchar(20), details_enc text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE correction_drafts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES users(id),
  conflict_id uuid REFERENCES conflicts(id) ON DELETE SET NULL, template_type varchar(32) NOT NULL,
  affidavit_text text NOT NULL,                 -- Fernet token
  payload_json text NOT NULL,                   -- canonical signed payload (no demographics)
  status varchar(16) NOT NULL DEFAULT 'draft', created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE signing_keys (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), key_id varchar(32) UNIQUE NOT NULL, public_key_pem text NOT NULL,
  algorithm varchar(16) NOT NULL DEFAULT 'Ed25519', is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE document_attestations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES users(id),
  draft_id uuid NOT NULL REFERENCES correction_drafts(id), key_id varchar(32) NOT NULL REFERENCES signing_keys(key_id),
  kind varchar(16) NOT NULL DEFAULT 'system_seal', signature_bytes bytea NOT NULL,
  document_sha256 varchar(64) NOT NULL, verification_qr text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE cases (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), citizen_id uuid NOT NULL REFERENCES users(id),
  assigned_officer uuid REFERENCES users(id),
  status varchar(16) NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_review','approved','rejected','needs_info')),
  priority varchar(8) NOT NULL DEFAULT 'normal', resolution_notes text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE case_evidence (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), case_id uuid NOT NULL REFERENCES cases(id),
  doc_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE, evidence_type varchar(32) NOT NULL DEFAULT 'identity_document',
  remarks text NOT NULL DEFAULT '', submitted_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE audit_log (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), seq bigint UNIQUE, tenant_id uuid NOT NULL REFERENCES users(id),
  action varchar(64) NOT NULL, entity_id uuid, current_hash varchar(64), prev_hash varchar(64),
  created_at timestamptz NOT NULL DEFAULT now());
CREATE SEQUENCE audit_seq;
CREATE TABLE email_otps (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), email varchar(254) NOT NULL, otp_hash varchar(64) NOT NULL,
  attempts int NOT NULL DEFAULT 0, expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now());

-- Identity of the current request. NULLIF guards against poolers resetting the setting to ''.
CREATE FUNCTION me() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.current_tenant_id', true), '')::uuid $$;
-- Role is read from the table, never from a session variable.
CREATE FUNCTION my_role() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT role FROM users WHERE id = me() $$;
-- SECURITY DEFINER helpers avoid recursive policies.
CREATE FUNCTION officer_has_doc(d uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT my_role()='officer' AND EXISTS(SELECT 1 FROM case_evidence e JOIN cases c ON c.id=e.case_id
     WHERE e.doc_id=d AND c.assigned_officer=me()) $$;
CREATE FUNCTION officer_has_citizen(t uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT my_role()='officer' AND EXISTS(SELECT 1 FROM cases WHERE citizen_id=t AND assigned_officer=me()) $$;
CREATE FUNCTION owns_case(c uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT EXISTS(SELECT 1 FROM cases WHERE id=c AND (citizen_id=me() OR (my_role()='officer' AND assigned_officer=me()))) $$;

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['users','documents','conflicts','correction_drafts','signing_keys','document_attestations',
                           'cases','case_evidence','audit_log','email_otps'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
  END LOOP;
END $$;

CREATE POLICY u_sel ON users FOR SELECT USING (id=me() OR my_role()='admin' OR officer_has_citizen(id));
CREATE POLICY u_upd ON users FOR UPDATE USING (id=me()) WITH CHECK (id=me());
CREATE POLICY d_own ON documents USING (tenant_id=me()) WITH CHECK (tenant_id=me());
CREATE POLICY d_off ON documents FOR SELECT USING (officer_has_doc(id));
CREATE POLICY d_off_u ON documents FOR UPDATE USING (officer_has_doc(id)) WITH CHECK (officer_has_doc(id));
CREATE POLICY c_own ON conflicts USING (tenant_id=me()) WITH CHECK (tenant_id=me());
CREATE POLICY c_off ON conflicts FOR SELECT USING (officer_has_doc(doc_a_id) AND officer_has_doc(doc_b_id));
CREATE POLICY r_own ON correction_drafts USING (tenant_id=me()) WITH CHECK (tenant_id=me());
CREATE POLICY r_off ON correction_drafts FOR SELECT USING (officer_has_citizen(tenant_id));
CREATE POLICY a_own ON document_attestations USING (tenant_id=me()) WITH CHECK (tenant_id=me());
CREATE POLICY a_off ON document_attestations FOR SELECT USING (officer_has_citizen(tenant_id));
CREATE POLICY a_off_i ON document_attestations FOR INSERT WITH CHECK (officer_has_citizen(tenant_id) AND kind='officer_review');
CREATE POLICY k_read ON signing_keys FOR SELECT USING (true);
CREATE POLICY cs_sel ON cases FOR SELECT USING (citizen_id=me() OR (my_role()='officer' AND (assigned_officer=me() OR assigned_officer IS NULL)));
CREATE POLICY cs_ins ON cases FOR INSERT WITH CHECK (citizen_id=me() AND assigned_officer IS NULL AND status='open');
CREATE POLICY cs_upd ON cases FOR UPDATE USING (my_role()='officer' AND (assigned_officer=me() OR assigned_officer IS NULL))
  WITH CHECK (assigned_officer=me());
CREATE POLICY ev_sel ON case_evidence FOR SELECT USING (owns_case(case_id));
CREATE POLICY ev_ins ON case_evidence FOR INSERT WITH CHECK (
  EXISTS(SELECT 1 FROM cases c WHERE c.id=case_id AND c.citizen_id=me())
  AND EXISTS(SELECT 1 FROM documents d WHERE d.id=doc_id AND d.tenant_id=me()));
CREATE POLICY l_ins ON audit_log FOR INSERT WITH CHECK (tenant_id=me());
CREATE POLICY l_sel ON audit_log FOR SELECT USING (tenant_id=me() OR my_role()='admin' OR officer_has_citizen(tenant_id));

-- Anti-escalation
CREATE FUNCTION block_role_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.role IS DISTINCT FROM OLD.role AND me() IS NOT NULL AND my_role() IS DISTINCT FROM 'admin' THEN
    RAISE EXCEPTION 'role change denied';
  END IF; RETURN NEW;
END $$;
CREATE TRIGGER users_role_guard BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION block_role_change();

-- Append-only, hash-chained audit ledger (one global chain, serialised with an advisory lock)
CREATE FUNCTION audit_hash(prev text, t uuid, a text, e uuid, ts timestamptz, s bigint) RETURNS text LANGUAGE sql STABLE AS
$$ SELECT encode(sha256(convert_to(concat_ws('|', prev, t::text, a, coalesce(e::text,''), extract(epoch from ts)::text, s::text),'UTF8')),'hex') $$;
CREATE FUNCTION audit_chain() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(727001);
  NEW.seq := nextval('audit_seq');
  NEW.created_at := clock_timestamp();
  SELECT current_hash INTO NEW.prev_hash FROM audit_log ORDER BY seq DESC LIMIT 1;
  NEW.prev_hash := coalesce(NEW.prev_hash, repeat('0',64));
  NEW.current_hash := audit_hash(NEW.prev_hash, NEW.tenant_id, NEW.action, NEW.entity_id, NEW.created_at, NEW.seq);
  RETURN NEW;
END $$;
CREATE TRIGGER audit_chain_t BEFORE INSERT ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_chain();
CREATE FUNCTION block_audit_log_mutation() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'audit_log is append-only'; END $$;
CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION block_audit_log_mutation();
CREATE FUNCTION audit_verify() RETURNS TABLE(entries bigint, broken_at bigint, head text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE r audit_log; p text := repeat('0',64); n bigint := 0;
BEGIN
  IF coalesce(my_role(),'') NOT IN ('officer','admin') THEN RAISE EXCEPTION 'not allowed'; END IF;
  FOR r IN SELECT * FROM audit_log ORDER BY seq LOOP
    IF r.prev_hash<>p OR r.current_hash<>audit_hash(p,r.tenant_id,r.action,r.entity_id,r.created_at,r.seq) THEN
      RETURN QUERY SELECT n, r.seq, p; RETURN;
    END IF;
    p := r.current_hash; n := n+1;
  END LOOP;
  RETURN QUERY SELECT n, NULL::bigint, p;
END $$;

-- Pre-login operations: the app role has no direct access to these paths.
CREATE FUNCTION otp_create(p_email text, p_hash text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
  IF (SELECT count(*) FROM email_otps WHERE email=p_email AND created_at > now()-interval '10 minutes') >= 3 THEN RETURN false; END IF;
  INSERT INTO email_otps(email,otp_hash,expires_at) VALUES (p_email,p_hash,now()+interval '5 minutes');
  RETURN true;
END $$;
CREATE FUNCTION otp_consume(p_email text, p_hash text, p_name text) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE o email_otps; uid uuid;
BEGIN
  SELECT * INTO o FROM email_otps WHERE email=p_email ORDER BY created_at DESC LIMIT 1 FOR UPDATE;
  IF o.id IS NULL OR o.expires_at < now() OR o.attempts >= 5 THEN RETURN NULL; END IF;
  IF o.otp_hash <> p_hash THEN UPDATE email_otps SET attempts=attempts+1 WHERE id=o.id; RETURN NULL; END IF;
  DELETE FROM email_otps WHERE email=p_email;
  INSERT INTO users(email,full_name) VALUES (p_email,p_name) ON CONFLICT (email) DO NOTHING;
  SELECT id INTO uid FROM users WHERE email=p_email;
  RETURN uid;
END $$;
CREATE FUNCTION set_role(p_email text, p_role text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
  IF my_role() IS DISTINCT FROM 'admin' THEN RAISE EXCEPTION 'admin only'; END IF;
  UPDATE users SET role=p_role WHERE email=p_email AND id<>me();
  RETURN FOUND;
END $$;
CREATE FUNCTION register_key(p_key_id text, p_pem text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
  IF EXISTS(SELECT 1 FROM signing_keys WHERE key_id=p_key_id) THEN RETURN; END IF;
  IF EXISTS(SELECT 1 FROM signing_keys) AND my_role() IS DISTINCT FROM 'admin' THEN RAISE EXCEPTION 'admin only'; END IF;
  UPDATE signing_keys SET is_active=false;
  INSERT INTO signing_keys(key_id,public_key_pem) VALUES (p_key_id,p_pem);
END $$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO consolith_app;
GRANT USAGE ON SCHEMA public TO consolith_app;
GRANT SELECT ON users, signing_keys TO consolith_app;
GRANT UPDATE (full_name) ON users TO consolith_app;
GRANT SELECT, INSERT, DELETE ON documents, conflicts TO consolith_app;
GRANT UPDATE (is_verified) ON documents TO consolith_app;
GRANT SELECT, INSERT ON correction_drafts, document_attestations, cases, case_evidence, audit_log TO consolith_app;
GRANT UPDATE (status, assigned_officer, resolution_notes) ON cases TO consolith_app;
