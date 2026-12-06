import { test, expect } from '@playwright/test';

test('server assistant shows evidence and opens a record', async ({ page }) => {
  await page.goto('/?page=search');
  await page.getByRole('button', { name: 'Ask MineralIQ' }).click();
  const panel = page.getByRole('region', { name: 'Ask MineralIQ' });
  await expect(panel.getByRole('button', { name: 'Close assistant' })).toBeFocused();
  await panel.getByRole('textbox', { name: 'Your question' }).fill('lithium recycling');
  await panel.getByRole('button', { name: 'Search evidence' }).click();
  const evidence = panel.locator('.assistant-evidence button').first();
  await expect(evidence).toBeVisible();
  await evidence.click();
  await expect(page.getByRole('dialog', { name: 'Record detail' })).toBeVisible();
});

test('assistant handles failures, keyboard close and mobile viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/?page=search');
  await page.getByRole('button', { name: 'Ask MineralIQ' }).click();
  const panel = page.getByRole('region', { name: 'Ask MineralIQ' });
  await page.route('**/assistant/answer', route => route.fulfill({ status: 503, body: '' }));
  await panel.getByLabel('Your question').fill('What is this?');
  await panel.getByRole('button', { name: 'Search evidence' }).click();
  await expect(panel.getByRole('alert')).toContainText('Could not retrieve evidence');
  await expect(panel.getByRole('button', { name: 'Retry' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.keyboard.press('Escape');
  await expect(panel).toBeHidden();
  await expect(page.getByRole('button', { name: 'Ask MineralIQ' })).toBeFocused();
});

test('server answer follows evidence in streamed response', async ({ page }) => {
  await page.route('**/assistant/answer', route => route.fulfill({status:200,contentType:'application/x-ndjson',body: [
    JSON.stringify({type:'evidence',data:{operation:'search',notice:'Classification is provisional.',result:{count:1},evidence:[{id:'S1',title:'Lithium recycling',kind:'patent'}]}}),
    JSON.stringify({type:'answer',text:'Lithium recycling [S1]',model:'server-test'})
  ].join('\n')+'\n'}));
  await page.goto('/?page=search');
  await page.getByRole('button', { name: 'Ask MineralIQ' }).click();
  await page.getByLabel('Your question').fill('lithium recycling');
  await page.getByRole('button', { name: 'Search evidence' }).click();
  await expect(page.getByText('Lithium recycling [S1]')).toBeVisible();
  await expect(page.locator('.assistant-evidence button').first()).toBeVisible();
});
