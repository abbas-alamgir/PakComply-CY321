// Starts Django for the Playwright tests on a throwaway SQLite database seeded with the demo organisation.
import { execFileSync, spawn } from 'node:child_process';
import { rmSync } from 'node:fs';
import path from 'node:path';

const backend = path.resolve(import.meta.dirname, '../../backend');
const venv = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python';
const python = process.env.PYTHON || path.join(backend, venv);
const db = path.join(backend, 'e2e.sqlite3');
rmSync(db, { force: true });
const env = { ...process.env, DATABASE_URL: `sqlite:///${db.replaceAll('\\', '/')}`,
  DJANGO_SETTINGS_MODULE: 'config.settings.dev', CELERY_TASK_ALWAYS_EAGER: '1' };
const run = (...args) => execFileSync(python, ['manage.py', ...args], { cwd: backend, env, stdio: 'inherit' });
run('migrate', '--noinput', '-v', '0');
run('seed_demo', '--password', process.env.E2E_PASSWORD || 'Demo-Pass-2026!');
spawn(python, ['manage.py', 'runserver', '127.0.0.1:8000', '--noreload'], { cwd: backend, env, stdio: 'inherit' });
