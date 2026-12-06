// Fail closed until verified NCM browser artifacts and an inference implementation exist.
self.onmessage = async ({ data }) => {
  try {
    if (data.type !== 'load') throw new Error('NCM is not loaded.');
    const response = await fetch('/models/ncm-xsum-v1/manifest.json', { cache: 'no-store' });
    if (!response.ok) throw new Error('NCM manifest unavailable.');
    const manifest = await response.json();
    if (!manifest.available) throw new Error(manifest.reason || 'NCM browser artifacts are unavailable.');
    throw new Error('NCM browser execution has not passed parity checks.');
  } catch (error) {
    self.postMessage({ type: 'error', id: data.id, code: 'ncm_unavailable', message: String(error.message || error) });
  }
};
