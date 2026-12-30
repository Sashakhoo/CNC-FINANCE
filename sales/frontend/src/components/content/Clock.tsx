import { useCallback, useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api, apiForm } from '../../services/api';
import { useCrmMutation } from '../../hooks/useCrm';
import { useT } from '../../i18n';
import { Modal } from '../common/Overlay';
import type { ClockData, ClockEvent } from '../../types/clock';

const TZ = 'Asia/Kuala_Lumpur';
const SHORT = 5;
const time = (iso: string) => new Date(iso).toLocaleTimeString('en-GB', { timeZone: TZ, hour: '2-digit', minute: '2-digit' });
const hours = (m: number) => `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m`;
export const mapUrl = (e: ClockEvent) => (e.latitude === null || e.longitude === null ? null : `https://www.google.com/maps?q=${e.latitude},${e.longitude}`);

type Place = { state: 'finding' } | { state: 'found'; lat: number; lng: number; acc: number } | { state: 'none'; reason: string };

function ClockModal({ kind, onClose }: { kind: 'IN' | 'OUT'; onClose: () => void }) {
  const { t } = useT();
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [camera, setCamera] = useState<'starting' | 'on' | 'off'>('starting');
  const [photo, setPhoto] = useState<{ blob: Blob; url: string } | null>(null);
  const [place, setPlace] = useState<Place>({ state: 'finding' });
  const [round, setRound] = useState(0); // a new round restarts the camera

  // The camera runs only while there is no photo, and always stops when the window closes.
  useEffect(() => {
    let live = true;
    setCamera('starting');
    (async () => {
      try {
        const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user', width: { ideal: 1280 } }, audio: false });
        if (!live) { s.getTracks().forEach((x) => x.stop()); return; }
        stream.current = s;
        if (video.current) { video.current.srcObject = s; await video.current.play(); }
        if (live) setCamera('on');
      } catch { if (live) setCamera('off'); }
    })();
    return () => { live = false; stream.current?.getTracks().forEach((x) => x.stop()); stream.current = null; };
  }, [round]);

  const locate = useCallback(() => {
    setPlace({ state: 'finding' });
    if (!('geolocation' in navigator)) { setPlace({ state: 'none', reason: 'This device can’t give a location.' }); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => setPlace({ state: 'found', lat: p.coords.latitude, lng: p.coords.longitude, acc: p.coords.accuracy }),
      (e) => setPlace({ state: 'none', reason: e.code === e.PERMISSION_DENIED ? 'Location is turned off for this site. Allow it in your browser settings, then try again.' : 'Your location could not be found. Try again near a window.' }),
      { enableHighAccuracy: true, timeout: 20_000, maximumAge: 0 },
    );
  }, []);
  useEffect(locate, [locate]);

  const take = () => {
    const v = video.current;
    if (!v?.videoWidth) return;
    const scale = Math.min(1, 640 / Math.max(v.videoWidth, v.videoHeight));
    const c = document.createElement('canvas');
    c.width = Math.round(v.videoWidth * scale); c.height = Math.round(v.videoHeight * scale);
    c.getContext('2d')!.drawImage(v, 0, 0, c.width, c.height);
    c.toBlob((blob) => {
      if (!blob) return;
      setPhoto({ blob, url: c.toDataURL('image/jpeg', 0.8) });
      stream.current?.getTracks().forEach((x) => x.stop());
    }, 'image/jpeg', 0.8);
  };

  const save = useCrmMutation(() => {
    const form = new FormData();
    form.set('kind', kind);
    form.set('photo', photo!.blob, 'clock.jpg');
    if (place.state === 'found') {
      form.set('latitude', String(place.lat)); form.set('longitude', String(place.lng)); form.set('accuracy_m', String(place.acc));
    }
    return apiForm('/content/clock', form);
  }, { success: kind === 'IN' ? t('Clocked in') : t('Clocked out'), onSuccess: onClose });

  const label = kind === 'IN' ? t('Clock in') : t('Clock out');
  return (
    <Modal open onClose={onClose} size="sm" title={label} subtitle={t('Your photo, time and location are saved. Only you and the director can see them.')}
      footer={<>
        <button type="button" className="btn-ghost" onClick={onClose}>{t('Cancel')}</button>
        {photo ? <>
          <button type="button" className="btn-ghost" disabled={save.isPending} onClick={() => { setPhoto(null); setRound(round + 1); }}>{t('Take again')}</button>
          <button type="button" className="btn-primary" disabled={save.isPending || place.state === 'finding'} onClick={() => save.mutate(undefined)}>{label}</button>
        </> : <button type="button" className="btn-primary" disabled={camera !== 'on'} onClick={take}>{t('Take photo')}</button>}
      </>}>
      <div className="space-y-3">
        {photo ? <img src={photo.url} alt={t('Your photo')} className="w-full max-h-[45vh] object-contain rounded-xl bg-s2" />
          : <video ref={video} playsInline muted className={camera === 'on' ? 'w-full max-h-[45vh] object-contain rounded-xl bg-s2' : 'hidden'} />}
        {!photo && camera === 'starting' && <p className="text-sm text-mute">{t('Starting the camera…')}</p>}
        {!photo && camera === 'off' && <p role="alert" className="text-sm text-danger">{t('The camera could not start. Allow the camera for this site in your browser settings, then try again.')}{' '}
          <button type="button" className="underline" onClick={() => setRound(round + 1)}>{t('Try again')}</button></p>}
        <p className="text-sm" role="status">
          {place.state === 'finding' && <span className="text-mute">{t('Finding your location…')}</span>}
          {place.state === 'found' && t('Location found, within {m} m', { m: Math.max(1, Math.round(place.acc)) })}
          {place.state === 'none' && <span className="text-danger">{t(place.reason)}{' '}<button type="button" className="underline" onClick={locate}>{t('Try again')}</button></span>}
        </p>
      </div>
    </Modal>
  );
}

function Moment({ e, onPhoto }: { e: ClockEvent; onPhoto: (e: ClockEvent) => void }) {
  const { t } = useT();
  const map = mapUrl(e);
  return (
    <div className="whitespace-nowrap">
      <span className="num font-medium">{time(e.at)}</span>
      <div className="text-xs text-mute">
        {map ? <a className="underline" href={map} target="_blank" rel="noopener noreferrer" title={`${e.latitude}, ${e.longitude}`}>{t('Map')}{e.accuracy_m !== null && e.accuracy_m > 100 ? ` (±${e.accuracy_m} m)` : ''}</a> : t('No location')}
        {' · '}<button type="button" className="underline" onClick={() => onPhoto(e)}>{t('Photo')}</button>
      </div>
    </div>
  );
}

/** Attendance on the Content page: the creator clocks in and out, the director sees when and where. */
export function ClockCard({ userId, admin, month }: { userId: number; admin: boolean; month: string }) {
  const { t, locale } = useT();
  const [press, setPress] = useState<'IN' | 'OUT' | null>(null);
  const [photo, setPhoto] = useState<ClockEvent | null>(null);
  const [all, setAll] = useState(false);
  const q = useQuery({
    queryKey: ['content', 'clock', userId, month], refetchInterval: 60_000,
    queryFn: () => api<ClockData>(`/content/clock?user_id=${userId}${month ? `&month=${month}` : ''}`),
  });
  if (q.error) return <p role="alert" className="text-sm text-danger">{q.error.message}</p>;
  if (!q.data) return null;
  const { running, sessions, total_minutes } = q.data;
  const date = (iso: string) => new Date(iso).toLocaleDateString(locale, { timeZone: TZ, weekday: 'short', day: '2-digit', month: 'short' });
  const map = running && mapUrl(running);
  const rows = all ? sessions : sessions.slice(0, SHORT);

  return (
    <section className="card card-pad" aria-label={t('Attendance')}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-medium">{running ? t('Clocked in since {time}', { time: time(running.at) }) : t('Not clocked in')}</h2>
          <p className="text-sm text-mute">{t('{hours} this month', { hours: hours(total_minutes) })}
            {admin && map && <> · <a className="underline" href={map} target="_blank" rel="noopener noreferrer">{t('See where on the map')}</a></>}</p>
        </div>
        {!admin && <button type="button" className="btn-primary" onClick={() => setPress(running ? 'OUT' : 'IN')}>{running ? t('Clock out') : t('Clock in')}</button>}
      </div>
      {sessions.length > 0 && <div className="overflow-x-auto mt-4">
        <table className="tbl w-full border-separate border-spacing-0">
          <thead><tr><th>{t('Date')}</th><th>{t('In')}</th><th>{t('Out')}</th><th>{t('Hours')}</th></tr></thead>
          <tbody>{rows.map((s) => (
            <tr key={s.in.id}>
              <td className="whitespace-nowrap">{date(s.in.at)}</td>
              <td><Moment e={s.in} onPhoto={setPhoto} /></td>
              <td>{s.out ? <Moment e={s.out} onPhoto={setPhoto} /> : <span className={running?.id === s.in.id ? 'text-mute' : 'text-danger'}>{running?.id === s.in.id ? t('Still working') : t('No clock out')}</span>}</td>
              <td className="num whitespace-nowrap">{s.minutes === null ? '—' : hours(s.minutes)}</td>
            </tr>))}</tbody>
        </table>
        {sessions.length > SHORT && <button type="button" className="btn-ghost h-8 mt-3" onClick={() => setAll(!all)}>{all ? t('Show less') : t('Show all {count}', { count: sessions.length })}</button>}
      </div>}
      {press && <ClockModal kind={press} onClose={() => setPress(null)} />}
      {photo && <Modal open onClose={() => setPhoto(null)} size="sm" title={`${date(photo.at)}, ${time(photo.at)}`}
        subtitle={photo.latitude === null ? t('No location') : `${photo.latitude}, ${photo.longitude}`}>
        <img src={`/api/content/clock/${photo.id}/photo`} alt={t('Clock photo')} className="w-full max-h-[60vh] object-contain rounded-xl bg-s2" /></Modal>}
    </section>
  );
}
