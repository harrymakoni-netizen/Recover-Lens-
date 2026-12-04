// Shown in demo mode (?demo=1): says the data is sample data and lists the three-minute tour.
// It lives in the app shell, never on the camera screen, so it cannot cover the patient (CLAUDE.md rule 1).
import { FlaskConical } from 'lucide-react';
import { Link } from 'react-router-dom';
import { currentDemo } from '../../lib/demoMode';
import { useApp } from '../../lib/appContext';

export function DemoBanner() {
  const { t, patientId } = useApp();
  if (!currentDemo().on) return null;
  const steps: Array<[string, string]> = [
    ['#todays-checkin', t('demo.step_checkin')],
    ['#exercise-library', t('demo.step_exercise')],
    [`/clinician/${patientId}`, t('demo.step_physio')],
    ['/ai-lab', t('demo.step_lab')],
  ];
  return (
    <section aria-label={t('demo.title')} className="mb-4 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 font-semibold">
          <FlaskConical size={16} aria-hidden /> {t('demo.title')}
        </p>
        <a href="?demo=0" className="inline-flex min-h-11 items-center rounded-lg px-2 font-medium underline">
          {t('demo.exit')}
        </a>
      </div>
      <p className="mt-1">{t('demo.sample')}</p>
      <ol className="mt-2 flex flex-wrap gap-2">
        {steps.map(([to, label], i) =>
          to.startsWith('#') ? (
            <li key={to}>
              <a href={to} className="inline-flex min-h-11 items-center rounded-full border border-amber-300 bg-white px-3 font-medium">
                {i + 1}. {label}
              </a>
            </li>
          ) : (
            <li key={to}>
              <Link to={to} className="inline-flex min-h-11 items-center rounded-full border border-amber-300 bg-white px-3 font-medium">
                {i + 1}. {label}
              </Link>
            </li>
          ),
        )}
      </ol>
    </section>
  );
}
