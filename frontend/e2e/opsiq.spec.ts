import { expect, test, type Page } from '@playwright/test';

/**
 * End-to-End tests running against an ISOLATED test backend:
 * - Disposable MongoDB database (`opsiq_test_e2e_*`) seeded with the 5 KB records
 * - Isolated temp copy of the 95-chunk ChromaDB collection + uploads dir
 * - Real FastAPI (8000), Vite (5173), and real configured Gemini API
 *
 * Production `opsiq` MongoDB and `backend/data/chroma` are NEVER mutated.
 * Disposable records created inside the isolated DB are also deleted in tests.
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

test('1. Dashboard health, metrics (5 docs / 95 chunks), Closed status, navigation, back/forward, and 5-viewport checks', async ({
  page,
}) => {
  const errors = attachErrorCollectors(page);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/dashboard');

  // Safety disclaimer & live service health
  await expect(page.getByRole('note', { name: /safety disclaimer/i })).toContainText(
    'no live SAP integration',
  );
  await expect(page.getByText('API Online')).toBeVisible();
  await expect(page.getByText('DB Connected')).toBeVisible();
  await expect(page.getByText('Gemini Configured')).toBeVisible();

  // Real KB metrics (5 docs / 95 chunks after Phase 7.4 reindex)
  await expect(page.getByText('KB Documents')).toBeVisible();
  await expect(page.locator('main')).toContainText('95');
  await expect(page.locator('main')).toContainText('5');

  // Verify ALL 5 incident statuses appear in breakdown including Closed
  const breakdown = page.getByRole('region', { name: 'Incident Status Breakdown' }).locator('dl');
  for (const label of ['Open', 'Investigating', 'Escalated', 'Resolved', 'Closed']) {
    await expect(breakdown.getByText(label, { exact: true })).toBeVisible();
  }

  // Responsive checks across all 5 viewports on all 5 pages
  const routes = [
    { name: 'Homepage', path: '/' },
    { name: 'Dashboard', path: '/dashboard' },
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
  await page.goto('/dashboard');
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
  await page.goto('/dashboard');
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

test('2. Knowledge Base list (5 docs / 95 chunks), SAP search, chunk preview, upload, duplicate 409, reindex, and cleanup', async ({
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

  // Confirm 5 existing sample runbooks and 95 indexed chunks load
  await expect(page.getByRole('tab', { name: 'Documents (5)' })).toBeVisible();
  await expect(page.locator('main')).toContainText('95');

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

  // Switch back to Documents and upload temporary test file (writes to isolated temp Chroma copy)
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
  const unexpectedResponses = errors.badResponses.filter((r) => !r.startsWith('409 '));
  expect(unexpectedResponses).toEqual([]);
});

test('3. Incidents CRUD, live Gemini M7 021 investigation, collapsible sections, citations, follow-up, summary copy, reload, and cleanup', async ({
  page,
  context,
}) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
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

  // Phase 6 layout: Problem Understanding + Recommended Investigation Steps open by default;
  // Confirmed Facts & Possible Hypotheses start collapsed until toggled.
  await expect(page.getByRole('heading', { name: /Recommended Investigation Steps/i })).toBeVisible();
  const factsToggle = page.getByRole('button', { name: /Confirmed Facts/i }).first();
  const hypToggle = page.getByRole('button', { name: /Possible Hypotheses/i }).first();
  await expect(factsToggle).toHaveAttribute('aria-expanded', 'false');
  await expect(hypToggle).toHaveAttribute('aria-expanded', 'false');

  // Expand all -> both open; Collapse all -> both collapse
  await page.getByRole('button', { name: 'Expand all' }).first().click();
  await expect(factsToggle).toHaveAttribute('aria-expanded', 'true');
  await expect(hypToggle).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByText('Not confirmed facts — verify manually')).toBeVisible();
  await expect(page.getByText(/Human validation required:/i)).toBeVisible();

  // Click first citation chip to highlight & expand chunk excerpt in Evidence Panel
  await page.getByRole('button', { name: /\[S\d+\]/ }).first().click();
  await expect(page.getByText(/Highlighted:\s*\[S\d+\]/i)).toBeVisible();

  await page.getByRole('button', { name: 'Collapse all' }).first().click();
  await expect(factsToggle).toHaveAttribute('aria-expanded', 'false');
  await expect(hypToggle).toHaveAttribute('aria-expanded', 'false');

  // Switch to senior_concise and send follow-up
  await page.getByRole('button', { name: /Senior Concise/i }).click();
  await page
    .getByLabel('Follow-up Question')
    .fill('I checked MMBE and unrestricted stock is zero. What should I verify next for M7 021?');
  await page.getByRole('button', { name: 'Send', exact: true }).click();
  await expect(page.getByText('Follow-up response added.')).toBeVisible({ timeout: 60_000 });

  // Generate resolution summary -> verify collapsed preview, expand, and Copy Summary
  await page.getByRole('button', { name: 'Generate Resolution Summary' }).click();
  const summaryToggle = page.getByRole('button', {
    name: /Grounded Resolution \/ Handoff Summary/i,
  });
  await expect(summaryToggle).toBeVisible({ timeout: 60_000 });
  await expect(summaryToggle).toHaveAttribute('aria-expanded', 'false');
  await summaryToggle.click();
  await expect(summaryToggle).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByText(/Root cause status:/i)).toBeVisible();

  await page.getByRole('button', { name: 'Copy Summary' }).click();
  await expect(page.getByRole('button', { name: 'Copied' })).toBeVisible();
  const clipboardText = await page.evaluate(() => navigator.clipboard.readText());
  expect(clipboardText).toContain('Executive Summary:');
  expect(clipboardText).toContain('Root Cause Status:');

  // Full page reload confirms all 4 turns + summary persist in isolated MongoDB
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
  await page.unroute('**/api/v1/incidents/*/messages*');

  // Delete disposable incident cleanly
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

test('4. Cross-module SD/FI (VF 050 + F5 102) investigation retrieves both SD and FI sources in Evidence Panel', async ({
  page,
}) => {
  const errors = attachErrorCollectors(page);
  const stamp = Date.now();
  const title = `[E2E TEST ${stamp}] VF 050 billing release with F5 102`;

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/investigate');

  await page.getByRole('button', { name: 'New Incident', exact: true }).click();
  await page.getByLabel(/Incident Title/i).fill(title);
  await page.getByLabel(/Error Message & Description/i).fill(
    'Billing document 90045210 saved with VF 050 (no accounting document generated). VF03 Edit->Log shows downstream FI error F5 102 for customer 100455 in company code 1000.',
  );
  await page.getByLabel(/SAP Module/i).selectOption('SD');
  await page.getByRole('button', { name: 'Create Incident' }).click();
  await expect(page.getByText('Ready to analyze this incident')).toBeVisible();

  await page.getByRole('button', { name: /Run Grounded Analysis/i }).click();
  await expect(page.getByText('Grounded analysis completed and saved.')).toBeVisible({
    timeout: 60_000,
  });

  // Verify both SD and FI citations appear in the Evidence & Citations panel
  const evidence = page.getByRole('complementary', { name: /Evidence/i });
  await expect(evidence).toContainText('sd billing account determination', { ignoreCase: true });
  await expect(evidence).toContainText('fi posting period', { ignoreCase: true });

  // Verify query-scoped SAP error badges render cleanly
  await expect(page.locator('main')).toContainText('VF050');
  await expect(page.locator('main')).toContainText('F5102');

  // Cleanup
  await page.getByRole('button', { name: 'Incidents' }).click();
  await page.getByLabel('Search incidents').fill(String(stamp));
  await page.getByRole('button', { name: 'Apply' }).click();
  await page.getByRole('button', { name: `Delete incident ${title}` }).click();
  await page.getByRole('button', { name: 'Delete Incident', exact: true }).click();
  await expect(page.getByText(/Deleted incident/i)).toBeVisible();

  expect(errors.pageErrors).toEqual([]);
  expect(errors.consoleErrors).toEqual([]);
  expect(errors.badResponses).toEqual([]);
});

test('5. Realistic unsupported SAPscript/SP01 query triggers insufficient-evidence guard (0 LLM) and simulated 503 error banner', async ({
  page,
}) => {
  const errors = attachErrorCollectors(page);
  const stamp = Date.now();
  const title = `[E2E TEST ${stamp}] SAPscript Z_LABEL barcode spool error`;

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/investigate');

  await page.getByRole('button', { name: 'New Incident', exact: true }).click();
  await page.getByLabel(/Incident Title/i).fill(title);
  await page.getByLabel(/Error Message & Description/i).fill(
    'Users printing warehouse shipping labels from custom SAPscript form Z_LABEL see misaligned barcodes and spool status Incorrect in SP01.',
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

test('6. Public homepage renders all Option A sections, loads genuine screenshots, passes 5 viewports, and launches /dashboard', async ({
  page,
}) => {
  const errors = attachErrorCollectors(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');

  await expect(
    page.getByRole('heading', { name: 'Resolve SAP Complexity With Intelligent Investigation.' }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'A Smarter Approach to SAP Support.' }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'Intelligence Across the Investigation Workflow.' }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'From Incident to Evidence-Based Action.' }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'One Workspace. Complete Investigation Visibility.' }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'Built Around Evidence. Designed for Control.' }),
  ).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'Bring More Intelligence to SAP Investigation.' }),
  ).toBeVisible();

  // Verify every screenshot image actually loaded (non-zero naturalWidth)
  await page.waitForLoadState('networkidle');
  const brokenImgs = await page.evaluate(() => {
    return Array.from(document.querySelectorAll('img'))
      .filter((img) => !img.complete || img.naturalWidth === 0)
      .map((img) => img.getAttribute('src'));
  });
  expect(brokenImgs).toEqual([]);

  // Responsive checks across all 5 viewports
  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await checkNoHorizontalOverflow(page, `Public Homepage ${vp.name}`);
  }

  // Launch Demo Workspace CTA navigates cleanly to /dashboard
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole('button', { name: 'Launch Demo Workspace' }).first().click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByText('Welcome to OpsIQ')).toBeVisible();

  expect(errors.pageErrors).toEqual([]);
  expect(errors.consoleErrors).toEqual([]);
  expect(errors.badResponses).toEqual([]);
});
