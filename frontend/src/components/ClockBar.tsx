import React from 'react';
import { useTranslation } from 'react-i18next';
import type { Clock } from '../api/privacyOps';
import ui from '../styles/ui.module.css';

/** Time used against a statutory deadline, with the time left in words. */
export const ClockBar: React.FC<{ clock: Clock; stopped?: boolean; label: string }> = ({ clock, stopped, label }) => {
  const { t } = useTranslation();
  const pct = Math.min(100, Math.max(0, clock.elapsed_pct));
  const hours = Math.floor(Math.abs(clock.remaining_seconds) / 3600);
  const text = stopped
    ? t('clock.stopped', 'Clock stopped')
    : clock.overdue
      ? t('clock.overdue', 'Overdue by {{h}} hours', { h: hours })
      : hours >= 48
        ? t('clock.daysLeft', '{{d}} days left', { d: Math.floor(hours / 24) })
        : t('clock.hoursLeft', '{{h}} hours left', { h: hours });
  return (
    <div>
      <div className={ui.progressTrack} role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100}
        aria-valuenow={Math.round(pct)} aria-valuetext={text}>
        <div className={ui.progressFill} style={{ width: `${pct}%` }} />
      </div>
      <div className={ui.cellMeta}>{text}</div>
    </div>
  );
};
