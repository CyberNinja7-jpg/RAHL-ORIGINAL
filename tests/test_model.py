import unittest
import torch

from rahl.model import ModelConfig, RahlNativeTransformer


class ModelTests(unittest.TestCase):

    def setUp(self):
        self.config = ModelConfig(
            vocab_size=256,
            d_model=64,
            n_heads=4,
            n_layers=2,
            max_seq_len=32,
            dropout=0.0
        )

        self.model = RahlNativeTransformer(self.config)

    def test_output_shape(self):
        x = torch.randint(0, 256, (2, 16))
        logits, _ = self.model(x)

        self.assertEqual(logits.shape, (2, 16, 256))

    def test_training_loss(self):
        x = torch.randint(0, 256, (2, 16))
        y = torch.randint(0, 256, (2, 16))

        _, loss = self.model(x, y)

        self.assertTrue(torch.isfinite(loss))

    def test_independent_weight_initialization(self):
        self.assertEqual(
            self.model.embedding.weight.data_ptr(),
            self.model.output.weight.data_ptr()
        )


if __name__ == "__main__":
    unittest.main()
