from pathlib import Path
import torch


def save_checkpoint(path, model, optimizer, step, config):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    torch.save({
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
        "step": step,
        "config": config.__dict__
    }, path)


def load_checkpoint(path, model, optimizer=None, device="cpu"):
    checkpoint = torch.load(
        path, map_location=device, weights_only=True
    )

    model.load_state_dict(checkpoint["model"])

    if optimizer is not None:
        optimizer.load_state_dict(checkpoint["optimizer"])

    return checkpoint["step"]
