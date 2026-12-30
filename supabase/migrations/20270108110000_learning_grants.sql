-- Learning: internal functions are not for signed-in people to call (30 December 2026).
-- New functions are executable by every signed-in person unless that is taken away. The first learning migration took it
-- away from the public and from visitors only, which left learn_tag_add callable by any signed-in person: a tag could
-- have been written on any company. test_learning.py caught it the same day. Only the worker writes tags.
revoke all on function learn_tag_add(uuid, text, text, text, text, text, text, text, numeric, uuid, text, text, uuid), learn_replies_seen(), learn_counts(uuid),
  learn_on_article(), learn_on_conflict(), learn_on_external(), learn_on_fact(), learn_on_free_check(), learn_on_reply(), learn_on_company_leaving(), learn_append_only()
  from public, anon, authenticated;
grant execute on function learn_tag_add(uuid, text, text, text, text, text, text, text, numeric, uuid, text, text, uuid), learn_replies_seen(), learn_counts(uuid) to service_role;
