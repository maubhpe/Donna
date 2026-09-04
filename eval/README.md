# Donna eval harness

Local fixture suite. No phone-home. Live Ollama is Test Pending / Not Performed.

Run:

```
cd apps/api && python -m pytest tests/eval/test_eval_harness.py -q
```

Routes scored separately: extract, reason, draft, cite.
