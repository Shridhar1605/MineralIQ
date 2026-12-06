import { test, expect } from '@playwright/test';

test('research links filter, expand evidence and open a record', async ({page}) => {
  await page.goto('/?page=research');
  await expect(page.getByRole('heading', {name:'Research links', exact:true})).toBeVisible();
  await expect(page.locator('.link-card').first()).toBeVisible();
  await page.getByRole('combobox', {name:'Mineral', exact:true}).selectOption('LI');
  await expect(page).toHaveURL(/linkMineral=LI/);
  await expect(page.locator('.link-card').first()).toBeVisible();
  await page.getByRole('button', {name:'View evidence'}).first().click();
  await expect(page.locator('.link-evidence').first()).toBeVisible();
  await page.locator('.link-card .link-title').first().click();
  await expect(page.getByRole('dialog', {name:'Record detail'})).toBeVisible();
});

test('about page, mobile navigation and readable layout', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto('/?page=search');
  await page.getByRole('button', {name:'Toggle navigation'}).click();
  await expect(page.getByRole('link', {name:'Help', exact:true})).toBeVisible();
  await expect(page.getByAltText('VIT logo')).toBeVisible();
  await page.getByRole('contentinfo').getByRole('link', {name:'About us',exact:true}).click();
  await expect(page.getByRole('heading', {name:'About the team'})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});

test('assistant keeps evidence when server model is unavailable', async ({page}) => {
  await page.goto('/?page=search');
  await page.getByRole('button', {name:'Ask MineralIQ'}).click();
  await page.getByLabel('Your question').fill('lithium recycling');
  await page.getByRole('button', {name:'Search evidence'}).click();
  await expect(page.locator('.assistant-evidence button').first()).toBeVisible();
  await expect(page.getByRole('alert')).toContainText('generation is unavailable');
  await expect(page.getByText('Local answer settings')).toHaveCount(0);
});
