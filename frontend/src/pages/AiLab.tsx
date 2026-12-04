// AI Lab (SPEC §17.14): how the CAIMEX models behave on the same written check-ins. Read-only, and
// honest: failures, missed red flags and plans that broke the prescription are listed, not hidden.
import { FlaskConical, Info } from 'lucide-react';
import { useApi } from '../hooks/useApi';
import { Card, CardTitle } from '../components/ui';
import { aiLabResult, type LabMiss, type LabModel } from '../lib/aiLab';
import { costText } from '../lib/aiMeta';
import { useApp } from '../lib/appContext';

interface Status {
  configured: boolean;
  provider: string;
  tasks?: Record<string, string[]>;
}

const pct = (a: number, b: number) => (b ? `${a}/${b}` : '—');

function Misses({ title, items, show }: { title: string; items: LabMiss[]; show: (m: LabMiss) => string }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-3">
      <div className="text-sm font-medium text-navy">{title}</div>
      <ul className="mt-1 space-y-1 text-sm text-navy-soft">
        {items.map((m) => (
          <li key={m.id} className="[overflow-wrap:anywhere]">
            “{m.text}” <span className="text-navy">({show(m)})</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ModelCard({ m }: { m: LabModel }) {
  const { t } = useApp();
  const r = m.reading;
  const s = m.second_opinion;
  return (
    <Card>
      <CardTitle icon={<FlaskConical size={18} />}>{m.model}</CardTitle>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          [t('lab.reading'), pct(r.caught, r.expected), t('lab.false_alarms', { n: r.false_alarms.length })],
          [t('lab.second'), pct(s.caught, s.expected), t('lab.false_alarms', { n: s.false_alarms.length })],
          [t('lab.plans'), pct(m.plan.clean, m.plan.runs), t('lab.empty_plans', { n: m.plan.empty })],
          [t('lab.failures'), String(m.failures.length), ''],
          [t('lab.cost'), m.cost_usd_per_checkin == null ? '—' : costText(m.cost_usd_per_checkin), m.calls_without_cost ? t('lab.no_cost', { n: m.calls_without_cost }) : ''],
          [t('lab.latency'), m.latency_ms_avg == null ? '—' : t('lab.ms', { n: m.latency_ms_avg }), m.latency_ms_p95 == null ? '' : t('lab.p95', { n: m.latency_ms_p95 })],
        ].map(([label, value, note]) => (
          <div key={label}>
            <dt className="text-xs text-navy-soft">{label}</dt>
            <dd className="text-xl font-semibold tabular-nums">{value}</dd>
            {note && <div className="text-xs text-navy-soft">{note}</div>}
          </div>
        ))}
      </dl>
      <details className="mt-3">
        <summary className="min-h-10 cursor-pointer py-2 font-medium text-teal-dark">{t('lab.details')}</summary>
        <Misses title={t('lab.missed_reading')} items={r.missed} show={(x) => (x.missed ?? []).join(', ')} />
        <Misses title={t('lab.missed_second')} items={s.missed} show={(x) => (x.missed ?? []).join(', ')} />
        <Misses title={t('lab.missed_both')} items={m.union_missed} show={(x) => (x.missed ?? []).join(', ')} />
        <Misses title={t('lab.extra_reading')} items={r.false_alarms} show={(x) => (x.extra ?? []).join(', ')} />
        <Misses title={t('lab.extra_second')} items={s.false_alarms} show={(x) => (x.extra ?? []).join(', ')} />
        <Misses title={t('lab.plan_problems')} items={m.plan.problems} show={(x) => (x.problems ?? []).join('; ')} />
        {m.failures.length > 0 && (
          <div className="mt-3">
            <div className="text-sm font-medium text-navy">{t('lab.failed_calls')}</div>
            <ul className="mt-1 space-y-0.5 text-sm text-navy-soft">
              {m.failures.map((f, i) => (
                <li key={`${f.id}-${f.step}-${i}`} className="[overflow-wrap:anywhere]">
                  {f.id} · {f.step} · {f.error}
                </li>
              ))}
            </ul>
          </div>
        )}
        {r.missed.length + s.missed.length + m.union_missed.length + r.false_alarms.length + s.false_alarms.length + m.plan.problems.length + m.failures.length === 0 && (
          <p className="mt-2 text-sm text-navy-soft">{t('lab.nothing_to_list')}</p>
        )}
      </details>
    </Card>
  );
}

export default function AiLab() {
  const { t, lang } = useApp();
  const status = useApi<Status>('/coach/status');
  const res = aiLabResult;
  const tasks = status.data?.tasks;
  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header>
        <h1 className="text-3xl font-bold tracking-tight md:text-4xl">{t('lab.title')}</h1>
        <p className="mt-2 max-w-3xl text-navy-soft">{t('lab.intro')}</p>
      </header>

      {tasks && (
        <Card>
          <CardTitle icon={<Info size={18} />}>{t('lab.in_use')}</CardTitle>
          <ul className="space-y-1 text-sm">
            {(['fast', 'plan', 'safety'] as const).map((k) => (
              <li key={k}>
                <span className="font-medium">{t(`lab.task.${k}`)}:</span> {(tasks[k] ?? []).join(', ')}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-navy-soft">{t('lab.in_use_note', { provider: status.data?.provider === 'caimex' ? 'CAIMEX' : status.data?.provider ?? '' })}</p>
        </Card>
      )}

      {!res ? (
        <Card>
          <p role="status" className="text-navy-soft">{t('lab.empty')}</p>
          <pre tabIndex={0} aria-label={t('lab.command')} className="mt-3 overflow-x-auto rounded-xl bg-navy/5 p-3 text-xs">{`cd backend
CAIMEX_API_KEY=... python -m scripts.ai_lab \\
  --models deepseek-v4-flash,qwen-qwen3.5-122b-a10b-gptq-int4 \\
  --out ../frontend/src/sim/aiLab.json`}</pre>
        </Card>
      ) : (
        <>
          {res.trial && (
            <p role="note" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-800">
              {t('lab.trial')}
            </p>
          )}
          <p className="text-sm text-navy-soft">
            {t('lab.meta', {
              n: res.checkins,
              flags: res.with_expected_red_flags,
              date: new Date(res.generated_at).toLocaleDateString(lang === 'en' ? 'en-GB' : 'en-GB'),
              prompts: Object.entries(res.prompts).map(([k, v]) => `${k} ${v}`).join(', '),
            })}
          </p>
          {res.models.map((m) => (
            <ModelCard key={m.model} m={m} />
          ))}
          {res.notes.length > 0 && (
            <Card>
              <CardTitle icon={<Info size={18} />}>{t('lab.why')}</CardTitle>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {res.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-navy-soft">{t('lab.why_note')}</p>
            </Card>
          )}
        </>
      )}

      <Card>
        <CardTitle icon={<Info size={18} />}>{t('lab.limits_title')}</CardTitle>
        <ul className="list-disc space-y-1 pl-5 text-sm text-navy-soft">
          <li>{t('lab.limit_written')}</li>
          <li>{t('lab.limit_labels')}</li>
          <li>{t('lab.limit_small')}</li>
          <li>{t('lab.limit_rules')}</li>
        </ul>
      </Card>
    </div>
  );
}
