// LS-30: evidence fields, the bounded-decision audit table, and new review reasons.
import assert from 'node:assert/strict';
import { before, describe, it } from 'node:test';

import { asRole, asUser, createDatabase, createUser } from './helpers.mjs';

const STUDENT = '00000000-0000-0000-0000-000000000001';
const STAFF = '00000000-0000-0000-0000-000000000002';

let db;
let reportId;
let analysisId;

async function rows(sql, params = []) {
  return (await db.query(sql, params)).rows;
}

function decision(fields = {}) {
  const row = {
    processing_status: 'succeeded',
    error_message: null,
    provider: 'mock',
    outcome: 'auto_route',
    confidence: null,
    evidence_sufficient: null,
    ...fields,
  };
  return db.query(
    `insert into ai_decisions (report_id, analysis_id, processing_status, error_message,
       provider, outcome, confidence, evidence_sufficient)
     values ($1, $2, $3, $4, $5, $6, $7, $8) returning id`,
    [
      reportId,
      analysisId,
      row.processing_status,
      row.error_message,
      row.provider,
      row.outcome,
      row.confidence,
      row.evidence_sufficient,
    ],
  );
}

before(async () => {
  db = await createDatabase();
  await createUser(db, STUDENT);
  await createUser(db, STAFF);
  await db.query(`update profiles set role = 'staff' where id = $1`, [STAFF]);
  const [location] = await rows('select id from locations limit 1');
  [{ id: reportId }] = await rows(
    'insert into reports (submitter_id, location_id) values ($1, $2) returning id',
    [STUDENT, location.id],
  );
  [{ id: analysisId }] = await rows(
    `insert into ai_analyses (report_id, processing_status, visible_evidence, photo_quality,
       note_agreement)
     values ($1, 'succeeded', '["A cover appears open"]', 'clear', 'agrees') returning id`,
    [reportId],
  );
});

describe('evidence fields on ai_analyses', () => {
  it('stores visible evidence apart from the summary', async () => {
    const [row] = await rows('select * from ai_analyses where id = $1', [analysisId]);
    assert.deepEqual(row.visible_evidence, ['A cover appears open']);
    assert.equal(row.photo_quality, 'clear');
    assert.equal(row.note_agreement, 'agrees');
  });

  it('only accepts the fixed evidence values', async () => {
    await assert.rejects(
      db.query(`update ai_analyses set photo_quality = 'great' where id = $1`, [analysisId]),
    );
    await assert.rejects(
      db.query(`update ai_analyses set note_agreement = 'maybe' where id = $1`, [analysisId]),
    );
  });
});

describe('ai_decisions audit table', () => {
  it('records a decision with its raw evidence', async () => {
    const [{ id }] = (await decision({ confidence: 0.9, evidence_sufficient: 0.95 })).rows;
    const [row] = await rows('select * from ai_decisions where id = $1', [id]);
    assert.equal(row.outcome, 'auto_route');
    assert.equal(Number(row.confidence), 0.9);
  });

  it('requires an error message exactly when the decision failed', async () => {
    await assert.rejects(decision({ processing_status: 'failed' }));
    await assert.rejects(decision({ error_message: 'timeout' }));
    await decision({
      processing_status: 'failed',
      error_message: 'timeout',
      outcome: 'manual_review',
    });
  });

  it('only accepts known outcomes and probabilities from 0 to 1', async () => {
    await assert.rejects(decision({ outcome: 'route_anyway' }));
    await assert.rejects(decision({ confidence: 1.5 }));
    await assert.rejects(decision({ evidence_sufficient: -0.1 }));
  });

  it('cannot be read or written by students or staff directly', async () => {
    for (const user of [STUDENT, STAFF]) {
      await asUser(db, user, async () => {
        assert.deepEqual((await db.query('select * from ai_decisions')).rows, []);
        await assert.rejects(decision());
      });
    }
    await asRole(db, 'anon', async () => {
      await assert.rejects(db.query('select * from ai_decisions'));
    });
  });
});

describe('review reasons', () => {
  it('accepts the bounded-decision reasons and still rejects unknown ones', async () => {
    for (const reason of [
      'decision_unavailable',
      'decision_failed',
      'decision_no_category',
      'models_disagree',
      'low_confidence',
      'insufficient_evidence',
      'conflicting_evidence',
      'uncertain',
    ]) {
      await db.query('update reports set review_reason = $1 where id = $2', [reason, reportId]);
    }
    await assert.rejects(
      db.query(`update reports set review_reason = 'jev_said_so' where id = $1`, [reportId]),
    );
  });

  it('removes decisions with their report', async () => {
    await db.query('delete from reports where id = $1', [reportId]);
    const [{ n }] = await rows('select count(*)::int as n from ai_decisions');
    assert.equal(n, 0);
  });
});
