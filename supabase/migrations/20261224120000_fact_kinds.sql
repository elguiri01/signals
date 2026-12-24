-- 20261224120000_fact_kinds.sql -- new words only, in a file of their own: a new enum value cannot be used in
-- the transaction that adds it, so the rules that use these are in the next file.
--   accepted: stands on the strength of its source under the company's verification policy; no person involved.
--   verified: a named person confirmed it (someone at the company, or its agency on a named person's word).
alter type fact_status add value if not exists 'accepted';
create type fact_kind as enum ('company_statement', 'specification', 'external', 'other');
