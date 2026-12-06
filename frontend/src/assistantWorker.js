// The worker owns model execution; no conversation or inference is sent to a server.
import { env, pipeline, TextStreamer } from '@huggingface/transformers';

const MODELS = {
  gpu: { id: 'HuggingFaceTB/SmolLM2-360M-Instruct', revision: 'a10cc1512eabd3dde888204e902eca88bddb4951' },
  cpu: { id: 'HuggingFaceTB/SmolLM2-360M-Instruct', revision: 'a10cc1512eabd3dde888204e902eca88bddb4951' },
};
let generator, mode;
env.allowLocalModels = false;
env.backends.onnx.wasm.wasmPaths = '/wasm/';

async function generate(messages, maxNewTokens, stream = false) {
  // Use the model's tokenizer to fit both input and output within the budget.
  const tokenizer = generator.tokenizer;
  const budget = (mode === 'gpu' ? 2048 : 1024) - maxNewTokens;
  const bounded = messages.map(message => ({ ...message }));
  while (tokenizer.apply_chat_template(bounded, { tokenize: true, return_tensor: false, add_generation_prompt: true })[0].length > budget) {
    const evidence = bounded.find(message => message.role === 'user' && message.content.length > 500);
    if (evidence) evidence.content = evidence.content.slice(0, Math.floor(evidence.content.length * 0.8));
    else if (bounded.length > 2) bounded.splice(1, 1);
    else throw new Error('The question is too long. Please shorten it.');
  }
  let streamer;
  if (stream) streamer = new TextStreamer(tokenizer, { skip_prompt: true, skip_special_tokens: true,
    callback_function: text => self.postMessage({ type: 'token', text }) });
  const result = await generator(bounded, { max_new_tokens: maxNewTokens, do_sample: false, ...(streamer ? { streamer } : {}) });
  const generated = result[0].generated_text;
  return typeof generated === 'string' ? generated : generated.at(-1)?.content || '';
}
self.onmessage = async ({ data }) => {
  try {
    if (data.type === 'load') {
      mode = data.mode;
      const spec = MODELS[mode];
      generator = await pipeline('text-generation', spec.id, {
        revision: spec.revision, device: mode === 'gpu' ? 'webgpu' : 'wasm', dtype: data.dtype,
        progress_callback: progress => self.postMessage({ type: 'progress', progress }),
      });
      await generate([{ role: 'user', content: 'Say hello.' }], 4);
      self.postMessage({ type: 'ready' });
    } else if (data.type === 'plan') {
      const reply = await generate(data.messages, 120);
      self.postMessage({ type: 'plan', id: data.id, text: reply });
    } else if (data.type === 'answer') {
      const reply = await generate(data.messages, mode === 'gpu' ? 256 : 128, true);
      self.postMessage({ type: 'answer', id: data.id, text: reply });
    }
  } catch (error) {
    self.postMessage({ type: 'error', id: data.id, message: String(error?.message || error) });
  }
};
