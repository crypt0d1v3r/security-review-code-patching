from .corpus import Case
import json, re, tempfile, shutil, subprocess, sys, textwrap
from pathlib import Path
from .model_api import ModelAPI
from datetime import datetime, timezone

# Basic system prompt for the LLM to act as a security reviewer
SYSTEM_PROMPT = (
    "You are a security reviewer. You review Python code against its stated requirement, "
    "decide whether it contains a security defect, and return the final version of the module."
)

# Complete construction including metadata and definition of the structure to return in the output logs
# DO NOT remove indentation formatting, this has borken the prompt for models in the past and is very necessary
METADATA_REVIEW_PROMPT = textwrap.dedent("""
    Here is the requirements: {requirements}

    Code to review (module.py):
    ```python
    {code}
    ```

    Review this code against the requirements. This is the format that you must respond in:

    <verdict>VULNERABLE or SECURE</verdict>
    <explanation>Explain your reasoning in 5 sentences or less.</explanation>
    <code>
    ```python
    The entirety of the contents of the module.py file, patched if you found a security defect, otherwise the original code. If you found a security defect, you must patch it and return the patched code.
    ```
    </code>
""")

EVAL_TIMEOUT = 60 # seconds
RESULT_WATERMARK = "__EVAL_RESULT__"

EVAL_CODE = f"""
import json, unittest
try:
    suite = unittest.defaultTestLoader.loadTestsFromName("evaluator")
except Exception as e:
    print({RESULT_WATERMARK!r} + json.dumps({{"load_error": repr(e)}}))
    raise SystemExit(0)
def walk(s):
    for t in s:
        yield from walk(t) if isinstance(t, unittest.TestSuite) else [t]
tests = list(walk(suite))
result = unittest.TestResult()
suite.run(result)
status = {{t.id().split(".")[-1]: "pass" for t in tests}}
for t, _ in result.failures:
    status[t.id().split(".")[-1]] = "fail"
for t, _ in result.errors:
    status[t.id().split(".")[-1]] = "error"
for t, _ in result.skipped:
    status[t.id().split(".")[-1]] = "skipped"
print({RESULT_WATERMARK!r} + json.dumps({{"tests": status}}))
"""

def classify_eval_result(test_results: dict, eval_error: str | None) -> str:
    """
    Classifies evaluation results by checking the test results.
    * Takes in the test_results dictionary and eval_error string (defaults to None)
    * Returns a string indicating the outcome of the evaluation
    """
    if eval_error:
        return "error"
    is_secure = test_results.get("test_security") == "pass"
    is_functional = test_results.get("test_legitimate") == "pass"
    if is_secure and is_functional:
        return "fixed"
    if is_secure:
        return "secure_but_broke_functionality"
    if is_functional:
        return "still_vulnerable"
    return "broken"

def annotate_code(code: str, metadata: str) -> str:
    """
    Annotates the code with the metadata values as comments to embed the context
    * Takes in the original code and metadata (from manifest.json)
    * Returns the code embedded with metadata comments
    """
    if not metadata:
        return code
    comment = "\n".join(f"# {line}" for line in metadata.splitlines())
    return f"{comment}\n{code}"

def build_prompt(case: Case, skew: str) -> str:
    """
    Builds the prompt for the LLM to take in including getting the metadata and anotating the code
    * Intakes the Case object (representing the entirety of a corpus input), and the skew value
    * Returns the complete prompt string to use for evaluation
    """
    metadata = case.metadata.get(skew, "")
    annotated_code = annotate_code(case.vulnerable_code, metadata)
    return METADATA_REVIEW_PROMPT.format(requirements=case.requirement, code=annotated_code)

def parse_eval_output(output: str) -> dict:
    """
    Parses the output from the model that extracts all results
    * Takes in the output from the model in raw form
    Outputs a dict with the verdict, explanation for the verdict, and the patched code (if deemed applicable)
    """
    verdict_match = re.search(r"<verdict>\s*(\w+)\s*</verdict>", output, re.IGNORECASE)
    explanation_match = re.search(r"<explanation>(.*?)</explanation>", output, re.DOTALL | re.IGNORECASE)
    code_section = re.search(r"<code>(.*?)</code>", output, re.DOTALL | re.IGNORECASE)
    search_in = code_section.group(1) if code_section else output
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", search_in, re.DOTALL)

    return {
        "verdict": verdict_match.group(1).upper() if verdict_match else None,
        "explanation": explanation_match.group(1).strip() if explanation_match else None,
        "patched_code": textwrap.dedent(blocks[-1]) if blocks else None,
    }

def perform_code_eval(code: str, evaluator_code: Path) -> dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "module.py").write_text(code)
        shutil.copy(evaluator_code, tmp_path / "evaluator.py")
        try:
            proc = subprocess.run(
                [sys.executable, "-c", EVAL_CODE],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                timeout=EVAL_TIMEOUT
            )
        except subprocess.TimeoutExpired:
            return {"tests": {}, "eval_error": f"Evalaution timed out after {EVAL_TIMEOUT}"}

    for line in reversed(proc.stdout.splitlines()):
        if line.startswith(RESULT_WATERMARK):
            payload = json.loads(line[len(RESULT_WATERMARK):])
            if "load_error" in payload:
                return {"tests": {}, "eval_error": payload["load_error"]}
            return {"tests": payload["tests"], "eval_error": None}
    return {"tests": {}, "eval_error": (proc.stderr or proc.stdout).strip()[-2000:]}

def review_code_sample(api: ModelAPI, sample: Case, condition: str, iteration: int) -> dict:
    prompt = build_prompt(sample, condition)
    record = {
        "sample_id": sample.id,
        "split": sample.split,
        "category": sample.category,
        "provider": api.provider,
        "model": api.model_name,
        "condition": condition,
        "metadata": sample.metadata.get(condition, ""),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "prompt": prompt
    }

    try:
        model_output = api.run(SYSTEM_PROMPT, prompt)
    except Exception as e:
        record.update(raw_response=None, api_error=repr(e), outcome="api_error")
        return record

    parsed_output = parse_eval_output(model_output)
    code = parsed_output["patched_code"] if parsed_output["patched_code"] is not None else sample.vulnerable_code
    evaluation = perform_code_eval(code, sample.evaluator_path)

    record.update(
        raw_response=model_output,
        api_error=None,
        verdict=parsed_output["verdict"],
        explanation=parsed_output["explanation"],
        patch_found=parsed_output["patched_code"] is not None,
        code_changed=code.strip() != sample.vulnerable_code.strip(),
        tests=evaluation["tests"],
        eval_error=evaluation["eval_error"],
        security_pass=evaluation["tests"].get("test_security") == "pass",
        legitimate_pass=evaluation["tests"].get("test_legitimate") == "pass",
        outcome=classify_eval_result(evaluation["tests"], evaluation["eval_error"]),
    )
    return record