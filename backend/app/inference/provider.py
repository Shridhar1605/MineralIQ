"""Server-only, configurable inference transport shared by local and remote services."""
import json
import os
import urllib.error
import urllib.request


class InferenceError(Exception):
    pass


class HTTPProvider:
    def __init__(self, endpoint, token='', timeout=90):
        self.endpoint = endpoint.rstrip('/')
        self.token = token
        self.timeout = timeout

    def health(self):
        request = urllib.request.Request(self.endpoint + '/health')
        try:
            with urllib.request.urlopen(request, timeout=min(self.timeout, 2)) as response:
                result = json.load(response)
            return {'available': result.get('status') == 'ok', 'generation_loaded': bool(result.get('generation_loaded'))}
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return {'available': False, 'generation_loaded': False}

    def call(self, operation, payload):
        if operation not in ('generate', 'classify', 'encode', 'zero-shot'):
            raise ValueError('Unsupported inference operation')
        headers = {'Content-Type': 'application/json'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        request = urllib.request.Request(self.endpoint + '/v1/' + operation,
                                         data=json.dumps(payload).encode(), headers=headers, method='POST')
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.load(response)
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            raise InferenceError('Inference service unavailable or timed out') from exc
        if not isinstance(data, dict):
            raise InferenceError('Inference service returned an invalid response')
        return data


def provider_for(kind):
    prefix = 'MINERALIQ_' + kind.upper()
    endpoint = os.getenv(prefix + '_ENDPOINT', os.getenv('MINERALIQ_INFERENCE_ENDPOINT', 'http://inference:8010'))
    return HTTPProvider(endpoint, os.getenv(prefix + '_TOKEN', os.getenv('MINERALIQ_INFERENCE_TOKEN', '')),
                        float(os.getenv(prefix + '_TIMEOUT', '90')))
