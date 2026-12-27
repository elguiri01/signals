-- A conversation that was looked at and states no problem is recorded as such, so it is not sent to the model again.
alter table thread_problem alter column problem_id drop not null;
