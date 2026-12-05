"""U3: do the model ids answer under the login with a scrubbed environment? One tiny structured call each."""
import sys
from pathlib import Path
from taskfactory.llm.claude_cli import ModelLayer, cli_version

ml = ModelLayer(Path("work/u3/cassettes"), Path("work/u3/ledger.jsonl"), mode="record")
schema = {"type": "object", "properties": {"answer": {"type": "integer"}}, "required": ["answer"]}
print("cli", cli_version())
for model, effort in [("sonnet", None), ("claude-fable-5-2", "low")]:
    req = {"mode": "structured", "model": model, "effort": effort, "system": "Answer with JSON only.",
           "prompt": "What is 17 + 25?", "schema": schema}
    r = ml.call("u3", None, model.replace("/", "_"), 1, req)
    print(model, r.output, r.meta)
