-- Pain points and benefits by product. One row is one problem a customer has, said in their words, with what the
-- product does about it and the facts that show it. A row may point at one of the company's pain points (the themes
-- the forum tracker sorts conversations into), which is the link from a product to the conversations worth joining.
-- Rows are written by tools/context.py and replaced on each build; nobody edits them in the app yet.
create table product_point (
  id            uuid primary key default gen_random_uuid(),
  tenant_id     uuid not null references tenant(id) on delete cascade,
  entity_id     uuid not null references entity(id) on delete cascade,
  pain          text not null,
  benefit       text not null,
  pain_point_id uuid references pain_point(id) on delete set null,
  fact_ids      uuid[] not null default '{}',
  position      int not null default 0,
  created_at    timestamptz not null default now()
);
create index product_point_entity on product_point (tenant_id, entity_id, position);
create index product_point_theme on product_point (tenant_id, pain_point_id);
alter table product_point enable row level security;
create policy product_point_read on product_point for select using (tenant_id in (select my_tenants()));
revoke all on product_point from anon, authenticated;
grant select on product_point to authenticated;
