"""Hybrid CNN LSTM (Section III.C, Fig. 2) and the two ablation variants (Section IV)."""
import torch
from torch import nn

from . import config as C

CHANNELS = 13
N_S = len(C.COMPONENTS)


class EcoResonanceNet(nn.Module):
    """Input  [batch, days, 3, 3, channels]: a cell and its 8 neighbours for 14 days.
    Output the next day's five stress components, the next day's ERI, and hazard scores for 3 days.

    kind "cnn_lstm" is the paper's model. "cnn" drops the LSTM and averages over the days.
    "lstm" drops the CNN and reads the centre cell only.
    """

    def __init__(self, weights, scale=None, kind="cnn_lstm", hidden=64, dropout=0.15):
        super().__init__()
        self.kind = kind
        self.register_buffer("w", torch.as_tensor(weights, dtype=torch.float32))   # ERI weights
        # Typical day to day change of each component, so all five are learned equally well.
        self.register_buffer("scale", torch.ones(N_S) if scale is None
                             else torch.as_tensor(scale, dtype=torch.float32))
        if kind != "lstm":
            self.cnn = nn.Sequential(                                   # Equation 2
                nn.Conv2d(CHANNELS, 32, 3, padding=1), nn.ReLU(),
                nn.Conv2d(32, 48, 3), nn.ReLU(), nn.Flatten())          # 3x3 to 1x1
        size = CHANNELS if kind == "lstm" else 48
        if kind != "cnn":
            self.lstm = nn.LSTM(size, hidden, batch_first=True)         # Equation 3
            size = hidden
        self.drop = nn.Dropout(dropout)
        self.dense = nn.Sequential(nn.Linear(size, 64), nn.ReLU())
        self.stress = nn.Linear(64, N_S)
        self.hazard = nn.Linear(64, len(C.HAZARDS))
        nn.init.zeros_(self.stress.weight)
        nn.init.zeros_(self.stress.bias)

    def forward(self, x):
        B, T, H, W, K = x.shape
        today = x[:, -1, H // 2, W // 2, -N_S:]
        if self.kind == "lstm":
            z = x[:, :, H // 2, W // 2]
        else:
            z = self.cnn(x.reshape(B * T, H, W, K).permute(0, 3, 1, 2)).view(B, T, -1)
        z = z.mean(1) if self.kind == "cnn" else self.lstm(z)[0][:, -1]
        z = self.dense(self.drop(z))
        # The network learns the change from today, so it starts out as good as "same as today".
        # The network learns the change from today, so it starts out equal to "same as today".
        s = today + self.scale * self.stress(z)
        if not self.training:
            s = s.clamp(0, 1)
        return s, s @ self.w, self.hazard(z)                            # Equation 4
