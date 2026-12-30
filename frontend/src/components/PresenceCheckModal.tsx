import { useEffect, useState } from 'react';
import { ShieldCheck, Clock } from 'lucide-react';
import { apiClient } from '../services/api';
import type { PresenceCheckPrompt } from '../hooks/useBrowserAuthenticity';

interface Props {
  prompt: PresenceCheckPrompt | null;
  onDone: () => void;
}

export function PresenceCheckModal({ prompt, onDone }: Props) {
  const [secondsLeft, setSecondsLeft] = useState(75);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!prompt) return;
    setSecondsLeft(prompt.timeout_seconds || 75);
    const timer = window.setInterval(() => {
      setSecondsLeft((prev) => {
        if (prev <= 1) {
          window.clearInterval(timer);
          void submitResponse('TIMED_OUT', 'Response timeout reached');
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prompt?.check_uid]);

  if (!prompt) return null;

  async function submitResponse(status: string, deferralReason = '') {
    if (!prompt || submitting) return;
    setSubmitting(true);
    try {
      await apiClient.post(`/authenticity/presence-checks/${encodeURIComponent(prompt.check_uid)}/respond`, {
        status,
        deferral_reason: deferralReason,
      });
    } catch {
      // ignore
    } finally {
      setSubmitting(false);
      onDone();
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="presence-check-title"
      className="fixed inset-0 z-50 bg-slate-900/60 p-4"
    >
      <div
        className="absolute w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl"
        style={{
          left: `clamp(16px, ${prompt.button_x_pct}%, calc(100vw - 440px))`,
          top: `clamp(16px, ${prompt.button_y_pct}%, calc(100vh - 340px))`,
        }}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-blue-700">
            <ShieldCheck className="h-5 w-5" />
            <h2 id="presence-check-title" className="text-base font-bold text-slate-900">
              Are you there?
            </h2>
          </div>
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
            <Clock className="h-3.5 w-3.5" />
            {secondsLeft}s
          </span>
        </div>

        <p className="mt-2 text-xs leading-relaxed text-slate-600">
          Please confirm you are actively working or select a reason below. Missed checks are recorded as unverified and
          never treated as misconduct.
        </p>

        <div className="mt-4 flex flex-col gap-2">
          <button
            type="button"
            autoFocus
            disabled={submitting}
            aria-label="Confirm I am actively working"
            onClick={() => submitResponse('CONFIRMED')}
            className="w-full rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            Yes, I am here
          </button>

          <div className="grid grid-cols-2 gap-2 pt-1">
            <button
              type="button"
              disabled={submitting}
              onClick={() => submitResponse('DEFERRED_MEETING', 'In a meeting')}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              In a Meeting
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => submitResponse('DEFERRED_READING', 'Reading documents')}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Reading Document
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => submitResponse('DEFERRED_ACCESSIBILITY', 'Accessibility tool')}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Accessibility Mode
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => submitResponse('DEFERRED_OFFLINE', 'Offline work')}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Offline Work
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
