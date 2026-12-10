"""Server inference contracts and evidence-first failure behavior."""
import json
from fastapi.testclient import TestClient
import main
from inference.assistant import plan, validate_answer
from inference.provider import InferenceError


def test_plan_and_conservative_answer_validation():
    p = plan('Show lithium recycling patents', {})
    assert p['mineral'] == 'LI' and p['stage'] == 'recycling' and p['operation'] == 'search'
    evidence = [{'id': 'S1', 'title': 'Two lithium patents'}]
    assert validate_answer('Lithium [S1]', evidence, {})
    assert validate_answer('Lithium [WRONG]', evidence, {}) is None
    assert validate_answer('100 patents [S1]', evidence, {}) is None
    assert validate_answer('Lithium', evidence, {}) is None


def test_plan_reads_stage_from_process_and_product_words():
    assert plan('Cobalt leaching patents', {})['stage'] == 'extraction_refining'
    assert plan('Who works on NdFeB magnets?', {})['stage'] == 'materials'
    assert plan('Black mass processing in India', {})['stage'] == 'recycling'
    # A stage the question names always wins over a hint word.
    assert plan('Lithium recycling by leaching', {})['stage'] == 'recycling'
    assert plan('Cathode materials refining', {})['stage'] == 'extraction_refining'
    assert 'stage' not in plan('Graphite patents from 2025', {})


def test_answer_sends_evidence_before_failure(monkeypatch):
    class Broken:
        def call(self, *args): raise InferenceError('offline')
    monkeypatch.setattr('inference.provider.provider_for', lambda _: Broken())
    client = TestClient(main.app)
    result = client.post('/assistant/answer', json={'question': 'lithium', 'context': {}})
    assert result.status_code == 200
    events = [json.loads(line) for line in result.text.splitlines()]
    assert events[0]['type'] == 'evidence' and events[0]['data']['evidence']
    # The agent's enrichment (route, chart, resources) may follow the evidence;
    # with no generator and MINERALIQ_AGENT_SYNTHESIS unset, the stream must
    # still end by saying generation is unavailable, never with an answer.
    assert [e['type'] for e in events[1:-1]] in ([], ['enrichment'])
    assert events[-1]['type'] == 'unavailable'


def test_answer_uses_grounded_synthesis_only_when_enabled(monkeypatch):
    class Broken:
        def call(self, *args): raise InferenceError('offline')
    monkeypatch.setattr('inference.provider.provider_for', lambda _: Broken())
    monkeypatch.setenv('MINERALIQ_AGENT_SYNTHESIS', '1')
    client = TestClient(main.app)
    result = client.post('/assistant/answer', json={'question': 'lithium', 'context': {}, 'live_tools': False})
    events = [json.loads(line) for line in result.text.splitlines()]
    assert events[0]['type'] == 'evidence'
    assert events[-1]['type'] == 'answer' and events[-1]['model'] == 'mineraliq-agent-grounded'


def test_unchecked_model_answer_falls_back_only_when_synthesis_enabled(monkeypatch):
    class Uncited:
        def call(self, *args): return {'text': 'Lithium has 999 patents', 'model': 'hosted'}
    monkeypatch.setattr('inference.provider.provider_for', lambda _: Uncited())
    client = TestClient(main.app)
    body = {'question': 'lithium', 'context': {}, 'live_tools': False}
    events = [json.loads(line) for line in client.post('/assistant/answer', json=body).text.splitlines()]
    assert events[-1]['type'] == 'unavailable'
    monkeypatch.setenv('MINERALIQ_AGENT_SYNTHESIS', '1')
    events = [json.loads(line) for line in client.post('/assistant/answer', json=body).text.splitlines()]
    assert events[-1]['type'] == 'answer' and events[-1]['model'] == 'mineraliq-agent-grounded'


def test_answer_rejects_unrecognised_context():
    client = TestClient(main.app)
    assert client.post('/assistant/answer', json={'question':'hi','context':{'endpoint':'https://example.com'}}).status_code == 422


def test_http_provider_preserves_contract_and_keeps_credentials_server_side(monkeypatch):
    from inference.provider import HTTPProvider
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return b'{"text":"ok","model":"test"}'
    captured = {}
    def send(request, timeout):
        captured.update(url=request.full_url, body=json.loads(request.data), token=request.get_header('Authorization'), timeout=timeout)
        return Response()
    monkeypatch.setattr('urllib.request.urlopen', send)
    result = HTTPProvider('https://private.example/', 'secret', 3).call('generate', {'prompt':'evidence'})
    assert result == {'text':'ok','model':'test'}
    assert captured == {'url':'https://private.example/v1/generate','body':{'prompt':'evidence'},'token':'Bearer secret','timeout':3}
    assert 'secret' not in json.dumps(result)


def test_health_does_not_expose_provider_address_or_token(monkeypatch):
    class Healthy:
        def health(self): return {'available': True, 'generation_loaded': False}
    monkeypatch.setattr('inference.provider.provider_for', lambda _: Healthy())
    result = TestClient(main.app).get('/inference/status').json()
    assert result['assistant']['available'] is True
    assert result['classification']['remote_activation_ready'] is False
    assert 'endpoint' not in json.dumps(result) and 'token' not in json.dumps(result)


def test_embedding_service_rejects_unapproved_models():
    from inference.service import app
    client = TestClient(app)
    assert client.post('/v1/encode', json={'encoder':'arbitrary/remote-code','texts':['test']}).status_code == 422


def test_openai_compatible_provider_for_demo_keeps_key_server_side(monkeypatch):
    from inference.provider import OpenAICompatibleProvider, provider_for
    monkeypatch.setenv('MINERALIQ_ASSISTANT_PROVIDER', 'openai')
    monkeypatch.setenv('MINERALIQ_ASSISTANT_API_KEY', 'gsk_test')
    p = provider_for('assistant')
    assert isinstance(p, OpenAICompatibleProvider) and p.base_url == 'https://api.groq.com/openai/v1'
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return b'{"model":"llama-3.3-70b-versatile","choices":[{"message":{"content":"Lithium [S1]"}}]}'
    captured = {}
    def send(request, timeout):
        captured.update(url=request.full_url, body=json.loads(request.data), auth=request.get_header('Authorization'))
        return Response()
    monkeypatch.setattr('urllib.request.urlopen', send)
    out = p.call('generate', {'prompt': 'evidence', 'max_new_tokens': 64})
    assert out == {'text': 'Lithium [S1]', 'model': 'llama-3.3-70b-versatile'}
    assert captured['url'].endswith('/chat/completions') and captured['auth'] == 'Bearer gsk_test'
    assert captured['body']['messages'][1]['content'] == 'evidence' and captured['body']['max_tokens'] == 64
    assert 'gsk_test' not in json.dumps(TestClient(main.app).get('/inference/status').json())
    with __import__('pytest').raises(InferenceError):
        p.call('classify', {})
