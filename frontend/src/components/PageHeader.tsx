import React from 'react';
import styles from './PageHeader.module.css';

interface PageHeaderProps {
  title: string;
  description?: string;
  /** Primary page action(s), shown on the end side of the title. */
  actions?: React.ReactNode;
}

/**
 * Standard header for every page except the Assessment home, which uses the
 * lavender hero. Serif title, short sans-serif description, optional actions.
 */
export const PageHeader: React.FC<PageHeaderProps> = ({ title, description, actions }) => (
  <header className={styles.header}>
    <div className={styles.text}>
      <h1 className={styles.title}>{title}</h1>
      {description && <p className={styles.description}>{description}</p>}
    </div>
    {actions && <div className={styles.actions}>{actions}</div>}
  </header>
);
