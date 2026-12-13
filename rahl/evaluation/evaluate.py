import torch


@torch.no_grad()
def evaluate(model, loader, device="cpu"):
    model.eval()

    losses = []

    for x, y in loader:
        x, y = x.to(device), y.to(device)
        _, loss = model(x, y)
        losses.append(loss.item())

    model.train()

    if not losses:
        return None

    return {
        "loss": sum(losses) / len(losses),
        "perplexity": torch.exp(
            torch.tensor(sum(losses) / len(losses))
        ).item()
    }
