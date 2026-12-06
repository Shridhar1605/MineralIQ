"""Probe whether the upstream XSum VQ decoder exports to ONNX on the current host."""
import argparse
import pathlib
import sys
import torch
from omegaconf import OmegaConf

parser = argparse.ArgumentParser()
parser.add_argument('--upstream', required=True)
parser.add_argument('--checkpoints', required=True)
parser.add_argument('--output', required=True)
args = parser.parse_args()
sys.path.insert(0, str(pathlib.Path(args.upstream).resolve()))
from tokenization.vqvae_tokenizer import VQVAETokenizer
cfg = OmegaConf.load(pathlib.Path(args.upstream) / 'config/eval/xsum.yaml')
cfg.tokenizer.vqvae.checkpoint_path = str(pathlib.Path(args.checkpoints) / 'tokenizer.pt')
tokenizer = VQVAETokenizer.from_config(cfg.tokenizer)
decoder = tokenizer.vqvae.decoder.eval()
torch.onnx.export(decoder, (torch.zeros(1, 48, 384),), args.output,
                  input_names=['embeddings'], output_names=['logits'], opset_version=17,
                  dynamo=False, external_data=True)
print('Decoder exported:', args.output)
import numpy as np
import onnxruntime as ort
sample = torch.linspace(-1, 1, 48 * 384).reshape(1, 48, 384)
with torch.no_grad():
    reference = decoder(sample).numpy()
converted = ort.InferenceSession(args.output, providers=['CPUExecutionProvider']).run(None, {'embeddings': sample.numpy()})[0]
error = float(np.max(np.abs(reference - converted)))
print('Decoder maximum absolute error:', error)
if not np.allclose(reference, converted, atol=1e-4, rtol=1e-4):
    raise RuntimeError('Decoder parity failed')
