import json
import re


def sft_resume_checkpoint(output_dir, requested, world_size):
    if requested != "latest":
        return requested
    rng = ["rng_state.pth"] if world_size == 1 else [f"rng_state_{rank}.pth" for rank in range(world_size)]
    required = ["optimizer.pt", "scheduler.pt", *rng]
    model_files = ("adapter_model.safetensors", "adapter_model.bin", "model.safetensors", "pytorch_model.bin")
    candidates = []
    for path in output_dir.glob("checkpoint-*"):
        if (match := re.fullmatch(r"checkpoint-(\d+)", path.name)) and path.is_dir():
            candidates.append((int(match[1]), path))
    for step, path in sorted(candidates, reverse=True):
        def nonempty(name):
            artifact = path / name
            return artifact.is_file() and artifact.stat().st_size > 0

        try:
            state = json.loads((path / "trainer_state.json").read_text())
            if state.get("global_step") != step:
                continue
            if all(map(nonempty, required)) and any(map(nonempty, model_files)):
                return str(path)
        except (FileNotFoundError, json.JSONDecodeError):
            continue
    return None
