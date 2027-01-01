-- Work from a card has no chat, so the worker takes the company file that was changed last. For that it has to see when.
GRANT SELECT (updated_at) ON vault_files TO worker_user;
