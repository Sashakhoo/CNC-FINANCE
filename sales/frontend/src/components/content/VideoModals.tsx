import { useState } from 'react';
import { api, apiForm } from '../../services/api';
import { useCrmMutation } from '../../hooks/useCrm';
import { useUi } from '../../store/useUi';
import { useT } from '../../i18n';
import { Modal } from '../common/Overlay';
import type { ContentVideo, FileKind, VideoType } from '../../types/content';

export const TYPE_LABEL: Record<VideoType, string> = { NORMAL: 'Normal editing', AI_STANDARD: 'AI standard', AI_PREMIUM: 'AI premium' };

const isLink = (v: string) => !v.trim() || /^https?:\/\/[^\s/]+/i.test(v.trim());

/** New video. With `footage` the director is sending a recording to be edited. */
export function NewVideoModal({ footage, ownerId, onClose }: { footage: boolean; ownerId: number; onClose: () => void }) {
  const { t } = useT();
  const toast = useUi((s) => s.toast);
  const [f, setF] = useState({ title: '', video_type: 'NORMAL' as VideoType, due_date: '', footage_url: '', note: '' });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const save = useCrmMutation(() => api('/content/videos', { body: {
    title: f.title.trim(), video_type: f.video_type, owner_id: ownerId, due_date: f.due_date || null,
    footage_url: footage ? f.footage_url.trim() || null : null, note: footage ? f.note.trim() || null : null,
  } }), { success: footage ? t('Footage sent') : t('Video added'), onSuccess: onClose });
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
  const path = `/content/videos/${video.id}`;

  const changed = () => Object.fromEntries(Object.entries(links)
    .filter(([k, v]) => v.trim() !== (video[k as keyof typeof links] ?? ''))
    .map(([k, v]) => [k, v.trim() || null]));
  const valid = () => Object.values(links).every(isLink) || (toast(t('Paste a full link starting with https://'), 'warn'), false);
  const saveLinks = async () => { const body = changed(); if (Object.keys(body).length) await api(path, { method: 'PATCH', body }); };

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
  const fileRow = (kind: FileKind, label: string) => (
    <div className="flex flex-col gap-2 border-t border-line/70 pt-3">
      {linkInput(`${kind}_url`, label)}
      {video.files[kind] && <a className="underline text-sm break-all" href={`/api${path}/files/${kind}`} download>{video.files[kind]}</a>}
      {!locked && <label className="flex flex-col gap-1 text-xs text-mute">{t('Or upload a file (up to 8 MB)')}
        <input type="file" className="text-sm" accept=".pdf,.doc,.docx,.ppt,.pptx,.txt,.png,.jpg,.jpeg" disabled={upload.isPending}
          onChange={(e) => { const file = e.target.files?.[0]; if (file) upload.mutate({ kind, file }); e.target.value = ''; }} /></label>}
    </div>
  );

  return (
    <Modal open onClose={onClose} title={video.title} subtitle={`${t(TYPE_LABEL[video.video_type])} · ${t(video.status)}`}
      footer={<>
        {admin && <button type="button" className="btn-ghost mr-auto" onClick={() => ask({ title: t('Delete this video?'), message: t('Its script and storyboard files are deleted too. This cannot be undone.'), confirmLabel: t('Delete'), danger: true, onConfirm: () => remove.mutate(undefined) })}>{t('Delete')}</button>}
        {!locked && <button type="button" className="btn-ghost" disabled={save.isPending} onClick={() => valid() && save.mutate(undefined)}>{t('Save')}</button>}
        {!locked && !admin && video.status !== 'SUBMITTED' && <button type="button" className="btn-primary" disabled={send.isPending}
          onClick={() => valid() && (links.video_url.trim() ? send.mutate(undefined) : toast(t('Add the link to the finished video first'), 'warn'))}>{t('Send for approval')}</button>}
      </>}>
      <div className="space-y-3">
        {(video.footage_url || video.note) && <div className="rounded-xl bg-s2 border border-line p-3 text-sm space-y-1">
          {video.footage_url && <div><ExternalLink href={video.footage_url}>{t('Open the raw footage')}</ExternalLink></div>}
          {video.note && <p className="whitespace-pre-wrap">{video.note}</p>}
        </div>}
        {video.feedback && <p className="text-sm whitespace-pre-wrap"><span className="label">{t('Comment')}</span><br />{video.feedback}</p>}
        {fileRow('script', t('Script or brief'))}
        {fileRow('storyboard', t('Storyboard'))}
        <div className="border-t border-line/70 pt-3">{linkInput('video_url', t('Finished video'))}</div>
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
