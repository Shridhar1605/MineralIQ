import {test,expect} from '@playwright/test';

const monthName=m=>new Date(m+'-01T12:00:00').toLocaleDateString('en-IN',{month:'short',year:'numeric'});

test('timeline coverage and month links reproduce search filters',async({page,request})=>{
 const data=await (await request.get('/analytics/trends')).json();
 await page.goto('/?page=trends');
 await expect(page.getByRole('heading',{name:'Follow the evidence over time.',exact:true})).toBeVisible();
 await expect(page.getByRole('table',{name:'Monthly observations and retrieval coverage'})).toBeVisible();
 await expect(page.getByText('Two consecutive qualifying three-month windows are required.',{exact:true})).toBeVisible();
 const row=data.series.find(r=>r.patents>0);
 if(row){
  await page.getByRole('link',{name:`View patents for ${monthName(row.month)}`,exact:true}).click();
  await expect(page).toHaveURL(/publication_from=/);
  await expect(page).toHaveURL(/relevance=in_scope/);
  await expect(page.locator('.result')).toHaveCount(Math.min(25,row.patents));
 }
 await page.goto('/?page=trends');
 await page.getByRole('combobox',{name:'Analysis mineral',exact:true}).selectOption('LI');
 await page.getByRole('checkbox',{name:'Include uncertain classifications',exact:true}).check();
 const refreshed=page.waitForResponse(r=>r.url().includes('/analytics/trends?')&&r.url().includes('mineral=LI')&&r.url().includes('relevance=include_uncertain')&&r.ok());
 await page.getByRole('button',{name:'Apply analysis filters',exact:true}).click();
 await refreshed;
 await expect(page).toHaveURL(/analysisMineral=LI/);await expect(page).toHaveURL(/analysisUncertain=1/);
 await expect(page.getByRole('table',{name:'Monthly observations and retrieval coverage'})).toBeVisible();
 await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0);
 await page.screenshot({path:'../data/verification/provisional-trends.png',fullPage:true});
});

test('completed-period gap evidence is bounded and paginated',async({page,request})=>{
 const d=await (await request.get('/gaps/candidates')).json();
 await page.goto('/?page=gaps');
 await expect(page.getByRole('heading',{name:'Areas for investigation.',exact:true})).toBeVisible();
 await expect(page.getByRole('table',{name:'Minerals and value-chain stages in completed research periods'})).toBeVisible();
 await expect(page.getByText('Select an organisation to begin',{exact:true})).toBeVisible();
 expect(await page.locator('.comparison-matrix tbody button').count()).toBe(30);
 if(!d.candidates.length){await expect(page.getByText(d.reason,{exact:true})).toBeVisible();return;}
 const candidate=d.candidates[0];
 await page.getByRole('button',{name:/^Inspect evidence:/}).first().click();
 await expect(page).toHaveURL(new RegExp('cellMineral='+candidate.mineral));
 const evidence=page.getByRole('region',{name:'Selected cell evidence',exact:true});
 await expect(evidence).toBeVisible();
 const research=evidence.getByRole('region',{name:'Supporting research publications',exact:true});
 await expect(research).toContainText(`${candidate.research.toLocaleString('en-IN')} matching records`);
 await expect(research.locator('.evidence-list li')).toHaveCount(Math.min(5,candidate.research));
 if(candidate.research>5){
  const first=await research.locator('.evidence-list li').evaluateAll(rows=>rows.map(r=>r.dataset.recordId));
  await research.getByRole('button',{name:'Next publications',exact:true}).click();
  await expect(page).toHaveURL(/eRes=5/);
  await expect(research).toContainText(`6–${Math.min(10,candidate.research)} of ${candidate.research}`);
  await expect(research.locator('.evidence-list li').first()).not.toHaveAttribute('data-record-id',first[0]);
  const second=await research.locator('.evidence-list li').evaluateAll(rows=>rows.map(r=>r.dataset.recordId));
  expect(second.some(t=>first.includes(t))).toBe(false);
 }
 await research.getByRole('button',{name:'Open all publications in Search →',exact:true}).click();
 await expect(page).toHaveURL(/publication_months=/);await expect(page).toHaveURL(/classified_only=true/);
 await expect(page.getByRole('heading',{name:`${candidate.research.toLocaleString('en-IN')} records`,exact:true})).toBeVisible();
 await page.locator('.result h3 a').first().click();
 await expect(page.getByRole('dialog')).toBeVisible();
});

test('analytics pages fit mobile and allow keyboard operation',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 for(const target of ['trends','gaps']){
  await page.goto('/?page='+target);
  await expect(page.getByRole('button',{name:'Apply analysis filters',exact:true})).toBeVisible();
  await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.getByRole('button',{name:'Apply analysis filters',exact:true}).focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0);
 }
 await page.screenshot({path:'../data/verification/provisional-gaps-mobile.png',fullPage:true});
});
