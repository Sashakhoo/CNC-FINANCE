import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import clsx from 'clsx';
import { useLocation, useNavigate } from 'react-router-dom';
import { useT } from '../../i18n';
import { useUi } from '../../store/useUi';
import { LangSwitch } from './LangSwitch';

interface Step { title: string; body: string; target?: string; path?: string; stages?: string[]; adminOnly?: boolean }

const FLOW = ['REVIEW', 'APPROVED', 'CONTACTED', 'REPLIED', 'MEETING', 'PROPOSAL', 'WON', 'LOST'];

const STEPS: Step[] = [
  { title: 'Welcome to your sales CRM', body: 'This short guide shows where to go and how a lead moves from first check to closed sale.' },
  { title: 'Start here every day', body: 'My Day shows your targets and who to chase. Handle overdue leads first, then today’s.', target: '/my-day', path: '/my-day' },
  { title: 'Your leads', body: 'Open a person in Contacts to record what you did and set their next follow-up date.', target: '/contacts', path: '/contacts' },
  { title: '1. Check the lead', body: 'A new lead waits in Review. Check the company and person are suitable, then Approve or Reject.', stages: ['REVIEW', 'APPROVED'] },
  { title: '2. Make contact', body: 'Call or email, then record it under Activities. Mark it Contacted, and Replied when they answer. Always set the next follow-up date.', stages: ['CONTACTED', 'REPLIED'] },
  { title: '3. Meet and propose', body: 'Record each meeting under Activities. Enter the deal value on the company page, send the quotation and move to Proposal.', stages: ['MEETING', 'PROPOSAL'] },
  { title: '4. Close', body: 'Mark Won from the contact page, which raises the invoice in Finance. If they say no, mark Lost and note why.', stages: ['WON', 'LOST'] },
  { title: 'For managers', body: 'Team compares everyone, sets monthly targets and assigns leads.', target: '/team', path: '/team', adminOnly: true },
  { title: 'Marketing content', body: 'Send footage, approve videos and close the month here.', target: '/content', path: '/content', adminOnly: true },
  { title: 'You’re ready', body: 'Open this guide again any time with the ? button at the top.', target: 'guide', path: '/my-day' },
];

const MARKETING_STEPS: Step[] = [
  { title: 'Welcome to Content', body: 'This short guide shows how to hand in your videos and how your pay is counted.', path: '/content' },
  { title: 'Your work to do', body: 'Do next lists the videos that need you. Open one to see the footage and instructions.', target: '/content' },
  { title: 'Hand in a video', body: 'Open a video, fill in the script and storyboard, upload your files, add the finished video link, then press Send for approval.' },
  { title: 'Weekly report', body: 'Press Weekly report once a week to log your content ideas.' },
  { title: 'Your pay', body: 'Videos count once they are approved. The top card shows your pay for the month.' },
  { title: 'You’re ready', body: 'Open this guide again any time with the ? button at the top.', target: 'guide' },
];

// v2: the guide gained the content screens, so everyone is shown it once more.
const seenKey = (userId: number) => `crm-guide-seen-v2-${userId}`;
const hasSeen = (userId: number) => { try { return localStorage.getItem(seenKey(userId)) === '1'; } catch { return true; } };
const markSeen = (userId: number) => { try { localStorage.setItem(seenKey(userId), '1'); } catch { /* storage unavailable */ } };

/** First-login walkthrough. Opens once per person on each browser, and again from the header's ? button. */
export function Tour({ userId, role }: { userId: number; role: 'ADMIN' | 'SALES' | 'MARKETING' }) {
  const open = useUi((s) => s.tourOpen);
  const setOpen = useUi((s) => s.setTour);
  useEffect(() => { if (!hasSeen(userId) && !useUi.getState().tourOpen) setOpen(true); }, [userId, setOpen]);
  const close = useCallback(() => { markSeen(userId); setOpen(false); }, [userId, setOpen]);
  const steps = role === 'MARKETING' ? MARKETING_STEPS : STEPS.filter((s) => role === 'ADMIN' || !s.adminOnly);
  return open ? <TourSteps steps={steps} onClose={close} /> : null;
}

function TourSteps({ steps, onClose }: { steps: Step[]; onClose: () => void }) {
  const { t } = useT();
  const nav = useNavigate();
  const { pathname } = useLocation();
  const i = useUi((s) => s.tourStep);
  const setI = useUi((s) => s.setTourStep);
  const [box, setBox] = useState<DOMRect | null>(null);
  const next = useRef<HTMLButtonElement>(null);
  const step = steps[i];
  const last = i === steps.length - 1;

  useEffect(() => { if (step.path && step.path !== pathname) nav(step.path); }, [i]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { next.current?.focus(); }, [i]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  // Ring the thing being described. Skipped when it isn't on screen (e.g. the menu is closed on a phone).
  useLayoutEffect(() => {
    const measure = () => {
      const el = step.target ? document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`) : null;
      el?.scrollIntoView?.({ block: 'nearest' });
      const r = el?.getBoundingClientRect();
      setBox(r && r.width > 0 && r.right > 0 && r.left < window.innerWidth ? r : null);
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [step, pathname]);

  return (
    <div className="fixed inset-0 z-[60]">
      {box
        ? <div aria-hidden className="absolute rounded-full ring-2 ring-lime pointer-events-none shadow-[0_0_0_9999px_rgb(0_0_0/0.55)]" style={{ top: box.top - 4, left: box.left - 4, width: box.width + 8, height: box.height + 8 }} />
        : <div aria-hidden className="absolute inset-0 bg-black/55" />}
      <div role="dialog" aria-modal="true" aria-label={t(step.title)}
        className="absolute left-1/2 -translate-x-1/2 bottom-4 sm:bottom-10 w-[min(520px,calc(100vw-24px))] bg-s1 border border-line rounded-xl3 shadow-2xl p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3 mb-3">
          <span className="text-xs text-dim num">{i + 1} / {steps.length}</span>
          <LangSwitch />
        </div>
        <h2 className="font-display text-xl font-medium tracking-tight">{t(step.title)}</h2>
        <p className="text-sm text-mute mt-2 leading-relaxed">{t(step.body)}</p>
        {step.stages && (
          <ol className="flex flex-wrap gap-1.5 mt-4" aria-label={t('Sales pipeline')}>
            {FLOW.map((s) => {
              const on = step.stages!.includes(s);
              return <li key={s} aria-current={on ? 'step' : undefined}
                className={clsx('h-7 px-2.5 rounded-full text-[11px] flex items-center border', on ? 'bg-lime text-ink border-lime font-medium' : 'bg-s2 border-line text-dim')}>{t(s)}</li>;
            })}
          </ol>
        )}
        <div className="flex items-center gap-2 mt-5">
          {!last && <button type="button" className="btn-text -ml-3 mr-auto" onClick={onClose}>{t('Skip')}</button>}
          {last && <span className="mr-auto" />}
          {i > 0 && <button type="button" className="btn-ghost" onClick={() => setI(i - 1)}>{t('Back')}</button>}
          <button ref={next} type="button" className="btn-primary" onClick={() => (last ? onClose() : setI(i + 1))}>{t(last ? 'Finish' : 'Next')}</button>
        </div>
      </div>
    </div>
  );
}
