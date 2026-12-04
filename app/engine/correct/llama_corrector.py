"""The language model itself, run inside the helper process (``--ai-worker``).

This is the only module that imports the model runtime (``llama_cpp``), the same rule as
``tesseract_engine.py`` for pytesseract. It reads one question per line on stdin and
answers on stdout, as JSON. Nothing is logged and nothing goes over a network: the helper
talks only to the program that started it, through its pipes.

The model never writes free text: a grammar limits its answer to one of the options it is
given (the OCR reading or real words from the word lists), and decoding is greedy, so the
same question always gets the same answer.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

EXIT_NO_PIPES = 40     # started without stdin/stdout
EXIT_LOAD_FAILED = 41  # runtime or model could not be loaded
EXIT_MISSING = 42      # runtime package or files missing
CONTEXT_TOKENS = 512
MAX_CONTEXT_CHARS = 1200
MAX_OPTIONS = 8
MAX_OPTION_CHARS = 48

SYSTEM = ("You correct OCR misreadings in Philippine government records written in English, "
          "Filipino (Tagalog) or Cebuano.")
ASK = ("In the text below, the word marked [[like this]] may have been misread by OCR. "
       "Which of these was most likely printed in the original document?\n"
       "Options: {options}\n\nText: {context}\n\nReply with one option exactly.")


def gbnf_literal(text: str) -> str:
    """A GBNF string literal."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def options_grammar(options: list[str]) -> str:
    """Grammar whose only sentences are the options."""
    return "root ::= " + " | ".join(gbnf_literal(o) for o in options)


def valid_job(job: Any) -> bool:
    """A well-formed question from the program."""
    if not isinstance(job, dict) or not isinstance(job.get("context"), str):
        return False
    options = job.get("options")
    return (isinstance(options, list) and 2 <= len(options) <= MAX_OPTIONS
            and all(isinstance(o, str) and 0 < len(o) <= MAX_OPTION_CHARS
                    and not any(ch.isspace() for ch in o) for o in options)
            and len(job["context"]) <= MAX_CONTEXT_CHARS)


def _load(runtime: Path, model: Path, threads: int):
    """Load the official llama.cpp CPU build from ``runtime`` and the model (memory-mapped).

    The CPU build has a variant per processor generation; ggml picks the best one the
    processor supports, so the same files run on old and new PCs.
    """
    os.environ["LLAMA_CPP_LIB_PATH"] = str(runtime)
    from llama_cpp import Llama, LlamaGrammar

    ggml = ctypes.CDLL(str(runtime / "ggml.dll"))
    ggml.ggml_backend_load_all_from_path.argtypes = [ctypes.c_char_p]
    ggml.ggml_backend_load_all_from_path.restype = None
    ggml.ggml_backend_load_all_from_path(str(runtime).encode())
    llm = Llama(model_path=str(model), n_ctx=CONTEXT_TOKENS, n_threads=threads,
                n_threads_batch=threads, n_batch=256, use_mmap=True, verbose=False)
    return llm, LlamaGrammar


def _answer(llm, grammar_class, context: str, options: list[str]) -> str:
    grammar = grammar_class.from_string(options_grammar(options), verbose=False)
    out = llm.create_chat_completion(
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": ASK.format(options=", ".join(options),
                                                         context=context)}],
        max_tokens=16, temperature=0.0, grammar=grammar)
    answer = out["choices"][0]["message"]["content"].strip()
    return answer if answer in options else options[0]


def _load_failed(out, exc: BaseException, code: str) -> None:
    """Say why loading failed: the exception's type for the program's log (no paths, no
    text), and the traceback on stderr for someone running the helper by hand (the program
    itself discards stderr)."""
    if sys.stderr is not None:
        traceback.print_exception(exc, file=sys.stderr)
    try:
        out.write(json.dumps({"ready": False, "code": code, "error": type(exc).__name__})
                  + "\n")
        out.flush()
    except (OSError, ValueError):
        pass


def serve(runtime: Path, model: Path, threads: int) -> int:
    """Helper process main loop. Returns the process exit code."""
    if sys.stdin is None or sys.stdout is None:
        return EXIT_NO_PIPES
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    out = sys.stdout
    if not (runtime / "ggml.dll").is_file() or not model.is_file():
        return EXIT_MISSING
    started = time.monotonic()
    try:
        llm, grammar_class = _load(runtime, model, threads)
    except ImportError as exc:
        _load_failed(out, exc, "model_missing")
        return EXIT_MISSING
    except Exception as exc:  # bad DLL, unsupported processor, damaged model file
        _load_failed(out, exc, "model_load_failed")
        return EXIT_LOAD_FAILED
    out.write(json.dumps({"ready": True, "load_s": round(time.monotonic() - started, 1)})
              + "\n")
    out.flush()
    for line in sys.stdin:
        try:
            job = json.loads(line)
        except ValueError:
            job = None
        if not valid_job(job):
            reply: dict[str, Any] = {"id": job.get("id") if isinstance(job, dict) else None,
                                     "error": "bad_request"}
        else:
            reply = {"id": job.get("id"),
                     "answer": _answer(llm, grammar_class, job["context"], job["options"])}
        out.write(json.dumps(reply, ensure_ascii=False) + "\n")
        out.flush()
    return 0
