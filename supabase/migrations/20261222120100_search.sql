-- 002_search.sql -- finding the right facts and passages for a question. Needs the pgvector extension
-- (bundled on Supabase and Neon). Kept apart from 001 so the system of record does not depend on it.
-- The embedding width is the model's; 1024 is a placeholder to be set once a model is chosen, and
-- changing it later means re-embedding, not migrating data.

create extension if not exists vector;

create table chunk (
  id          uuid primary key default gen_random_uuid(),
  tenant_id   uuid not null,
  document_id uuid not null,
  ord         integer not null,
  body        text not null,
  embedding   vector(1024),
  unique (tenant_id, document_id, ord),
  foreign key (tenant_id, document_id) references document (tenant_id, id) on delete cascade
);
create index chunk_embedding on chunk using hnsw (embedding vector_cosine_ops);

alter table fact add column embedding vector(1024);
create index fact_embedding on fact using hnsw (embedding vector_cosine_ops);

-- Plain word search as the fallback and the cross-check: product names and model numbers are exact strings
-- that a vector search can miss.
alter table fact  add column tsv tsvector generated always as (to_tsvector('english', statement)) stored;
alter table chunk add column tsv tsvector generated always as (to_tsvector('english', body)) stored;
create index fact_tsv  on fact  using gin (tsv);
create index chunk_tsv on chunk using gin (tsv);
