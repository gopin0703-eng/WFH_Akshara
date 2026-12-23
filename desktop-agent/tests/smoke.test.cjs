const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const { OfflineEventQueue } = require('../src/offlineQueue.cjs');

// 1. Verify electron binary exists
const electronExe = require('electron');
assert(fs.existsSync(electronExe), `Electron binary missing at ${electronExe}`);

// 2. Verify headless Electron startup & clean exit
const cleanEnv = { ...process.env, AKSHARA_HEADLESS_SMOKE: '1' };
delete cleanEnv.ELECTRON_RUN_AS_NODE;
const res = spawnSync(electronExe, ['.'], {
  cwd: path.resolve(__dirname, '..'),
  env: cleanEnv,
  timeout: 15000,
});
assert.strictEqual(res.status, 0, `Electron exited with status ${res.status}`);

// 3. Verify offline queue deduplication & backoff flush
const tmpFile = path.join(__dirname, 'tmp_queue.json');
if (fs.existsSync(tmpFile)) fs.unlinkSync(tmpFile);
const q = new OfflineEventQueue(tmpFile);
assert.strictEqual(q.enqueue({ event_uid: 'u-1', active_seconds: 15 }), true);
assert.strictEqual(q.enqueue({ event_uid: 'u-1', active_seconds: 15 }), false);
assert.strictEqual(q.size(), 1);
assert(q.nextBackoffMs() >= 2000);
fs.unlinkSync(tmpFile);

console.log('Electron smoke tests PASSED');
