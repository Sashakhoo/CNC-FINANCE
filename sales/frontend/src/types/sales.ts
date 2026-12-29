import type { ProspectStatus } from '.';

export interface Kpis { calls: number; meetings: number; proposals: number; sales: number }
export interface Actuals extends Kpis { commission: number }
export interface SalesLead { id: number; full_name: string; company: string; phone: string | null; status: ProspectStatus; deal_value: number | null; follow_up_at: string | null; days_overdue: number; idle_days: number }
export type DealType = 'TRAINING' | 'CONSULTANCY' | 'DEVELOPMENT';
export interface WonDeal { company: string; deal_type: DealType; amount: number; commission: number }
export interface MyDayData { rates: Record<DealType, number>; deals: WonDeal[]; user: { id: number; username: string }; month: string; days_left: number; target: Kpis; actual: Actuals; open_leads: number; overdue: SalesLead[]; today: SalesLead[]; week: SalesLead[]; stuck: SalesLead[] }
export interface TeamRep { id: number; username: string; role: string; target: Kpis; actual: Actuals; open_leads: number; overdue: number; on_schedule: number | null }
export interface TeamData { month: string; days_left: number; reps: TeamRep[]; totals: { sales: number; sales_target: number; pipeline_value: number; overdue: number; unassigned: number } }
export interface AssignableLead { id: number; full_name: string; company: string; status: ProspectStatus; owner: string | null }
