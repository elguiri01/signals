# Signals

"Signals" is a working name and will change. It is kept out of table names and stored data so a rename touches only this repository, the dashboard address and this file.

A company's knowledge base and context layer, the questions its customers are asking in public, and the loop between the two.

- `supabase/migrations/` holds the database schema. Supabase applies new files here to the project when they reach `main`.

Nothing in this repository is a secret. Keys and connection strings live outside it.
- `supabase/SCHEMA.md` explains the schema and walks one real case through it.
- `tools/db.py` connects scripts on the droplet to the database and can dry-run SQL without keeping it.
- `tools/truth.py` builds a client's truth database from a manifest of documents: facts with a quote each, contradictions, gaps, and the questions people ask in public that no fact answers.
