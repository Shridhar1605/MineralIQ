import {test,expect} from '@playwright/test';

test('AI assessments are paginated and separate from human validation',async({page,request})=>{
 const response=await request.get('/quality/ai/status');
 test.skip(!response.ok(),'AI review migration is not deployed');
 const status=await response.json();test.skip(!status.run,'No frozen AI batch');
 await page.goto('/?page=quality');
 const panel=page.getByRole('region',{name:'AI assessment',exact:true});
 await expect(panel).toBeVisible();
 await expect(panel).toContainText('AI-generated assessments');
 await expect(page.getByRole('heading',{name:'Independent human validation',exact:true})).toBeVisible();
 await expect(panel.getByRole('combobox',{name:'Dataset purpose'})).toHaveValue('evaluation');
 await expect(panel.getByText('1–10 of 600',{exact:true})).toBeVisible();
 if(status.classifier){
  await panel.getByText('Classifier comparison and activation checks',{exact:true}).click();
  await expect(panel.getByRole('table',{name:'AI-reference agreement on the reserved sample'})).toBeVisible();
  await expect(panel).toContainText(status.classifier.report.eligible?'Candidate passed the activation checks.':'Candidate did not pass all activation checks');
  await expect(panel).toContainText('Active classifier: '+(status.active_classifier||'Keyword baseline'));
 }
 await panel.getByRole('button',{name:'Next assessments',exact:true}).click();
 await expect(panel.getByText('11–20 of 600',{exact:true})).toBeVisible();
 await panel.getByRole('combobox',{name:'AI review category'}).selectOption('organisation');
 await expect(panel.getByRole('heading',{name:'LG ENERGY SOLUTION, LTD.',exact:true})).toBeVisible();
 await expect(panel).toContainText('Canonical identity: LG Energy Solution, Ltd.');
 await panel.getByRole('combobox',{name:'AI review category'}).selectOption('link');
 await expect(panel).toContainText('Relationship support: not supported');
 await page.screenshot({path:'../data/verification/ai-review-page.png',fullPage:true});
});
