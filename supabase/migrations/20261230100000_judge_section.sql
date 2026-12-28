-- The judges are now told which part of the page a sentence sits in (a "not suitable for" item reads differently from a summary).
alter table judge_item add column if not exists section text not null default '';
