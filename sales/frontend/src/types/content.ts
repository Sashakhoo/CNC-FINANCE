export type VideoType = 'NORMAL' | 'AI_STANDARD' | 'AI_PREMIUM';
export type VideoStatus = 'PLANNED' | 'IN_PROGRESS' | 'SUBMITTED' | 'REVISIONS' | 'APPROVED';
export type FileKind = 'script' | 'storyboard' | 'thumbnail';

export interface Scene { visual: string; voice: string; seconds: number | null; image_id?: number | null }
export interface Pack { hook: string; points: string; cta: string; scenes: Scene[]; caption: string }

export interface ContentVideo {
  id: number; title: string; video_type: VideoType; status: VideoStatus; due_date: string | null;
  footage_url: string | null; note: string | null; script_url: string | null; storyboard_url: string | null; video_url: string | null;
  submitted_on: string | null; approved_on: string | null; sent_back: number; feedback: string | null;
  files: Record<FileKind, string | null>;
  pack: Pack | null;
}

export interface ContentTargets {
  normal: number; ai_standard: number; ai_premium: number; scripts: number; storyboards: number; ideas: number; reports: number;
  first_pass: number; on_time: number;
}

export interface ContentMonthData {
  creator: { id: number; username: string };
  month: string; closed: boolean; this_week: string;
  stats: Omit<ContentTargets, 'first_pass' | 'on_time'> & { first_pass: number | null; on_time: number | null };
  targets: ContentTargets;
  score: number; per_video: number; full_bonus: number;
  videos_done: number; videos_target: number; video_pay: number; bonus: number; total_pay: number;
  videos: ContentVideo[];
  reports: { week_start: string; ideas: number; plan_url: string | null; notes: string | null }[];
}
