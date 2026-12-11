// Explicit opt-in. Synthetic accounts only; credentials and response bodies never leave memory.
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { request } from 'node:http';
import { mkdir, writeFile } from 'node:fs/promises';

if (!process.argv.includes('--run')) {
  console.log('node scripts/business-http.mjs --run');
  process.exit(0);
}
const base = 'http://127.0.0.1:5173/api/v1';
const report = {
  startedAt: new Date().toISOString(),
  base,
  syntheticOnly: true,
  modelRequests: 0,
  cases: [],
};
const accounts = [];
function call(account, path, method = 'GET', body) {
  return new Promise((resolve, reject) => {
    const bytes =
      body === undefined ? undefined : Buffer.from(JSON.stringify(body));
    const req = request(
      base + path,
      {
        method,
        headers: {
          ...(account?.tokens
            ? { Authorization: `Bearer ${account.tokens.accessToken}` }
            : {}),
          ...(bytes
            ? {
                'Content-Type': 'application/json',
                'Content-Length': bytes.length,
              }
            : {}),
        },
      },
      (res) => {
        const chunks = [];
        res.on('data', (chunk) => chunks.push(chunk));
        res.on('end', () => {
          try {
            resolve({
              status: res.statusCode,
              body: JSON.parse(Buffer.concat(chunks).toString('utf8')),
            });
          } catch {
            reject(new Error('Invalid JSON response'));
          }
        });
      },
    );
    req.setTimeout(15000, () => req.destroy(new Error('HTTP timeout')));
    req.on('error', () => reject(new Error('HTTP transport failed')));
    req.end(bytes);
  });
}
function ok(r, status = 200) {
  assert.equal(r.status, status);
  assert.equal(r.body.code, 0);
  return r.body.data;
}
function denied(r, status) {
  assert.equal(r.status, status);
  assert.equal(r.body.data, null);
}
function differencePaths(a, b, path = '') {
  if (Object.is(a, b)) return [];
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object')
    return [path || '(scalar)'];
  return [...new Set([...Object.keys(a), ...Object.keys(b)])].flatMap((k) =>
    differencePaths(a[k], b[k], path ? `${path}.${k}` : k),
  );
}
function week(offset = 0) {
  const date = new Date();
  date.setUTCHours(12, 0, 0, 0);
  date.setUTCDate(
    date.getUTCDate() - ((date.getUTCDay() + 6) % 7) + 7 * offset,
  );
  return date.toISOString().slice(0, 10);
}
function plusDays(date, days) {
  const d = new Date(`${date}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}
async function check(id, name, action) {
  const start = performance.now();
  let result;
  try {
    const details = await action();
    result = { id, name, passed: true, ...details };
  } catch (e) {
    // Assertion payloads may contain tokens or profile data: persist only scalar HTTP/version evidence explicitly returned.
    result = {
      id,
      name,
      passed: false,
      errorType: e.name,
      message: 'Assertion or request failed; response omitted',
      differencePaths: differencePaths(e.actual, e.expected).slice(0, 20),
      ...(typeof e.actual === 'number' && typeof e.expected === 'number'
        ? { actual: e.actual, expected: e.expected }
        : {}),
    };
  }
  result.durationMs = Math.round(performance.now() - start);
  report.cases.push(result);
  console.log(JSON.stringify(result));
  return result.passed;
}
async function account(label) {
  const a = {
    label,
    credentials: {
      email: `business-${randomUUID()}@example.invalid`,
      password: randomBytes(24).toString('base64url'),
    },
  };
  a.userId = ok(
    await call(null, '/auth/register', 'POST', a.credentials),
    201,
  ).id;
  a.tokens = ok(await call(null, '/auth/login', 'POST', a.credentials));
  accounts.push(a);
  return a;
}
const profileInput = {
  birthYear: 1995,
  heightCm: 170.25,
  activityLevel: 'LIGHT',
  timezone: 'Asia/Shanghai',
  healthNotes: '业务验收虚构资料',
  sleepSchedule: '虚构作息',
};
const feedback = {
  execution: 'most',
  sleep: 'same',
  feeling: 'normal',
  note: '虚构周反馈',
};
const assessmentInput = (offset) => ({
  weekStartDate: week(offset),
  feedback,
  healthSnapshot: { weightKg: 65.5, activityMinutes: 0 },
});
const draftInput = (offset = 0) => ({
  weekStartDate: week(offset),
  aiSummary: '固定虚构摘要',
  items: [
    {
      category: 'BODY',
      title: '虚构活动',
      description: '仅验收',
      scheduledWeekdays: '1,3,5',
      targetQuantity: 10,
      targetUnit: '分钟',
      sortOrder: 1,
    },
    {
      category: 'SLEEP',
      title: '虚构作息',
      scheduledWeekdays: '2,4',
      targetQuantity: 1,
      targetUnit: '次',
      sortOrder: 0,
    },
  ],
});
try {
  ok(await call(null, '/health'));
  const a = await account('A');
  const b = await account('B');
  await check(
    'AUTH-02',
    'protected request, duplicate registration, wrong password',
    async () => {
      denied(await call(null, '/health-profile'), 401);
      denied(await call(null, '/auth/register', 'POST', a.credentials), 409);
      denied(
        await call(null, '/auth/login', 'POST', {
          ...a.credentials,
          password: 'wrong-test-password',
        }),
        401,
      );
    },
  );
  await check(
    'AUTH-03',
    'invalid email, blank/short password, UTF-8 password limit',
    async () => {
      for (const credentials of [
        { email: 'invalid', password: 'abcdefgh' },
        { email: `invalid-${randomUUID()}@example.invalid`, password: 'short' },
        {
          email: `invalid-${randomUUID()}@example.invalid`,
          password: '中'.repeat(25),
        },
      ]) {
        denied(await call(null, '/auth/register', 'POST', credentials), 400);
      }
    },
  );
  await check(
    'WEEK-01',
    'missing profile rejects assessment without creating partial rows',
    async () => {
      denied(
        await call(
          a,
          '/health-weekly-assessments',
          'POST',
          assessmentInput(-1),
        ),
        404,
      );
      denied(await call(a, `/health-weekly-assessments/${week(-1)}`), 404);
    },
  );
  let profile = ok(await call(a, '/health-profile', 'POST', profileInput), 201);
  await check(
    'PRO-01',
    'Chinese profile and enum/decimal/timezone round trip',
    async () => {
      const p = ok(await call(a, '/health-profile'));
      for (const key of Object.keys(profileInput))
        assert.equal(p[key], profileInput[key]);
    },
  );
  await check(
    'PRO-04',
    'concurrent profile creation creates exactly one',
    async () => {
      const results = await Promise.all([
        call(b, '/health-profile', 'POST', profileInput),
        call(b, '/health-profile', 'POST', profileInput),
      ]);
      assert.deepEqual(results.map((r) => r.status).sort(), [201, 409]);
      assert.equal(
        ok(await call(b, '/health-profile')).birthYear,
        profileInput.birthYear,
      );
    },
  );
  await check(
    'PRO-02',
    'partial update preserves omitted fields and increments version',
    async () => {
      const old = profile;
      profile = ok(
        await call(a, '/health-profile', 'PATCH', {
          version: old.version,
          birthYear: 1994,
        }),
      );
      assert.ok(profile.version > old.version);
      assert.equal(profile.heightCm, old.heightCm);
      assert.equal(ok(await call(a, '/health-profile')).birthYear, 1994);
    },
  );
  await check(
    'PRO-03',
    'null preserves fields; explicit clear; invalid clear never changes state',
    async () => {
      profile = ok(
        await call(a, '/health-profile', 'PATCH', {
          version: profile.version,
          healthNotes: null,
        }),
      );
      assert.equal(profile.healthNotes, profileInput.healthNotes);
      for (const extra of [
        { clearFields: ['unknown'] },
        { clearFields: ['healthNotes', 'healthNotes'] },
        { healthNotes: '冲突', clearFields: ['healthNotes'] },
      ]) {
        denied(
          await call(a, '/health-profile', 'PATCH', {
            version: profile.version,
            ...extra,
          }),
          400,
        );
        assert.deepEqual(ok(await call(a, '/health-profile')), profile);
      }
      profile = ok(
        await call(a, '/health-profile', 'PATCH', {
          version: profile.version,
          clearFields: ['healthNotes'],
        }),
      );
      assert.equal(profile.healthNotes, null);
    },
  );
  await check(
    'PRO-05',
    'same-version concurrent profile writes have one winner',
    async () => {
      const results = await Promise.all(
        [1992, 1993].map((birthYear) =>
          call(a, '/health-profile', 'PATCH', {
            version: profile.version,
            birthYear,
          }),
        ),
      );
      assert.deepEqual(results.map((r) => r.status).sort(), [200, 409]);
      profile = ok(await call(a, '/health-profile'));
      assert.equal(
        profile.birthYear,
        ok(results.find((r) => r.status === 200)).birthYear,
      );
    },
  );
  await check(
    'PRO-06',
    'invalid year/height/precision/enum/timezone/notes leave profile intact',
    async () => {
      for (const extra of [
        { birthYear: 1899 },
        { heightCm: 301 },
        { heightCm: 170.123 },
        { activityLevel: 'UNKNOWN' },
        { timezone: 'Invalid/Zone' },
        { healthNotes: 'a'.repeat(1001) },
      ]) {
        denied(
          await call(a, '/health-profile', 'PATCH', {
            version: profile.version,
            ...extra,
          }),
          400,
        );
        assert.deepEqual(ok(await call(a, '/health-profile')), profile);
      }
    },
  );
  let goal = ok(
    await call(a, '/health-goals', 'POST', {
      category: 'EXERCISE',
      title: '虚构目标',
      description: '待清空',
      targetValue: 0,
      targetUnit: '分钟',
      targetDate: week(2),
    }),
    201,
  );
  const goalRead = async () =>
    ok(await call(a, '/health-goals')).find((g) => g.id === goal.id);
  await check('GOAL-01', 'create/edit/list goal round trip', async () => {
    goal = ok(
      await call(a, `/health-goals/${goal.id}`, 'PATCH', {
        version: goal.version,
        title: '虚构目标已编辑',
      }),
    );
    assert.deepEqual(await goalRead(), goal);
  });
  await check(
    'GOAL-02',
    'zero target preserved; unpaired, negative, overprecision targets rejected',
    async () => {
      assert.equal(goal.targetValue, 0);
      for (const extra of [
        { targetValue: -1 },
        { targetValue: 1.234 },
        { targetValue: 1, targetUnit: null },
        { targetUnit: '次' },
      ]) {
        denied(
          await call(a, '/health-goals', 'POST', {
            category: 'BODY',
            title: 'invalid synthetic',
            ...extra,
          }),
          400,
        );
      }
      assert.deepEqual(await goalRead(), goal);
    },
  );
  await check('GOAL-03', 'ACTIVE -> PAUSED -> ACTIVE', async () => {
    for (const status of ['PAUSED', 'ACTIVE']) {
      goal = ok(
        await call(a, `/health-goals/${goal.id}`, 'PATCH', {
          version: goal.version,
          status,
        }),
      );
      assert.equal((await goalRead()).status, status);
    }
  });
  await check(
    'GOAL-05',
    'clear target pair, description, date; reject stale and blank/unknown updates',
    async () => {
      const old = goal.version;
      goal = ok(
        await call(a, `/health-goals/${goal.id}`, 'PATCH', {
          version: goal.version,
          clearFields: ['description', 'target', 'targetDate'],
        }),
      );
      for (const key of [
        'description',
        'targetValue',
        'targetUnit',
        'targetDate',
      ])
        assert.equal(goal[key], null);
      denied(
        await call(a, `/health-goals/${goal.id}`, 'PATCH', {
          version: old,
          title: 'stale',
        }),
        409,
      );
      for (const extra of [{ title: ' ' }, { clearFields: ['unknown'] }])
        denied(
          await call(a, `/health-goals/${goal.id}`, 'PATCH', {
            version: goal.version,
            ...extra,
          }),
          400,
        );
      assert.deepEqual(await goalRead(), goal);
    },
  );
  await check(
    'GOAL-06',
    'concurrent edit/end rejects stale write; final state matches winner',
    async () => {
      const results = await Promise.all(
        [{ title: '并发编辑' }, { status: 'COMPLETED' }].map((extra) =>
          call(a, `/health-goals/${goal.id}`, 'PATCH', {
            version: goal.version,
            ...extra,
          }),
        ),
      );
      assert.deepEqual(results.map((r) => r.status).sort(), [200, 409]);
      goal = await goalRead();
      assert.deepEqual(goal, ok(results.find((r) => r.status === 200)));
    },
  );
  await check(
    'GOAL-04',
    'ended goal cannot be edited or restored',
    async () => {
      if (goal.status !== 'COMPLETED')
        goal = ok(
          await call(a, `/health-goals/${goal.id}`, 'PATCH', {
            version: goal.version,
            status: 'COMPLETED',
          }),
        );
      for (const extra of [{ title: 'ended-edit' }, { status: 'ACTIVE' }])
        denied(
          await call(a, `/health-goals/${goal.id}`, 'PATCH', {
            version: goal.version,
            ...extra,
          }),
          409,
        );
      assert.deepEqual(await goalRead(), goal);
    },
  );
  let plan = ok(await call(a, '/health-plans/draft', 'POST', draftInput()));
  await check(
    'PLAN-01',
    'plan read sorts items and preserves weekdays/category',
    async () => {
      plan = ok(await call(a, `/health-plans/${week()}`));
      assert.deepEqual(
        plan.items.map((i) => i.sortOrder),
        [0, 1],
      );
      assert.equal(plan.items[1].scheduledWeekdays, '1,3,5');
      assert.equal(plan.items[1].category, 'BODY');
    },
  );
  await check(
    'PLAN-06',
    'invalid drafts do not replace existing content',
    async () => {
      for (const mutate of [
        (d) => {
          d.weekStartDate = plusDays(week(), 1);
        },
        (d) => {
          d.items[0].scheduledWeekdays = '1,1';
        },
        (d) => {
          d.items[0].category = 'exercise';
        },
        (d) => {
          d.items = [];
        },
        (d) => {
          d.items[0].targetQuantity = 0;
        },
        (d) => {
          d.items[0].title = 'a'.repeat(151);
        },
      ]) {
        const input = draftInput();
        mutate(input);
        denied(await call(a, '/health-plans/draft', 'POST', input), 400);
        assert.deepEqual(ok(await call(a, `/health-plans/${week()}`)), plan);
      }
    },
  );
  await check('PLAN-02', 'draft replacement removes old items', async () => {
    const replacement = draftInput();
    replacement.aiSummary = '另一份虚构摘要';
    replacement.items = [replacement.items[0]];
    plan = ok(await call(a, '/health-plans/draft', 'POST', replacement));
    assert.equal(plan.items.length, 1);
    assert.deepEqual(ok(await call(a, `/health-plans/${week()}`)), plan);
  });
  await check(
    'PLAN-03/04',
    'exact confirmation persists; repeated/stale confirmation and overwrite denied',
    async () => {
      const old = plan.version;
      plan = ok(
        await call(a, `/health-plans/${plan.id}/confirm`, 'POST', {
          version: old,
        }),
      );
      assert.equal(plan.status, 'CONFIRMED');
      assert.deepEqual(ok(await call(a, `/health-plans/${week()}`)), plan);
      for (const version of [old, plan.version])
        denied(
          await call(a, `/health-plans/${plan.id}/confirm`, 'POST', {
            version,
          }),
          409,
        );
      denied(await call(a, '/health-plans/draft', 'POST', draftInput()), 409);
      assert.deepEqual(ok(await call(a, `/health-plans/${week()}`)), plan);
    },
  );
  await check(
    'PLAN-05',
    'item-only replacement advances version; old confirmation must fail',
    async () => {
      const input = draftInput(1);
      const original = ok(await call(a, '/health-plans/draft', 'POST', input));
      input.items[0].targetQuantity = 20;
      const changed = ok(await call(a, '/health-plans/draft', 'POST', input));
      const response = await call(
        a,
        `/health-plans/${original.id}/confirm`,
        'POST',
        { version: original.version },
      );
      const observed = ok(await call(a, `/health-plans/${week(1)}`));
      report.planVersionEvidence = {
        originalVersion: original.version,
        replacedVersion: changed.version,
        staleConfirmHttp: response.status,
        persistedStatus: observed.status,
        persistedQuantity: observed.items.find((i) => i.category === 'BODY')
          .targetQuantity,
      };
      assert.ok(changed.version > original.version);
      denied(response, 409);
      assert.equal(observed.status, 'DRAFT');
    },
  );
  let assessment = ok(
    await call(a, '/health-weekly-assessments', 'POST', assessmentInput(-1)),
    201,
  );
  await check(
    'WEEK-02',
    'zero metrics, explicit clearing and feedback persisted',
    async () => {
      assert.equal(assessment.healthSnapshot.activityMinutes, 0);
      assessment = ok(
        await call(a, `/health-weekly-assessments/${week(-1)}`, 'PATCH', {
          feedbackVersion: assessment.feedback.version,
          snapshotVersion: assessment.healthSnapshot.version,
          feedback: { execution: 'all' },
          healthSnapshot: { avgSleepMinutes: 0 },
          clearFields: ['note', 'weightKg'],
        }),
      );
      assert.equal(assessment.feedback.note, null);
      assert.equal(assessment.healthSnapshot.weightKg, null);
      assert.equal(assessment.healthSnapshot.avgSleepMinutes, 0);
      assert.deepEqual(
        ok(await call(a, `/health-weekly-assessments/${week(-1)}`)),
        assessment,
      );
    },
  );
  await check(
    'WEEK-03',
    'current/future/non-Monday assessments rejected',
    async () => {
      for (const date of [week(), week(1), plusDays(week(-3), 1)])
        denied(
          await call(a, '/health-weekly-assessments', 'POST', {
            ...assessmentInput(-3),
            weekStartDate: date,
          }),
          400,
        );
    },
  );
  await check(
    'WEEK-04',
    'concurrent duplicate week creates one feedback/snapshot pair',
    async () => {
      const results = await Promise.all([
        call(a, '/health-weekly-assessments', 'POST', assessmentInput(-2)),
        call(a, '/health-weekly-assessments', 'POST', assessmentInput(-2)),
      ]);
      assert.deepEqual(results.map((r) => r.status).sort(), [201, 409]);
      assert.deepEqual(
        ok(await call(a, `/health-weekly-assessments/${week(-2)}`)),
        ok(
          results.find((r) => r.status === 201),
          201,
        ),
      );
    },
  );
  await check(
    'WEEK-05',
    'feedback-only and metrics-only versions update independently',
    async () => {
      let before = assessment;
      assessment = ok(
        await call(a, `/health-weekly-assessments/${week(-1)}`, 'PATCH', {
          feedbackVersion: before.feedback.version,
          feedback: { feeling: 'good' },
        }),
      );
      assert.ok(assessment.feedback.version > before.feedback.version);
      assert.equal(
        assessment.healthSnapshot.version,
        before.healthSnapshot.version,
      );
      before = assessment;
      assessment = ok(
        await call(a, `/health-weekly-assessments/${week(-1)}`, 'PATCH', {
          snapshotVersion: before.healthSnapshot.version,
          healthSnapshot: { activityMinutes: 10 },
        }),
      );
      assert.ok(
        assessment.healthSnapshot.version > before.healthSnapshot.version,
      );
      assert.equal(assessment.feedback.version, before.feedback.version);
    },
  );
  await check(
    'WEEK-06',
    'one stale version rejects entire mixed transaction',
    async () => {
      for (const stale of ['feedbackVersion', 'snapshotVersion']) {
        const input = {
          feedbackVersion: assessment.feedback.version,
          snapshotVersion: assessment.healthSnapshot.version,
          feedback: { execution: 'few' },
          healthSnapshot: { activityMinutes: 99 },
        };
        input[stale] -= 1;
        denied(
          await call(
            a,
            `/health-weekly-assessments/${week(-1)}`,
            'PATCH',
            input,
          ),
          409,
        );
        assert.deepEqual(
          ok(await call(a, `/health-weekly-assessments/${week(-1)}`)),
          assessment,
        );
      }
    },
  );
  await check(
    'WEEK-07',
    'historical profile snapshot immutable; next week uses changed profile',
    async () => {
      const oldYear = assessment.healthSnapshot.birthYear;
      profile = ok(
        await call(a, '/health-profile', 'PATCH', {
          version: profile.version,
          birthYear: 1991,
        }),
      );
      assert.equal(
        ok(await call(a, `/health-weekly-assessments/${week(-1)}`))
          .healthSnapshot.birthYear,
        oldYear,
      );
      const next = ok(
        await call(
          a,
          '/health-weekly-assessments',
          'POST',
          assessmentInput(-3),
        ),
        201,
      );
      assert.equal(next.healthSnapshot.birthYear, 1991);
    },
  );
  await check(
    'WEEK-08',
    'date ranges: endpoints, empty, reversed, 366/367 day difference',
    async () => {
      const query = (start, end) =>
        call(a, `/health-weekly-assessments?startDate=${start}&endDate=${end}`);
      assert.equal(ok(await query(week(-3), week(-1))).length, 3);
      assert.deepEqual(ok(await query(week(-10), week(-9))), []);
      denied(await query(week(-1), week(-3)), 400);
      ok(await query(week(-3), plusDays(week(-3), 366)));
      denied(await query(week(-3), plusDays(week(-3), 367)), 400);
    },
  );
  await check(
    'ISO-01',
    'other account cannot mutate goal/confirm plan; own list/profile isolated',
    async () => {
      denied(
        await call(b, `/health-goals/${goal.id}`, 'PATCH', {
          version: goal.version,
          title: 'cross-user',
        }),
        404,
      );
      denied(
        await call(b, `/health-plans/${plan.id}/confirm`, 'POST', {
          version: plan.version,
        }),
        404,
      );
      assert.deepEqual(ok(await call(b, '/health-goals')), []);
      assert.deepEqual(ok(await call(b, '/health-plans')), []);
      assert.notEqual(ok(await call(b, '/health-profile')).id, profile.id);
      assert.deepEqual(await goalRead(), goal);
      assert.deepEqual(ok(await call(a, `/health-plans/${week()}`)), plan);
    },
  );
  await check(
    'ISO-02',
    'same-week records belong to principal; injected userId ignored',
    async () => {
      const own = ok(
        await call(b, '/health-weekly-assessments', 'POST', {
          ...assessmentInput(-1),
          userId: a.userId,
          feedback: { ...feedback, note: '用户B虚构反馈' },
        }),
        201,
      );
      assert.notEqual(own.feedback.id, assessment.feedback.id);
      assert.deepEqual(
        ok(await call(a, `/health-weekly-assessments/${week(-1)}`)),
        assessment,
      );
      assert.equal(
        ok(await call(b, `/health-weekly-assessments/${week(-1)}`)).feedback
          .note,
        '用户B虚构反馈',
      );
    },
  );
  await check(
    'AUTH-01/08',
    'logout denies old access; re-login preserves profile; refresh rotates credentials',
    async () => {
      const old = a.tokens;
      ok(await call(a, '/auth/logout', 'POST'));
      denied(await call(a, '/health-profile'), 401);
      denied(
        await call(null, '/auth/refresh', 'POST', {
          refreshToken: old.refreshToken,
        }),
        401,
      );
      a.tokens = ok(await call(null, '/auth/login', 'POST', a.credentials));
      assert.deepEqual(ok(await call(a, '/health-profile')), profile);
      const current = a.tokens;
      a.tokens = ok(
        await call(null, '/auth/refresh', 'POST', {
          refreshToken: current.refreshToken,
        }),
      );
      assert.notEqual(a.tokens.refreshToken, current.refreshToken);
      denied(
        await call(null, '/auth/refresh', 'POST', {
          refreshToken: current.refreshToken,
        }),
        401,
      );
    },
  );
} catch (e) {
  report.setupFailure = {
    errorType: e.name,
    message: 'Setup/transport failed; private response omitted',
  };
  process.exitCode = 1;
} finally {
  for (const a of accounts) {
    try {
      ok(await call(a, '/auth/logout', 'POST'));
    } catch {
      report.logoutFailure = true;
    }
  }
  report.finishedAt = new Date().toISOString();
  report.passed = report.cases.filter((c) => c.passed).length;
  report.failed = report.cases.filter((c) => !c.passed).length;
  await mkdir('test-results', { recursive: true });
  await writeFile(
    'test-results/business-http.json',
    JSON.stringify(report, null, 2),
  );
  console.log(
    JSON.stringify({
      passed: report.passed,
      failed: report.failed,
      setupFailure: report.setupFailure,
      planVersionEvidence: report.planVersionEvidence,
    }),
  );
  if (report.failed) process.exitCode = 1;
}
