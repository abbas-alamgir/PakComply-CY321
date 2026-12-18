import React from 'react';
import { NavLink } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Me } from '../api/auth';
import ui from '../styles/ui.module.css';
import styles from './TopNav.module.css';

interface TopNavProps {
  me: Me;
  onSignOut: () => void;
}

const NAV_ITEMS = [
  { to: '/', key: 'nav.assessment', fallback: 'Assessment checklist', end: true },
  { to: '/dashboard', key: 'nav.dashboard', fallback: 'Dashboard', end: false },
  { to: '/onboarding', key: 'nav.onboarding', fallback: 'Scope', end: false },
  { to: '/questionnaire', key: 'nav.questionnaire', fallback: 'Questionnaire', end: false },
  { to: '/integrations', key: 'nav.integrations', fallback: 'Connectors & Assets', end: false },
  { to: '/gaps', key: 'nav.gaps', fallback: 'Findings', end: false },
  { to: '/checklist', key: 'nav.checklist', fallback: 'Checklist', end: false },
  { to: '/inventory', key: 'nav.inventory', fallback: 'Inventory', end: false },
  { to: '/policy', key: 'nav.policy', fallback: 'Privacy notice', end: false },
  { to: '/breaches', key: 'nav.breaches', fallback: 'Breaches', end: false },
  { to: '/requests', key: 'nav.requests', fallback: 'Requests', end: false },
  { to: '/devices', key: 'nav.devices', fallback: 'Devices', end: false },
  { to: '/website', key: 'nav.website', fallback: 'Website', end: false },
  { to: '/evidence', key: 'nav.evidence', fallback: 'Evidence vault', end: false },
  { to: '/reports', key: 'nav.reports', fallback: 'Reports', end: false },
  { to: '/alerts', key: 'nav.alerts', fallback: 'Alerts', end: false },
  { to: '/rulebook', key: 'nav.rulebook', fallback: 'Rulebook', end: false },
  { to: '/portal', key: 'nav.portal', fallback: 'Portals & data', end: false },
];

export const TopNav: React.FC<TopNavProps> = ({ me, onSignOut }) => {
  const { t, i18n } = useTranslation();

  const toggleLanguage = () => {
    i18n.changeLanguage(i18n.language === 'en' ? 'ur' : 'en');
  };

  return (
    <header className={styles.bar}>
      <div className={styles.inner}>
        <NavLink to="/" end className={styles.brand}>
          <span className={styles.wordmark}>{t('app.title', 'PakComply')}</span>
          <span className={styles.orgName}>{me.organisation?.name ?? ''}</span>
        </NavLink>

        <nav className={styles.nav} aria-label="Main navigation">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `${styles.navLink} ${isActive ? styles.active : ''}`.trim()
              }
            >
              {t(item.key, item.fallback)}
            </NavLink>
          ))}
        </nav>

        <div className={styles.actions}>
          <div className={styles.account}>
            <span className={styles.userName}>{me.name || me.email}</span>
            <span className={styles.roleLabel}>{t(`role.${me.role}`, me.role)}</span>
          </div>

          <button
            type="button"
            className={`${ui.secondaryButton} ${ui.compact}`}
            onClick={toggleLanguage}
            lang={i18n.language === 'en' ? 'ur' : 'en'}
          >
            {i18n.language === 'en' ? 'اردو' : 'English'}
          </button>

          <button type="button" className={`${ui.secondaryButton} ${ui.compact}`} onClick={onSignOut}>
            {t('auth.signOut', 'Sign out')}
          </button>
        </div>
      </div>
    </header>
  );
};
