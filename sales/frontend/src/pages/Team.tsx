import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '../services/api';
import { qs, useCrmMutation } from '../hooks/useCrm';
import { useDebounced } from '../hooks/useDebounced';
import { MetricCard, PageHeader } from '../components/common/Card';
import { Modal } from '../components/common/Overlay';
import { SearchInput } from '../components/common/Form';
import { Skeleton } from '../components/common/Misc';
import { fmtNum, fmtRM } from '../utils/format';
import { useT } from '../i18n';
import { LangSwitch } from '../components/common/LangSwitch';
import { statusLabel, type Paged } from '../types';
import type { AssignableLead, TeamData, TeamRep } from '../types/sales';

const FIELDS = [['calls', 'Calls and emails per week'], ['meetings', 'Meetings per month'], ['proposals', 'Proposals per month'], ['sales', 'Sales won per month (RM)']] as const;

function Targets({ reps, onClose }: { reps: TeamRep[]; onClose: () => void }) {
  const { t } = useT();
  const [repId, setRepId] = useState(reps[0].id);
  const rep = reps.find((r) => r.id === repId)!;
  const [edits, setEdits] = useState<Record<string, string>>({});
  const value = (k: (typeof FIELDS)[number][0]) => edits[k] ?? String(rep.target[k]);
  const save = useCrmMutation(() => api(`/sales/targets/${repId}`, { method: 'PUT', body: Object.fromEntries(FIELDS.map(([k]) => [k, Number(value(k))])) }),
    { success: t('Targets saved for {name}', { name: rep.username }), onSuccess: () => setEdits({}) });
  return (
    <Modal open onClose={onClose} title={t('Set targets')} subtitle={t('Applies from this month until you change it.')} size="sm"
      footer={<><button type="button" className="btn-ghost" onClick={onClose}>{t('Close')}</button>
        <button type="button" className="btn-primary" disabled={save.isPending} onClick={() => save.mutate(undefined)}>{t('Save')}</button></>}>
      <div className="space-y-3">
        <label className="flex flex-col gap-1.5"><span className="label">{t('Person')}</span>
          <select className="input" value={repId} onChange={(e) => { setRepId(Number(e.target.value)); setEdits({}); }}>
            {reps.map((r) => <option key={r.id} value={r.id}>{r.username}</option>)}
          </select></label>
        {FIELDS.map(([k, label]) => (
          <label key={k} className="flex flex-col gap-1.5"><span className="label">{t(label)}</span>
            <input type="number" min={0} step={k === 'sales' ? 'any' : 1} className="input" value={value(k)} onChange={(e) => setEdits({ ...edits, [k]: e.target.value })} /></label>
        ))}
      </div>
    </Modal>
  );
}

function Assign({ reps, onClose }: { reps: TeamRep[]; onClose: () => void }) {
  const { t, lang } = useT();
  const [owner, setOwner] = useState('none');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [ids, setIds] = useState<number[]>([]);
  const [to, setTo] = useState('');
  const term = useDebounced(search);
  const q = useQuery({ queryKey: ['sales', 'leads', owner, term, page], queryFn: () => api<Paged<AssignableLead>>(`/sales/leads${qs({ owner, q: term, page, page_size: 50 })}`) });
  const items = q.data?.items ?? [];
  const pages = Math.max(1, Math.ceil((q.data?.total ?? 0) / 50));
  const reset = () => { setPage(1); setIds([]); };
  const save = useCrmMutation(() => api<{ changed: number }>('/sales/assign', { body: { ids, owner_id: to === 'nobody' ? null : Number(to) } }),
    { success: (r) => t('Leads updated: {count}', { count: r.changed }), onSuccess: reset });
  const all = items.length > 0 && items.every((l) => ids.includes(l.id));
  return (
    <Modal open onClose={onClose} title={t('Assign leads')} size="lg"
      footer={<>
        <select aria-label={t('Assign to')} className="input w-auto mr-auto" value={to} onChange={(e) => setTo(e.target.value)}>
          <option value="">{t('Assign to…')}</option>
          {reps.map((r) => <option key={r.id} value={r.id}>{r.username}</option>)}
          <option value="nobody">{t('Nobody (unassign)')}</option>
        </select>
        <button type="button" className="btn-ghost" onClick={onClose}>{t('Close')}</button>
        <button type="button" className="btn-primary" disabled={!ids.length || !to || save.isPending} onClick={() => save.mutate(undefined)}>{t('Assign {count}', { count: ids.length || '' })}</button>
      </>}>
      <div className="flex flex-wrap gap-2 mb-3">
        <SearchInput value={search} onChange={(v) => { setSearch(v); reset(); }} placeholder={t('Search name or company')} className="flex-1 min-w-[200px]" />
        <select aria-label={t('Current owner')} className="input w-auto" value={owner} onChange={(e) => { setOwner(e.target.value); reset(); }}>
          <option value="none">{t('No owner')}</option><option value="all">{t('Everyone')}</option>
          {reps.map((r) => <option key={r.id} value={String(r.id)}>{r.username}</option>)}
        </select>
      </div>
      {q.isError ? <p role="alert" className="text-sm text-danger">{q.error.message}</p> : q.isPending ? <Skeleton className="h-40" /> : !items.length ? <p className="text-sm text-mute py-4">{t('No open leads here.')}</p> : (
        <>
          <label className="flex items-center gap-3 py-2 text-xs text-mute">
            <input type="checkbox" checked={all} onChange={() => setIds(all ? [] : items.map((l) => l.id))} />{t('Select all on this page')}
          </label>
          <ul>{items.map((l) => (
            <li key={l.id} className="border-t border-line/70">
              <label className="flex items-center gap-3 py-2.5 text-sm cursor-pointer">
                <input type="checkbox" checked={ids.includes(l.id)} onChange={() => setIds(ids.includes(l.id) ? ids.filter((i) => i !== l.id) : [...ids, l.id])} />
                <span className="flex-1">{l.company} · {l.full_name}<span className="block text-xs text-mute">{lang === 'zh' ? t(l.status) : statusLabel(l.status)} · {l.owner ?? t('No owner')}</span></span>
              </label>
            </li>))}</ul>
          {pages > 1 && <div className="flex justify-center items-center gap-3 mt-3 text-xs text-mute">
            <button type="button" className="btn-ghost h-8" disabled={page <= 1} onClick={() => { setPage(page - 1); setIds([]); }}>{t('Previous')}</button>
            <span>{page} / {pages}</span>
            <button type="button" className="btn-ghost h-8" disabled={page >= pages} onClick={() => { setPage(page + 1); setIds([]); }}>{t('Next')}</button>
          </div>}
        </>
      )}
    </Modal>
  );
}

const of = (a: number, t: number, f: (n: number) => string = fmtNum) => (t > 0 ? `${f(a)} / ${f(t)}` : f(a));

export default function Team() {
  const { t } = useT();
  const [open, setOpen] = useState<'targets' | 'assign' | null>(null);
  const q = useQuery({ queryKey: ['sales', 'team'], queryFn: () => api<TeamData>('/sales/team') });
  if (q.isPending) return <div className="space-y-4"><Skeleton className="h-28" /><Skeleton className="h-72" /></div>;
  if (q.isError) return <p role="alert" className="text-sm text-danger">{q.error.message}</p>;
  const { reps, totals, days_left } = q.data;
  return (
    <div className="space-y-5">
      <PageHeader title={t('Team')} subtitle={t('Days left this month: {days}. Calls are counted for this week.', { days: days_left })}
        actions={<>
          <LangSwitch />
          <button type="button" className="btn-ghost" disabled={!reps.length} onClick={() => setOpen('targets')}>{t('Set targets')}</button>
          <button type="button" className="btn-primary" disabled={!reps.length} onClick={() => setOpen('assign')}>{t('Assign leads')}</button>
        </>} />
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        <MetricCard label={t('Team sales won')} value={of(totals.sales, totals.sales_target, fmtRM)} />
        <MetricCard label={t('Open pipeline')} value={fmtRM(totals.pipeline_value)} />
        <MetricCard label={t('Overdue follow-ups')} value={fmtNum(totals.overdue)} />
        <MetricCard label={t('Leads with no owner')} value={fmtNum(totals.unassigned)} />
      </div>
      <div className="card card-pad overflow-x-auto">
        <table className="tbl w-full border-separate border-spacing-0">
          <thead><tr>{['Person', 'Calls, week', 'Meetings', 'Proposals', 'Sales won', 'Open leads', 'On schedule', 'Overdue'].map((h) => <th key={h}>{t(h)}</th>)}</tr></thead>
          <tbody>{reps.map((r) => (
            <tr key={r.id}>
              <td><Link to={`/my-day?user=${r.id}`} className="font-medium hover:text-lime">{r.username}</Link></td>
              <td className="num">{of(r.actual.calls, r.target.calls)}</td><td className="num">{of(r.actual.meetings, r.target.meetings)}</td>
              <td className="num">{of(r.actual.proposals, r.target.proposals)}</td><td className="num">{of(r.actual.sales, r.target.sales, fmtRM)}</td>
              <td className="num">{r.open_leads}</td><td className="num">{r.on_schedule === null ? '—' : `${r.on_schedule}%`}</td>
              <td className={r.overdue ? 'num text-danger' : 'num'}>{r.overdue}</td>
            </tr>))}</tbody>
        </table>
        <p className="text-xs text-dim mt-3">{t('On schedule is the share of follow-up dates that are not overdue. People appear here after they have signed in to the CRM once.')}</p>
      </div>
      {open === 'targets' && <Targets reps={reps} onClose={() => setOpen(null)} />}
      {open === 'assign' && <Assign reps={reps} onClose={() => setOpen(null)} />}
    </div>
  );
}
