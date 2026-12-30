// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import type { Pack } from '../types/content';
import { clipboardText, mergePack, packText, parsePack, seconds } from './pack';

const EMPTY: Pack = { hook: '', points: '', cta: '', caption: '', scenes: [] };

describe('parsePack', () => {
  it('reads a chat answer with bold headings and a markdown table', () => {
    const p = parsePack('## 1. Script\n**Hook (first 3 seconds):** Stop scrolling\n\n**Main Points:**\n- One\n- Two\n**CTA:** Sign up\n\n### Storyboard\n| Scene | Visual | Voiceover | Duration |\n|---|:---:|---|---|\n| 1 | Office | Hello | 0-3s |\n| 2 | Desk | Bye | 5 sec |\n\n**Caption:** Learn AI #ai');
    expect(p).toEqual({ hook: 'Stop scrolling', points: '- One\n- Two', cta: 'Sign up', caption: 'Learn AI #ai',
      scenes: [{ visual: 'Office', voice: 'Hello', seconds: 3 }, { visual: 'Desk', voice: 'Bye', seconds: 5 }] });
  });
  it('reads a list of scenes with labelled lines', () => {
    expect(parsePack('Scene 1: Opening\nVisual: Empty office\nVoiceover: Nobody saw\nit coming\nDuration: 4s\n\n**Scene 2** – The letter\nText: Fired').scenes)
      .toEqual([{ visual: 'Opening\nEmpty office', voice: 'Nobody saw\nit coming', seconds: 4 }, { visual: 'The letter', voice: 'Fired', seconds: null }]);
  });
  it('reads spreadsheet rows with and without a header, and line breaks inside a cell', () => {
    expect(parsePack('Office\t"Line one\nLine ""two"""\t5\nDesk\tBye\t').scenes)
      .toEqual([{ visual: 'Office', voice: 'Line one\nLine "two"', seconds: 5 }, { visual: 'Desk', voice: 'Bye', seconds: null }]);
    expect(parsePack('No\tSeconds\tVoiceover\tOn screen\n1\t5\tHi\tOffice').scenes).toEqual([{ visual: 'Office', voice: 'Hi', seconds: 5 }]);
  });
  it('treats plain text as a script, and does not mistake a sentence for a heading', () => {
    expect(parsePack('Hook them early\nTeach one thing\nPoints matter\nJoin us')).toEqual({ hook: 'Hook them early', points: 'Teach one thing\nPoints matter', cta: 'Join us' });
  });
  it('says when something was too long', () => expect(parsePack(`Hook: ${'x'.repeat(600)}`).cut).toBe(true));
});

it('copies out and pastes back unchanged', () => {
  const pack: Pack = { hook: 'A', points: 'One\nTwo', cta: 'Go', caption: '#x', scenes: [{ visual: 'He says "hi"\nand sits', voice: '', seconds: 4, image_id: null }, { visual: 'B', voice: 'C', seconds: null, image_id: null }] };
  expect(mergePack(EMPTY, parsePack(packText(pack)))).toEqual(pack);
  expect(parsePack(packText(EMPTY))).toEqual({});
});

it('keeps pictures and unpasted parts', () => {
  const s = (visual: string, image_id: number | null) => ({ visual, voice: '', seconds: null, image_id });
  const pack = { ...EMPTY, hook: 'Keep', scenes: [s('a', 1), s('b', null), s('c', 3)] };
  const row = [{ visual: 'new', voice: '', seconds: null }];
  expect(mergePack(pack, { scenes: row })).toEqual({ ...pack, scenes: [s('new', 1), s('', 3)] });
  expect(mergePack(pack, { scenes: row }, 1).scenes).toEqual([s('a', 1), s('new', null), s('c', 3)]);
});

it('reads durations', () => expect(['5', '5s', '0:05', '3-8s', '1:00', 'Office', ''].map(seconds)).toEqual([5, 5, 5, 5, 60, null, null]));

it('keeps the columns of a pasted Google Docs table', () => {
  const html = '<p>Storyboard</p><table><tr><td><p>1</p></td><td><p>Office</p><p>Night</p></td><td>Hi</td></tr></table>';
  const text = clipboardText({ getData: (t: string) => (t === 'text/html' ? html : 'Storyboard\n1\nOffice\nNight\nHi') } as unknown as DataTransfer);
  expect(parsePack(text).scenes).toEqual([{ visual: 'Office\nNight', voice: 'Hi', seconds: null }]);
});
