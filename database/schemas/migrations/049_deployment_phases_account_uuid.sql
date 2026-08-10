-- Migration 049: deployment_phases.account_id INTEGER -> UUID
--
-- accounts.id is a UUID, but deployment_phases.account_id was declared INTEGER
-- and the /deployment/{account_id}/... routes were typed int. The dashboard
-- sends the real account UUID, so every request returned 422 and the page
-- silently rendered nothing — which is why the feature never worked.
--
-- Any rows present were created by calling the old integer-typed endpoint, so
-- their account_id values are not real account ids and cannot be mapped to a
-- UUID. There is no phase history worth preserving (the feature never ran), so
-- the table is emptied before the column is retyped.

DELETE FROM deployment_phases;

ALTER TABLE deployment_phases DROP CONSTRAINT IF EXISTS deployment_phases_account_id_key;
ALTER TABLE deployment_phases DROP CONSTRAINT IF EXISTS deployment_phases_account_id_fkey;

ALTER TABLE deployment_phases ALTER COLUMN account_id DROP DEFAULT;

ALTER TABLE deployment_phases
    ALTER COLUMN account_id TYPE UUID USING NULL;

ALTER TABLE deployment_phases
    ADD CONSTRAINT deployment_phases_account_id_key UNIQUE (account_id);

ALTER TABLE deployment_phases
    ADD CONSTRAINT deployment_phases_account_id_fkey
    FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE;

ALTER TABLE deployment_phases OWNER TO trading_user;
