import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../services/api';
import { useCrmMutation } from '../hooks/useCrm';
import { useUi } from '../store/useUi';
import { useT } from '../i18n';
import { CommissionCalculator } from '../components/common/CommissionCalculator';
import { PageHeader } from '../components/common/Card';
import { Modal } from '../components/common/Overlay';
import { Bar, EmptyState, Skeleton } from '../components/common/Misc';
import { StatusBadge } from '../components/common/Badges';
import { fmtNum, fmtRM } from '../utils/format';
import type { ProspectStatus } from '../types';
import type { MyDayData, SalesLead } from '../types/sales';

// WON is left out on purpose: it raises a Finance invoice, so it is done from the contact page.
const STAGES: ProspectStatus[] = ['CONTACTED', 'REPLIED', 'MEETING', 'PROPOSAL', 'LOST'];

function TargetCard({ label, actual, target, money }: { label: string; actual: number; target: number; money?: boolean }) {
  const { t } = useT();
  const show = money ? fmtRM : fmtNum;
  return (
    <div className="card card-pad flex flex-col gap-3">
      <span className="text-[13px] text-mute">{label}</span>
      <div className="num text-[22px] leading-none font-medium">{show(actual)}{target > 0 && <span className="text-mute text-sm"> / {show(target)}</span>}</div>
      {target > 0 ? <Bar value={actual} max={target} /> : <span className="text-xs text-dim">{t('No target set')}</span>}
    </div>
  );
}

function QuickUpdate({ lead, onClose }: { lead: SalesLead; onClose: () => void }) {
  const toast = useUi((s) => s.toast);
  const { t, lang } = useT();
  const stage_ = (s: string) => (lang === 'zh' ? t(s) : s.replace(/_/g, ' '));
  const [kind, setKind] = useState('call');
  const [note, setNote] = useState('');
  const [stage, setStage] = useState('');
  const [next, setNext] = useState('');
  const save = useCrmMutation(async () => {
    if (note.trim()) await api('/activities', { body: { activity_type: kind, text: note.trim(), contact_id: lead.id } });
    if (stage) await api(`/contacts/${lead.id}/status`, { body: { status: stage } });
    // An old date is done once it has been dealt with; a future one stays unless replaced.
    const stale = lead.follow_up_at && new Date(lead.follow_up_at).getTime() <= Date.now();
    if (next || stale) await api(`/contacts/${lead.id}`, { method: 'PATCH', body: { follow_up_at: next ? new Date(`${next}T09:00:00`).toISOString() : null } });
  }, { success: t('Updated'), onSuccess: onClose });
  return (
    <Modal open onClose={onClose} title={lead.company} subtitle={`${lead.full_name}${lead.phone ? ` · ${lead.phone}` : ''}`} size="sm"
      footer={<>
        <button type="button" className="btn-ghost" onClick={onClose}>{t('Cancel')}</button>
        <button type="button" className="btn-primary" disabled={save.isPending}
          onClick={() => (note.trim() ? save.mutate(undefined) : toast(t('Write a short note about what happened'), 'warn'))}>{t('Save')}</button>
      </>}>
      <div className="space-y-3">
        <label className="flex flex-col gap-1.5"><span className="label">{t('What did you do?')}</span>
          <select className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
            {['call', 'email', 'meeting', 'linkedin', 'other'].map((k) => <option key={k} value={k}>{lang === 'zh' ? t(k) : k[0].toUpperCase() + k.slice(1)}</option>)}
          </select></label>
        <label className="flex flex-col gap-1.5"><span className="label">{t('What happened?')}</span>
          <input className="input" data-autofocus value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} /></label>
        <label className="flex flex-col gap-1.5"><span className="label">{t('Move stage')}</span>
          <select className="input" value={stage} onChange={(e) => setStage(e.target.value)}>
            <option value="">{t('Keep as {stage}', { stage: stage_(lead.status) })}</option>
            {STAGES.filter((s) => s !== lead.status).map((s) => <option key={s} value={s}>{stage_(s)}</option>)}
          </select></label>
        <label className="flex flex-col gap-1.5"><span className="label">{t('Next follow-up')}</span>
          <input type="date" className="input" value={next} onChange={(e) => setNext(e.target.value)} /></label>
      </div>
    </Modal>
  );
}

function LeadList({ title, leads, note, onUpdate }: { title: string; leads: SalesLead[]; note: (l: SalesLead) => string; onUpdate?: (l: SalesLead) => void }) {
  const { t, lang } = useT();
  if (!leads.length) return null;
  return (
    <section className="card card-pad" aria-label={title}>
      <h2 className="font-display text-lg font-medium mb-2">{title} <span className="text-mute text-sm">{leads.length}</span></h2>
      <ul>{leads.map((l) => (
        <li key={l.id} className="flex flex-wrap items-center gap-3 py-3 border-t border-line/70">
          <div className="flex-1 min-w-[200px]">
            <Link to={`/contacts/${l.id}`} className="text-sm font-medium hover:text-lime">{l.company} · {l.full_name}</Link>
            <div className="text-xs text-mute mt-0.5">{[note(l), l.deal_value ? fmtRM(l.deal_value) : null, l.phone].filter(Boolean).join(' · ')}</div>
          </div>
          <StatusBadge status={l.status} label={lang === 'zh' ? t(l.status) : undefined} />
          {onUpdate && <button type="button" className="btn-ghost h-8" onClick={() => onUpdate(l)}>{t('Update')}</button>}
        </li>))}</ul>
    </section>
  );
}

export default function MyDay() {
  const { t, locale } = useT();
  const due = (l: SalesLead) => new Date(l.follow_up_at!).toLocaleDateString(locale, { day: '2-digit', month: 'short' });
  const userId = useSearchParams()[0].get('user');
  const [lead, setLead] = useState<SalesLead | null>(null);
  const q = useQuery({ queryKey: ['sales', 'my-day', userId], queryFn: () => api<MyDayData>(`/sales/my-day${userId ? `?user_id=${Number(userId)}` : ''}`) });
  if (q.isPending) return <div className="space-y-4"><Skeleton className="h-28" /><Skeleton className="h-72" /></div>;
  if (q.isError) return <p role="alert" className="text-sm text-danger">{q.error.message}</p>;
  const d = q.data;
  const nothing = !d.overdue.length && !d.today.length && !d.week.length && !d.stuck.length;
  return (
    <div className="space-y-5">
      <PageHeader title={userId ? t('{name}’s day', { name: d.user.username }) : t('My Day')}
        subtitle={t('Days left this month: {days} · Open leads: {leads}', { days: d.days_left, leads: d.open_leads })} />
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        <TargetCard label={t('Calls and emails this week')} actual={d.actual.calls} target={d.target.calls} />
        <TargetCard label={t('Meetings this month')} actual={d.actual.meetings} target={d.target.meetings} />
        <TargetCard label={t('Proposals this month')} actual={d.actual.proposals} target={d.target.proposals} />
        <TargetCard label={t('Sales won this month')} actual={d.actual.sales} target={d.target.sales} money />
      </div>
      <CommissionCalculator rates={d.rates} deals={d.deals} earned={d.actual.commission} />
      {nothing && <EmptyState title={t(d.open_leads ? 'Nothing to chase' : 'No leads yet')}
        body={t(d.open_leads ? 'No follow-ups due in the next 7 days. Set a follow-up date on your leads so they show up here.' : 'Leads assigned to you appear here.')} />}
      <LeadList title={t('Overdue')} leads={d.overdue} note={(l) => t('Due {date}, days late: {days}', { date: due(l), days: l.days_overdue })} onUpdate={setLead} />
      <LeadList title={t('Due today')} leads={d.today} note={() => t('Due today')} onUpdate={setLead} />
      <LeadList title={t('Next 7 days')} leads={d.week} note={(l) => t('Due {date}', { date: due(l) })} onUpdate={setLead} />
      <LeadList title={t('Stuck')} leads={d.stuck} note={(l) => t('No activity, days: {days}', { days: l.idle_days })} onUpdate={setLead} />
      {lead && <QuickUpdate lead={lead} onClose={() => setLead(null)} />}
    </div>
  );
}
