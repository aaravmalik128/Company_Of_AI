-- The Researcher is told which of its researches are in the Vault, so it never says that a file was not saved.

GRANT SELECT (tenant_id, run_id, name) ON vault_files TO worker_user;
