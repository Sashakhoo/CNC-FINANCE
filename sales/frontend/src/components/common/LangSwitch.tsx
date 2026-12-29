import clsx from 'clsx';
import { useUi } from '../../store/useUi';

export function LangSwitch() {
  const lang = useUi((s) => s.lang);
  const setLang = useUi((s) => s.setLang);
  return (
    <div role="group" aria-label="Language / 语言" className="inline-flex p-1 rounded-full bg-s2 border border-line">
      {([['en', 'English'], ['zh', '中文']] as const).map(([v, label]) => (
        <button key={v} type="button" lang={v === 'zh' ? 'zh-CN' : 'en'} aria-pressed={lang === v} onClick={() => setLang(v)}
          className={clsx('h-8 px-3 rounded-full text-xs font-medium', lang === v ? 'bg-fg text-bg' : 'text-mute hover:text-fg')}>{label}</button>
      ))}
    </div>
  );
}
