"""Confirme a falha do mutante e o bloqueio pelo fluxo real."""

import os
import subprocess
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from test_modelo_fluxo import ModeloFluxoTest, executar

assert __debug__
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = Path("main.blood").read_text()
    assert source.count("s.policy = false") == 1
    (root / "main.blood").write_text(
        source.replace("s.policy = false", "s.policy = true")
    )
    (root / "package.blood").write_bytes(Path("package.blood").read_bytes())
    failure = subprocess.run(
        ["blood", "test", "--offline", "--engine", "native", "--seeds", "0:1"],
        cwd=root,
        env={**os.environ, "BLOOD_NO_VERDICT_CACHE": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = failure.stdout + failure.stderr
    assert (
        failure.returncode != 0 and "assert failed in" in output and "seed=0" in output
    ), output

case = ModeloFluxoTest()
try:
    case.setUp()
    with redirect_stdout(StringIO()):
        actual = case.iniciar("rechecagem")
        for op in (
            "planejar",
            "candidatar",
            "ok1",
            "ok2",
            "politicas",
            "aprovar",
            "ok1",
        ):
            case.assertEqual(executar(actual, op), 0)
        before = actual.arquivo.read_bytes()
        from test_modelo_fluxo import fluxo

        try:
            code = executar(actual, "aprovar")
        except fluxo.ErroFluxo:
            code = 2
        case.assertEqual(code, 2)
        case.assertEqual(actual.arquivo.read_bytes(), before)
        for op in ("politicas", "aprovar", "prontidao", "entregar"):
            case.assertEqual(executar(actual, op), 0)
finally:
    case.doCleanups()
print(
    "Mutante detectado na semente 0. Fluxo bloqueou e retomou após renovar políticas."
)
