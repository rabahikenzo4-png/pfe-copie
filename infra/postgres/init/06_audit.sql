-- Phase 4 : journal d'audit chaîné par hash (ADR 0007). Ajout seul, jamais modifiable.
CREATE TABLE audit_log (
    seq         bigint    PRIMARY KEY,
    ts          text      NOT NULL,   -- UTC, format fixe : YYYY-MM-DDTHH:MM:SS.uuuuuuZ
    actor_sub   text      NOT NULL,
    actor_role  text      NOT NULL,
    event_type  text      NOT NULL,
    payload     text      NOT NULL,   -- JSON canonique (octets exacts couverts par le hash)
    prev_hash   char(64)  NOT NULL,
    hash        char(64)  NOT NULL UNIQUE
);

-- Entrée du hash : champs préfixés par leur longueur en octets (sans ambiguïté de séparateur).
CREATE FUNCTION audit_hash_input(
    p_prev text, p_seq bigint, p_ts text, p_sub text, p_role text, p_event text, p_payload text
) RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT string_agg(octet_length(f)::text || ':' || f, '' ORDER BY ord)
    FROM unnest(ARRAY[p_prev, p_seq::text, p_ts, p_sub, p_role, p_event, p_payload])
         WITH ORDINALITY AS t(f, ord)
$$;

CREATE FUNCTION audit_hash(
    p_prev text, p_seq bigint, p_ts text, p_sub text, p_role text, p_event text, p_payload text
) RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT encode(sha256(convert_to(
        audit_hash_input(p_prev, p_seq, p_ts, p_sub, p_role, p_event, p_payload), 'UTF8')), 'hex')
$$;

-- Aucune modification ni suppression, pour personne.
CREATE FUNCTION audit_log_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log est en ajout seul (% interdit)', TG_OP;
END $$;

CREATE TRIGGER audit_log_no_update_delete
    BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();
CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log FOR EACH STATEMENT EXECUTE FUNCTION audit_log_immutable();

-- Toute insertion (même directe) doit prolonger la chaîne : seq contigu et prev_hash = dernier hash.
CREATE FUNCTION audit_log_continuity() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_seq  bigint;
    v_hash text;
BEGIN
    SELECT a.seq, a.hash INTO v_seq, v_hash FROM audit_log a ORDER BY a.seq DESC LIMIT 1;
    IF NOT FOUND THEN
        v_seq := 0;
        v_hash := repeat('0', 64);
    END IF;
    IF NEW.seq <> v_seq + 1 OR NEW.prev_hash <> v_hash THEN
        RAISE EXCEPTION 'audit_log : la chaîne doit être prolongée (seq %, prev_hash)', v_seq + 1;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER audit_log_chain_continuity
    BEFORE INSERT ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_continuity();

-- Seul point d'écriture : calcule seq, prev_hash et hash sous verrou (pas de bifurcation possible).
CREATE FUNCTION audit_append(
    p_actor_sub text, p_actor_role text, p_event_type text, p_payload text
) RETURNS TABLE (o_seq bigint, o_hash text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_prev text;
    v_seq  bigint;
    v_ts   text;
    v_hash text;
BEGIN
    PERFORM pg_advisory_xact_lock(7040001);
    SELECT a.seq, a.hash INTO v_seq, v_prev FROM audit_log a ORDER BY a.seq DESC LIMIT 1;
    IF NOT FOUND THEN
        v_seq := 0;
        v_prev := repeat('0', 64);
    END IF;
    v_seq := v_seq + 1;
    v_ts := to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"');
    v_hash := audit_hash(v_prev, v_seq, v_ts, p_actor_sub, p_actor_role, p_event_type, p_payload);
    INSERT INTO audit_log (seq, ts, actor_sub, actor_role, event_type, payload, prev_hash, hash)
    VALUES (v_seq, v_ts, p_actor_sub, p_actor_role, p_event_type, p_payload, v_prev, v_hash);
    RETURN QUERY SELECT v_seq, v_hash;
END $$;

-- Droits : l'application écrit via audit_append uniquement ; l'auditeur lit ; personne d'autre.
REVOKE ALL ON audit_log FROM PUBLIC;
REVOKE ALL ON FUNCTION audit_append(text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit_hash(text, bigint, text, text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION audit_hash_input(text, bigint, text, text, text, text, text) FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO sga_audit_writer, sga_auditor;
GRANT EXECUTE ON FUNCTION audit_append(text, text, text, text) TO sga_audit_writer;
GRANT SELECT ON audit_log TO sga_auditor;
-- sga_data_engineer : aucun droit sur audit_log (SoD : ne peut ni lire ni modifier le journal).
