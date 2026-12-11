// Opt-in integration check. Creates one isolated synthetic account; never prints credentials.
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { mkdir, writeFile } from 'node:fs/promises';
import { request as httpRequest } from 'node:http';

if (!process.argv.includes('--run')) {
  console.log('Run explicitly: node scripts/http-smoke.mjs --run [--models]');
  process.exit(0);
}
const base = 'http://127.0.0.1:5173/api/v1';
const withModels = process.argv.includes('--models');
const chatOnly = process.argv.includes('--chat-only');
const report = {
  date: new Date().toISOString(),
  base,
  syntheticDataOnly: true,
  modelsRequested: withModels,
  results: [],
};
let tokens;
let lastHttp = {};
function call(path, method = 'GET', body, access = tokens?.accessToken) {
  return new Promise((resolve, reject) => {
    const payload =
      body === undefined ? undefined : Buffer.from(JSON.stringify(body));
    const req = httpRequest(
      `${base}${path}`,
      {
        method,
        headers: {
          ...(payload
            ? {
                'Content-Type': 'application/json',
                'Content-Length': payload.length,
              }
            : {}),
          ...(access ? { Authorization: `Bearer ${access}` } : {}),
        },
      },
      (res) => {
        const chunks = [];
        res.on('data', (chunk) => chunks.push(chunk));
        res.on('end', () => {
          try {
            const body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
            lastHttp = {
              http: res.statusCode,
              apiCode: typeof body.code === 'number' ? body.code : null,
            };
            resolve({ status: res.statusCode, body });
          } catch {
            reject(new Error('Invalid JSON response'));
          }
        });
      },
    );
    req.setTimeout(path === '/agent/chat' ? 220000 : 15000, () =>
      req.destroy(new Error('HTTP timeout')),
    );
    req.on('error', () => reject(new Error('HTTP transport failed')));
    req.end(payload);
  });
}
async function check(name, action) {
  const started = performance.now();
  try {
    const details = await action();
    const result = {
      name,
      passed: true,
      durationMs: Math.round(performance.now() - started),
      ...details,
    };
    report.results.push(result);
    console.log(JSON.stringify(result));
  } catch {
    const failed = {
      name,
      passed: false,
      durationMs: Math.round(performance.now() - started),
      ...lastHttp,
    };
    report.results.push(failed);
    console.log(JSON.stringify(failed));
    throw new Error(
      `Check failed: ${name}. Response bodies intentionally omitted.`,
    );
  }
}
function success(response, status = 200) {
  assert.equal(response.status, status);
  assert.equal(response.body.code, 0);
  return response.body.data;
}
function week(offset = 0) {
  const d = new Date();
  d.setUTCHours(12, 0, 0, 0);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7) + offset * 7);
  return d.toISOString().slice(0, 10);
}
try {
  await check('Vite proxy to Java health', async () => {
    const r = await call('/health', 'GET', undefined, null);
    success(r);
    return { http: r.status };
  });
  await check('Unauthenticated profile rejected', async () => {
    const r = await call('/health-profile', 'GET', undefined, null);
    assert.equal(r.status, 401);
    return { http: r.status };
  });
  const credentials = {
    email: `web-smoke-${randomUUID()}@example.invalid`,
    password: randomBytes(24).toString('base64url'),
  };
  await check('Synthetic account registration', async () => {
    const r = await call('/auth/register', 'POST', credentials, null);
    const data = success(r, 201);
    assert.equal(data.email, credentials.email);
    return { http: r.status };
  });
  await check('Login contract', async () => {
    const r = await call('/auth/login', 'POST', credentials, null);
    tokens = success(r);
    assert.equal(tokens.tokenType, 'Bearer');
    assert.ok(tokens.accessToken && tokens.refreshToken);
    return { http: r.status };
  });
  if (!chatOnly) {
    await check('New account has no profile', async () => {
      const r = await call('/health-profile');
      assert.equal(r.status, 404);
      return { http: r.status };
    });
    let profile;
    await check('Create synthetic profile with Chinese UTF-8', async () => {
      const r = await call('/health-profile', 'POST', {
        birthYear: 1995,
        heightCm: 170,
        activityLevel: 'LIGHT',
        timezone: 'Asia/Shanghai',
        healthNotes: '前端自动验收虚构资料，非真实健康信息。',
      });
      profile = success(r, 201);
      assert.equal(
        profile.healthNotes,
        '前端自动验收虚构资料，非真实健康信息。',
      );
      return { http: r.status };
    });
    const oldVersion = profile.version;
    await check('Profile versioned PATCH and clearFields', async () => {
      const r = await call('/health-profile', 'PATCH', {
        version: profile.version,
        sleepSchedule: '虚构测试作息',
        clearFields: ['healthNotes'],
      });
      profile = success(r);
      assert.equal(profile.healthNotes, null);
      assert.ok(profile.version > oldVersion);
      return { http: r.status };
    });
    await check('Stale profile version rejected', async () => {
      const r = await call('/health-profile', 'PATCH', {
        version: oldVersion,
        birthYear: 1994,
      });
      assert.equal(r.status, 409);
      return { http: r.status };
    });
    await check('New account goals are empty', async () => {
      assert.deepEqual(success(await call('/health-goals')), []);
      return { http: 200 };
    });
    let goal;
    await check('Create synthetic health goal', async () => {
      const r = await call('/health-goals', 'POST', {
        category: 'EXERCISE',
        title: '前端验收虚构目标',
        targetValue: 30,
        targetUnit: '分钟/周',
      });
      goal = success(r, 201);
      assert.equal(goal.status, 'ACTIVE');
      return { http: r.status };
    });
    await check('Versioned goal status update', async () => {
      const r = await call(`/health-goals/${goal.id}`, 'PATCH', {
        version: goal.version,
        status: 'PAUSED',
      });
      assert.equal(success(r).status, 'PAUSED');
      return { http: r.status };
    });
    let plan;
    await check(
      'Prepare synthetic draft through existing Java API',
      async () => {
        const r = await call('/health-plans/draft', 'POST', {
          weekStartDate: week(),
          aiSummary: '仅用于前端契约验收的虚构计划。',
          items: [
            {
              category: 'BODY',
              title: '验收测试活动',
              description: '测试数据，不是医疗建议。',
              scheduledWeekdays: '1,3,5',
              targetQuantity: 10,
              targetUnit: '分钟',
              sortOrder: 0,
            },
          ],
        });
        plan = success(r);
        assert.equal(plan.status, 'DRAFT');
        return { http: r.status, fixtureSetupOnly: true };
      },
    );
    await check('Plan list contract', async () => {
      const list = success(await call('/health-plans'));
      assert.ok(
        list.some(
          (p) => p.id === plan.id && p.items[0].scheduledWeekdays === '1,3,5',
        ),
      );
      return { http: 200 };
    });
    await check('Confirm plan with exact version', async () => {
      const r = await call(`/health-plans/${plan.id}/confirm`, 'POST', {
        version: plan.version,
      });
      assert.equal(success(r).status, 'CONFIRMED');
      return { http: r.status };
    });
    let assessment;
    const feedback = {
      execution: 'most',
      sleep: 'same',
      feeling: 'normal',
      note: '前端验收虚构反馈。',
    };
    await check('Create completed-week assessment', async () => {
      const r = await call('/health-weekly-assessments', 'POST', {
        weekStartDate: week(-1),
        feedback,
        healthSnapshot: { weightKg: 65, activityMinutes: 30 },
      });
      assessment = success(r, 201);
      assert.equal(assessment.feedback.note, feedback.note);
      return { http: r.status };
    });
    await check('Assessment update uses both versions', async () => {
      const r = await call(`/health-weekly-assessments/${week(-1)}`, 'PATCH', {
        feedbackVersion: assessment.feedback.version,
        snapshotVersion: assessment.healthSnapshot.version,
        feedback: { execution: 'all' },
        healthSnapshot: { activityMinutes: 35 },
        clearFields: ['note'],
      });
      const value = success(r);
      assert.equal(value.feedback.note, null);
      assert.equal(value.healthSnapshot.activityMinutes, 35);
      return { http: r.status };
    });
    await check('Assessment range query', async () => {
      const list = success(
        await call(
          `/health-weekly-assessments?startDate=${week(-2)}&endDate=${week()}`,
        ),
      );
      assert.equal(list.length, 1);
      return { http: 200 };
    });
    await check('Refresh rotates both credentials', async () => {
      const old = tokens;
      const r = await call(
        '/auth/refresh',
        'POST',
        { refreshToken: old.refreshToken },
        null,
      );
      tokens = success(r);
      assert.notEqual(tokens.refreshToken, old.refreshToken);
      assert.notEqual(tokens.accessToken, old.accessToken);
      return { http: r.status };
    });
  }
  if (withModels) {
    let threadId = null;
    for (const [name, message] of [
      ['Greeting', '你好'],
      [
        'Health consultation',
        '虚构验收场景：我想建立规律作息，可以先从哪一个简单习惯开始？请简短回答。',
      ],
      ['Follow-up with same conversation', '能把刚才的建议再总结成一句话吗？'],
    ]) {
      await check(name, async () => {
        const r = await call('/agent/chat', 'POST', { message, threadId });
        const chat = success(r);
        assert.match(
          chat.threadId,
          /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/,
        );
        if (threadId) assert.equal(chat.threadId, threadId);
        threadId = chat.threadId;
        assert.ok(['READY', 'REVIEW', 'REJECT'].includes(chat.status));
        if (chat.status !== 'READY') {
          assert.equal(chat.data, null);
          assert.deepEqual(chat.memoryCandidates, []);
          assert.equal(chat.adjustmentTarget, null);
        } else {
          assert.equal(typeof chat.data, 'string');
          assert.match(chat.data, /[\u4e00-\u9fff]/);
        }
        return {
          http: r.status,
          businessStatus: chat.status,
          intent: chat.intent,
          sameThread: true,
          ready: chat.status === 'READY',
        };
      });
    }
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
} finally {
  if (tokens) {
    try {
      await check('Logout revokes test session', async () => {
        const r = await call('/auth/logout', 'POST');
        success(r);
        const rejected = await call('/health-profile');
        assert.equal(rejected.status, 401);
        return { http: r.status, postLogoutHttp: rejected.status };
      });
    } catch {
      process.exitCode = 1;
    }
  }
  report.passed = report.results.filter((r) => r.passed).length;
  report.failed = report.results.length - report.passed;
  await mkdir('test-results', { recursive: true });
  await writeFile(
    `test-results/http-${chatOnly ? 'chat' : 'smoke'}.json`,
    JSON.stringify(report, null, 2),
  );
  console.log(
    JSON.stringify({
      passed: report.passed,
      failed: report.failed,
      modelsRequested: withModels,
    }),
  );
}
