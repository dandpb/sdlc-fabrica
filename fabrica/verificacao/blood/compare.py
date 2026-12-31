import json
import random
import statistics
import subprocess
import time

from test_modelo_fluxo import PERMITIDAS, Modelo, sequencia

assert __debug__
phase = {
    name: i
    for i, name in enumerate(
        ("triagem", "construcao", "verificacao", "pronta", "entregue", "fechada")
    )
}
rng = random.Random(3012)
actions = sorted(set.union(*PERMITIDAS.values()) | {"mudar", "adulterar", "adulterar2"})
prefix = ["planejar", "candidatar", "ok1", "ok2", "politicas", "aprovar"]
cases = [sequencia(i) for i in range(1024)]
cases += [prefix + [a, "prontidao", "entregar", "fechar"] for a in actions]
cases += [prefix + rng.choices(actions, k=40) for _ in range(1024)]
wire = json.dumps(cases, separators=(",", ":")).encode()


def python():
    codes = []
    start = time.perf_counter_ns()
    for case in cases:
        m = Modelo()
        for a in case:
            status = m.aplicar(a)
            codes.append(phase[m.fase] * 10 + status)
    return codes, (time.perf_counter_ns() - start) / 1e6


def native():
    raw = subprocess.check_output(["./model"], input=wire, timeout=20)
    codes = json.loads(raw)
    ns = codes.pop()
    return codes, ns / 1e6


ref = python()[0]
samples = {"python": [], "blood": []}
for i in range(-1, 12):
    for name in ("python", "blood") if i % 2 == 0 else ("blood", "python"):
        out, ms = (python if name == "python" else native)()
        if out != ref:
            assert len(out) == len(ref)
            j = next(i for i, (a, b) in enumerate(zip(ref, out)) if a != b)
            for case in cases:
                if j < len(case):
                    raise ValueError(case[: j + 1])
                j -= len(case)
        if i >= 0:
            samples[name].append(ms)
print(
    json.dumps(
        {
            "traces": len(cases),
            "steps": len(ref),
            "median_ms": {k: statistics.median(v) for k, v in samples.items()},
            "ms": samples,
        },
        indent=2,
    )
)
