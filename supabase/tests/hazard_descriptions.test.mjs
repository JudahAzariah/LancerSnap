// LS-34: clearer Facilities vs Potential safety hazard descriptions.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { before, describe, it } from 'node:test';
import { fileURLToPath } from 'node:url';

import { createDatabase } from './helpers.mjs';

const MIGRATION = readFileSync(
  join(
    dirname(fileURLToPath(import.meta.url)),
    '..',
    'migrations',
    '20261209000000_clearer_hazard_descriptions.sql',
  ),
  'utf8',
);

const FACILITIES = 'Facilities / maintenance issue';
const HAZARD = 'Potential safety hazard';

const OLD = {
  [FACILITIES]:
    'Something in a building or on the grounds that is broken, damaged, leaking, or needs repair or cleaning.',
  [HAZARD]:
    'A condition that could cause injury or harm, such as a spill, exposed wiring, broken glass, or a blocked exit.',
};
const NEW = {
  [FACILITIES]:
    'Something in a building or on the grounds that is broken, worn, leaking, dirty, or needs repair or cleaning, and is not likely to hurt someone soon.',
  [HAZARD]:
    'A condition that could injure someone soon if left alone, such as a spill or wet floor in a walkway, exposed wiring, broken glass, a trip hazard, or a blocked exit. Choose this instead of Facilities when the main concern is that someone could be hurt.',
};

describe('clearer hazard descriptions (LS-34)', () => {
  let db;

  before(async () => {
    db = await createDatabase();
  });

  async function description(name) {
    const { rows } = await db.query('select description from categories where name = $1', [name]);
    return rows[0].description;
  }

  async function setDescription(name, text) {
    await db.query('update categories set description = $2 where name = $1', [name, text]);
  }

  it('gives both categories the new wording', async () => {
    assert.equal(await description(FACILITIES), NEW[FACILITIES]);
    assert.equal(await description(HAZARD), NEW[HAZARD]);
  });

  it('says which category to choose when someone could be hurt', async () => {
    assert.match(await description(HAZARD), /instead of Facilities/);
    assert.match(await description(FACILITIES), /not likely to hurt someone/);
  });

  it('keeps a description an administrator has edited', async () => {
    const edited = 'Our own wording, set by an administrator.';
    await setDescription(FACILITIES, edited);
    await setDescription(HAZARD, OLD[HAZARD]);
    await db.exec(MIGRATION);
    assert.equal(await description(FACILITIES), edited);
    assert.equal(await description(HAZARD), NEW[HAZARD]);
  });

  it('changes no other category and adds none', async () => {
    const { rows } = await db.query('select count(*)::int as n from categories');
    assert.equal(rows[0].n, 6);
    const other = await db.query(
      `select count(*)::int as n from categories
       where name not in ($1, $2) and description in ($3, $4)`,
      [FACILITIES, HAZARD, NEW[FACILITIES], NEW[HAZARD]],
    );
    assert.equal(other.rows[0].n, 0);
  });
});
