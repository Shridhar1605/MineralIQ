"""Deterministic request planning and conservative generated-answer checks."""
import json
import re
import datetime as dt
from zoneinfo import ZoneInfo

MINERALS = {'LI': r'\blithium\b', 'REE': r'\brare earths?\b', 'GRA': r'\bgraphite\b', 'CO': r'\bcobalt\b', 'NI': r'\bnickel\b'}
STAGES = {'exploration': r'\bexploration\b', 'mining': r'\bmining\b', 'beneficiation': r'\bbeneficiation\b', 'extraction_refining': r'\b(?:extraction|refining)\b', 'materials': r'\bmaterials?\b', 'recycling': r'\brecycl\w*\b'}
# Process and product words that imply a stage. Used only when the question
# names no stage itself, so "recycling by leaching" stays a recycling question.
STAGE_HINTS = {'recycling': r'\bblack[ -]mass\b',
               'extraction_refining': r'\b(?:leach\w*|bioleach\w*|hydrometallurg\w*|pyrometallurg\w*|solvent extraction)\b',
               'materials': r'\b(?:cathodes?|anodes?|magnets?|ndfeb|lfp|nmc|nca)\b'}


def plan(question, context):
    text = question.strip()
    context = {k: v for k, v in context.items() if v is not None and v != ''}
    op = context.pop('operation', None)
    if not op or op == 'auto':
        op = ('trends' if re.search(r'\b(trend|growth|monthly)\b', text, re.I) else
              'gaps' if re.search(r'\b(gaps?|opportunit\w*)\b', text, re.I) else
              'coverage' if re.search(r'\bcoverage\b', text, re.I) else
              'record' if context.get('record_id') and re.search(r'\b(this|record|it|abstract)\b', text, re.I) else
              'organisation' if context.get('organisation') and re.search(r'\b(this organisation|this organization|their)\b', text, re.I) else 'search')
    for key, mappings in [('mineral', [MINERALS]), ('stage', [STAGES, STAGE_HINTS])]:
        for mapping in mappings:
            match = next((value for value, pattern in mapping.items() if re.search(pattern, text, re.I)), None)
            if match:
                context[key] = match
                break
    years = re.findall(r'\b(20\d{2})\b', text)
    if years:
        today = dt.datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
        context['start'] = years[0] + '-01-01'
        context['end'] = min(years[-1] + '-12-31', today)
    query = re.sub(r'\b(show|find|search|for|what|which|are|the|a|an|of|in|about|please|tell|me|patents?|records?|research|and|with|related|recent|on|is|do|you|know|more)\b', ' ', text, flags=re.I)
    query = re.sub(r'[^\w\s-]', ' ', query)
    return {'operation': op, 'query': ' '.join(query.split())[:300], **context}


def validate_answer(text, evidence, result):
    if not isinstance(text, str) or not text.strip(): return None
    ids = {r.get('id') for r in evidence}
    citations = re.findall(r'\[([^\]]+)\]', text)
    if any(x not in ids for x in citations) or (evidence and not citations): return None
    # Reject numbers absent from supplied structured evidence, after stripping IDs.
    output = re.sub(r'\[[^\]]+\]', '', text)
    available = json.dumps({'evidence': evidence, 'result': result}, default=str).replace(',', '')
    for number in re.findall(r'(?<![\w])\d+(?:[.,]\d+)*(?:%?)', output):
        if number.replace(',', '').rstrip('%') not in available: return None
    return text.strip()
