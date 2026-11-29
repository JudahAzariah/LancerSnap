// LS-20: the staff-only assignment audit trail.
import assert from 'node:assert/strict';
import { before, describe, it } from 'node:test';

import { asRole, asUser, createDatabase, createUser } from './helpers.mjs';

const STUDENT = '00000000-0000-0000-0000-000000000001';
const STAFF = '00000000-0000-0000-0000-000000000002';

let db;
let reportId;
let teamId;

async function rows(sql, params = []) {
  return (await db.query(sql, params)).rows;
}

before(async () => {
  db = await createDatabase();
  await createUser(db, STUDENT);
  await createUser(db, STAFF);
  await db.query(`update profiles set role = 'staff' where id = $1`, [STAFF]);
  const [location] = await rows('select id from locations limit 1');
  [{ id: teamId }] = await rows(`select id from teams where name like 'Facilities%'`);
  await db.query('insert into team_members (team_id, user_id) values ($1, $2)', [teamId, STAFF]);
  [{ id: reportId }] = await rows(
    `insert into reports (submitter_id, location_id, assigned_team_id, status)
     values ($1, $2, $3, 'assigned') returning id`,
    [STUDENT, location.id, teamId],
  );
  await db.query(
    `insert into assignment_history (report_id, to_team_id, to_assignee_id, actor_id, note)
     values ($1, $2, $3, $3, 'Accepted')`,
    [reportId, teamId, STAFF],
  );
});

describe('assignment history', () => {
  it('records who changed the team or assignee, and when', async () => {
    const [entry] = await rows('select * from assignment_history where report_id = $1', [reportId]);
    assert.equal(entry.to_assignee_id, STAFF);
    assert.equal(entry.actor_id, STAFF);
    assert.ok(entry.created_at instanceof Date);
  });

  it('limits the staff note to 500 characters', async () => {
    await assert.rejects(
      db.query('insert into assignment_history (report_id, note) values ($1, $2)', [
        reportId,
        'x'.repeat(501),
      ]),
    );
  });

  it('cannot be read or written by students or staff directly', async () => {
    for (const user of [STUDENT, STAFF]) {
      await asUser(db, user, async () => {
        assert.deepEqual((await db.query('select * from assignment_history')).rows, []);
        await assert.rejects(
          db.query('insert into assignment_history (report_id) values ($1)', [reportId]),
        );
      });
    }
    await asRole(db, 'anon', async () => {
      await assert.rejects(db.query('select * from assignment_history'));
    });
  });

  it('is removed with its report', async () => {
    await db.query('delete from reports where id = $1', [reportId]);
    const [{ n }] = await rows('select count(*)::int as n from assignment_history');
    assert.equal(n, 0);
  });
});
