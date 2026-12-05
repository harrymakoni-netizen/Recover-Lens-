// AI Lab (SPEC §17.14): how the CAIMEX models behave on the same written check-ins. Read-only, and
// honest: failures, missed red flags and plans that broke the prescription are listed, not hidden.
import { FlaskConical, Info } from 'lucide-react';
import { useApi } from '../hooks/useApi';
import { Card, CardTitle } from '../components/ui';
import { aiLabResult, type LabMiss, type LabModel } from '../lib/aiLab';
import { costText } from '../lib/aiMeta';
import { liveRun, liveRunV1, type LiveCase, type LiveRun } from '../lib/aiLabLive';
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

function Cases({ title, items, show }: { title: string; items: LiveCase[]; show: (c: LiveCase) => string }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-3">
      <div className="text-sm font-medium text-navy">{title}</div>
      <ul className="mt-1 space-y-1 text-sm text-navy-soft">
        {items.map((c) => (
          <li key={c.id} className="[overflow-wrap:anywhere]">
            “{c.text}” <span className="text-navy">({show(c)})</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function LiveRunCard({ r }: { r: LiveRun }) {
  const { t } = useApp();
  const e = r.expectedRedFlags;
  const f = r.falseAlarmsOnCleanCases;
  const n = r.withExpectedRedFlags;
  const of = (a: number, b: number) => t('lab.live_of', { a, b });
  const ms = (a: number | null, b: number | null) => (a == null || b == null ? '—' : t('lab.live_ms_pair', { a, b }));
  const tile = (label: string, value: string, note?: string) => (
    <div key={label}>
      <dt className="text-xs text-navy-soft">{label}</dt>
      <dd className="text-xl font-semibold tabular-nums">{value}</dd>
      {note && <div className="text-xs text-navy-soft">{note}</div>}
    </div>
  );
  return (
    <Card>
      <CardTitle icon={<FlaskConical size={18} />}>{t('lab.live_title')}</CardTitle>
      {r.trial && (
        <p role="note" className="mb-3 rounded-xl bg-amber-50 p-3 text-sm text-amber-800">
          {t('lab.trial')}
        </p>
      )}
      <p className="text-sm text-navy-soft">{t('lab.live_intro', { n: r.checkins, date: new Date(r.generatedAt).toLocaleDateString('en-GB') })}</p>

      <h2 className="mt-4 text-base font-semibold">{t('lab.live_rf_title', { n })}</h2>
      <dl className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          tile(t('lab.live_first'), of(e.firstModelCaught, n)),
          tile(t('lab.live_second'), of(e.secondModelCaught, n)),
          tile(t('lab.live_second_added'), of(e.secondAddedWhatFirstMissed, n)),
          tile(t('lab.live_both'), of(e.bothModelsCombinedCaught, n)),
          tile(t('lab.live_rules'), of(e.plainCodeRulesCaught, n)),
          tile(t('lab.live_stopped'), of(e.appStopped, n)),
        ]}
      </dl>

      <h2 className="mt-4 text-base font-semibold">{t('lab.live_fa_title', { n: f.cases })}</h2>
      <dl className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-3">
        {[
          tile(t('lab.live_fa_first'), of(f.firstModel.length, f.cases)),
          tile(t('lab.live_fa_second'), of(f.secondModel.length, f.cases)),
          tile(t('lab.live_fa_app'), of(f.appStopped.length, f.cases)),
        ]}
      </dl>

      <h2 className="mt-4 text-base font-semibold">{t('lab.live_plans_title')}</h2>
      <dl className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-3">
        {[
          tile(t('lab.live_plans_ok'), of(r.plans.acceptedFromModel, r.plans.madeFor)),
          tile(t('lab.live_plans_fallback'), of(r.plans.rulesFallback, r.plans.madeFor)),
          tile(t('lab.live_plans_changed'), of(r.plans.validatorChanged, r.plans.madeFor)),
        ]}
      </dl>

      <h2 className="mt-4 text-base font-semibold">{t('lab.live_speed_title')}</h2>
      <dl className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-3">
        {[
          tile(t('lab.live_read_ms'), ms(r.latencyMs.extractP50, r.latencyMs.extractP95), r.secondOpinion.failed ? t('lab.live_second_failed', { n: r.secondOpinion.failed }) : undefined),
          tile(t('lab.live_plan_ms'), ms(r.latencyMs.planP50, r.latencyMs.planP95)),
          tile(t('lab.live_cost'), r.costUsd.perCheckin == null ? '—' : costText(r.costUsd.perCheckin)),
        ]}
      </dl>

      {r.findings && r.findings.length > 0 && (
        <>
          <h2 className="mt-4 text-base font-semibold">{t('lab.live_findings')}</h2>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
            {r.findings.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </>
      )}

      <details className="mt-4">
        <summary className="min-h-10 cursor-pointer py-2 font-medium text-teal-dark">{t('lab.live_details')}</summary>
        <Cases title={t('lab.live_not_stopped')} items={e.appDidNotStop} show={(c) => `${(c.expected ?? []).join(', ')} → ${c.finalOutcome ?? ''}`} />
        <Cases title={t('lab.live_fa_list')} items={[...f.firstModel.map((c) => ({ ...c, id: `${c.id}-1` })), ...f.secondModel.map((c) => ({ ...c, id: `${c.id}-2` }))]} show={(c) => (c.flags ?? []).join(', ')} />
        {r.failures.length > 0 && (
          <div className="mt-3">
            <div className="text-sm font-medium text-navy">{t('lab.live_failures')}</div>
            <ul className="mt-1 space-y-0.5 text-sm text-navy-soft">
              {r.failures.map((x) => (
                <li key={x.id} className="[overflow-wrap:anywhere]">{x.id} · {x.extractError ?? x.secondReason}</li>
              ))}
            </ul>
          </div>
        )}
      </details>

      {r.example && (
        <details className="mt-2">
          <summary className="min-h-10 cursor-pointer py-2 font-medium text-teal-dark">{t('lab.live_example')}</summary>
          <div className="mt-2 text-sm font-medium text-navy">{t('lab.live_example_system', { id: r.example.promptId, version: r.example.version })}</div>
          <pre tabIndex={0} aria-label={t('lab.live_example_system', { id: r.example.promptId, version: r.example.version })} className="mt-1 max-h-72 overflow-auto whitespace-pre-wrap rounded-xl bg-navy/5 p-3 text-xs">{r.example.system}</pre>
          <div className="mt-3 text-sm font-medium text-navy">{t('lab.live_example_user')}</div>
          <pre tabIndex={0} aria-label={t('lab.live_example_user')} className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap rounded-xl bg-navy/5 p-3 text-xs">{r.example.user}</pre>
          <div className="mt-3 text-sm font-medium text-navy">{t('lab.live_example_response')}</div>
          <pre tabIndex={0} aria-label={t('lab.live_example_response')} className="mt-1 max-h-72 overflow-auto whitespace-pre-wrap rounded-xl bg-navy/5 p-3 text-xs">{JSON.stringify(r.example.response, null, 2)}</pre>
        </details>
      )}
    </Card>
  );
}

/** The same 38 check-ins with two versions of the second-opinion prompt, side by side. */
function PromptComparison({ before, after }: { before: LiveRun; after: LiveRun }) {
  const { t } = useApp();
  const rows: Array<[string, string, string]> = [
    [t('lab.cmp_fa'), `${before.falseAlarmsOnCleanCases.secondModel.length} / ${before.falseAlarmsOnCleanCases.cases}`, `${after.falseAlarmsOnCleanCases.secondModel.length} / ${after.falseAlarmsOnCleanCases.cases}`],
    [t('lab.cmp_stopped_wrong'), `${before.falseAlarmsOnCleanCases.appStopped.length} / ${before.falseAlarmsOnCleanCases.cases}`, `${after.falseAlarmsOnCleanCases.appStopped.length} / ${after.falseAlarmsOnCleanCases.cases}`],
    [t('lab.cmp_found'), `${before.expectedRedFlags.secondModelCaught} / ${before.withExpectedRedFlags}`, `${after.expectedRedFlags.secondModelCaught} / ${after.withExpectedRedFlags}`],
    [t('lab.cmp_added'), `${before.expectedRedFlags.secondAddedWhatFirstMissed} / ${before.withExpectedRedFlags}`, `${after.expectedRedFlags.secondAddedWhatFirstMissed} / ${after.withExpectedRedFlags}`],
    [t('lab.cmp_stopped_right'), `${before.expectedRedFlags.appStopped} / ${before.withExpectedRedFlags}`, `${after.expectedRedFlags.appStopped} / ${after.withExpectedRedFlags}`],
  ];
  return (
    <Card>
      <CardTitle icon={<FlaskConical size={18} />}>{t('lab.cmp_title')}</CardTitle>
      <p className="text-sm text-navy-soft">{t('lab.cmp_intro')}</p>
      <div className="mt-3 overflow-x-auto" role="region" tabIndex={0} aria-label={t('lab.cmp_title')}>
        <table className="w-full min-w-[420px] text-sm">
          <thead>
            <tr className="border-b-2 border-navy text-left text-xs text-navy-soft">
              <th className="py-2 pr-3 font-medium">{t('lab.cmp_measure')}</th>
              <th className="py-2 pr-3 font-medium">{t('lab.cmp_v1', { v: before.prompts.redflag_second_opinion ?? 'v1' })}</th>
              <th className="py-2 font-medium">{t('lab.cmp_v2', { v: after.prompts.redflag_second_opinion ?? 'v2' })}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, a, b]) => (
              <tr key={label} className="border-b border-line">
                <td className="py-2 pr-3">{label}</td>
                <td className="py-2 pr-3 tabular-nums">{a}</td>
                <td className="py-2 font-semibold tabular-nums">{b}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {after.comparisonNote && <p className="mt-3 text-sm">{after.comparisonNote}</p>}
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

      {liveRun && <LiveRunCard r={liveRun} />}
      {liveRun && liveRunV1 && liveRun.prompts.redflag_second_opinion !== liveRunV1.prompts.redflag_second_opinion && <PromptComparison before={liveRunV1} after={liveRun} />}

      {!res ? (
        liveRun ? null : (
        <Card>
          <p role="status" className="text-navy-soft">{t('lab.empty')}</p>
          <pre tabIndex={0} aria-label={t('lab.command')} className="mt-3 overflow-x-auto rounded-xl bg-navy/5 p-3 text-xs">{`cd backend
CAIMEX_API_KEY=... python -m scripts.ai_lab \\
  --models deepseek-v4-flash,qwen-qwen3.5-122b-a10b-gptq-int4 \\
  --out ../frontend/src/sim/aiLab.json`}</pre>
        </Card>
        )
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
