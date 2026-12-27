-- VARIANTS. A product's facts were all filed against the product, so a page could state two safe working loads with
-- nothing to say that one belongs to the Partner version. Each figure now says what it applies to (tools/variants.py):
--   base       the product as normally supplied
--   variant    a separately named model, size or version of it. The variant is an entry of its own under the product
--              (entity kind 'variant', parent_id = the product), and the fact points at it.
--   part       an accessory or component that has a figure of its own (a lifting pole's load is not the bed's)
--   condition  the product, but only in a stated configuration or circumstance (with an extension fitted)
-- The fact stays filed against the product, so nothing that reads a product's facts loses any.
alter type entity_kind add value if not exists 'variant';
alter table fact add column scope text check (scope in ('base', 'variant', 'part', 'condition')),
                 add column scope_label text not null default '',
                 add column variant_id uuid,
                 add column scoped_at timestamptz,
                 add constraint fact_variant_fk foreign key (tenant_id, variant_id) references entity (tenant_id, id);
create index fact_variant on fact (variant_id) where variant_id is not null;
