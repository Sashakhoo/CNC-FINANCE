import { useUi } from './store/useUi';

/** Chinese for My Day and Team, keyed by the English text. Anything not listed stays in English. */
const ZH: Record<string, string> = {
  'My Day': '我的今天', 'Team': '团队', '{name}’s day': '{name} 的今天',
  'Days left this month: {days} · Open leads: {leads}': '本月剩余 {days} 天 · 跟进中的客户：{leads}',
  'Days left this month: {days}. Calls are counted for this week.': '本月剩余 {days} 天。电话和邮件按本周计算。',
  'Calls and emails this week': '本周电话和邮件', 'Meetings this month': '本月会议', 'Proposals this month': '本月报价方案',
  'Sales won this month': '本月成交额', 'No target set': '未设定目标',
  'Nothing to chase': '暂无待跟进事项', 'No leads yet': '还没有客户',
  'No follow-ups due in the next 7 days. Set a follow-up date on your leads so they show up here.': '未来 7 天没有到期的跟进。请为客户设定跟进日期，它们就会显示在这里。',
  'Leads assigned to you appear here.': '分配给您的客户会显示在这里。',
  'Overdue': '已逾期', 'Due today': '今天到期', 'Next 7 days': '未来 7 天', 'Stuck': '停滞',
  'Due {date}, days late: {days}': '应于 {date} 跟进，逾期 {days} 天', 'Due {date}': '{date} 到期', 'No activity, days: {days}': '{days} 天没有动静',
  'Update': '更新', 'Updated': '已更新', 'Cancel': '取消', 'Save': '保存', 'Close': '关闭',
  'Write a short note about what happened': '请简单写下发生了什么',
  'What did you do?': '您做了什么？', 'What happened?': '结果如何？', 'Move stage': '更改阶段', 'Keep as {stage}': '保持为{stage}', 'Next follow-up': '下次跟进',
  'call': '电话', 'email': '邮件', 'meeting': '会议', 'linkedin': '领英', 'other': '其他',
  'NEW': '新客户', 'REVIEW': '待审核', 'APPROVED': '已批准', 'REJECTED': '已拒绝', 'CONTACTED': '已联系', 'REPLIED': '已回复',
  'MEETING': '会议阶段', 'PROPOSAL': '报价阶段', 'WON': '成交', 'LOST': '丢单', 'DO_NOT_CONTACT': '请勿联系',
  'Set targets': '设定目标', 'Assign leads': '分配客户', 'Applies from this month until you change it.': '从本月起生效，直到您修改为止。',
  'Person': '成员', 'Calls and emails per week': '每周电话和邮件', 'Meetings per month': '每月会议', 'Proposals per month': '每月报价方案',
  'Sales won per month (RM)': '每月成交额 (RM)', 'Targets saved for {name}': '已保存 {name} 的目标',
  'Assign to': '分配给', 'Assign to…': '分配给…', 'Nobody (unassign)': '无人（取消分配）', 'Assign {count}': '分配 {count}',
  'Leads updated: {count}': '已更新 {count} 位客户', 'Search name or company': '搜索姓名或公司', 'Current owner': '当前负责人',
  'No owner': '无负责人', 'Everyone': '所有人', 'No open leads here.': '这里没有跟进中的客户。', 'Select all on this page': '全选本页',
  'Previous': '上一页', 'Next': '下一页',
  'Team sales won': '团队成交额', 'Open pipeline': '进行中的商机金额', 'Overdue follow-ups': '逾期跟进', 'Leads with no owner': '无负责人的客户',
  'Calls, week': '本周电话', 'Meetings': '会议', 'Proposals': '报价', 'Sales won': '成交额', 'Open leads': '跟进中客户', 'On schedule': '按时率',
  'On schedule is the share of follow-up dates that are not overdue. People appear here after they have signed in to the CRM once.': '按时率是指未逾期的跟进日期所占比例。成员登录过一次 CRM 后才会显示在这里。',
};

export type Vars = Record<string, string | number>;

export function translate(lang: 'en' | 'zh', text: string, vars: Vars = {}) {
  const template = (lang === 'zh' && ZH[text]) || text;
  return template.replace(/\{(\w+)\}/g, (whole, key: string) => String(vars[key] ?? whole));
}

export function useT() {
  const lang = useUi((s) => s.lang);
  return { lang, locale: lang === 'zh' ? 'zh-CN' : 'en-GB', t: (text: string, vars?: Vars) => translate(lang, text, vars) };
}
