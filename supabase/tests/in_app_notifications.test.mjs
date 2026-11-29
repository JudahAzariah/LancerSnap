// LS-21: in-app student notifications.
import assert from 'node:assert/strict';
import { before, describe, it } from 'node:test';

import { asUser, createDatabase, createUser } from './helpers.mjs';

const STUDENT = '00000000-0000-0000-0000-000000000001';
const OTHER = '00000000-0000-0000-0000-000000000002';

let db;
let reportId;
let historyId;

async function rows(sql, params = []) {
  return (await db.query(sql, params)).rows;
}

async function addNotification(recipient = STUDENT) {
  const [row] = await rows(
    `insert into notifications (report_id, recipient_id, status_history_id, event_type, channel)
     values ($1, $2, $3, 'status_changed', 'in_app') returning id, read_at, delivery_state`,
    [reportId, recipient, historyId],
  );
  return row;
}

before(async () => {
  db = await createDatabase();
  await createUser(db, STUDENT);
  await createUser(db, OTHER);
  const [location] = await rows('select id from locations limit 1');
  [{ id: reportId }] = await rows(
    'insert into reports (submitter_id, location_id) values ($1, $2) returning id',
    [STUDENT, location.id],
  );
  [{ id: historyId }] = await rows(
    `insert into status_history (report_id, from_status, to_status)
     values ($1, 'submitted', 'assigned') returning id`,
    [reportId],
  );
});

describe('in-app notifications', () => {
  it('start unread and pending', async () => {
    const created = await addNotification();
    assert.equal(created.read_at, null);
    assert.equal(created.delivery_state, 'pending');
  });

  it('allow only one notification per status change and student', async () => {
    await assert.rejects(addNotification());
    // A different recipient for the same change is a separate notification.
    await addNotification(OTHER);
  });

  it('are visible only to their own recipient', async () => {
    const seen = await asUser(db, OTHER, async () =>
      (await db.query('select recipient_id from notifications')).rows,
    );
    assert.deepEqual(
      seen.map((n) => n.recipient_id),
      [OTHER],
    );
  });

  it('cannot be marked read by a client directly', async () => {
    await asUser(db, STUDENT, async () => {
      await assert.rejects(db.query('update notifications set read_at = now()'));
    });
  });
});
