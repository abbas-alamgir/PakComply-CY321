import React, { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import * as Tabs from '@radix-ui/react-tabs';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Rule, complianceApi } from '../api/compliance';
import { toProblem } from '../api/http';
import { PageHeader } from '../components/PageHeader';
import { DisclaimerNotice } from '../components/DisclaimerNotice';
import { ErrorState } from '../components/ErrorState';
import { EmptyState } from '../components/EmptyState';
import { TableSkeleton } from '../components/Skeleton';
import { RightDrawer } from '../components/RightDrawer';
import ui from '../styles/ui.module.css';
import styles from './RulebookView.module.css';

const usd = (amount: number | null, lang: string) =>
  amount == null ? null : new Intl.NumberFormat(lang === 'ur' ? 'ur-PK' : 'en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(amount);

/** Labels shown with a rule: applies to you, unverified, commission-defined. */
const RuleTags: React.FC<{ rule: Rule }> = ({ rule }) => {
  const { t } = useTranslation();
  return (
    <div className={styles.tags}>
      {rule.applicable === true && <span className={`${ui.tag} ${styles.appliesTag}`}>{t('rulebook.appliesToYou', 'Applies to you')}</span>}
      {!rule.verified && <span className={ui.tag}>{t('rulebook.unverified', 'Unverified')}</span>}
      {rule.commission_defined && <span className={ui.tag}>{t('rulebook.commissionDefined', 'Set by the Commission')}</span>}
    </div>
  );
};

const RuleDetail: React.FC<{ rule: Rule }> = ({ rule }) => {
  const { t, i18n } = useTranslation();
  const amount = usd(rule.penalty_amount_usd, i18n.language);
  const rows: [string, React.ReactNode][] = [
    [t('rulebook.fields.section', 'Section'), rule.ref || rule.section],
    [t('rulebook.fields.appliesTo', 'Applies to'), t(`rulebook.appliesTo.${rule.applies_to}`, rule.applies_to)],
    [t('rulebook.fields.area', 'Area'), t(`area.${rule.area}`, rule.area)],
    [
      t('rulebook.fields.condition', 'Applies when'),
      rule.condition_expr ? <code key="condition" className={ui.code}>{rule.condition_expr}</code> : t('rulebook.always', 'Always'),
    ],
    [t('rulebook.fields.penalty', 'Penalty tier'), amount ? `${rule.penalty_tier} · ${t('rulebook.upTo', 'up to {{amount}}', { amount })}` : rule.penalty_tier],
    [t('rulebook.fields.deadline', 'Deadline'), rule.deadline_spec || '—'],
    [t('rulebook.fields.checks', 'Checked by'), rule.check_types.join(', ') || '—'],
    [t('rulebook.fields.questions', 'Questions'), rule.question_codes.join(', ') || '—'],
    [t('rulebook.fields.controls', 'Controls'), rule.control_codes.join(', ') || '—'],
    [
      t('rulebook.fields.verification', 'Verification'),
      rule.verified
        ? t('rulebook.verifiedBy', 'Checked against the Bill by {{name}}', { name: rule.verified_by })
        : t('rulebook.notVerified', 'Not yet checked against the Bill text'),
    ],
  ];
  return (
    <div className={styles.detail}>
      <RuleTags rule={rule} />
      <p className={styles.plainText}>{rule.plain_text}</p>
      <dl className={styles.detailList}>
        {rows.map(([label, value]) => (
          <div key={label} className={styles.detailRow}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {rule.legal_review_note && (
        <p className={ui.quietNotice} role="note">
          {rule.legal_review_note}
        </p>
      )}
    </div>
  );
};

export const RulebookView: React.FC = () => {
  const { t, i18n } = useTranslation();
  const urdu = i18n.language === 'ur';
  const [params, setParams] = useSearchParams();
  const [area, setArea] = useState('all');
  const [onlyApplicable, setOnlyApplicable] = useState(false);
  const [search, setSearch] = useState('');

  const bookQuery = useQuery({ queryKey: ['rulebook'], queryFn: complianceApi.getRulebook });
  const rulesQuery = useQuery({ queryKey: ['rules'], queryFn: () => complianceApi.getRules() });
  const rules = useMemo(() => rulesQuery.data ?? [], [rulesQuery.data]);

  const areas = useMemo(() => [...new Set(rules.map((r) => r.area))], [rules]);
  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rules.filter(
      (r) =>
        (area === 'all' || r.area === area) &&
        (!onlyApplicable || r.applicable === true) &&
        (!q || `${r.id} ${r.ref} ${r.title} ${r.plain_text}`.toLowerCase().includes(q)),
    );
  }, [rules, area, onlyApplicable, search]);

  const openId = params.get('rule');
  const openRule = openId ? rules.find((r) => r.id === openId) : undefined;
  const setOpen = (id: string | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (id) next.set('rule', id);
        else next.delete('rule');
        return next;
      },
      { replace: true },
    );

  const book = bookQuery.data;
  const error = bookQuery.error ?? rulesQuery.error;

  return (
    <div className={ui.page}>
      <PageHeader
        title={t('rulebook.title', 'Rulebook')}
        description={t(
          'rulebook.description',
          'The rules PakComply checks, paraphrased from the draft Bill, with its definitions and known drafting problems.',
        )}
      />
      <DisclaimerNotice />

      {error && (
        <ErrorState
          message={toProblem(error).message}
          onRetry={() => {
            bookQuery.refetch();
            rulesQuery.refetch();
          }}
        />
      )}

      {book && (
        <section className={styles.summary} aria-labelledby="rulebook-framework">
          <div className={styles.stack}>
            <h2 id="rulebook-framework" className={ui.sectionTitle}>
              {urdu ? book.name_ur || book.name : book.name}
            </h2>
            <p className={ui.fieldHint}>
              {t('rulebook.version', 'Version {{version}} · {{status}}', {
                version: book.version,
                status: t(`rulebook.status.${book.status}`, book.status),
              })}
            </p>
          </div>
          <p className={ui.quietNotice} role="note">
            {t(
              'rulebook.verifiedSummary',
              '{{verified}} of {{total}} rules have been checked against the Bill text. Rules marked "Unverified" paraphrase the draft and still need that check.',
              { verified: book.verified_count, total: book.rule_count },
            )}
          </p>
        </section>
      )}

      <Tabs.Root defaultValue="rules" className={styles.tabs}>
        <Tabs.List className={ui.tabList} aria-label={t('rulebook.sectionsLabel', 'Rulebook sections')}>
          <Tabs.Trigger value="rules" className={ui.tabButton}>
            {t('rulebook.tabs.rules', 'Rules')}
          </Tabs.Trigger>
          <Tabs.Trigger value="definitions" className={ui.tabButton}>
            {t('rulebook.tabs.definitions', 'Definitions')}
          </Tabs.Trigger>
          <Tabs.Trigger value="notes" className={ui.tabButton}>
            {t('rulebook.tabs.notes', 'Drafting notes')}
          </Tabs.Trigger>
        </Tabs.List>

        <Tabs.Content value="rules" className={styles.panel}>
          <div className={ui.toolbar}>
            <div className={styles.filters}>
              <label className={styles.filter}>
                <span className="sr-only">{t('rulebook.search', 'Search rules')}</span>
                <input
                  type="search"
                  className={ui.input}
                  placeholder={t('rulebook.search', 'Search rules')}
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              <label className={styles.filter}>
                <span className="sr-only">{t('common.filter', 'Filter by area')}</span>
                <select className={ui.select} value={area} onChange={(e) => setArea(e.target.value)}>
                  <option value="all">{t('common.allAreas', 'All areas')}</option>
                  {areas.map((a) => (
                    <option key={a} value={a}>
                      {t(`area.${a}`, a)}
                    </option>
                  ))}
                </select>
              </label>
              <label className={styles.checkbox}>
                <input
                  type="checkbox"
                  checked={onlyApplicable}
                  onChange={(e) => setOnlyApplicable(e.target.checked)}
                  className={ui.choiceInput}
                />
                {t('rulebook.onlyApplicable', 'Only rules that apply to us')}
              </label>
            </div>
            <span className={ui.fieldHint} aria-live="polite">
              {t('rulebook.count', '{{count}} rules shown', { count: visible.length })}
            </span>
          </div>

          {rulesQuery.isPending && <TableSkeleton rows={8} />}
          {rulesQuery.isSuccess && visible.length === 0 && (
            <EmptyState
              title={t('rulebook.emptyTitle', 'No rules match')}
              description={t('rulebook.emptyDesc', 'Clear the search or choose another area.')}
            />
          )}
          {visible.length > 0 && (
            <div className={ui.tableCard}>
              <table className={ui.table}>
                <caption className="sr-only">{t('rulebook.tableCaption', 'Rules of the draft Bill')}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t('rulebook.fields.rule', 'Rule')}</th>
                    <th scope="col">{t('rulebook.fields.requirement', 'Requirement')}</th>
                    <th scope="col">{t('rulebook.fields.appliesTo', 'Applies to')}</th>
                    <th scope="col">{t('rulebook.fields.penalty', 'Penalty tier')}</th>
                    <th scope="col">
                      <span className="sr-only">{t('assessment.actions', 'Actions')}</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {visible.map((r) => (
                    <tr key={r.id}>
                      <td className={styles.ruleCell}>
                        <span className={ui.code}>{r.id}</span>
                        <div className={ui.cellMeta}>{r.ref}</div>
                      </td>
                      <td className={styles.textCell}>
                        <div className={ui.cellTitle}>{r.title}</div>
                        <div className={ui.cellMeta}>{r.plain_text}</div>
                        <RuleTags rule={r} />
                      </td>
                      <td>{t(`rulebook.appliesTo.${r.applies_to}`, r.applies_to)}</td>
                      <td className={ui.numCell}>{r.penalty_tier}</td>
                      <td>
                        <button
                          type="button"
                          className={`${ui.secondaryButton} ${ui.compact}`}
                          onClick={() => setOpen(r.id)}
                          aria-label={t('rulebook.openRule', 'Details for {{id}}', { id: r.id })}
                        >
                          {t('assessment.viewDetails', 'View details')}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Tabs.Content>

        <Tabs.Content value="definitions" className={styles.panel}>
          {book && (
            <dl className={styles.definitions}>
              {book.definitions.map((d) => (
                <div key={d.term} className={styles.definition}>
                  <dt>
                    <span className={styles.term}>{urdu ? d.term_ur || d.term_en : d.term_en}</span>{' '}
                    <span className={ui.fieldHint}>{d.section}</span>
                  </dt>
                  <dd>{urdu ? d.text_ur || d.text_en : d.text_en}</dd>
                </div>
              ))}
            </dl>
          )}
        </Tabs.Content>

        <Tabs.Content value="notes" className={styles.panel}>
          {book && (
            <>
              <p className={ui.sectionLead}>
                {t(
                  'rulebook.notesLead',
                  'Known problems in the draft text. PakComply follows the most likely reading and flags these until the Bill is enacted.',
                )}
              </p>
              <ul className={styles.notes}>
                {book.drafting_notes.map((n, i) => (
                  <li key={`${n.section}-${i}`} className={styles.note}>
                    <span className={ui.code}>{n.section}</span>
                    <p>{urdu ? n.text_ur || n.text_en : n.text_en}</p>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Tabs.Content>
      </Tabs.Root>

      <RightDrawer
        open={Boolean(openRule)}
        onOpenChange={(open) => !open && setOpen(null)}
        title={openRule ? `${openRule.id} · ${openRule.title}` : ''}
      >
        {openRule && <RuleDetail rule={openRule} />}
      </RightDrawer>
    </div>
  );
};
