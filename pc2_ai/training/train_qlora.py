"""
Validated QLoRA Fine-Tuning Pipeline (Transformers + PEFT + TRL) & Ollama Modelfile Export.

Note: Do NOT train directly on Ollama GGUF files. Use original Hugging Face Qwen weights
(e.g. Qwen/Qwen2.5-1.5B-Instruct or Qwen/Qwen3-4B) on a CUDA GPU, export merged/adapter GGUF,
and register via `ollama create tarrifiq-qwen -f Modelfile`.
"""

import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DATASET_DIR = ROOT_DIR / "pc2_ai" / "training" / "datasets"
OUTPUT_DIR = ROOT_DIR / "pc2_ai" / "training" / "checkpoints"


def check_training_readiness(base_model: str = "Qwen/Qwen2.5-1.5B-Instruct") -> dict:
    has_cuda = False
    try:
        import torch
        has_cuda = torch.cuda.is_available()
    except Exception:
        has_cuda = False
    missing_pkgs = []
    for pkg in ("torch", "transformers", "peft", "trl", "bitsandbytes"):
        try:
            __import__(pkg)
        except Exception:
            missing_pkgs.append(pkg)

    return {
        "base_model": base_model,
        "cuda_available": has_cuda,
        "missing_packages": missing_pkgs,
        "dataset_ready": (DATASET_DIR / "train.jsonl").exists(),
        "status": "READY" if (has_cuda and not missing_pkgs) else "PENDING_EXECUTION_NO_CUDA_GPU_OR_QLORA_DEPS",
    }


def write_ollama_modelfile(base_ollama_model: str = "qwen2.5:1.5b") -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    modelfile = OUTPUT_DIR / "Modelfile.tarrifiq"
    modelfile.write_text(
        f"FROM {base_ollama_model}\n"
        "PARAMETER temperature 0.1\n"
        "PARAMETER num_ctx 8192\n"
        'SYSTEM """You are TarrifIQ AI. Never invent tariff rates, RVC percentages, or legal citations. '
        'Always defer compliance calculations to PC1 deterministic tools."""\n',
        encoding="utf-8",
    )
    return modelfile


def run_qlora_training(base_model: str = "Qwen/Qwen2.5-1.5B-Instruct") -> dict:
    readiness = check_training_readiness(base_model)
    modelfile = write_ollama_modelfile()
    if readiness["status"] != "READY":
        report = {
            **readiness,
            "modelfile_path": str(modelfile),
            "note": "Training skipped cleanly because CUDA GPU or PEFT/TRL/bitsandbytes is unavailable on this host. Zero synthetic metrics recorded.",
        }
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "finetune_status.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report

    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16)
    tok = AutoTokenizer.from_pretrained(base_model)
    model = AutoModelForCausalLM.from_pretrained(base_model, quantization_config=bnb, device_map="auto")
    ds = load_dataset("json", data_files={"train": str(DATASET_DIR / "train.jsonl"), "validation": str(DATASET_DIR / "val.jsonl")})

    peft_cfg = LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM")
    args = SFTConfig(
        output_dir=str(OUTPUT_DIR / "qwen_tarrifiq_lora"),
        per_device_train_batch_size=2,
        num_train_epochs=2,
        learning_rate=2e-4,
        logging_steps=5,
        save_strategy="epoch",
    )
    trainer = SFTTrainer(model=model, args=args, train_dataset=ds["train"], eval_dataset=ds["validation"], peft_config=peft_cfg, processing_class=tok)
    train_out = trainer.train()
    trainer.save_model(str(OUTPUT_DIR / "qwen_tarrifiq_lora"))
    return {"status": "COMPLETED", "metrics": train_out.metrics, "modelfile": str(modelfile)}


if __name__ == "__main__":
    print(json.dumps(run_qlora_training(), indent=2))
