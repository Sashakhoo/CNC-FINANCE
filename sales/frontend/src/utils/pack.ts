import type { Pack, Scene } from '../types/content';

/** Reads a pasted script and storyboard into the standard template, and writes it back out as text. */
export const MAX_SCENES = 60;
const LIMIT = { hook: 500, points: 5000, cta: 500, caption: 3000, visual: 500, voice: 1000 };
type Field = 'hook' | 'points' | 'cta' | 'caption';
type Section = Field | 'storyboard';
type Row = Omit<Scene, 'image_id'>;
export type Parsed = Partial<Record<Field, string>> & { scenes?: Row[]; cut?: boolean };

// A heading is one of these words alone on its line, or followed by a colon. "Hook them early" is not a heading.
const HEADINGS: [Section, string][] = [
  ['hook', 'hook|opening hook|opening'], ['points', 'main points?|key points?|points|body|script'],
  ['cta', 'call to action|cta'], ['caption', 'caption(?: and hashtags| & hashtags)?'],
  ['storyboard', 'storyboard|scenes|shot list|shots'],
];
const RULES = HEADINGS.map(([k, words]) => [k, new RegExp(`^[\\s#>*_\\-•]*(?:\\d+[.)]\\s*)?[*_]*(?:${words})\\s*(?:\\([^)]*\\))?[*_]*\\s*(?:[:：][*_]*\\s*(.*)|[*_]*)$`, 'i')] as const);
const SCENE = /^[\s#>*_\-•]*(?:scene|shot)\s*\d+\s*(?:\([^)]*\))?[*_]*\s*[:：.\-–—]?[*_]*\s*(.*)$/i;
const PART: [keyof Row, RegExp][] = [
  ['voice', /^[\s*_\-•]*(?:voice ?over|voice|vo|narration|narrator|dialogue|audio|on[- ]?screen text|text)[*_]*\s*[:：][*_]*\s*(.*)$/i],
  ['visual', /^[\s*_\-•]*(?:visuals?|on[- ]?screen|action|picture)[*_]*\s*[:：][*_]*\s*(.*)$/i],
  ['seconds', /^[\s*_\-•]*(?:seconds?|duration|length|time)[*_]*\s*[:：][*_]*\s*(.*)$/i],
];
const plain = (s: string) => s.replace(/\*\*|__/g, '').trim();

/** "5", "5 sec", "0:05" or "0-3s" → seconds; anything else → null. */
export function seconds(v: string): number | null {
  const s = v.trim().toLowerCase();
  const at = (x: string) => { const [m, n] = x.split(':'); return n === undefined ? Number(m) : Number(m) * 60 + Number(n); };
  const m = /^(\d+(?:[:.]\d+)?)\s*s?\s*(?:[-–—]|to)?\s*(\d+(?:[:.]\d+)?)?\s*(?:s|secs?|seconds?)?\.?$/.exec(s);
  if (!m) return null;
  const n = Math.round(m[2] === undefined ? at(m[1]) : at(m[2]) - at(m[1]));
  return Number.isFinite(n) && n >= 0 && n <= 3600 ? n : null;
}

/** Tab-separated cells as copied from Excel, Sheets or Word, where a quoted cell may hold line breaks. */
function tabRows(text: string): string[][] {
  const rows: string[][] = [[]];
  let cell = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += '"'; i++; } else quoted = false; }
    else if (c === '"' && !cell) quoted = true;
    else if (c === '\t') { rows[rows.length - 1].push(cell); cell = ''; }
    else if (c === '\n') { rows[rows.length - 1].push(cell); cell = ''; rows.push([]); }
    else cell += c;
  }
  rows[rows.length - 1].push(cell);
  return rows;
}
const isTable = (text: string) => text.includes('\t') || text.split('\n').filter((l) => (l.match(/\|/g)?.length ?? 0) >= 2).length >= 2;

function tableScenes(text: string): Row[] {
  const rows = (text.includes('\t') ? tabRows(text) : text.split('\n').filter((l) => l.includes('|') && !/^[\s|:\-–]+$/.test(l))
    .map((l) => l.trim().replace(/^\||\|$/g, '').split('|')))
    .map((r) => r.map((c) => plain(c.replace(/<br\s*\/?>/gi, '\n')))).filter((r) => r.some(Boolean));
  const kind = (c: string) => (/^(scene|shot|no\.?|#)( (no\.?|number|#))?$/i.test(c) ? 'number' : /^(picture|image|photo)s?$/i.test(c) ? 'skip'
    : /on.?screen text|voice|dialogue|narrat|audio|^text$|^script$/i.test(c) ? 'voice' : /sec|duration|length|^time/i.test(c) ? 'seconds'
      : /screen|visual|action|description/i.test(c) ? 'visual' : null);
  const head = rows[0]?.map(kind) ?? [];
  const known = head.filter(Boolean).length >= 2 && head.includes('visual') && rows[0].every((c) => c.length < 40);
  return (known ? rows.slice(1) : rows).map((r) => {
    if (known) {
      const get = (k: string) => r.filter((_, i) => head[i] === k).filter(Boolean).join('\n');
      return { visual: get('visual'), voice: get('voice'), seconds: seconds(get('seconds')) };
    }
    const cells = r.length > 1 && /^((scene|shot)\s*)?\d+\.?$/i.test(r[0]) ? r.slice(1) : r;
    const last = cells.length > 1 ? seconds(cells[cells.length - 1]) : null;
    const body = last === null ? cells : cells.slice(0, -1);
    return { visual: body[0] ?? '', voice: body.slice(1).filter(Boolean).join('\n'), seconds: last };
  });
}

function sceneList(text: string): Row[] {
  if (isTable(text)) return tableScenes(text);
  const lines = text.split('\n').filter((l) => l.trim() && !/^[\s\-*_=]+$/.test(l));
  if (!lines.some((l) => SCENE.test(l))) return lines.map((l) => ({ visual: plain(l.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, '')), voice: '', seconds: null }));
  const out: Row[] = [];
  let part: 'visual' | 'voice' = 'visual';
  for (const line of lines) {
    const start = SCENE.exec(line);
    if (start) { out.push({ visual: plain(start[1]), voice: '', seconds: null }); part = 'visual'; continue; }
    const s = out[out.length - 1];
    if (!s) continue;
    const hit = PART.map(([k, re]) => [k, re.exec(line)] as const).find(([, m]) => m);
    if (hit?.[0] === 'seconds') { s.seconds = seconds(plain(hit[1]![1])); continue; }
    if (hit) part = hit[0] as 'visual' | 'voice';
    const value = plain(hit ? hit[1]![1] : line);
    s[part] = [s[part], value].filter(Boolean).join('\n');
  }
  return out;
}

export function parsePack(raw: string): Parsed {
  const text = raw.replace(/\r\n?/g, '\n').replace(/\u00a0/g, ' ').trim();
  const out: Parsed = {};
  if (!text) return out;
  const parts: Partial<Record<Section, string[]>> = {};
  const loose: string[] = [];
  let now: Section | null = null;
  for (const line of text.split('\n')) {
    const hit: readonly [Section, RegExpExecArray | null] | undefined = line.includes('\t') ? undefined : RULES.map(([k, re]) => [k, re.exec(line)] as const).find(([, m]) => m);
    if (hit) { now = hit[0]; parts[now] ??= []; if (hit[1]![1]) parts[now]!.push(hit[1]![1]); continue; }
    if (now !== 'storyboard' && SCENE.test(line) && !line.includes('\t')) now = 'storyboard';
    if (now) (parts[now] ??= []).push(line); else loose.push(line);
  }
  const field = (k: Field, v: string) => {
    const s = k === 'hook' || k === 'cta' ? plain(v).replace(/\s*\n\s*/g, ' ') : plain(v);
    if (!s) return;
    if (s.length > LIMIT[k]) out.cut = true;
    out[k] = s.slice(0, LIMIT[k]);
  };
  (['hook', 'points', 'cta', 'caption'] as const).forEach((k) => parts[k] && field(k, parts[k]!.join('\n')));
  let board = parts.storyboard?.join('\n') ?? '';
  const rest = loose.join('\n').trim();
  if (rest && !Object.keys(parts).length) {
    if (isTable(rest)) board = rest;
    else {
      const lines = rest.split('\n').filter((l) => l.trim());
      // No headings at all: the first line is the hook and the last is the call to action.
      if (lines.length >= 3) { field('hook', lines[0]); field('points', lines.slice(1, -1).join('\n')); field('cta', lines[lines.length - 1]); } else field('points', rest);
    }
  }
  const scenes = sceneList(board).filter((s) => s.visual || s.voice || s.seconds !== null);
  if (scenes.length) {
    if (scenes.length > MAX_SCENES || scenes.some((s) => s.visual.length > LIMIT.visual || s.voice.length > LIMIT.voice)) out.cut = true;
    out.scenes = scenes.slice(0, MAX_SCENES).map((s) => ({ ...s, visual: s.visual.slice(0, LIMIT.visual), voice: s.voice.slice(0, LIMIT.voice) }));
  }
  return out;
}

/** Puts pasted parts into the template from scene `from` on. Parts that weren't pasted, and pictures, stay. */
export function mergePack(pack: Pack, p: Parsed, from = 0): Pack {
  const next = { ...pack };
  (['hook', 'points', 'cta', 'caption'] as const).forEach((k) => { if (p[k]) next[k] = p[k]!; });
  if (p.scenes) {
    const kept = pack.scenes.slice(from + p.scenes.length).filter((s) => from > 0 || s.image_id);
    next.scenes = [...pack.scenes.slice(0, from), ...p.scenes.map((s, i) => ({ ...s, image_id: pack.scenes[from + i]?.image_id ?? null })),
      ...kept.map((s) => (from > 0 ? s : { visual: '', voice: '', seconds: null, image_id: s.image_id }))].slice(0, MAX_SCENES);
  }
  return next;
}

const cell = (v: string) => (/[\t\n"]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
/** The template as text: paste it into a chat, Word or Excel, and paste it back here. */
export function packText(p: Pack): string {
  const scenes = p.scenes.length ? p.scenes : [{ visual: '', voice: '', seconds: null }];
  return [`Hook: ${p.hook}`, '', 'Main points:', p.points, '', `Call to action: ${p.cta}`, '', 'Caption:', p.caption, '', 'Storyboard:',
    ['Scene', 'On screen', 'Voiceover or text', 'Seconds'].join('\t'),
    ...scenes.map((s, i) => [String(i + 1), cell(s.visual), cell(s.voice), s.seconds ?? ''].join('\t'))].join('\n');
}

/** Clipboard text with tables kept as tables: Google Docs and web pages lose the columns in their plain text. */
export function clipboardText(data: DataTransfer): string {
  const text = data.getData('text/plain'), html = data.getData('text/html');
  if (text.includes('\t') || !/<table/i.test(html)) return text;
  const walk = (n: Node): string => {
    if (n.nodeType === Node.TEXT_NODE) return (n.textContent ?? '').replace(/\s+/g, ' ');
    if (!(n instanceof HTMLElement)) return '';
    if (/^(STYLE|SCRIPT|HEAD)$/.test(n.tagName)) return '';
    if (n.tagName === 'BR') return '\n';
    if (n.tagName === 'TABLE') return '\n' + [...(n as HTMLTableElement).rows].map((r) => [...r.cells].map((c) => cell([...c.childNodes].map(walk).join('').trim())).join('\t')).join('\n') + '\n';
    const inner = [...n.childNodes].map(walk).join('');
    return /^(P|DIV|LI|H[1-6]|TR|UL|OL)$/.test(n.tagName) ? `${inner}\n` : inner;
  };
  // DOMParser documents are inert: nothing in the pasted HTML runs or loads. Its nodes belong to this window's classes.
  return walk(new DOMParser().parseFromString(html, 'text/html').body).replace(/\n{3,}/g, '\n\n').trim();
}

export const clipboardImage = (data: DataTransfer): File | null =>
  [...data.items].find((i) => i.kind === 'file' && i.type.startsWith('image/'))?.getAsFile() ?? null;

/** Any picture the browser can open, as a JPEG small enough to store and to fit the Word file. */
export async function shrinkImage(file: Blob, max = 1280): Promise<Blob> {
  const img = await createImageBitmap(file);
  const k = Math.min(1, max / Math.max(img.width, img.height));
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(img.width * k)); c.height = Math.max(1, Math.round(img.height * k));
  const g = c.getContext('2d')!;
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
  g.drawImage(img, 0, 0, c.width, c.height);
  return new Promise((ok, no) => c.toBlob((b) => (b ? ok(b) : no(new Error('image'))), 'image/jpeg', 0.85));
}
