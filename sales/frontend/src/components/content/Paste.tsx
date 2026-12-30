import { useState } from 'react';
import { ImagePlus } from 'lucide-react';
import { useT } from '../../i18n';
import { clipboardText } from '../../utils/pack';

/** One box for everything: paste a whole script and storyboard and it fills in the template below. */
export function PasteBox({ onText }: { onText: (text: string) => boolean }) {
  const { t } = useT();
  const [text, setText] = useState('');
  const use = (v: string) => setText(onText(v) ? '' : v);
  return (
    <div className="rounded-xl border border-dashed border-line2 p-3 space-y-2">
      <label className="flex flex-col gap-1.5"><span className="text-sm font-medium">{t('Paste your whole script and storyboard here')}</span>
        <textarea className="input h-16 py-2" value={text} placeholder={t('From ChatGPT, Claude, Word, Google Docs or Excel. It fills in the boxes below.')}
          onPaste={(e) => { const v = clipboardText(e.clipboardData); if (v.trim()) { e.preventDefault(); use(v); } }}
          onChange={(e) => setText(e.target.value)} /></label>
      {text.trim() && <button type="button" className="btn-primary h-8" onClick={() => use(text)}>{t('Fill in the boxes')}</button>}
    </div>
  );
}

/** A scene's picture: click to choose a file, or paste one anywhere in the scene's row. */
export function ScenePicture({ n, src, busy, locked, onFile, onRemove }: { n: number; src: string | null; busy: boolean; locked: boolean; onFile: (f: File) => void; onRemove: () => void }) {
  const { t } = useT();
  const label = src ? t('Change the picture for scene {n}', { n }) : t('Add a picture for scene {n}', { n });
  if (locked) return src ? <a href={src} target="_blank" rel="noopener noreferrer"><img src={src} alt={t('Scene {n}', { n })} className="h-24 w-full object-contain rounded-xl bg-s2 border border-line" /></a> : <span className="text-xs text-dim">{t('No picture')}</span>;
  return (
    <div className="flex flex-col gap-1">
      <label className="relative flex flex-col items-center justify-center gap-1 h-24 rounded-xl bg-s2 border border-dashed border-line2 text-[11px] leading-tight text-mute text-center cursor-pointer overflow-hidden focus-within:border-lime">
        {busy ? t('Uploading…') : src ? <img src={src} alt={t('Scene {n}', { n })} className="h-full w-full object-contain" /> : <><ImagePlus size={18} aria-hidden /><span>{t('Paste or choose picture')}</span></>}
        <input type="file" accept="image/*" className="absolute inset-0 opacity-0 cursor-pointer" aria-label={label} disabled={busy}
          onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onFile(f); }} />
      </label>
      {src && !busy && <button type="button" className="text-[11px] text-mute underline" onClick={onRemove}>{t('Remove picture')}</button>}
    </div>
  );
}
