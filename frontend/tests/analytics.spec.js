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

const MINERAL={LI:'Lithium',REE:'Rare earths',GRA:'Graphite',CO:'Cobalt',NI:'Nickel'};
const STAGE={exploration:'Exploration',mining:'Mining',beneficiation:'Beneficiation',extraction_refining:'Extraction / refining',materials:'Materials',recycling:'Recycling'};

test('gap opportunities open their evidence in place and paginate',async({page,request})=>{
 const d=await (await request.get('/gaps/candidates?limit=30')).json();
 await page.goto('/?page=gaps');
 await expect(page.getByRole('heading',{name:"Where is India's research ahead of its patents?",exact:true})).toBeVisible();
 await expect(page.getByRole('table',{name:'Research papers and patents by mineral and stage'})).toBeVisible();
 await expect(page.getByText('Choose an organisation to begin',{exact:true})).toBeVisible();
 expect(await page.locator('.comparison-matrix tbody button').count()).toBe(30);
 // Every box states its status in words, not only by colour.
 await expect(page.locator('.comparison-matrix .gap-cell-status')).toHaveCount(30);
 if(!d.candidates.length){await expect(page.getByText(d.reason,{exact:true})).toBeVisible();return;}
 await expect(page.locator('.opportunity')).toHaveCount(Math.min(3,d.candidates.length));
 const candidate=d.candidates[0];
 await page.getByRole('button',{name:`See the papers and patents for ${MINERAL[candidate.mineral]} · ${STAGE[candidate.stage]}`,exact:true}).click();
 await expect(page).toHaveURL(new RegExp('cellMineral='+candidate.mineral));
 // Evidence opens inside the card that was clicked, not at the bottom of the page.
 const evidence=page.locator('.opportunity').first().getByRole('region',{name:'Selected cell evidence',exact:true});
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

test('a map box opens its evidence right under the map and can be closed',async({page,request})=>{
 const d=await (await request.get('/gaps/candidates?limit=30')).json();
 test.skip(!d.effective_months.length,'no comparable months in this data');
 const top=new Set(d.candidates.slice(0,3).map(c=>c.mineral+c.stage));
 const cell=d.cells.find(c=>!top.has(c.mineral+c.stage));
 await page.goto('/?page=gaps');
 await page.getByRole('button',{name:new RegExp(`^${MINERAL[cell.mineral]}, ${STAGE[cell.stage].replace('/','\\/')}:`)}).click();
 const map=page.locator('#gap-map');
 await expect(map.getByRole('region',{name:'Selected cell evidence',exact:true})).toBeVisible();
 await expect(page.getByRole('heading',{name:`Papers and patents: ${MINERAL[cell.mineral]} · ${STAGE[cell.stage]}`,exact:true})).toBeFocused();
 await map.getByRole('button',{name:'Close',exact:true}).click();
 await expect(page).not.toHaveURL(/cellMineral=/);
 await expect(map.getByRole('region',{name:'Selected cell evidence',exact:true})).toHaveCount(0);
});

test('analytics pages fit mobile and allow keyboard operation',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 for(const target of ['trends','gaps']){
  await page.goto('/?page='+target);
  if(target==='gaps')await page.getByText('Change dates, mineral or stage',{exact:true}).click();
  await expect(page.getByRole('button',{name:'Apply analysis filters',exact:true})).toBeVisible();
  await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await page.getByRole('button',{name:'Apply analysis filters',exact:true}).focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('main [aria-busy="true"]')).toHaveCount(0);
 }
 await page.screenshot({path:'../data/verification/provisional-gaps-mobile.png',fullPage:true});
});
