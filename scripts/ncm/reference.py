"""Reproduce the pinned XSum release on CPU. Run only with trusted upstream checkpoints."""
import argparse
import json
import pathlib
import sys
import time

import torch
from omegaconf import OmegaConf

parser = argparse.ArgumentParser()
parser.add_argument('--upstream', required=True)
parser.add_argument('--checkpoints', required=True)
parser.add_argument('--text', default='Lithium batteries can be recycled to recover lithium and reduce mining demand.')
args = parser.parse_args()
sys.path.insert(0, str(pathlib.Path(args.upstream).resolve()))
from models.next_concept import NextConceptTransformer
from tokenization.vqvae_tokenizer import VQVAETokenizer
from transformers import AutoTokenizer

cfg = OmegaConf.load(pathlib.Path(args.upstream) / 'config/eval/xsum.yaml')
root = pathlib.Path(args.checkpoints)
cfg.tokenizer.vqvae.checkpoint_path = str(root / 'tokenizer.pt')
tokenizer = VQVAETokenizer.from_config(cfg.tokenizer)
net = NextConceptTransformer(vqvae_local=tokenizer.vqvae, config=cfg.model)
checkpoint = torch.load(root / 'generator.pt', map_location='cpu', weights_only=False)
net.load_state_dict(checkpoint['model'], strict=True)
net.eval(); tokenizer.vqvae.eval()
text_tokenizer = AutoTokenizer.from_pretrained('gpt2')
ids = text_tokenizer(args.text)['input_ids'][:cfg.model.prefix_len]
ids = (ids + [tokenizer.pre_tokenizer.pad_token_id] * cfg.model.prefix_len)[:cfg.model.prefix_len]
torch.manual_seed(0)
start = time.perf_counter()
with torch.no_grad():
    generated = net.generate(None, torch.tensor([ids]), temperature=cfg.generation.temperature,
                             top_k=cfg.generation.top_k, top_p=cfg.generation.top_p,
                             cfg_scale=cfg.generation.cfg_scale, cfg_null_eos=tokenizer.pre_tokenizer.eos_token_id)
    _, levels = tokenizer.vqvae.vq.idx_to_zhats(generated, return_zlevels=True)
    logits = tokenizer.vqvae.decoder(levels[-1]).double()
    # Reference eval_shard.py uses sequential frequency/adjacency penalties.
    batch, length, vocab = logits.shape
    allowance = checkpoint['inference']['token_unigram'][:vocab].double() * length
    count = torch.zeros(batch, vocab, dtype=torch.float64)
    selected = []
    alpha, window, decay = (float(x) for x in cfg.generation.adjacency_penalty.split(','))
    for i in range(length):
        scores = logits[:, i, :].clone()
        scores -= cfg.generation.frequency_penalty * (count - allowance).clamp_min(0)
        scores += cfg.generation.frequency_deficit * ((length-i)/length) * (allowance-count).clamp_min(0)
        for j, token in enumerate(reversed(selected[-int(window):])):
            scores.scatter_add_(1, token[:, None], torch.full((batch, 1), -alpha * decay**j, dtype=torch.float64))
        token = scores.argmax(-1); selected.append(token)
        count.scatter_add_(1, token[:, None], torch.ones(batch, 1, dtype=torch.float64))
    tokens = torch.stack(selected, dim=1)[0].tolist()
    eos, pad = tokenizer.pre_tokenizer.eos_token_id, tokenizer.pre_tokenizer.pad_token_id
    if eos in tokens: tokens = tokens[:tokens.index(eos)]
    output = tokenizer.pre_tokenizer.decode([x for x in tokens if x not in (eos, pad)], skip_special_tokens=True)
print(json.dumps({'text': args.text, 'output': output, 'seconds': round(time.perf_counter()-start, 3), 'token_ids': tokens}))
