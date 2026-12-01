from pathlib import Path

from trl import SFTConfig, SFTTrainer

from sft_checkpoint import sft_resume_checkpoint
from training import load_training_data, lora_config, parser, training_options


def main():
    cli = parser("Supervised Lean migration fine-tuning.", learning_rate=2e-4, batch_size=1)
    cli.epilog = "Use --resume-from-checkpoint latest to resume from the newest complete DDP checkpoint, if any."
    cli.add_argument("--max-per-edit-signature", type=int, default=8,
                     help="Maximum training examples per set of edits; 0 disables the cap.")
    cli.add_argument("--keep-duplicate-pairs", action="store_true",
                     help="Keep repeated pairs in a pre-weighted SFT snapshot.")
    cli.add_argument("--weighted-extra-pairs", nargs="+", type=Path,
                     help="Append pre-weighted training pairs without changing the base split or signature cap.")
    cli.add_argument("--extra-window-jsonl", nargs="+", type=Path,
                     help="Append audited, pre-rendered SFT windows without changing the base split.")
    cli.add_argument("--version-header", action="store_true",
                     help="Prefix prompts with the Lean/Mathlib version pair; prepared windows must already match.")
    args = cli.parse_args()
    tokenizer, train, val, _ = load_training_data(args)
    config = SFTConfig(
        **training_options(args, val is not None),
        max_length=args.max_prompt + args.max_completion,
        completion_only_loss=True,
        model_init_kwargs={"torch_dtype": "float32" if args.cpu else "bfloat16"},
    )
    trainer = SFTTrainer(
        model=args.model,
        args=config,
        train_dataset=train,
        eval_dataset=val,
        processing_class=tokenizer,
        peft_config=lora_config(args.lora),
    )
    resume = sft_resume_checkpoint(args.output_dir, args.resume_from_checkpoint, trainer.args.world_size)
    if args.resume_from_checkpoint == "latest" and trainer.is_world_process_zero():
        print(f"SFT resume checkpoint: {resume or 'none (fresh start)'}", flush=True)
    trainer.train(resume_from_checkpoint=resume)
    if args.validation_pairs:
        trainer.save_metrics("eval", trainer.evaluate())
    trainer.save_model()


if __name__ == "__main__":
    main()
