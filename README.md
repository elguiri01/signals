# VeroContext

Your expertise. Everywhere answers are found.

The product is VeroContext (named by Adrian, 2026-12-23; verocontext.com). It was Fontavera for one day, and fontavera.com redirects to the new address. "Signals" was the working name and survives only as this repository's name and the pilot dashboard's address, neither of which is in table names or stored data.

A company's knowledge base and context layer, the questions its customers are asking in public, and the loop between the two.

- `supabase/migrations/` holds the database schema. Supabase applies new files here to the project when they reach `main`.

Nothing in this repository is a secret. Keys and connection strings live outside it.
- `supabase/SCHEMA.md` explains the schema and walks one real case through it.
- `tools/db.py` connects scripts on the droplet to the database and can dry-run SQL without keeping it.
- `tools/truth.py` builds a client's truth database from a manifest of documents: facts with a quote each, contradictions, gaps, and the questions people ask in public that no fact answers.
