import json
import shutil
import subprocess
from pathlib import Path

import pytest

RUN = Path(__file__).parents[1] / "src/rlebench2/agent_adapters/kinex/run.mjs"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required")
def test_gemini_vertex_fetch_rewrites_only_that_model():
    script = f"""
    const m = await import({json.dumps(RUN.as_uri())});
    const seen = [];
    const f = m.geminiVertexFetch(async (u, i) => {{ seen.push(i ? i.body : null); return new Response('{{}}'); }},
      'gemini-4-argon', {{ thinkingLevel: 'HIGH', autoToolMode: true }});
    const body = JSON.stringify({{ tools: [{{}}], toolConfig: {{ functionCallingConfig: {{ mode: 'VALIDATED' }} }},
      generationConfig: {{ thinkingConfig: {{ includeThoughts: true, thinkingBudget: -1 }} }} }});
    const base = 'https://aiplatform.googleapis.com/v1/projects/p/locations/global/publishers/google/models/';
    await f(base + 'gemini-4-argon:streamGenerateContent?alt=sse', {{ method: 'POST', body }});
    await f(base + 'gemini-3.8-flash:generateContent', {{ method: 'POST', body }});
    console.log(JSON.stringify(seen));
    """
    output = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    rewritten, untouched = json.loads(output.stdout)
    rewritten = json.loads(rewritten)
    assert rewritten["generationConfig"]["thinkingConfig"] == {"includeThoughts": True, "thinkingLevel": "HIGH"}
    assert "toolConfig" not in rewritten
    assert json.loads(untouched)["toolConfig"]["functionCallingConfig"]["mode"] == "VALIDATED"
