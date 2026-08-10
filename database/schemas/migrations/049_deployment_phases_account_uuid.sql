-- Migration 049: deployment_phases.account_id INTEGER -> UUID
--
-- accounts.id is a UUID, but deployment_phases.account_id was declared INTEGER
-- and the /deployment/{account_id}/... routes were typed int. The dashboard
-- sends the real account UUID, so every request returned 422 and the page
-- silently rendered nothing — which is why the table never had a single row
-- despite get_deployment_status() auto-creating a Phase 1 record on first read.
--
-- The table is empty in every environment, so the column is simply retyped
-- rather than migrated in place.

ALTER TABLE deployment_phases DROP CONSTRAINT IF EXISTS deployment_phases_account_id_key;

ALTER TABLE deployment_phases
    ALTER COLUMN account_id TYPE UUID USING NULL;

ALTER TABLE deployment_phases
    ADD CONSTRAINT deployment_phases_account_id_key UNIQUE (account_id);

ALTER TABLE deployment_phases
    DROP CONSTRAINT IF EXISTS deployment_phases_account_id_fkey;

ALTER TABLE deployment_phases
    ADD CONSTRAINT deployment_phases_account_id_fkey
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE;

ALTER TABLE deployment_phases OWNER TO trading_user;
