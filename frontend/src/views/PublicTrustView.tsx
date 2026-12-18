import React from 'react';
import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { portalApi } from '../api/portal';
import { toProblem } from '../api/http';
import { ErrorState } from '../components/ErrorState';
import { TableSkeleton } from '../components/Skeleton';
import ui from '../styles/ui.module.css';

/** The public trust page (BUILD_SPEC 6.10): only the controls the organisation chose. No sign-in, no evidence. */
export const PublicTrustView: React.FC = () => {
  const { slug = '' } = useParams();
  const { t } = useTranslation();
  const page = useQuery({ queryKey: ['public-trust', slug], queryFn: () => portalApi.publicTrust(slug) });
  const status = (s: string) => t(`trust.status.${s}`, s.replace(/_/g, ' '));

  return (
    <main className={ui.page}>
      {page.isPending && <TableSkeleton rows={4} />}
      {page.isError && <ErrorState message={toProblem(page.error).status === 404
        ? t('trust.notFound', 'There is no trust page at this address.') : toProblem(page.error).message} />}
      {page.data && (
        <>
          <h1>{page.data.organisation}</h1>
          {page.data.headline && <p>{page.data.headline}</p>}
          <div className={ui.tableCard}>
            <table className={ui.table}>
              <caption className={ui.sectionTitle}>{t('trust.controls', 'Published controls')}</caption>
              <thead><tr>
                <th scope="col">{t('trust.control', 'Control')}</th>
                <th scope="col">{t('trust.statusCol', 'Status')}</th>
              </tr></thead>
              <tbody>
                {page.data.controls.map((c) => (
                  <tr key={c.code}>
                    <td><div className={ui.cellTitle}>{c.name}</div><div className={ui.cellMeta}>{c.code}</div></td>
                    <td><span className={ui.tag}>{status(c.status)}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {page.data.contact_email && (
            <p>{t('trust.contact', 'Privacy contact:')} <a href={`mailto:${page.data.contact_email}`}>{page.data.contact_email}</a></p>
          )}
          <p className={ui.quietNotice}>{page.data.disclaimer}</p>
        </>
      )}
    </main>
  );
};
