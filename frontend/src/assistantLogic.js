const MINERALS = [['LI', /\blithium\b/i], ['REE', /\brare earths?\b/i], ['GRA', /\bgraphite\b/i], ['CO', /\bcobalt\b/i], ['NI', /\bnickel\b/i]];
const STAGES = [['exploration', /\bexploration\b/i], ['mining', /\bmining\b/i], ['beneficiation', /\bbeneficiation\b/i], ['extraction_refining', /\b(extraction|refining)\b/i], ['materials', /\bmaterials?\b/i], ['recycling', /\brecycl\w*\b/i]];
export const OPERATIONS = ['search', 'record', 'organisation', 'trends', 'gaps', 'coverage'];
export function contextFromPage(params) {
  return { mineral: params.get('analysisMineral') || params.get('mineral') || undefined,
    stage: params.get('analysisStage') || params.get('stage') || undefined,
    record_id: params.get('record') || undefined, organisation: params.get('organisation') || undefined,
    start: params.get('analysisStart') || undefined, end: params.get('analysisEnd') || undefined };
}
export function makePlan(question, pageContext, operation) {
  const text = question.trim();
  const mineral = MINERALS.find(([, pattern]) => pattern.test(text))?.[0] || pageContext.mineral;
  const stage = STAGES.find(([, pattern]) => pattern.test(text))?.[0] || pageContext.stage;
  const years = [...text.matchAll(/\b(20\d{2})\b/g)].map(match => match[1]);
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' });
  const yearEnd = years.length ? `${years.at(-1)}-12-31` : '';
  const chosen = operation || (/\b(trend|growth|monthly)\b/i.test(text) ? 'trends' : /\b(gaps?|opportunit\w*)\b/i.test(text) ? 'gaps' : /\bcoverage\b/i.test(text) ? 'coverage' : /^(what about|how about|and\b|those\b|them\b)/i.test(text) && pageContext.operation ? pageContext.operation : pageContext.record_id && /\b(this|record|it|abstract)\b/i.test(text) ? 'record' : pageContext.organisation && /\b(this organisation|this organization|their)\b/i.test(text) ? 'organisation' : 'search');
  const stop = /\b(show|find|search|for|what|which|are|the|a|an|of|in|about|please|tell|me|patents?|records?|research|and|with|related|recent|on|is|do|you|know|more)\b/gi;
  const query = text.replace(stop, ' ').replace(/[^\w\s-]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 300);
  return { operation: chosen, query, ...(mineral && { mineral }), ...(stage && { stage }),
    ...(pageContext.record_id && { record_id: pageContext.record_id }), ...(pageContext.organisation && { organisation: pageContext.organisation }),
    ...(years.length ? { start: `${years[0]}-01-01`, end: yearEnd > today ? today : yearEnd } : { ...(pageContext.start && { start: pageContext.start }), ...(pageContext.end && { end: pageContext.end }) }) };
}
export function validatePlan(value) {
  if (!value || typeof value !== 'object' || !OPERATIONS.includes(value.operation)) return null;
  const keys = ['operation', 'query', 'record_id', 'organisation', 'mineral', 'stage', 'kind', 'start', 'end', 'relevance'];
  if (Object.keys(value).some(key => !keys.includes(key))) return null;
  if (Object.entries(value).some(([, val]) => typeof val !== 'string')) return null;
  if (value.mineral && !MINERALS.some(([id]) => id === value.mineral)) return null;
  if (value.stage && !STAGES.some(([id]) => id === value.stage)) return null;
  if (value.kind && !['patent', 'publication', 'rd'].includes(value.kind)) return null;
  if (value.relevance && !['in_scope', 'include_uncertain'].includes(value.relevance)) return null;
  if ([value.start, value.end].some(v => v && !/^\d{4}-\d{2}-\d{2}$/.test(v))) return null;
  if (value.operation === 'record' && !value.record_id || value.operation === 'organisation' && !value.organisation) return null;
  return value;
}
export function parseModelPlan(text) {
  try { return validatePlan(JSON.parse(text.match(/\{[\s\S]*\}/)?.[0] || '')); } catch { return null; }
}
