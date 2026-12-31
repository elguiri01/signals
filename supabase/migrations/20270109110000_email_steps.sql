-- Five more emails may be drafted and approved: the "late or partial" notice and the four return emails.
alter table email_copy drop constraint email_copy_step_check;
alter table email_copy add constraint email_copy_step_check check (step = any (array['confirm', 'problem', 'offer', 'results_first', 'results_done', 'results_late', 'return_free_1', 'return_free_2', 'return_paid_1', 'return_paid_2']));
