-- LS-34: make "Facilities / maintenance issue" and "Potential safety hazard"
-- easier to tell apart (project-owner decision, 2026-12-09: the injury test).
--
-- Claude and Jev both choose a category from these descriptions. The original
-- texts overlapped: a spill or broken glass was both "needs repair or cleaning"
-- and "could cause injury". The new texts say which one to choose.
--
-- Only the original seed text is replaced, so a description an administrator
-- has already edited is kept. No category is added, renamed, or removed.

update public.categories
set description = 'Something in a building or on the grounds that is broken, worn, leaking, dirty, or needs repair or cleaning, and is not likely to hurt someone soon.'
where name = 'Facilities / maintenance issue'
  and description = 'Something in a building or on the grounds that is broken, damaged, leaking, or needs repair or cleaning.';

update public.categories
set description = 'A condition that could injure someone soon if left alone, such as a spill or wet floor in a walkway, exposed wiring, broken glass, a trip hazard, or a blocked exit. Choose this instead of Facilities when the main concern is that someone could be hurt.'
where name = 'Potential safety hazard'
  and description = 'A condition that could cause injury or harm, such as a spill, exposed wiring, broken glass, or a blocked exit.';
