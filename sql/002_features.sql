-- Additive and safe to re-run: token revocation, activity log, account erasure, retention.
ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version int NOT NULL DEFAULT 0;

CREATE OR REPLACE FUNCTION bump_token_version() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=public AS
$$ UPDATE users SET token_version = token_version + 1 WHERE id = me() $$;

-- A citizen sees their own actions and what officers did on their cases.
CREATE OR REPLACE FUNCTION my_activity() RETURNS TABLE(action varchar, by_you boolean, at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT l.action, l.tenant_id = me(), l.created_at FROM audit_log l
   WHERE l.tenant_id = me() OR l.entity_id IN (SELECT id FROM cases WHERE citizen_id = me())
   ORDER BY l.seq DESC LIMIT 50 $$;

-- Erase personal data. The audit ledger keeps only random ids and action names.
CREATE OR REPLACE FUNCTION erase_me() RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE u uuid := me(); old_email text;
BEGIN
  IF u IS NULL THEN RAISE EXCEPTION 'no user'; END IF;
  SELECT email INTO old_email FROM users WHERE id=u AND role='citizen';
  IF old_email IS NULL THEN RAISE EXCEPTION 'only citizen accounts can be erased here'; END IF;
  DELETE FROM document_attestations WHERE tenant_id=u;
  DELETE FROM correction_drafts WHERE tenant_id=u;
  DELETE FROM conflicts WHERE tenant_id=u;
  DELETE FROM case_evidence WHERE case_id IN (SELECT id FROM cases WHERE citizen_id=u);
  DELETE FROM documents WHERE tenant_id=u;
  UPDATE cases SET resolution_notes='', status=CASE WHEN status IN ('open','in_review') THEN 'rejected' ELSE status END WHERE citizen_id=u;
  DELETE FROM email_otps WHERE email=old_email;
  UPDATE users SET email='erased-'||u::text||'@invalid', full_name='', token_version=token_version+1 WHERE id=u;
  PERFORM totp_off();
END $$;

-- Retention: documents older than N days are removed unless a case is waiting on them.
CREATE OR REPLACE FUNCTION purge_expired(days int) RETURNS int LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE n int;
BEGIN
  DELETE FROM documents d WHERE d.created_at < now() - make_interval(days => greatest(days,1))
    AND NOT EXISTS (SELECT 1 FROM case_evidence e JOIN cases c ON c.id=e.case_id WHERE e.doc_id=d.id AND c.status IN ('open','in_review'));
  GET DIAGNOSTICS n = ROW_COUNT; RETURN n;
END $$;

REVOKE ALL ON FUNCTION bump_token_version(), my_activity(), erase_me(), purge_expired(int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION bump_token_version(), my_activity(), erase_me(), purge_expired(int) TO consolith_app;

ALTER TABLE documents DROP CONSTRAINT IF EXISTS documents_document_type_check;
ALTER TABLE documents ADD CONSTRAINT documents_document_type_check
  CHECK (document_type IN ('aadhaar','pan','passport','marksheet','epfo','voter','dl','birth','bank','community'));

CREATE OR REPLACE FUNCTION audit_head() RETURNS TABLE(entries bigint, head text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT (SELECT count(*) FROM audit_log), current_hash::text FROM audit_log
   WHERE coalesce(my_role(),'') IN ('officer','admin') ORDER BY seq DESC LIMIT 1 $$;
CREATE OR REPLACE FUNCTION audit_hash_at(n bigint) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT current_hash::text FROM audit_log WHERE coalesce(my_role(),'') IN ('officer','admin') ORDER BY seq OFFSET greatest(n-1,0) LIMIT 1 $$;
REVOKE ALL ON FUNCTION audit_head(), audit_hash_at(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit_head(), audit_hash_at(bigint) TO consolith_app;

-- Second sign-in step (authenticator app). The secret is stored encrypted.
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret text NOT NULL DEFAULT '';
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_enabled boolean NOT NULL DEFAULT false;
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_last bigint NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_fails int NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_locked_until timestamptz;

CREATE OR REPLACE FUNCTION totp_begin(p_secret text) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
  UPDATE users SET totp_secret=p_secret WHERE id=me() AND NOT totp_enabled;
  RETURN FOUND;
END $$;
-- A code works once: its time step must be newer than the last one accepted.
CREATE OR REPLACE FUNCTION totp_accept(p_step bigint) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
BEGIN
  UPDATE users SET totp_enabled=true, totp_last=p_step, totp_fails=0 WHERE id=me() AND totp_last < p_step AND totp_secret<>'';
  RETURN FOUND;
END $$;
CREATE OR REPLACE FUNCTION totp_fail() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=public AS
$$ UPDATE users SET totp_fails = CASE WHEN totp_fails >= 4 THEN 0 ELSE totp_fails + 1 END,
   totp_locked_until = CASE WHEN totp_fails >= 4 THEN now() + interval '15 minutes' ELSE totp_locked_until END WHERE id = me() $$;
CREATE OR REPLACE FUNCTION totp_off() RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=public AS
$$ UPDATE users SET totp_enabled=false, totp_secret='', totp_fails=0 WHERE id = me() $$;
REVOKE ALL ON FUNCTION totp_begin(text), totp_accept(bigint), totp_fail(), totp_off() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION totp_begin(text), totp_accept(bigint), totp_fail(), totp_off() TO consolith_app;

-- A person may correct what was read from their own document. Nobody else may, including an officer holding the case.
GRANT UPDATE (extracted_fields, needs_review) ON documents TO consolith_app;
CREATE OR REPLACE FUNCTION owner_only_fields() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF current_user = 'consolith_app' AND me() IS DISTINCT FROM OLD.tenant_id
     AND (NEW.extracted_fields IS DISTINCT FROM OLD.extracted_fields OR NEW.needs_review IS DISTINCT FROM OLD.needs_review)
  THEN RAISE EXCEPTION 'only the owner may change what was read from a document'; END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS documents_owner_fields ON documents;
CREATE TRIGGER documents_owner_fields BEFORE UPDATE ON documents FOR EACH ROW EXECUTE FUNCTION owner_only_fields();
