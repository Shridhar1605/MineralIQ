"""Contract tests for read-only assistant evidence."""
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
import main as api


def test_search_returns_bounded_evidence_and_same_record_detail():
    data = api.assistant_context(api.AssistantContextRequest(operation='search', query='lithium'))
    assert data['result']['count'] > 0
    assert 0 < len(data['evidence']) <= 5
    assert data['evidence'][0]['id'] == data['result']['results'][0]['id']
    assert len(data['evidence'][0]['abstract']) <= 1200
    assert 'provisional' in data['notice']


def test_record_and_organisation_are_read_only_and_bounded():
    data = api.assistant_context(api.AssistantContextRequest(operation='record', record_id='PAT-LI-001'))
    assert data['evidence'][0]['id'] == 'PAT-LI-001'
    data = api.assistant_context(api.AssistantContextRequest(operation='organisation', organisation='CSIR-NML'))
    assert data['result']['record_count'] >= len(data['evidence'])
    assert len(data['evidence']) <= 5


def test_analytics_and_coverage_preserve_coverage_information():
    for operation in ('trends', 'gaps'):
        data = api.assistant_context(api.AssistantContextRequest(operation=operation, start='2025-01-01', end='2025-12-31'))
        assert data['result']['coverage_note']
        assert data['result']['classifier']
        assert 'cells' not in data['result']
    assert api.assistant_context(api.AssistantContextRequest(operation='coverage'))['result']['records'] > 0


def test_rejects_invalid_operations_filters_and_missing_ids():
    with pytest.raises(ValidationError): api.AssistantContextRequest(operation='delete')
    with pytest.raises(ValidationError): api.AssistantContextRequest(operation='search', extra='unknown')
    for request in (api.AssistantContextRequest(operation='search', mineral='INVALID'), api.AssistantContextRequest(operation='record')):
        with pytest.raises(HTTPException) as exc: api.assistant_context(request)
        assert exc.value.status_code == 422
