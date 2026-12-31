import { useEffect, useRef, useState } from 'react';
import { apiClient } from '../services/api';

export interface PresenceCheckPrompt {
  id: number;
  check_uid: string;
  trigger_reason: string;
  status: string;
  timeout_seconds: number;
  prompted_at: string;
  button_x_pct: number;
  button_y_pct: number;
}

/**
 * Collects 60-second aggregate interaction counts strictly within the active
 * browser tab during an authorized work session when the feature flag is enabled.
 * Never captures typed characters, passwords, clipboard, or raw trajectories.
 */
export function useBrowserAuthenticity(isSessionActive: boolean, isEmployee: boolean) {
  const [enabled, setEnabled] = useState(false);
  const [pendingCheck, setPendingCheck] = useState<PresenceCheckPrompt | null>(null);
  const [lastStatus, setLastStatus] = useState<string>('LIMITED_BROWSER');

  const countsRef = useRef({
    mouseMove: 0,
    mouseClick: 0,
    scroll: 0,
    keyboard: 0,
    windowSwitch: 0,
    lastPointerX: -1,
    lastPointerY: -1,
    stationarySinceMs: Date.now(),
    pointerDownAtMs: 0,
    keyDownAtMs: 0,
    lastClickTimes: [] as number[],
    windowStart: new Date().toISOString(),
  });

  useEffect(() => {
    if (!isEmployee) return;
    let cancelled = false;
    apiClient
      .get('/authenticity/config')
      .then(({ data }) => {
        if (!cancelled) setEnabled(Boolean(data?.enabled));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [isSessionActive, isEmployee]);

  useEffect(() => {
    if (!enabled || !isSessionActive || !isEmployee) return;

    let cancelled = false;
    async function checkPendingPresence() {
      try {
        const { data } = await apiClient.get('/authenticity/my');
        if (cancelled) return;
        const pending = (data?.presence_checks || []).find((p: PresenceCheckPrompt) => p.status === 'PENDING');
        if (pending) {
          setPendingCheck((prev) => (prev?.id === pending.id ? prev : pending));
        }
      } catch {
        // ignore polling errors
      }
    }
    void checkPendingPresence();
    const presencePoll = window.setInterval(checkPendingPresence, 10000);

    const c = countsRef.current;
    c.windowStart = new Date().toISOString();
    c.stationarySinceMs = Date.now();

    const onPointerMove = (e: PointerEvent) => {
      c.mouseMove += 1;
      if (c.lastPointerX < 0) {
        c.lastPointerX = e.clientX;
        c.lastPointerY = e.clientY;
        return;
      }
      const dx = Math.abs(e.clientX - c.lastPointerX);
      const dy = Math.abs(e.clientY - c.lastPointerY);
      if (dx > 5 || dy > 5) {
        c.lastPointerX = e.clientX;
        c.lastPointerY = e.clientY;
        c.stationarySinceMs = Date.now();
      }
    };

    const onPointerDown = () => {
      const now = Date.now();
      if (c.pointerDownAtMs === 0) c.pointerDownAtMs = now;
      c.mouseClick += 1;
      c.stationarySinceMs = now;
      c.lastClickTimes = [...c.lastClickTimes.slice(-9), now];
    };

    const onPointerUp = () => {
      c.pointerDownAtMs = 0;
    };

    const onWheel = () => {
      c.scroll += 1;
      c.stationarySinceMs = Date.now();
    };

    const onKeyDown = (e: KeyboardEvent) => {
      // Never inspect or store e.key / typed characters
      const now = Date.now();
      if (!e.repeat) {
        c.keyboard += 1;
      }
      if (c.keyDownAtMs === 0) c.keyDownAtMs = now;
      c.stationarySinceMs = now;
    };

    const onKeyUp = () => {
      c.keyDownAtMs = 0;
    };

    const onBlurOrHide = () => {
      // Safe reset for missing release events when tab loses focus
      c.pointerDownAtMs = 0;
      c.keyDownAtMs = 0;
      if (document.hidden) {
        c.windowSwitch += 1;
      }
    };

    window.addEventListener('pointermove', onPointerMove, { passive: true });
    window.addEventListener('pointerdown', onPointerDown, { passive: true });
    window.addEventListener('pointerup', onPointerUp, { passive: true });
    window.addEventListener('wheel', onWheel, { passive: true });
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('keyup', onKeyUp);
    window.addEventListener('blur', onBlurOrHide);
    document.addEventListener('visibilitychange', onBlurOrHide);

    const timer = window.setInterval(async () => {
      const now = Date.now();
      const windowEnd = new Date(now).toISOString();
      const stuckTouchSeconds = c.pointerDownAtMs > 0 ? Math.floor((now - c.pointerDownAtMs) / 1000) : 0;
      const heldKeySeconds = c.keyDownAtMs > 0 ? Math.floor((now - c.keyDownAtMs) / 1000) : 0;
      const stationarySeconds = Math.floor((now - c.stationarySinceMs) / 1000);

      // Check regular click interval pattern without storing raw timestamps
      let regularIntervals = false;
      if (c.lastClickTimes.length >= 6) {
        const diffs = c.lastClickTimes.slice(1).map((t, i) => t - c.lastClickTimes[i]);
        const avg = diffs.reduce((a, b) => a + b, 0) / diffs.length;
        const maxDev = Math.max(...diffs.map((d) => Math.abs(d - avg)));
        if (avg > 0 && maxDev < 35) regularIntervals = true;
      }

      const payload = {
        event_uid: `web-${now}-${Math.random().toString(36).slice(2, 8)}`,
        window_start: c.windowStart,
        window_end: windowEnd,
        source_mode: 'browser_limited',
        telemetry_complete: !document.hidden,
        capability_status: 'LIMITED_BROWSER',
        mouse_move_count: c.mouseMove,
        mouse_click_count: c.mouseClick,
        scroll_count: c.scroll,
        keyboard_count: c.keyboard,
        window_switch_count: c.windowSwitch,
        stuck_touch_seconds: stuckTouchSeconds,
        stationary_pointer_seconds: stationarySeconds,
        held_key_seconds: heldKeySeconds,
        regular_input_intervals: regularIntervals,
        continuous_mouse_press: stuckTouchSeconds >= 90,
        held_keyboard_input: heldKeySeconds >= 90,
      };

      c.mouseMove = 0;
      c.mouseClick = 0;
      c.scroll = 0;
      c.keyboard = 0;
      c.windowSwitch = 0;
      c.lastClickTimes = [];
      c.windowStart = windowEnd;

      try {
        const { data } = await apiClient.post('/authenticity/summaries', payload);
        if (data?.event?.classification) {
          setLastStatus(data.event.classification);
        }
        if (data?.presence_check && data.presence_check.status === 'PENDING') {
          setPendingCheck(data.presence_check);
        }
      } catch {
        // Non-blocking: browser telemetry never disrupts employee work
      }
    }, 60000);

    return () => {
      cancelled = true;
      window.clearInterval(presencePoll);
      window.clearInterval(timer);
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('wheel', onWheel);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('keyup', onKeyUp);
      window.removeEventListener('blur', onBlurOrHide);
      document.removeEventListener('visibilitychange', onBlurOrHide);
    };
  }, [enabled, isSessionActive, isEmployee]);

  return {
    authenticityEnabled: enabled,
    pendingCheck,
    clearPendingCheck: () => setPendingCheck(null),
    lastStatus,
  };
}
