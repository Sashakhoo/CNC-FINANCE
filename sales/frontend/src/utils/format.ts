import { locale, tr } from '../i18n';
export const fmtNum = (n: number) => n.toLocaleString('en-MY');
export const fmtRM = (n: number) => `RM ${Math.round(n).toLocaleString('en-MY')}`;
export const fmtPct = (n: number, digits = 1) => `${n >= 0 ? '+' : ''}${n.toFixed(digits)}%`;

export function fmtDate(iso: string | null | undefined) {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString(locale(), { day: '2-digit', month: 'short', year: 'numeric' });
}

export function fmtDateTime(iso: string) {
  const d = new Date(iso);
  const today = new Date();
  const time = d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === today.toDateString()) return tr('Today {v0}', { v0: time });
  const y = new Date(today.getTime() - 86400000);
  if (d.toDateString() === y.toDateString()) return tr('Yesterday {v0}', { v0: time });
  return `${fmtDate(iso)} ${time}`;
}

export function timeAgo(iso: string | null | undefined) {
  if (!iso) return '—';
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 0) return tr('upcoming');
  if (s < 60) return tr('just now');
  if (s < 3600) return tr('{v0}m ago', { v0: Math.floor(s / 60) });
  if (s < 86400) return tr('{v0}h ago', { v0: Math.floor(s / 3600) });
  const d = Math.floor(s / 86400);
  if (d === 1) return tr('yesterday');
  if (d < 30) return tr('{v0} days ago', { v0: d });
  if (d < 365) return tr('{v0} mo ago', { v0: Math.floor(d / 30) });
  return tr('{v0} yr ago', { v0: Math.floor(d / 365) });
}

export const initials = (name: string) =>
  name.replace(/ (Sdn Bhd|Pte Ltd)$/, '').split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase();

export const shortName = (name: string) => name.replace(/ (Sdn Bhd|Pte Ltd)$/, '');

export const greeting = () => {
  const h = new Date().getHours();
  return tr(h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening');
};
