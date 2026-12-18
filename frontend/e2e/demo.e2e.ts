import { expect, test, type Page } from '@playwright/test';

const PASSWORD = process.env.E2E_PASSWORD || 'Demo-Pass-2026!';

async function signIn(page: Page, email: string) {
  await page.goto('/login');
  await page.getByLabel('Work email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

test('a wrong password keeps the user on the sign-in page', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Work email').fill('it@demofintech.pk');
  await page.getByLabel('Password').fill('not-the-password');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

test('IT staff see the demo dashboard, the open breach and the late request', async ({ page }) => {
  await signIn(page, 'it@demofintech.pk');
  await page.goto('/dashboard');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await page.goto('/breaches');
  await expect(page.getByText('BR-0001').first()).toBeVisible();
  await page.goto('/requests');
  await expect(page.getByText('DSR-0002').first()).toBeVisible();
  await page.goto('/devices');
  await expect(page.getByText('DF-LT-003').first()).toBeVisible();
});

test('the server refuses writes from an auditor (403), whatever the UI shows', async ({ page }) => {
  await signIn(page, 'auditor@demofintech.pk');
  const cookies = await page.context().cookies();
  const csrf = cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const read = await page.request.get('/api/v1/breaches');
  expect(read.status()).toBe(200);
  const write = await page.request.post('/api/v1/breaches', {
    headers: { 'X-CSRFToken': csrf, Origin: 'http://localhost:5173', Referer: 'http://localhost:5173/' },
    data: { description: 'should be refused', detected_at: new Date().toISOString(), aware_at: new Date().toISOString() },
  });
  expect(write.status()).toBe(403);
});
