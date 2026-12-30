export interface ClockEvent { id: number; at: string; latitude: number | null; longitude: number | null; accuracy_m: number | null }
export interface ClockSession { in: ClockEvent; out: ClockEvent | null; minutes: number | null }
export interface ClockData { month: string; running: ClockEvent | null; total_minutes: number; sessions: ClockSession[] }
