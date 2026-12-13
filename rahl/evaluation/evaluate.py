import math
import torch


@torch.no_grad()
def evaluate(model, dataloader, device="cpu"):

    model.eval()
    losses = []

    for batch in dataloader:
        batch = batch.to(device)

        output = model(
            input_ids=batch,
            labels=batch
        )

        losses.append(output.loss.item())

    if not losses:
        raise ValueError("Evaluation dataset is empty.")

    loss = sum(losses) / len(losses)

    model.train()

    return {
        "loss": loss,
        "perplexity": math.exp(min(loss, 100))
    }
