import { useState } from 'react';
import { useT } from '../../i18n';
import { fmtRM } from '../../utils/format';
import type { DealType, MyDayData } from '../../types/sales';

const NAMES: Record<DealType, string> = { TRAINING: 'Training', CONSULTANCY: 'Consultancy', DEVELOPMENT: 'Development' };

/** This month's commission from won deals, plus a what-if calculator. Rates come from the server. */
export function CommissionCalculator({ rates, deals, earned }: { rates: MyDayData['rates']; deals: MyDayData['deals']; earned: number }) {
  const { t } = useT();
  const [type, setType] = useState<DealType>('TRAINING');
  const [amount, setAmount] = useState('');
  const value = Math.max(Number(amount) || 0, 0);
  const pct = (d: DealType) => `${Math.round(rates[d] * 100)}%`;
  return (
    <div className="grid lg:grid-cols-2 gap-3">
      <section className="card card-pad" aria-label={t('Commission this month')}>
        <h2 className="font-display text-lg font-medium">{t('Commission this month')}</h2>
        <div className="num text-[28px] font-medium mt-1">{fmtRM(earned)}</div>
        {deals.length ? (
          <ul className="mt-2">{deals.map((d) => (
            <li key={d.company} className="flex items-center justify-between gap-3 py-2 border-t border-line/70 text-sm">
              <span>{d.company}<span className="block text-xs text-mute">{t(NAMES[d.deal_type])} · {fmtRM(d.amount)} × {pct(d.deal_type)}</span></span>
              <span className="num">{fmtRM(d.commission)}</span>
            </li>))}</ul>
        ) : <p className="text-sm text-mute mt-2">{t('No deals won yet this month.')}</p>}
      </section>
      <section className="card card-pad space-y-3" aria-label={t('Commission calculator')}>
        <h2 className="font-display text-lg font-medium">{t('Commission calculator')}</h2>
        <label className="flex flex-col gap-1.5"><span className="label">{t('Deal type')}</span>
          <select className="input" value={type} onChange={(e) => setType(e.target.value as DealType)}>
            {(Object.keys(NAMES) as DealType[]).map((d) => <option key={d} value={d}>{t(NAMES[d])} ({pct(d)})</option>)}
          </select></label>
        <label className="flex flex-col gap-1.5"><span className="label">{t('Deal value (RM)')}</span>
          <input className="input" type="number" min="0" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <div className="flex items-baseline justify-between border-t border-line/70 pt-3">
          <span className="text-sm text-mute">{t('Your commission')}</span>
          <output className="num text-[24px] font-medium">{fmtRM(value * rates[type])}</output>
        </div>
      </section>
    </div>
  );
}
