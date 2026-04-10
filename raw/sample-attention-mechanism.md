# Attention Mechanism in Transformers

The attention mechanism is the core innovation behind transformer models. Introduced in the paper "Attention Is All You Need" (Vaswani et al., 2017), it allows models to weigh the importance of different parts of the input sequence when producing each output token.

## How it works

Given a sequence of input tokens, attention computes three vectors for each token:
- **Query (Q):** What this token is looking for
- **Key (K):** What this token offers to others
- **Value (V):** The actual content to aggregate

The attention score between a query and all keys is computed as:

```
Attention(Q, K, V) = softmax(QK^T / sqrt(d_k)) * V
```

Where `d_k` is the dimension of the key vectors — dividing by its square root prevents vanishing gradients with large dimensions.

## Multi-head attention

Instead of running a single attention operation, transformers run `h` parallel attention heads, each learning to attend to different aspects of the sequence. The outputs are concatenated and linearly projected:

```
MultiHead(Q, K, V) = Concat(head_1, ..., head_h) W^O
```

This lets the model simultaneously attend to information from different representation subspaces at different positions.

## Self-attention vs cross-attention

- **Self-attention:** Q, K, V all come from the same sequence (used in both encoder and decoder)
- **Cross-attention:** Q comes from the decoder, K and V come from the encoder output (bridges encoder to decoder)

## Why it matters

Before transformers, sequence models (RNNs, LSTMs) struggled with long-range dependencies because information had to pass through many sequential steps. Attention provides a direct, learnable path between any two positions in the sequence — O(1) steps regardless of distance.

## Computational complexity

- Time: O(n² · d) per layer — quadratic in sequence length n
- This is the main bottleneck for processing very long sequences

## Key variants

- **Sparse attention** (Longformer, BigBird): attend to a subset of positions to reduce O(n²) cost
- **Linear attention** (Performers): approximate the softmax with kernel methods for O(n) complexity
- **Flash Attention**: IO-aware exact attention that is significantly faster in practice

## Source
Vaswani et al., "Attention Is All You Need", NeurIPS 2017. https://arxiv.org/abs/1706.03762
