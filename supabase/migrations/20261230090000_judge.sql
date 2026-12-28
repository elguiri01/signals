-- Item 7: measuring the statement check. One row per sentence put before the judges, with the facts it cited.
-- 'written' rows are what the writer really produced; 'planted' rows carry a fault we put there, so the right answer is known.
create table if not exists judge_item (
  id uuid primary key default gen_random_uuid(),
  tenant_id uuid not null references tenant(id) on delete cascade,
  kind text not null check (kind in ('SENTENCE','PROBLEM')),
  body text not null,
  facts jsonb not null,
  origin text not null check (origin in ('written','planted')),
  planted text not null default '',
  product text not null default '',
  verdicts jsonb not null default '{}',
  reading boolean,                       -- a third reading by a stronger model: not a person
  reading_note text not null default '',
  label boolean,                         -- a person's ruling: true = the facts state it
  label_by uuid,
  labelled_at timestamptz,
  created_at timestamptz not null default now(),
  unique (tenant_id, body)
);
alter table judge_item enable row level security;
drop policy if exists judge_item_admin on judge_item;
create policy judge_item_admin on judge_item for all using (is_platform_admin()) with check (is_platform_admin());
grant select, update on judge_item to authenticated;
