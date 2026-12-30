import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import { useCrmMutation } from '../hooks/useCrm';
import { useMe } from '../hooks/useAuth';
import { useUi } from '../store/useUi';
import { useT } from '../i18n';
import { PageHeader } from '../components/common/Card';
import { Modal } from '../components/common/Overlay';
import { Bar, EmptyState, Skeleton } from '../components/common/Misc';
import { NewVideoModal, TYPE_LABEL, VideoModal, checklist } from '../components/content/VideoModals';
import { ClockCard } from '../components/content/Clock';
import { fmtRM } from '../utils/format';
import type { ContentMonthData, ContentTargets, ContentVideo } from '../types/content';

function Progress({ label, actual, target, suffix = '' }: { label: string; actual: number | null; target: number; suffix?: string }) {
  return (
    <div className="card card-pad flex flex-col gap-3">
      <span className="text-[13px] text-mute">{label}</span>
      <div className="num text-[22px] leading-none font-medium">{actual === null ? '—' : `${actual}${suffix}`}<span className="text-mute text-sm"> / {target}{suffix}</span></div>
      <Bar value={actual ?? 0} max={target || 1} />
    </div>
  );
}

function ReportModal({ data, onClose }: { data: ContentMonthData; onClose: () => void }) {
  const { t } = useT();
  const toast = useUi((s) => s.toast);
  const current = data.reports.find((r) => r.week_start === data.this_week);
  const [ideas, setIdeas] = useState(String(current?.ideas ?? ''));
  const [plan, setPlan] = useState(current?.plan_url ?? '');
  const [notes, setNotes] = useState(current?.notes ?? '');
  const save = useCrmMutation(() => api('/content/report', { method: 'PUT', body: { ideas: Number(ideas) || 0, plan_url: plan.trim() || null, notes: notes.trim() || null } }),
    { success: t('Report sent'), onSuccess: onClose });
  return (
    <Modal open onClose={onClose} size="sm" title={t('Weekly report')} subtitle={t('Week of {date}', { date: data.this_week })}
      footer={<>
        <button type="button" className="btn-ghost" onClick={onClose}>{t('Cancel')}</button>
        <button type="button" className="btn-primary" disabled={save.isPending}
          onClick={() => (/^\d+$/.test(ideas) ? save.mutate(undefined) : toast(t('Enter how many content ideas you planned'), 'warn'))}>{t('Send')}</button>
      </>}>
      <div className="space-y-3">
        <label className="flex flex-col gap-1.5"><span className="label">{t('Content ideas planned this week')}</span>
          <input className="input" data-autofocus type="number" min={0} value={ideas} onChange={(e) => setIdeas(e.target.value)} /></label>
        <label className="flex flex-col gap-1.5"><span className="label">{t('Link to your plan')}</span>
          <input className="input" type="url" placeholder="https://" value={plan} onChange={(e) => setPlan(e.target.value)} /></label>
        <label className="flex flex-col gap-1.5"><span className="label">{t('Notes')}</span>
          <textarea className="input h-24 py-2" value={notes} maxLength={5000} onChange={(e) => setNotes(e.target.value)} /></label>
      </div>
    </Modal>
  );
}

const TARGET_LABELS: [keyof ContentTargets, string][] = [
  ['normal', 'Normal editing videos'], ['ai_standard', 'AI standard videos'], ['ai_premium', 'AI premium videos'],
  ['scripts', 'Scripts'], ['storyboards', 'Storyboards'], ['ideas', 'Content ideas'], ['reports', 'Weekly reports'],
  ['first_pass', 'First-pass approval (%)'], ['on_time', 'On time (%)'],
];

function PlanModal({ data, onClose }: { data: ContentMonthData; onClose: () => void }) {
  const { t } = useT();
  const [targets, setTargets] = useState<Record<string, string>>(() => Object.fromEntries(TARGET_LABELS.map(([k]) => [k, String(data.targets[k])])));
  const [pay, setPay] = useState({ per_video: String(data.per_video), full_bonus: String(data.full_bonus) });
  const save = useCrmMutation(() => api(`/content/plan/${data.creator.id}`, { method: 'PUT', body: {
    targets: Object.fromEntries(Object.entries(targets).map(([k, v]) => [k, Number(v) || 0])),
    per_video: Number(pay.per_video) || 0, full_bonus: Number(pay.full_bonus) || 0,
  } }), { success: t('Saved'), onSuccess: onClose });
  const field = (label: string, value: string, set: (v: string) => void) => (
    <label key={label} className="flex flex-col gap-1.5"><span className="label">{label}</span>
      <input className="input" type="number" min={0} value={value} onChange={(e) => set(e.target.value)} /></label>
  );
  return (
    <Modal open onClose={onClose} title={t('Targets and pay')} subtitle={data.creator.username}
      footer={<>
        <button type="button" className="btn-ghost" onClick={onClose}>{t('Cancel')}</button>
        <button type="button" className="btn-primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>{t('Save')}</button>
      </>}>
      <div className="grid sm:grid-cols-2 gap-3">
        {field(t('Pay per approved video (RM)'), pay.per_video, (v) => setPay({ ...pay, per_video: v }))}
        {field(t('Bonus for reaching the video target (RM)'), pay.full_bonus, (v) => setPay({ ...pay, full_bonus: v }))}
        {TARGET_LABELS.map(([k, label]) => field(t(label), targets[k], (v) => setTargets({ ...targets, [k]: v })))}
      </div>
    </Modal>
  );
}

export default function Content() {
  const { t, locale } = useT();
  const me = useMe().data!;
  const admin = me.role === 'ADMIN';
  const ask = useUi((s) => s.ask);
  const [month, setMonth] = useState('');
  const [picked, setPicked] = useState<number | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [dialog, setDialog] = useState<'footage' | 'video' | 'report' | 'plan' | null>(null);

  const creators = useQuery({ queryKey: ['content', 'creators'], enabled: admin, queryFn: () => api<{ id: number; username: string }[]>('/content/creators') });
  const userId = admin ? picked ?? creators.data?.[0]?.id : me.id;
  const q = useQuery({
    queryKey: ['content', 'month', userId, month], enabled: !!userId,
    queryFn: () => api<ContentMonthData>(`/content/month?user_id=${userId}${month ? `&month=${month}` : ''}`),
  });
  const close = useCrmMutation((b: { month: string; closed: boolean }) => api(`/content/months/${userId}/${b.month}`, { method: 'PUT', body: { closed: b.closed } }), { success: t('Updated') });

  if (admin && creators.data && !creators.data.length) {
    return <EmptyState title={t('No marketing user yet')} body={t('Set a person’s Sales role to MARKETING in Settings, under Team & roles. They appear there after signing in once.')} />;
  }
  const error = creators.error ?? q.error;
  if (error) return <p role="alert" className="text-sm text-danger">{error.message}</p>;
  if (!q.data) return <div className="space-y-4"><Skeleton className="h-28" /><Skeleton className="h-72" /></div>;
  const d = q.data;

  const date = (v: string | null) => (v ? new Date(`${v}T00:00:00`).toLocaleDateString(locale, { day: '2-digit', month: 'short' }) : '—');
  const have = (v: ContentVideo, kind: 'script' | 'storyboard') => checklist(v)[kind];
  const waiting = d.videos.filter((v) => v.status === 'SUBMITTED');
  const todo = d.videos.filter((v) => v.status !== 'APPROVED' && v.status !== 'SUBMITTED')
    .sort((a, b) => Number(b.status === 'REVISIONS') - Number(a.status === 'REVISIONS'));
  const next = admin ? waiting : todo.slice(0, 5);
  const selected = d.videos.find((v) => v.id === open);
  const s = d.stats;

  return (
    <div className="space-y-5">
      <PageHeader title={admin ? t('{name}’s content', { name: d.creator.username }) : t('My content')}
        subtitle={d.closed ? t('This month is closed. Figures are frozen.') : t('Videos count once they are approved.')} />
      <div className="flex flex-wrap items-center gap-2">
        {admin && (creators.data?.length ?? 0) > 1 && <select className="input w-auto" aria-label={t('Person')} value={userId} onChange={(e) => setPicked(Number(e.target.value))}>
          {creators.data!.map((c) => <option key={c.id} value={c.id}>{c.username}</option>)}</select>}
        <input className="input w-auto" type="month" aria-label={t('Month')} value={month || d.month} onChange={(e) => setMonth(e.target.value)} />
        <span className="flex-1" />
        {admin ? <>
          <button type="button" className="btn-primary" onClick={() => setDialog('footage')}>{t('Send footage')}</button>
          <button type="button" className="btn-ghost" onClick={() => setDialog('plan')}>{t('Targets and pay')}</button>
          <button type="button" className="btn-ghost" onClick={() => (d.closed
            ? close.mutate({ month: d.month, closed: false })
            : ask({ title: t('Close this month?'), message: t('The score and pay are frozen as they are now. You can reopen it.'), confirmLabel: t('Close month'), onConfirm: () => close.mutate({ month: d.month, closed: true }) }))}>
            {d.closed ? t('Reopen month') : t('Close month')}</button>
        </> : <>
          <button type="button" className="btn-primary" onClick={() => setDialog('video')}>{t('Add video')}</button>
          <button type="button" className="btn-ghost" onClick={() => setDialog('report')}>{t('Weekly report')}</button>
        </>}
      </div>

      <ClockCard key={userId} userId={userId!} admin={admin} month={month} />

      <section className="card card-pad grid grid-cols-2 lg:grid-cols-3 gap-4" aria-label={t('Pay this month')}>
        <div><div className="text-[13px] text-mute">{t('Total pay this month')}</div><div className="num text-[26px] font-medium">{fmtRM(d.total_pay)}</div></div>
        <div><div className="text-[13px] text-mute">{t('Videos: {count} × {rate}', { count: d.videos_done, rate: fmtRM(d.per_video) })}</div><div className="num text-lg">{fmtRM(d.video_pay)}</div></div>
        <div><div className="text-[13px] text-mute">{t('Bonus for {count} videos', { count: d.videos_target })}</div><div className="num text-lg">{fmtRM(d.bonus)}</div>
          {!d.bonus && d.videos_target > d.videos_done && <div className="text-xs text-dim">{t('{left} more to get {amount}', { left: d.videos_target - d.videos_done, amount: fmtRM(d.full_bonus) })}</div>}</div>
      </section>

      {next.length > 0 && <section className="card card-pad">
        <h2 className="font-display text-lg font-medium mb-2">{admin ? t('Waiting for your approval') : t('Do next')} <span className="text-mute text-sm">{next.length}</span></h2>
        <ul>{next.map((v) => (
          <li key={v.id} className="flex flex-wrap items-center gap-3 py-3 border-t border-line/70">
            <div className="flex-1 min-w-[200px]"><div className="text-sm font-medium">{v.title}</div>
              <div className="text-xs text-mute">{[t(v.status), v.due_date && t('Due {date}', { date: date(v.due_date) }), v.status === 'REVISIONS' && v.feedback].filter(Boolean).join(' · ')}</div></div>
            <button type="button" className="btn-ghost h-8" onClick={() => setOpen(v.id)}>{admin ? t('Review') : t('Fill in and upload')}</button>
          </li>))}</ul>
      </section>}

      <section className="card card-pad">
        <h2 className="font-display text-lg font-medium mb-2">{t('Videos')}</h2>
        <p className="text-sm text-mute mb-3">{d.videos.length
          ? t('Open a video to fill in its script and storyboard and to upload files.')
          : admin ? t('No videos yet. Send footage to create the first one. Its script and storyboard template opens inside it.')
            : t('No videos yet. Add a video, then fill in its script and storyboard and upload your files.')}</p>
        {!d.videos.length ? <button type="button" className="btn-primary" onClick={() => setDialog(admin ? 'footage' : 'video')}>{admin ? t('Send footage') : t('Add video')}</button> : (
          <div className="overflow-x-auto">
            <table className="tbl w-full border-separate border-spacing-0">
              <thead><tr><th>{t('Video')}</th><th aria-label={t('Open')} /><th>{t('Type')}</th><th>{t('Due date')}</th><th>{t('Script')}</th><th>{t('Storyboard')}</th><th>{t('Status')}</th></tr></thead>
              <tbody>{d.videos.map((v) => (
                <tr key={v.id}>
                  <td><button type="button" className="text-left font-medium underline-offset-2 hover:underline" onClick={() => setOpen(v.id)}>{v.title}</button></td>
                  <td><button type="button" className="btn-ghost h-8 whitespace-nowrap" onClick={() => setOpen(v.id)}>{v.status === 'APPROVED' ? t('Open') : t('Fill in and upload')}</button></td>
                  <td>{t(TYPE_LABEL[v.video_type])}</td>
                  <td>{date(v.due_date)}</td>
                  <td className={have(v, 'script') ? '' : 'text-dim'}>{have(v, 'script') ? t('Done') : t('Missing')}</td>
                  <td className={have(v, 'storyboard') ? '' : 'text-dim'}>{have(v, 'storyboard') ? t('Done') : t('Missing')}</td>
                  <td>{t(v.status)}</td>
                </tr>))}</tbody>
            </table>
          </div>
        )}
      </section>

      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        <Progress label={t('Videos approved')} actual={d.videos_done} target={d.videos_target} />
        <Progress label={t('Normal editing videos')} actual={s.normal} target={d.targets.normal} />
        <Progress label={t('AI standard videos')} actual={s.ai_standard} target={d.targets.ai_standard} />
        <Progress label={t('AI premium videos')} actual={s.ai_premium} target={d.targets.ai_premium} />
        <Progress label={t('Scripts')} actual={s.scripts} target={d.targets.scripts} />
        <Progress label={t('Storyboards')} actual={s.storyboards} target={d.targets.storyboards} />
        <Progress label={t('Content ideas')} actual={s.ideas} target={d.targets.ideas} />
        <Progress label={t('Weekly reports')} actual={s.reports} target={d.targets.reports} />
        <Progress label={t('First-pass approval')} actual={s.first_pass} target={d.targets.first_pass} suffix="%" />
        <Progress label={t('On time')} actual={s.on_time} target={d.targets.on_time} suffix="%" />
        <Progress label={t('KPI score')} actual={d.score} target={100} />
      </div>

      {d.reports.length > 0 && <section className="card card-pad">
        <h2 className="font-display text-lg font-medium mb-2">{t('Weekly reports')}</h2>
        <ul>{d.reports.map((r) => (
          <li key={r.week_start} className="py-2 border-t border-line/70 text-sm">
            <span className="font-medium">{t('Week of {date}', { date: date(r.week_start) })}</span> · {t('{count} ideas', { count: r.ideas })}
            {r.plan_url && <> · <a className="underline" href={r.plan_url} target="_blank" rel="noopener noreferrer">{t('Open link')}</a></>}
            {r.notes && <p className="text-mute whitespace-pre-wrap">{r.notes}</p>}
          </li>))}</ul>
      </section>}

      {selected && <VideoModal key={selected.id} video={selected} admin={admin} onClose={() => setOpen(null)} />}
      {(dialog === 'footage' || dialog === 'video') && <NewVideoModal footage={dialog === 'footage'} ownerId={d.creator.id} onClose={() => setDialog(null)} onCreated={admin ? undefined : setOpen} />}
      {dialog === 'report' && <ReportModal data={d} onClose={() => setDialog(null)} />}
      {dialog === 'plan' && <PlanModal data={d} onClose={() => setDialog(null)} />}
    </div>
  );
}
