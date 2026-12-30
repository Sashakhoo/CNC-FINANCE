import { useState } from 'react';
import { Copy, Download } from 'lucide-react';
import { api, apiForm } from '../../services/api';
import { useCrmMutation } from '../../hooks/useCrm';
import { useUi } from '../../store/useUi';
import { useT } from '../../i18n';
import { Modal } from '../common/Overlay';
import { PasteBox, ScenePicture } from './Paste';
import { MAX_SCENES, clipboardImage, clipboardText, mergePack, packText, parsePack, shrinkImage } from '../../utils/pack';
import type { ContentVideo, FileKind, Pack, Scene, VideoType } from '../../types/content';

export const TYPE_LABEL: Record<VideoType, string> = { NORMAL: 'Normal editing', AI_STANDARD: 'AI standard', AI_PREMIUM: 'AI premium' };

const MIN_SCENES = 3; // same rule as the server
const BLANK_SCENE: Scene = { visual: '', voice: '', seconds: null };
const startPack = (p: Pack | null): Pack => p ?? { hook: '', points: '', cta: '', caption: '', scenes: [BLANK_SCENE, BLANK_SCENE, BLANK_SCENE] };

/** Which parts of the standard template a video has. */
export function checklist(v: Pick<ContentVideo, 'pack' | 'files' | 'script_url' | 'storyboard_url' | 'video_url'>) {
  const p = startPack(v.pack);
  return {
    script: !!(v.files.script || v.script_url || (p.hook.trim() && p.points.trim() && p.cta.trim())),
    storyboard: !!(v.files.storyboard || v.storyboard_url || p.scenes.filter((s) => s.visual.trim()).length >= MIN_SCENES),
    caption: !!p.caption.trim(),
    thumbnail: !!v.files.thumbnail,
    video: !!v.video_url,
  };
}
const CHECK_LABEL = { script: 'Script', storyboard: 'Storyboard', caption: 'Caption', thumbnail: 'Thumbnail', video: 'Finished video' };

const isLink = (v: string) => !v.trim() || /^https?:\/\/[^\s/]+/i.test(v.trim());

/** New video. With `footage` the director is sending a recording to be edited. */
export function NewVideoModal({ footage, ownerId, onClose, onCreated }: { footage: boolean; ownerId: number; onClose: () => void; onCreated?: (id: number) => void }) {
  const { t } = useT();
  const toast = useUi((s) => s.toast);
  const [f, setF] = useState({ title: '', video_type: 'NORMAL' as VideoType, due_date: '', footage_url: '', note: '' });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = useCrmMutation(() => api<{ id: number }>('/content/videos', { body: {
    title: f.title.trim(), video_type: f.video_type, owner_id: ownerId, due_date: f.due_date || null,
    footage_url: footage ? f.footage_url.trim() || null : null, note: footage ? f.note.trim() || null : null,
  } }), { success: footage ? t('Footage sent') : t('Video added'), onSuccess: (r) => { onClose(); onCreated?.(r.id); } });
  const submit = () => {
    if (!f.title.trim()) return toast(t('Give the video a title'), 'warn');
    if (footage && (!f.footage_url.trim() || !isLink(f.footage_url))) return toast(t('Paste a full link starting with https://'), 'warn');
    save.mutate(undefined);
  };
  return (
    <Modal open onClose={onClose} size="sm" title={footage ? t('Send footage') : t('Add video')}
      footer={<>
        <button type="button" className="btn-ghost" onClick={onClose}>{t('Cancel')}</button>
        <button type="button" className="btn-primary" disabled={save.isPending} onClick={submit}>{footage ? t('Send') : t('Save')}</button>
      </>}>
      <div className="space-y-3">
        <label className="flex flex-col gap-1.5"><span className="label">{t('Title')}</span>
          <input className="input" data-autofocus value={f.title} maxLength={200} onChange={set('title')} /></label>
        {footage && <label className="flex flex-col gap-1.5"><span className="label">{t('Link to your recording')}</span>
          <input className="input" type="url" placeholder="https://drive.google.com/…" value={f.footage_url} onChange={set('footage_url')} />
          <span className="text-xs text-dim">{t('Set the link’s sharing so the editor can open it.')}</span></label>}
        {footage && <label className="flex flex-col gap-1.5"><span className="label">{t('What you want')}</span>
          <textarea className="input h-20 py-2" value={f.note} maxLength={2000} onChange={set('note')} /></label>}
        <label className="flex flex-col gap-1.5"><span className="label">{t('Type')}</span>
          <select className="input" value={f.video_type} onChange={set('video_type')}>
            {Object.entries(TYPE_LABEL).map(([k, v]) => <option key={k} value={k}>{t(v)}</option>)}
          </select></label>
        <label className="flex flex-col gap-1.5"><span className="label">{t('Due date')}</span>
          <input className="input" type="date" value={f.due_date} onChange={set('due_date')} /></label>
      </div>
    </Modal>
  );
}

function ExternalLink({ href, children }: { href: string; children: React.ReactNode }) {
  return <a className="underline text-sm break-all" href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
}

export function VideoModal({ video, admin, onClose }: { video: ContentVideo; admin: boolean; onClose: () => void }) {
  const { t } = useT();
  const toast = useUi((s) => s.toast);
  const ask = useUi((s) => s.ask);
  const locked = video.status === 'APPROVED';
  const [links, setLinks] = useState({ script_url: video.script_url ?? '', storyboard_url: video.storyboard_url ?? '', video_url: video.video_url ?? '' });
  const [comment, setComment] = useState('');
  const [pack, setPack] = useState(() => startPack(video.pack));
  const [before, setBefore] = useState<Pack | null>(null); // what a paste replaced, for Undo
  const [busy, setBusy] = useState<number | null>(null); // the scene whose picture is uploading
  const path = `/content/videos/${video.id}`;

  const changed = () => {
    const body: Record<string, unknown> = Object.fromEntries(Object.entries(links)
      .filter(([k, v]) => v.trim() !== (video[k as keyof typeof links] ?? ''))
      .map(([k, v]) => [k, v.trim() || null]));
    if (JSON.stringify(pack) !== JSON.stringify(startPack(video.pack))) body.pack = pack;
    return body;
  };
  const done = checklist({ ...video, ...links, pack });
  // Works on the latest state: a picture can finish uploading after more typing.
  const setScene = (i: number, patch: Partial<Scene>) => setPack((p) => ({ ...p, scenes: p.scenes.map((s, n) => (n === i ? { ...s, ...patch } : s)) }));

  const paste = (text: string, from?: number) => {
    const found = parsePack(text);
    const use = from === undefined ? found : { scenes: found.scenes, cut: found.cut };
    if (!use.scenes && !(from === undefined && (use.hook || use.points || use.cta || use.caption))) { toast(t('Nothing to fill in was found. Copy the blank template and try again.'), 'warn'); return false; }
    setBefore(pack);
    setPack(mergePack(pack, use, from));
    toast(use.cut ? t('Filled in, but some text was too long and was cut. Check it.') : t('Filled in. Check it, then save.'), use.cut ? 'warn' : undefined);
    return true;
  };
  const addPicture = async (i: number, file: File) => {
    if (busy !== null) return;
    setBusy(i);
    try {
      let blob: Blob;
      try { blob = await shrinkImage(file); } catch { toast(t('That picture can’t be opened. Try a PNG or JPG.'), 'error'); return; }
      const form = new FormData();
      form.append('file', blob, 'scene.jpg');
      const { id } = await apiForm<{ id: number }>(`${path}/images`, form);
      setScene(i, { image_id: id });
    } catch (e) { toast((e as Error).message, 'error'); } finally { setBusy(null); }
  };
  /** In a scene's row: a picture goes on that scene, a copied table fills in from that scene down. */
  const pasteInScene = (i: number) => (e: React.ClipboardEvent) => {
    if (locked) return;
    const text = clipboardText(e.clipboardData), image = clipboardImage(e.clipboardData);
    // Excel and Word also put a picture of the cells on the clipboard: text wins there.
    if (image && !text.trim()) { e.preventDefault(); void addPicture(i, image); } else if (text.trim().includes('\t') && busy === null) { e.preventDefault(); paste(text, i); }
  };
  const copy = async (p: Pack, message: string) => {
    try { await navigator.clipboard.writeText(packText(p)); toast(message); } catch { toast(t('Could not copy. Allow the clipboard for this site.'), 'error'); }
  };
  const valid = () => Object.values(links).every(isLink) || (toast(t('Paste a full link starting with https://'), 'warn'), false);
  const saveLinks = async () => { const body = changed(); if (Object.keys(body).length) await api(path, { method: 'PATCH', body }); };

  const exportWord = useCrmMutation(async () => { if (!locked) await saveLinks(); }, { onSuccess: () => {
    const a = document.createElement('a');
    a.href = `/api${path}/export`; a.download = '';
    document.body.append(a); a.click(); a.remove();
  } });
  const save = useCrmMutation(saveLinks, { success: t('Saved'), onSuccess: onClose });
  const send = useCrmMutation(async () => { await saveLinks(); await api(`${path}/submit`, { method: 'POST' }); },
    { success: t('Sent for approval'), onSuccess: onClose });
  const review = useCrmMutation((approve: boolean) => api(`${path}/review`, { body: { approve, comment: comment.trim() || null } }),
    { success: t('Updated'), onSuccess: onClose });
  const upload = useCrmMutation(({ kind, file }: { kind: FileKind; file: File }) => {
    const form = new FormData();
    form.append('file', file);
    return apiForm(`${path}/files/${kind}`, form);
  }, { success: t('File uploaded') });
  const remove = useCrmMutation(() => api(path, { method: 'DELETE' }), { success: t('Video deleted'), onSuccess: onClose });

  const linkInput = (key: keyof typeof links, label: string) => (
    <div className="flex flex-col gap-1.5">
      <label className="flex flex-col gap-1.5"><span className="label">{label}</span>
        {!locked && <input className="input" type="url" placeholder="https://" value={links[key]} onChange={(e) => setLinks({ ...links, [key]: e.target.value })} />}</label>
      {video[key] && <ExternalLink href={video[key]!}>{t('Open link')}</ExternalLink>}
    </div>
  );
  const fileInput = (kind: FileKind, label: string) => (
    <div className="flex flex-col gap-1.5">
      <span className="label">{label}</span>
      {video.files[kind] && <a className="underline text-sm break-all" href={`/api${path}/files/${kind}`} download>{video.files[kind]}</a>}
      {!locked && <input type="file" className="text-sm" aria-label={label} disabled={upload.isPending}
        accept={kind === 'thumbnail' ? '.png,.jpg,.jpeg' : '.pdf,.doc,.docx,.ppt,.pptx,.txt,.png,.jpg,.jpeg'}
        onChange={(e) => { const file = e.target.files?.[0]; if (file) upload.mutate({ kind, file }); e.target.value = ''; }} />}
    </div>
  );
  const textField = (key: 'hook' | 'points' | 'cta' | 'caption', label: string, hint: string, max: number, tall = false) => (
    <label className="flex flex-col gap-1.5"><span className="label">{label}</span>
      {tall
        ? <textarea className="input h-24 py-2" value={pack[key]} maxLength={max} readOnly={locked} placeholder={hint} onChange={(e) => setPack({ ...pack, [key]: e.target.value })} />
        : <input className="input" value={pack[key]} maxLength={max} readOnly={locked} placeholder={hint} onChange={(e) => setPack({ ...pack, [key]: e.target.value })} />}
    </label>
  );
  const heading = (n: number, label: string) => <h3 className="font-display text-base font-medium">{n}. {label}</h3>;
  const attach = (kind: 'script' | 'storyboard') => (
    <div className="rounded-xl bg-s2 border border-line p-3 grid sm:grid-cols-2 gap-3">
      {fileInput(kind, kind === 'script' ? t('Upload your script (up to 8 MB)') : t('Upload your storyboard (up to 8 MB)'))}
      {linkInput(`${kind}_url`, t('Or paste a link'))}
    </div>
  );

  return (
    <Modal open onClose={onClose} size="lg" title={video.title} subtitle={`${t(TYPE_LABEL[video.video_type])} · ${t(video.status)}`}
      footer={<>
        {admin && <button type="button" className="btn-ghost mr-auto" onClick={() => ask({ title: t('Delete this video?'), message: t('Its script and storyboard files are deleted too. This cannot be undone.'), confirmLabel: t('Delete'), danger: true, onConfirm: () => remove.mutate(undefined) })}>{t('Delete')}</button>}
        {!locked && <button type="button" className="btn-ghost" disabled={save.isPending || busy !== null} onClick={() => valid() && save.mutate(undefined)}>{t('Save')}</button>}
        {!locked && !admin && video.status !== 'SUBMITTED' && <button type="button" className="btn-primary" disabled={send.isPending || busy !== null}
          onClick={() => valid() && (links.video_url.trim() ? send.mutate(undefined) : toast(t('Add the link to the finished video first'), 'warn'))}>{t('Send for approval')}</button>}
      </>}>
      <div className="space-y-3">
        {(video.footage_url || video.note) && <div className="rounded-xl bg-s2 border border-line p-3 text-sm space-y-1">
          {video.footage_url && <div><ExternalLink href={video.footage_url}>{t('Open the raw footage')}</ExternalLink></div>}
          {video.note && <p className="whitespace-pre-wrap">{video.note}</p>}
        </div>}
        {video.feedback && <p className="text-sm whitespace-pre-wrap"><span className="label">{t('Comment')}</span><br />{video.feedback}</p>}
        <ul className="flex flex-wrap gap-2 text-xs" aria-label={t('What is done')}>
          {(Object.keys(CHECK_LABEL) as (keyof typeof CHECK_LABEL)[]).map((k) => (
            <li key={k} className={`rounded-full border border-line px-2.5 py-1 ${done[k] ? 'bg-s2 font-medium' : 'text-dim'}`}>{done[k] ? '✓' : '○'} {t(CHECK_LABEL[k])}</li>))}
        </ul>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-ghost h-8" disabled={exportWord.isPending || busy !== null} onClick={() => valid() && exportWord.mutate(undefined)}><Download size={14} aria-hidden /> {locked ? t('Export to Word') : t('Save and export to Word')}</button>
          <button type="button" className="btn-ghost h-8" onClick={() => copy(pack, t('Copied'))}><Copy size={14} aria-hidden /> {t('Copy all text')}</button>
          {!locked && <button type="button" className="btn-ghost h-8" onClick={() => copy({ hook: '', points: '', cta: '', caption: '', scenes: [BLANK_SCENE, BLANK_SCENE, BLANK_SCENE] }, t('Blank template copied. Fill it in anywhere, then paste it back here.'))}>{t('Copy blank template')}</button>}
        </div>
        {!locked && busy === null && <PasteBox onText={paste} />}
        {before && <p className="text-sm">{t('Your paste replaced what was here.')} <button type="button" className="underline" onClick={() => { setPack(before); setBefore(null); }}>{t('Undo paste')}</button></p>}
        <section className="border-t border-line/70 pt-3 space-y-3">
          {heading(1, t('Script'))}
          {textField('hook', t('Hook (first 3 seconds)'), t('The line that stops people scrolling'), 500)}
          {textField('points', t('Main points'), t('What the video says, one point per line'), 5000, true)}
          {textField('cta', t('Call to action'), t('What the viewer should do next'), 500)}
          {attach('script')}
        </section>
        <section className="border-t border-line/70 pt-3 space-y-3">
          {heading(2, t('Storyboard'))}
          <p className="text-xs text-dim">{t('One row per scene. It counts once {count} scenes are filled in.', { count: MIN_SCENES })}{!locked && ` ${t('To add a picture, copy it, click in the scene and press Ctrl+V.')}`}</p>
          {pack.scenes.map((s, i) => (
            <div key={i} className="grid grid-cols-[1fr_auto] sm:grid-cols-[7rem_1fr_1fr_6rem_auto] gap-2 items-start" onPaste={pasteInScene(i)}>
              <div className="col-span-2 sm:col-span-1"><ScenePicture n={i + 1} src={s.image_id ? `/api${path}/images/${s.image_id}` : null} busy={busy === i} locked={locked} onFile={(f) => void addPicture(i, f)} onRemove={() => setScene(i, { image_id: null })} /></div>
              <textarea className="input h-24 py-2 col-span-2 sm:col-span-1" aria-label={t('Scene {n}: what is on screen', { n: i + 1 })} placeholder={t('Scene {n}: what is on screen', { n: i + 1 })} value={s.visual} maxLength={500} readOnly={locked} onChange={(e) => setScene(i, { visual: e.target.value })} />
              <textarea className="input h-24 py-2 col-span-2 sm:col-span-1" aria-label={t('Voiceover or text')} placeholder={t('Voiceover or text')} value={s.voice} maxLength={1000} readOnly={locked} onChange={(e) => setScene(i, { voice: e.target.value })} />
              <input className="input" type="number" min={0} max={3600} aria-label={t('Seconds')} placeholder={t('Seconds')} value={s.seconds ?? ''} readOnly={locked} onChange={(e) => setScene(i, { seconds: e.target.value ? Math.min(3600, Math.max(0, Math.round(Number(e.target.value)))) : null })} />
              {!locked && <button type="button" className="btn-ghost h-8" disabled={busy !== null} aria-label={t('Remove scene {n}', { n: i + 1 })} onClick={() => setPack({ ...pack, scenes: pack.scenes.filter((_, n) => n !== i) })}>✕</button>}
            </div>))}
          {!locked && pack.scenes.length < MAX_SCENES && <button type="button" className="btn-ghost h-8" onClick={() => setPack({ ...pack, scenes: [...pack.scenes, BLANK_SCENE] })}>{t('Add scene')}</button>}
          {attach('storyboard')}
        </section>
        <section className="border-t border-line/70 pt-3 space-y-3">
          {heading(3, t('Posting'))}
          {textField('caption', t('Caption and hashtags'), t('The text posted with the video'), 3000, true)}
          {fileInput('thumbnail', t('Thumbnail image'))}
        </section>
        <section className="border-t border-line/70 pt-3 space-y-3">
          {heading(4, t('Finished video'))}
          {linkInput('video_url', t('Link to the finished video'))}
        </section>
        {admin && video.status === 'SUBMITTED' && <div className="border-t border-line/70 pt-3 space-y-2">
          <label className="flex flex-col gap-1.5"><span className="label">{t('Comment (needed to send back)')}</span>
            <textarea className="input h-20 py-2" value={comment} maxLength={2000} onChange={(e) => setComment(e.target.value)} /></label>
          <div className="flex gap-2 justify-end">
            <button type="button" className="btn-ghost" disabled={review.isPending}
              onClick={() => (comment.trim() ? review.mutate(false) : toast(t('Say what needs fixing'), 'warn'))}>{t('Send back')}</button>
            <button type="button" className="btn-primary" disabled={review.isPending} onClick={() => review.mutate(true)}>{t('Approve')}</button>
          </div>
        </div>}
      </div>
    </Modal>
  );
}
