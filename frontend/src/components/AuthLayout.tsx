import React from 'react';
import { useTranslation } from 'react-i18next';
import { DisclaimerNotice } from './DisclaimerNotice';
import ui from '../styles/ui.module.css';
import styles from './AuthLayout.module.css';

interface AuthLayoutProps {
  title: string;
  description?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  wide?: boolean;
}

/** The frame for every signed-out screen: wordmark, one card, the draft-Bill notice. */
export const AuthLayout: React.FC<AuthLayoutProps> = ({ title, description, children, footer, wide }) => {
  const { t, i18n } = useTranslation();
  const toggleLanguage = () => i18n.changeLanguage(i18n.language === 'en' ? 'ur' : 'en');

  return (
    <div className={styles.screen}>
      <header className={styles.topBar}>
        <span className={styles.wordmark}>{t('app.title', 'PakComply')}</span>
        <button
          type="button"
          className={`${ui.secondaryButton} ${ui.compact}`}
          onClick={toggleLanguage}
          lang={i18n.language === 'en' ? 'ur' : 'en'}
        >
          {i18n.language === 'en' ? 'اردو' : 'English'}
        </button>
      </header>
      <main className={styles.main}>
        <section className={`${styles.card} ${wide ? styles.wide : ''}`.trim()} aria-labelledby="auth-title">
          <div className={styles.heading}>
            <h1 id="auth-title" className={styles.title}>{title}</h1>
            {description && <p className={styles.description}>{description}</p>}
          </div>
          {children}
        </section>
        {footer && <div className={styles.footer}>{footer}</div>}
        <DisclaimerNotice />
      </main>
    </div>
  );
};
