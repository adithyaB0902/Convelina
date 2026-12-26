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
  CHECK (document_type IN ('aadhaar','pan','passport','marksheet','epfo','voter','dl','birth'));

CREATE OR REPLACE FUNCTION audit_head() RETURNS TABLE(entries bigint, head text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT (SELECT count(*) FROM audit_log), current_hash::text FROM audit_log
   WHERE coalesce(my_role(),'') IN ('officer','admin') ORDER BY seq DESC LIMIT 1 $$;
CREATE OR REPLACE FUNCTION audit_hash_at(n bigint) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS
$$ SELECT current_hash::text FROM audit_log WHERE coalesce(my_role(),'') IN ('officer','admin') ORDER BY seq OFFSET greatest(n-1,0) LIMIT 1 $$;
REVOKE ALL ON FUNCTION audit_head(), audit_hash_at(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit_head(), audit_hash_at(bigint) TO consolith_app;
