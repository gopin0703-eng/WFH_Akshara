const fs = require('fs');
const path = require('path');

class OfflineEventQueue {
  constructor(storagePath) {
    this.storagePath = storagePath;
    this.events = [];
    this.retryCount = 0;
    this.load();
  }

  load() {
    try {
      if (this.storagePath && fs.existsSync(this.storagePath)) {
        const raw = fs.readFileSync(this.storagePath, 'utf-8');
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) this.events = parsed;
      }
    } catch {
      this.events = [];
    }
  }

  save() {
    if (!this.storagePath) return;
    fs.mkdirSync(path.dirname(this.storagePath), { recursive: true });
    fs.writeFileSync(this.storagePath, JSON.stringify(this.events, null, 2), 'utf-8');
  }

  enqueue(evt) {
    if (!evt || !evt.event_uid) return false;
    if (this.events.some((e) => e.event_uid === evt.event_uid)) return false;
    this.events.push({ ...evt, is_offline_synced: true });
    this.save();
    return true;
  }

  size() {
    return this.events.length;
  }

  nextBackoffMs() {
    const base = 2000;
    const cap = 60000;
    return Math.min(cap, base * Math.pow(2, this.retryCount));
  }

  async flush(syncFn) {
    if (this.events.length === 0) return { sent: 0, remaining: 0 };
    const batch = this.events.slice(0, 25);
    try {
      await syncFn(batch);
      const sentIds = new Set(batch.map((b) => b.event_uid));
      this.events = this.events.filter((e) => !sentIds.has(e.event_uid));
      this.retryCount = 0;
      this.save();
      return { sent: batch.length, remaining: this.events.length };
    } catch (err) {
      this.retryCount = Math.min(this.retryCount + 1, 6);
      throw err;
    }
  }
}

module.exports = { OfflineEventQueue };
