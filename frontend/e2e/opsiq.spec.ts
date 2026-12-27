import { expect, test, type Page } from '@playwright/test';

/**
 * End-to-End tests running against real FastAPI (8000), Vite (5173),
 * MongoDB 9.0, ChromaDB (26 chunks / 5 sample docs), and live Gemini API.
 *
 * All temporary records created during tests are explicitly deleted in cleanup.
 */

function attachErrorCollectors(page: Page) {
  const pageErrors: string[] = [];
  const consoleErrors: string[] = [];
  const badResponses: string[] = [];

  page.on('pageerror', (err) => pageErrors.push(err.message));
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      consoleErrors.push(msg.text());
    }
  });
  page.on('response', (res) => {
    if (res.status() >= 400) {
      badResponses.push(`${res.status()} ${res.request().method()} ${res.url()}`);
    }
  });

  return { pageErrors, consoleErrors, badResponses };
}

async function checkNoHorizontalOverflow(page: Page, label: string) {
  const overflow = await page.evaluate(() => {
    return {
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    };
  });
  expect(
    overflow.scrollWidth,
    `Horizontal overflow detected on ${label}: scrollWidth=${overflow.scrollWidth} > clientWidth=${overflow.clientWidth}`,
  ).toBeLessThanOrEqual(overflow.clientWidth + 2);
}

const VIEWPORTS = [
  { name: '1440px Desktop', width: 1440, height: 900 },
  { name: '1280px Desktop', width: 1280, height: 800 },
  { name: '768px Tablet', width: 768, height: 1024 },
  { name: '390px Mobile', width: 390, height: 844 },
  { name: '320px Narrow Mobile', width: 320, height: 568 },
] as const;

test('1. Dashboard health, metrics, Closed status, navigation, back/forward, and 5-viewport responsive checks', async ({
  page,
}) => {
  const errors = attachErrorCollectors(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');

  // Safety disclaimer & live service health
  await expect(page.getByRole('note', { name: /safety disclaimer/i })).toContainText(
    'no live SAP integration',
  );
  await expect(page.getByText('API Online')).toBeVisible();
  await expect(page.getByText('DB Connected')).toBeVisible();
  await expect(page.getByText('Gemini Configured')).toBeVisible();

  // Real KB metrics (5 docs / 26 chunks)
  await expect(page.getByText('KB Documents')).toBeVisible();
  await expect(page.locator('main')).toContainText('26');
  await expect(page.locator('main')).toContainText('5');

  // Verify ALL 5 incident statuses appear in breakdown including Closed
  const breakdown = page.getByRole('region', { name: 'Incident Status Breakdown' }).locator('dl');
  for (const label of ['Open', 'Investigating', 'Escalated', 'Resolved', 'Closed']) {
    await expect(breakdown.getByText(label, { exact: true })).toBeVisible();
  }

  // Responsive checks across all 5 viewports on all 4 pages
  const routes = [
    { name: 'Dashboard', path: '/' },
    { name: 'Incidents', path: '/incidents' },
    { name: 'AI Investigation', path: '/investigate' },
    { name: 'Knowledge Base', path: '/knowledge' },
  ];

  for (const route of routes) {
    await page.goto(route.path);
    await expect(page.locator('main')).toBeVisible();
    for (const vp of VIEWPORTS) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await checkNoHorizontalOverflow(page, `${route.name} ${vp.name}`);
    }
  }

  // Mobile navigation drawer opens & navigates on 390px
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await page.getByRole('button', { name: 'Open navigation menu' }).click();
  await expect(page.getByRole('button', { name: 'Incidents', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Incidents', exact: true }).click();
  await expect(page).toHaveURL(/\/incidents$/);

  // Mobile collapsible workspace & evidence panel toggles on 390px
  await page.goto('/investigate');
  const workspaceToggle = page.getByRole('button', { name: /Investigation Workspace/i });
  await expect(workspaceToggle).toHaveAttribute('aria-expanded', 'false');
  await workspaceToggle.click();
  await expect(workspaceToggle).toHaveAttribute('aria-expanded', 'true');

  const evidenceToggle = page.getByRole('button', { name: /Evidence & Citations/i });
  await expect(evidenceToggle).toHaveAttribute('aria-expanded', 'false');
  await evidenceToggle.click();
  await expect(evidenceToggle).toHaveAttribute('aria-expanded', 'true');

  // Desktop navigation + browser back/forward
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/');
  await page.getByRole('button', { name: 'Incidents', exact: true }).click();
  await expect(page).toHaveURL(/\/incidents$/);

  await page.getByRole('button', { name: 'Knowledge Base', exact: true }).click();
  await expect(page).toHaveURL(/\/knowledge$/);

  await page.goBack();
  await expect(page).toHaveURL(/\/incidents$/);
  await page.goForward();
  await expect(page).toHaveURL(/\/knowledge$/);

  expect(errors.pageErrors).toEqual([]);
  expect(errors.consoleErrors).toEqual([]);
  expect(errors.badResponses).toEqual([]);
});

test('2. Knowledge Base list, SAP search, chunk preview, upload, duplicate 409, reindex, and cleanup', async ({
  page,
}) => {
  const errors = attachErrorCollectors(page);
  const stamp = Date.now();
  const tempTitle = `E2E Temp Runbook ${stamp}`;
  const tempFilename = `e2e_temp_${stamp}.md`;
  const tempContent = [
    `# ${tempTitle}`,
    '',
    'Educational temporary E2E test document.',
    `Unique token E2E_MARKER_${stamp} for CO settlement check in KOB1.`,
    'Message KI 235 indicates a Controlling object is required.',
  ].join('\n');

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/knowledge');

  // Confirm 5 existing sample runbooks load
  await expect(page.getByRole('tab', { name: 'Documents (5)' })).toBeVisible();

  // Preview chunks of an existing sample runbook
  await page.getByRole('button', { name: /Preview chunks for sd billing/i }).click();
  await expect(page.getByRole('dialog')).toContainText('Indexed ChromaDB Chunks');
  await expect(page.getByRole('dialog')).toContainText('Educational Sample Material');
  await page.getByRole('button', { name: 'Close dialog' }).click();

  // Search Knowledge Base with real SAP error code
  await page.getByRole('tab', { name: 'Search Knowledge Base' }).click();
  await page.getByLabel('Knowledge base search query').fill('MIGO error M7 021');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.locator('main')).toContainText('Parsed error: M7021');
  await expect(page.locator('main')).toContainText('boost');

  // Switch back to Documents and upload temporary test file
  await page.getByRole('tab', { name: /Documents/ }).click();
  await page.getByRole('button', { name: 'Upload Document' }).click();
  await page.getByLabel(/Document File/i).setInputFiles({
    name: tempFilename,
    mimeType: 'text/markdown',
    buffer: Buffer.from(tempContent, 'utf-8'),
  });
  await page.getByLabel(/Display Title/i).fill(tempTitle);
  await page.getByLabel(/Mark as educational sample/i).check();
  await page.getByRole('button', { name: 'Upload & Index' }).click();

  await expect(page.getByText(`Indexed "${tempTitle}"`)).toBeVisible();
  await expect(page.getByRole('tab', { name: 'Documents (6)' })).toBeVisible();

  // Duplicate SHA-256 detection (expects 409)
  await page.getByRole('button', { name: 'Upload Document' }).click();
  await page.getByLabel(/Document File/i).setInputFiles({
    name: `dup_${tempFilename}`,
    mimeType: 'text/markdown',
    buffer: Buffer.from(tempContent, 'utf-8'),
  });
  await page.getByRole('button', { name: 'Upload & Index' }).click();
  await expect(page.getByRole('alert')).toContainText('Duplicate document detected');
  await page.getByRole('button', { name: 'Close dialog' }).click();

  // Reindex temporary document
  await page.getByRole('button', { name: `Reindex ${tempTitle}` }).click();
  await expect(page.getByText(`Reindexed "${tempTitle}"`)).toBeVisible();

  // Delete ONLY the temporary document
  await page.getByRole('button', { name: `Delete ${tempTitle}` }).click();
  await page.getByRole('button', { name: 'Delete Document' }).click();
  await expect(page.getByRole('tab', { name: 'Documents (5)' })).toBeVisible();

  expect(errors.pageErrors).toEqual([]);
  // Exactly one expected 409 from the duplicate upload check above.
  const unexpectedResponses = errors.badResponses.filter((r) => !r.startsWith('409 '));
  expect(unexpectedResponses).toEqual([]);
});

test('3. Incidents CRUD, real live Gemini investigation (Junior + Senior follow-up + Summary), and cleanup', async ({
  page,
}) => {
  const errors = attachErrorCollectors(page);
  const stamp = Date.now();
  const title = `[E2E TEST ${stamp}] MIGO goods issue M7 021`;

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/incidents');

  // Create disposable incident
  await page.getByRole('button', { name: 'New Incident', exact: true }).first().click();
  await page.getByLabel(/Incident Title/i).fill(title);
  await page.getByLabel(/Error Message & Description/i).fill(
    'When posting a goods issue in MIGO for plant 1000, SAP fails with Message no. M7 021 deficit of stock.',
  );
  await page.getByRole('button', { name: 'Create Incident' }).click();
  await expect(page.getByText(`Created incident "${title}"`)).toBeVisible();

  // Search & filter
  await page.getByLabel('Search incidents').fill(String(stamp));
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.getByRole('button', { name: title, exact: true })).toBeVisible();

  // Open detail & update status
  await page.getByRole('button', { name: title, exact: true }).click();
  await expect(page).toHaveURL(/\/incidents\/[^/]+$/);
  await page.getByLabel('Status').selectOption('escalated');
  await page.getByRole('button', { name: 'Save Changes' }).click();
  await expect(page.getByText('Incident updated successfully.')).toBeVisible();

  // Open in AI Investigation Workbench
  await page.getByRole('button', { name: 'Open in AI Investigation' }).click();
  await expect(page).toHaveURL(/\/investigate\/[^/]+$/);
  await checkNoHorizontalOverflow(page, 'Investigation Workbench Desktop');

  // Real live Gemini analysis (junior_guided)
  await page.getByRole('button', { name: /Run Grounded Analysis/i }).click();
  await expect(page.getByText('Grounded analysis completed and saved.')).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByRole('heading', { name: /Confirmed Facts/i })).toBeVisible();
  await expect(page.getByRole('heading', { name: /Possible Hypotheses/i })).toBeVisible();
  await expect(page.getByText('Not confirmed facts — verify manually')).toBeVisible();
  await expect(page.getByRole('heading', { name: /Recommended Investigation Steps/i })).toBeVisible();
  await expect(page.getByText(/Human validation required:/i)).toBeVisible();

  // Click first citation chip to highlight & expand chunk excerpt in Evidence Panel
  await page.getByRole('button', { name: '[S1]' }).first().click();
  await expect(page.getByText(/Highlighted:\s*\[S1\]/i)).toBeVisible();

  // Switch to senior_concise and send follow-up (wait strictly for assistant reply)
  await page.getByRole('button', { name: /Senior Concise/i }).click();
  await page
    .getByLabel('Follow-up Question')
    .fill('I checked MMBE and unrestricted stock is zero. What should I verify next for M7 021?');
  await page.getByRole('button', { name: 'Send', exact: true }).click();
  await expect(page.getByText('Follow-up response added.')).toBeVisible({ timeout: 60_000 });

  // Generate resolution summary
  await page.getByRole('button', { name: 'Generate Resolution Summary' }).click();
  await expect(page.getByText('Grounded Resolution / Handoff Summary')).toBeVisible({
    timeout: 60_000,
  });

  // Full page reload confirms all 4 conversation turns + summary persist in MongoDB
  await page.reload();
  await expect(page.getByText(/4 of 4 message\(s\) persisted in MongoDB/i)).toBeVisible();
  await expect(
    page.getByText(
      'I checked MMBE and unrestricted stock is zero. What should I verify next for M7 021?',
    ),
  ).toBeVisible();
  await expect(page.getByText('Grounded Resolution / Handoff Summary')).toBeVisible();

  // Transient 503 on conversation refresh must NOT erase already-displayed messages
  await page.route('**/api/v1/incidents/*/messages*', async (route) => {
    await route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({
        error: { code: 'database_unavailable', message: 'Simulated refresh outage', details: {} },
      }),
    });
  });
  await page.getByRole('button', { name: 'Refresh conversation' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'Simulated refresh outage' })).toBeVisible();
  await expect(page.getByText(/4 of 4 message\(s\) persisted in MongoDB/i)).toBeVisible();
  await expect(
    page.getByText(
      'I checked MMBE and unrestricted stock is zero. What should I verify next for M7 021?',
    ),
  ).toBeVisible();
  await page.unroute('**/api/v1/incidents/*/messages*');

  // Return to incident detail & delete disposable incident cleanly
  await page.getByRole('button', { name: 'Incidents' }).click();
  await page.getByLabel('Search incidents').fill(String(stamp));
  await page.getByRole('button', { name: 'Apply' }).click();
  await page.getByRole('button', { name: `Delete incident ${title}` }).click();
  await page.getByRole('button', { name: 'Delete Incident', exact: true }).click();
  await expect(page.getByText(/Deleted incident/i)).toBeVisible();

  expect(errors.pageErrors).toEqual([]);
  const unexpectedConsole = errors.consoleErrors.filter((m) => !m.includes('503'));
  expect(unexpectedConsole).toEqual([]);
  const unexpectedResponses = errors.badResponses.filter((r) => !r.startsWith('503 '));
  expect(unexpectedResponses).toEqual([]);
});

test('4. Insufficient evidence guard (real backend) and safe provider error banner (route-simulated 503)', async ({
  page,
}) => {
  const errors = attachErrorCollectors(page);
  const stamp = Date.now();
  const title = `[E2E TEST ${stamp}] Quantum espresso telemetry`;

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/investigate');

  // Create unrelated non-SAP incident
  await page.getByRole('button', { name: 'New Incident', exact: true }).click();
  await page.getByLabel(/Incident Title/i).fill(title);
  await page.getByLabel(/Error Message & Description/i).fill(
    'Unrelated non-SAP coffee machine boiler calibration error XYZ-99999.',
  );
  await page.getByLabel(/SAP Module/i).selectOption('BASIS');
  await page.getByRole('button', { name: 'Create Incident' }).click();
  await expect(page.getByText('Ready to analyze this incident')).toBeVisible();

  // Real insufficient-evidence response (does not invoke Gemini)
  await page.getByRole('button', { name: /Run Grounded Analysis/i }).click();
  await expect(page.getByRole('alert')).toContainText('Insufficient knowledge-base evidence');
  await expect(page.getByRole('heading', { name: /Possible Hypotheses/i })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: /Recommended Investigation Steps/i })).toHaveCount(
    0,
  );

  // Route-simulated Gemini 503 high-demand error handling check (isolated)
  await page.route('**/api/v1/incidents/*/analyze', async (route) => {
    await route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({
        error: {
          code: 'gemini_unavailable',
          message:
            "Gemini model 'gemini-3.5-flash-lite' is temporarily unavailable due to high demand. Please retry shortly.",
          details: { model: 'gemini-3.5-flash-lite' },
        },
      }),
    });
  });

  await page.getByRole('button', { name: /Run Grounded Analysis/i }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'temporarily unavailable' })).toBeVisible();
  await page.unroute('**/api/v1/incidents/*/analyze');

  // Delete disposable incident
  await page.getByRole('button', { name: 'Incidents' }).click();
  await page.getByLabel('Search incidents').fill(String(stamp));
  await page.getByRole('button', { name: 'Apply' }).click();
  await page.getByRole('button', { name: `Delete incident ${title}` }).click();
  await page.getByRole('button', { name: 'Delete Incident', exact: true }).click();
  await expect(page.getByText(/Deleted incident/i)).toBeVisible();

  expect(errors.pageErrors).toEqual([]);
  const unexpectedResponses = errors.badResponses.filter((r) => !r.startsWith('503 '));
  expect(unexpectedResponses).toEqual([]);
});
