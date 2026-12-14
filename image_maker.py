import hashlib
import os
import time
from pathlib import Path
import numpy as np
from PIL import Image
import torch
import torch.nn as nn

MODELS_DIR = Path("models")
OUTPUT_DIR = Path("outputs")


class VAEGANGenerator(nn.Module):
    """
    ConvTranspose2d decoder/generator mapping a latent vector z -> RGB image in [-1, 1].
    Adjust `latent_dim` and channel layers to match your trained VAE-GAN generator.
    """

    def __init__(self, latent_dim: int = 128, base_channels: int = 256):
        super().__init__()
        self.latent_dim = latent_dim
        self.project = nn.Sequential(
            nn.Linear(latent_dim, base_channels * 4 * 4),
            nn.BatchNorm1d(base_channels * 4 * 4),
            nn.LeakyReLU(0.2, inplace=True),
        )
        self.net = nn.Sequential(
            nn.Unflatten(1, (base_channels, 4, 4)),
            nn.ConvTranspose2d(base_channels, base_channels // 2, 4, 2, 1),
            nn.BatchNorm2d(base_channels // 2),
            nn.LeakyReLU(0.2, inplace=True),
            nn.ConvTranspose2d(base_channels // 2, base_channels // 4, 4, 2, 1),
            nn.BatchNorm2d(base_channels // 4),
            nn.LeakyReLU(0.2, inplace=True),
            nn.ConvTranspose2d(base_channels // 4, base_channels // 8, 4, 2, 1),
            nn.BatchNorm2d(base_channels // 8),
            nn.LeakyReLU(0.2, inplace=True),
            nn.ConvTranspose2d(base_channels // 8, 3, 4, 2, 1),
            nn.Tanh(),
        )

    def forward(self, z: torch.Tensor) -> torch.Tensor:
        h = self.project(z)
        return self.net(h)


_GENERATOR_MODEL: VAEGANGenerator | None = None
_DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")


def _find_checkpoint() -> Path | None:
    if not MODELS_DIR.exists():
        return None
    checkpoints = sorted(
        list(MODELS_DIR.glob("*.pt")) + list(MODELS_DIR.glob("*.pth")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return checkpoints[0] if checkpoints else None


def _get_generator(latent_dim: int = 128) -> VAEGANGenerator:
    global _GENERATOR_MODEL
    if _GENERATOR_MODEL is None:
        gen = VAEGANGenerator(latent_dim=latent_dim).to(_DEVICE)
        ckpt_path = _find_checkpoint()
        if ckpt_path is not None:
            state = torch.load(ckpt_path, map_location=_DEVICE)
            if isinstance(state, dict):
                for key in ("generator", "decoder", "G", "model_state_dict", "state_dict"):
                    if key in state and isinstance(state[key], dict):
                        state = state[key]
                        break
            try:
                gen.load_state_dict(state, strict=False)
            except Exception:
                pass
        gen.eval()
        _GENERATOR_MODEL = gen
    return _GENERATOR_MODEL


def _prompt_to_latent(prompt: str, latent_dim: int = 128) -> torch.Tensor:
    digest = hashlib.sha256(prompt.encode("utf-8")).digest()
    seed = int.from_bytes(digest[:8], "little") % (2**31)
    rng = np.random.default_rng(seed)
    z_np = rng.standard_normal((1, latent_dim)).astype(np.float32)
    return torch.from_numpy(z_np).to(_DEVICE)


def generate_image(prompt: str, image_size: tuple[int, int] = (256, 256)) -> Image.Image:
    """
    Generate an image from a text prompt using the VAE-GAN generator, save a PNG
    copy to `outputs/`, and return the PIL Image for direct UI rendering.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    gen = _get_generator(latent_dim=128)
    z = _prompt_to_latent(prompt or "aether visual", latent_dim=gen.latent_dim)

    with torch.no_grad():
        out = gen(z).squeeze(0).cpu()

    img_np = ((out.clamp(-1.0, 1.0) + 1.0) * 127.5).byte().permute(1, 2, 0).numpy()
    pil_img = Image.fromarray(img_np, mode="RGB")
    if image_size and pil_img.size != image_size:
        pil_img = pil_img.resize(image_size, Image.Resampling.BICUBIC)

    filename = f"aether_{int(time.time() * 1000)}_{os.getpid()}.png"
    out_path = OUTPUT_DIR / filename
    pil_img.save(out_path)
    return pil_img
